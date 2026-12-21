"""Offline reviewer notes cannot change source approvals or bypass evidence checks."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from airworthiness.review_workbench import (SCHEMA, _reference, read_opinions, validate_opinions)
from scripts.build_review_workbench import csv_safe, write_packet


class ReviewWorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.doc = dict(source_id="CH01-S003", chapter_id="ch01", title="样本", document_code="EX-1",
                        review_status="pending", document_status="effective", content_kind="extracted",
                        extraction_note="仅供核查", url="https://www.caac.gov.cn/",
                        body="第十条 参考条款\n\n逐字短引必须回到正文段落核实。")
        self.ref = {"source_id": self.doc["source_id"]}
        self.hint = {"source_locator": "clause-10", "quote": "逐字短引必须回到正文段落核实。"}
        self.base = {"entity_id": "KM-CH01-N002", "kind": "节点", "entity_type": "knowledge_node",
                     "name": "样本", "summary": "说明", "chapter": "ch01", "review_status": "pending",
                     "item_status": "pending", "basis_source_ids": self.doc["source_id"], "data_version": "v2"}
        self.item = _reference(self.base, self.ref, self.doc, self.hint)
        self.packet = {"schema": SCHEMA, "references": [self.item], "pilot": [], "data_signature": "v",
                       "counts": {"候选定位": 1}}
        self.event = dict(key=self.item["key"], fingerprint=self.item["fingerprint"], data_signature="v",
                          action="建议采纳", reviewer="演示", reviewed_at="2024-10-08T09:00:00+08:00",
                          opinion="仅测试逻辑。")

    def test_only_verbatim_text_at_an_existing_anchor_becomes_a_candidate(self):
        self.assertEqual(self.item["status"], "候选定位")
        self.assertEqual(self.item["label"], "第10条 · 段落已定位，页码待核")
        self.assertTrue(self.item["reader"].endswith("#reading-clause-10"))
        self.assertNotIn("quote", self.ref)
        changed = _reference(self.base, self.ref, dict(self.doc, body="新增原文"), self.hint)
        self.assertEqual(changed["status"], "定位失效")
        self.assertFalse(changed["quote"])
        self.assertNotEqual(changed["fingerprint"], self.item["fingerprint"])
        for update in (dict(content_kind="metadata"), dict(evidence_restricted=True),
                       dict(document_status="abolished"), dict(document_status="unknown")):
            item = _reference(self.base, self.ref, {**self.doc, **update}, self.hint)
            self.assertNotIn("#", item["reader"])
            self.assertFalse(item["quote"])
        nav = _reference(self.base, {**self.ref, "role": "navigation"}, self.doc, self.hint)
        self.assertEqual(nav["status"], "仅导航")
        self.assertFalse(nav["quote"])

    def test_notes_cannot_approve_or_reuse_stale_fingerprints(self):
        pack = {"schema": SCHEMA, "data_signature": "v", "events": [self.event]}
        self.assertEqual(validate_opinions(self.packet, pack), 1)
        for change in (dict(action="approved"), dict(review_status="approved"), dict(reviewer=" "),
                       dict(data_signature="old"), dict(fingerprint="other"), dict(key="no_such_ref"),
                       dict(reviewed_at="2020-01-01"), dict(reviewed_at="2999-01-01T12:00:00Z")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_opinions(self.packet, {**pack, "events": [{**self.event, **change}]})
        with self.assertRaises(ValueError):
            validate_opinions(self.packet, {**pack, "events": [self.event, self.event]})
        self.item["status"] = "识别受限"
        with self.assertRaises(ValueError):
            validate_opinions(self.packet, pack)
        self.assertEqual(self.doc["review_status"], "pending")

    def test_sheet_round_trip_hashes_overwrite_guard_and_script_escaping(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.item["summary"] = "</script><script>alert(0)</script>"
            manifest = write_packet(folder, self.packet)
            self.assertEqual(manifest["html_sha256"], manifest["files"]["index.html"])
            html = (folder / "index.html").read_text(encoding="utf8")
            self.assertEqual(html.count("<script>"), 1)
            self.assertNotIn("onclick=", html)
            self.assertEqual(csv_safe("  =A1"), "'  =A1")
            path = folder / "references.csv"
            with path.open(encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertFalse(row["reviewer"])
            row.update(self.event)
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
            self.assertEqual(validate_opinions(self.packet, read_opinions(path)), 1)
            tampered = read_opinions(path)
            tampered["sheet_values"][0]["quote"] = "改动了被核查的原文"
            with self.assertRaisesRegex(ValueError, "已被改动"):
                validate_opinions(self.packet, tampered)
            with self.assertRaisesRegex(ValueError, "另选输出目录"):
                write_packet(folder, self.packet)
            js = folder / "opinion.json"
            js.write_text(json.dumps(read_opinions(path)), encoding="utf-8")
            self.assertEqual(validate_opinions(self.packet, read_opinions(js)), 1)
