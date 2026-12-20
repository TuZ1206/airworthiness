"""Isolated fictitious approvals. No real source, person or ledger is approved here."""
import csv
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from airworthiness import catalog, ingest
from airworthiness.graph_export import approved_graph_payload
from airworthiness.knowledge_maps import (REVIEW_FIELDS, load_review_ledger, node_context, public_map)
from airworthiness.review_evidence import location_matches, review_target
from tests.test_locator_integration import make_inputs, write_csv, QUOTE


SID = "CH01-S001"
NODE = "KM-CH01-N001"


def fixture():
    doc = dict(source_id=SID, chapter_id="ch01", document_code="TEST-1", document_status="effective",
               content_kind="extracted", sha256="a" * 64, review_status="approved",
               url="https://www.caac.gov.cn/test", body="第九条 适航证\n\n" + QUOTE,
               body_provenance={"original_sha256": "c" * 64, "markdown_sha256": "d" * 64})
    ref = dict(source_id=SID, source_locator="clause-9", quote=QUOTE)
    node = dict(knowledge_node_id=NODE, name="测试甲", category="测试", summary="测试内容",
                review_status="approved", source_refs=[ref])
    other = dict(deepcopy(node), knowledge_node_id="KM-CH01-N002", name="测试乙")
    relation = dict(knowledge_relation_id="KM-CH01-R001", from_node_id=NODE, type="组成",
                    to_node_id=other["knowledge_node_id"], review_status="approved", source_refs=[dict(ref)])
    payload = dict(chapter_id="ch01", version="test-v1", title="隔离测试", review_status="approved",
                   nodes=[node, other], relations=[relation])
    return payload, {SID: doc}


def fixture_approvals(payload, docs):
    entities = [("source", docs[SID]), ("knowledge_map", payload)]
    entities.extend(("knowledge_node", item) for item in payload["nodes"])
    entities.extend(("knowledge_relation", item) for item in payload["relations"])
    ledger = {}
    for kind, item in entities:
        target = review_target(kind, item, docs, payload["version"])
        ledger[kind, target["entity_id"]] = dict(target, reviewer="测试样例", review_status="approved",
                                                reviewed_at="2024-01-01T10:30:00+08:00", comment="仅测试")
    return ledger


