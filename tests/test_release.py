import json
import unittest
from pathlib import Path

from airworthiness.bindings import can_share, load_bindings, source_binding_matches
from airworthiness.identity import build_document_identity
from airworthiness.ingest import read_csv, share_originals
from airworthiness.release import regressions
from airworthiness.extraction_risks import flag_risks

ROOT = Path(__file__).resolve().parents[1]


class RecoveryTests(unittest.TestCase):
    def test_audited_binding_invalidates_changed_version_and_all_attachments(self):
        rows = read_csv(ROOT / "data/chapters/ch01/sources.csv")
        manifest = json.loads((ROOT / "data/acquired/manifest.json").read_text("utf8"))
        bindings = load_bindings(ROOT)
        for sid in ("CH01-S005", "CH01-S006", "CH01-S008", "CH01-S020"):
            row = next(x for x in rows if x["source_id"] == sid)
            entry, pin = manifest[sid], bindings[sid]
            header = (ROOT / f"data/chapters/ch01/documents/{sid}.md").read_text("utf-8-sig")
            self.assertTrue(source_binding_matches(row, entry, pin, header))
            self.assertTrue(source_binding_matches(dict(row, sha256="2"*64), entry, pin, header + "\n新备注"))
            self.assertFalse(source_binding_matches(row, dict(entry, sha256="1"*64), pin, header))
            self.assertFalse(source_binding_matches(row, dict(entry, archive_member_sha256="a"*64), pin, header))
            self.assertFalse(source_binding_matches(dict(row, document_code="R1"), entry, pin, header))
            self.assertFalse(source_binding_matches(dict(row, publish_date="2000-01-01"), entry, pin, header))
            self.assertFalse(source_binding_matches(row, entry, pin, header.replace(entry["original_sha256"], "c"*64)))

    def test_different_files_dates_and_versions_never_use_longest_text(self):
        target = dict(source_id="t", document_code="AP-1-R2", publish_date="2025-06-01",
                      document_status="effective", url="https://www.caac.gov.cn/a",
                      title="同名", review_status="pending", chapter_id="ch01", body="摘录",
                      sha256="a"*64, content_kind="excerpt", body_provenance={"pdf_sha256": "d"*64})
        donor = dict(target, source_id="d", sha256="b"*64, content_kind="extracted", body="原文")
        self.assertTrue(can_share(target, donor))
        for change in (dict(document_code="AP-1-R1"), dict(publish_date="2020-06-01"),
                       dict(document_status="abolished"), dict(body_provenance={"pdf_sha256":"f"*64})):
            self.assertFalse(can_share(target, dict(donor, **change)))
        share_originals([target, donor, dict(donor, source_id="x", body="较长但不同的原文")])
        self.assertNotIn("reused_from", target)
        docs = [donor, dict(donor, source_id="2", sha256="c"*64),
                dict(donor, source_id="3", body="不同的提取文本")]
        self.assertEqual(len(build_document_identity(docs)["canonical_documents"]), 2)

    def test_regressions_cannot_be_offset_by_different_sources_or_terms(self):
        minimum = dict(sources=2, chapters=1, terms=1, effective_readable=1,
                       readable_ids=["a"], located_terms=["t"])
        report = dict(totals=dict(sources=2, chapters=1), metrics=dict(terms=1, effective_readable=1),
                      issues=[], errors=[])
        self.assertEqual(regressions(report, minimum, ["a"], ["t"]), [])
        self.assertEqual(len(regressions(report, minimum, ["b"], ["other"])), 2)
        report["issues"].append(dict(kind="stale_acquisition", source_id="x"))
        self.assertTrue(regressions(report, minimum, ["a"], ["t"]))

    def test_scans_restrict_evidence_without_rewriting_text(self):
        source = dict(content_kind="extracted", body="原文", extraction_note="",
                      body_provenance={"original_sha256": "d01b166bde42a42de531770ff1e046f07491b7bb8daaa2951f2cdbb5b3bc4ff8"})
        flag_risks([source])
        self.assertTrue(source["evidence_restricted"])
        self.assertEqual(source["body"], "原文")
        self.assertIn("指数", source["extraction_note"])
