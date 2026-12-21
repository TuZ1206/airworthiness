"""Related reading must never upgrade a missing term locator or bypass review."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from airworthiness import catalog, glossary_context as gc, reading, release


class RelatedPassageTests(unittest.TestCase):
    def setUp(self):
        self.quote = "对于这个试验件，应核对材料和制造过程的记录。"
        self.body = "## 第九条 试验规定\n\n" + self.quote
        self.anchor = next(p["id"] for p in reading.document_locations(self.body) if p["kind"] == "paragraph")
        self.term = dict(term_id="CH03-T011", term="案例术语", source_id="CH03-S003",
                         chapter_id="ch03", locator_status="source_only", review_status="pending",
                         locator_anchor="", locator_evidence="", has_page="false", definition_verified=False,
                         anchor_or_url="/chapters/ch03?source=CH03-S003")
        self.sid = "CH03-S005"
        self.docs = {sid: dict(chapter_id="ch03", source_id=sid, document_code="AC-1",
                               review_status="pending", document_status="effective",
                               content_kind="fulltext", body=self.body, html=reading.render_document(self.body)[0])
                     for sid in [self.sid, self.term["source_id"]]}
        self.rule = gc.Pointer("案例术语", "CH03-S003", self.sid, "AC-1", self.anchor, self.quote, "范围须另核。")
        rule = patch.dict(gc.POINTERS, {self.term["term_id"]: self.rule})
        rule.start()
        self.addCleanup(rule.stop)

    def test_original_direct_locator_and_definition_are_independent(self):
        result = gc.add_related_passages([self.term], self.docs, {})[0]
        passage = result.pop("related_passage")
        self.assertEqual(result, self.term)
        self.assertEqual(passage["quote"], self.quote)
        self.assertEqual(passage["source_id"], self.sid)
        self.assertEqual(passage["anchor"], self.anchor)
        self.assertIn("第9条", passage["label"])
        for status in ("verified_clause", "text_match"):
            row = dict(self.term, locator_status=status, related_passage=passage)
            self.assertNotIn("related_passage", gc.add_related_passages([row], self.docs, {})[0])

    def test_scope_and_current_review_are_checked_on_both_ends(self):
        for sid in self.docs:
            for override in [dict(chapter_id="ch04"), dict(content_kind="metadata"), dict(content_kind="excerpt"),
                             dict(body=""), dict(document_status="abolished"), dict(document_status="unknown"),
                             dict(evidence_restricted=True), dict(review_status="rejected"),
                             dict(review_status="update_required")]:
                with self.subTest(sid=sid, override=override):
                    docs = copy.deepcopy(self.docs)
                    docs[sid].update(override)
                    self.assertIsNone(gc.related_passage(self.term, docs, {}))
            for decision in ("revoked", "rejected", "update_required"):
                ledger = {("source", sid): {"review_status": decision}}
                self.assertIsNone(gc.related_passage(self.term, self.docs, ledger))
        for change in (dict(term="改名"), dict(source_id=self.sid), dict(review_status="revoked")):
            self.assertIsNone(gc.related_passage(dict(self.term, **change), self.docs, {}))

    def test_duplicate_changed_or_missing_prose_cannot_reuse_the_old_pointer(self):
        current = gc.related_passage(self.term, self.docs, {})
        for body in (self.body + "\n\n" + self.quote, self.body + "已修改", "没有原文。"):
            self.docs[self.sid]["body"] = body
            self.assertIsNone(gc.related_passage(self.term, self.docs, {}))
            self.assertIsNone(gc.related_passage(self.term, self.docs, {}, stored=current))

    def test_release_compares_chapter_document_and_target(self):
        row = gc.add_related_passages([self.term], self.docs, {})[0]
        stats = {"terms": 1, "related_passages": 1}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "chapters").mkdir()
            (root / "chapters/ch03.json").write_text(json.dumps({"glossary": [row]}), encoding="utf8")
            terms = {row["term_id"]: row}
            release.check_related_passages(root, terms, self.docs, stats)
            with self.assertRaises(ValueError):
                release.check_related_passages(root, terms, self.docs, dict(stats, related_passages=0))
            self.docs[self.sid]["html"] = "<p>No anchor</p>"
            with self.assertRaises(ValueError):
                release.check_related_passages(root, terms, self.docs, stats)
            row["related_passage"]["quote"] = "人为改写"
            with self.assertRaises(ValueError):
                release.check_related_passages(root, terms, self.docs, stats)

    def test_context_module_participates_in_catalog_invalidation(self):
        with TemporaryDirectory() as tmp, patch.object(catalog, "__file__", str(Path(tmp) / "catalog.py")):
            before = catalog.input_fingerprint(tmp)
            (Path(tmp) / "glossary_context.py").write_text("# new registration", encoding="utf8")
            self.assertNotEqual(catalog.input_fingerprint(tmp), before)