class ReviewChecks(unittest.TestCase):
    def setUp(self):
        self.map, self.docs = fixture()
        self.ledger = fixture_approvals(self.map, self.docs)

    def context(self):
        return node_context(self.map, NODE, self.ledger, self.docs)

    def test_verified_source_reachable_but_navigation_excluded(self):
        self.map["nodes"][0]["source_refs"].append(dict(source_id="CH01-S020", role="navigation",
                                                       source_locator="受控原件第1章"))
        self.ledger = fixture_approvals(self.map, self.docs)
        allowed = self.context()["question_context"]["allowed_sources"]
        self.assertEqual([ref["source_id"] for ref in allowed], [SID])
        self.assertEqual(allowed[0]["source_locator"], "clause-9")
        self.assertEqual(allowed[0]["original_sha256"], "c" * 64)
        self.assertEqual(len(self.context()["relations"]), 1)

    def test_wrong_or_incomplete_approval_fails_closed(self):
        for key in list(self.ledger)[:3]:
            for field, bad in [("basis_source_ids", "CH01-S099"), ("data_version", "old"),
                               ("reviewer", " "), ("reviewed_at", "yesterday"),
                               ("reviewed_at", "2999-01-01T01:00:00+00:00"), ("review_status", "rejected")]:
                with self.subTest(key=key, field=field):
                    old = self.ledger[key][field]
                    self.ledger[key][field] = bad
                    self.assertIsNone(self.context())
                    self.ledger[key][field] = old

    def test_even_a_fresh_fingerprint_cannot_approve_false_locator_or_stale_document(self):
        for change in [dict(source_locator="clause-85"), dict(quote="并不存在的完整条文引文。"),
                       dict(source_locator=""), dict(quote="适航证")]:
            with self.subTest(change=change):
                payload = deepcopy(self.map)
                payload["nodes"][0]["source_refs"][0].update(change)
                self.assertIsNone(node_context(payload, NODE, fixture_approvals(payload, self.docs), self.docs))
        for change in [dict(document_status="abolished"), dict(document_status="unknown"),
                       dict(content_kind="metadata"), dict(content_kind="excerpt"), dict(review_status="pending"),
                       dict(body_provenance={})]:
            with self.subTest(change=change):
                docs = {SID: dict(self.docs[SID], **change)}
                self.assertFalse(public_map(self.map, fixture_approvals(self.map, docs), docs)["available"])

    def test_restricted_extractions_remain_unusable_with_matching_quote_and_signature(self):
        doc = {**self.docs[SID], "evidence_restricted": True}
        self.assertFalse(location_matches(self.map["nodes"][0]["source_refs"][0], doc))
        ledger = fixture_approvals(self.map, {SID: doc})
        self.assertFalse(public_map(self.map, ledger, {SID: doc})["available"])

    def test_bare_approved_csv_does_not_become_public_approval(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            make_inputs(root, alias=True)
            path = root / "data/chapters/ch01/sources.csv"
            with path.open(encoding="utf8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            rows[0]["review_status"] = "approved"
            write_csv(path, ingest.SOURCE_FIELDS, rows)
            database = root / "test.sqlite"
            result = catalog.build_catalog(root, database)
            self.assertIn("unverified_approval", {issue["kind"] for issue in result["issues"]})
            self.assertEqual(catalog.document(database, SID)["review_status"], "update_required")
            self.assertTrue(all(d["review_status"] != "approved" for d in catalog.resources(database)["items"]))
            self.assertFalse(any(approved_graph_payload(database).values()))

    def test_revisions_and_source_changes_invalidate_existing_approval(self):
        for change in [dict(document_code="TEST-2"), dict(sha256="e" * 64),
                       dict(body=self.docs[SID]["body"] + "\n新增内容"), dict(url="https://www.caac.gov.cn/b"),
                       dict(body_provenance={"original_sha256": "b" * 64, "markdown_sha256": "d" * 64})]:
            with self.subTest(change=change):
                self.assertFalse(public_map(self.map, self.ledger, {SID: dict(self.docs[SID], **change)})["available"])
        self.map["version"] = "test-v2"
        self.assertIsNone(self.context())
        self.map["version"] = "test-v1"
        self.map["nodes"][0]["summary"] = "本次未经核对的改动"
        self.assertIsNone(self.context())

    def test_ledger_revocation_overrides_snapshot_in_api_context_and_all_exports(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            make_inputs(root, alias=True)
            source_path = root / "data/chapters/ch01/sources.csv"
            with source_path.open(encoding="utf8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            rows[0]["review_status"] = "approved"
            write_csv(source_path, ingest.SOURCE_FIELDS, rows)
            manifest = root / "data/acquired/manifest.json"
            data = json.loads(manifest.read_text(encoding="utf8"))
            data[SID]["original_sha256"] = "c" * 64
            manifest.write_text(json.dumps(data), encoding="utf8")
            maps = root / "data/knowledge-maps"
            maps.mkdir()
            (maps / "ch01.json").write_text(json.dumps(self.map), encoding="utf8")
            reviews = root / "data/reviews"
            reviews.mkdir()
            docs = {doc["source_id"]: doc for doc in ingest.load_inputs(root)[1]}
            ledger = fixture_approvals(self.map, docs)
            path = reviews / "review-ledger.csv"
            write_csv(path, REVIEW_FIELDS, ledger.values())
            database = root / "test.sqlite"
            catalog.build_catalog(root, database)
            self.assertTrue(catalog.knowledge_map(database, "ch01")["available"])
            self.assertTrue(catalog.knowledge_node(database, NODE)["question_context"]["allowed_sources"])
            exported = approved_graph_payload(database)
            self.assertEqual(len(exported["knowledge_nodes"]), 2)
            self.assertEqual(len(exported["knowledge_relations"]), 1)
            self.assertEqual(len(exported["canonical_documents"]), 1)
            # An inconsistent normalized table must not be masked by the old cached snapshot.
            with catalog.connect(database) as db:
                db.execute("UPDATE documents SET document_code='OLD' WHERE source_id=?", (SID,))
                db.commit()
            self.assertFalse(catalog.knowledge_map(database, "ch01")["available"])
            self.assertFalse(any(approved_graph_payload(database).values()))
            with catalog.connect(database) as db:
                db.execute("UPDATE documents SET document_code='TEST-1' WHERE source_id=?", (SID,))
                db.execute("UPDATE knowledge_source_refs SET source_locator='clause-999'")
                db.commit()
            self.assertIsNone(catalog.knowledge_node(database, NODE))
            self.assertEqual(approved_graph_payload(database)["knowledge_nodes"], [])
            with catalog.connect(database) as db:
                db.execute("UPDATE knowledge_source_refs SET source_locator='clause-9'")
                db.execute("INSERT INTO review_ledger(entity_type, entity_id, review_status, line) "
                           "VALUES('source', ?, 'update_required', 99)", (SID,))
                db.commit()
            self.assertFalse(catalog.knowledge_map(database, "ch01")["available"])
            self.assertFalse(catalog.chapter(database, "ch01")["knowledge_map"]["available"])
            self.assertIsNone(catalog.knowledge_node(database, NODE))
            self.assertFalse(any(approved_graph_payload(database).values()))
            invalid = dict(ledger["source", SID], reviewed_at="bad-date")
            write_csv(path, REVIEW_FIELDS, [*ledger.values(), invalid])
            _, latest, errors = load_review_ledger(root)
            self.assertTrue(errors)
            self.assertFalse(public_map(self.map, latest, docs)["available"])
