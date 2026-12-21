"""Offline tests for the Phase 6 preflight. No official cache or network required."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from scripts import phase6_review as pre


class PhaseSixReview(unittest.TestCase):
    def test_all_reference_and_pilot_questions_are_scoped(self):
        notes = json.loads(pre.CONFIG.read_text("utf8"))
        self.assertEqual(len(notes["pilot"]), 17)
        self.assertEqual(len(notes["questions"]), 146)
        self.assertEqual(len(set(notes["questions"].values())), 146)
        self.assertEqual(len(notes["alternatives"]), 6)
        priority = {k for k in notes["questions"] if k.startswith(("KM-CH02-", "KM-CH06-"))}
        self.assertEqual(len(priority), 34)
        self.assertTrue(priority.issubset(notes["sections"]))
        for key, (sid, anchor, page, _, text) in notes["alternatives"].items():
            self.assertNotEqual(key.partition("@")[2], sid)
            self.assertIn(sid.split("-")[0], key)
            self.assertGreater(page, 0)
            self.assertTrue(anchor.startswith("paragraph-"))
            self.assertGreaterEqual(len(pre.compact(text)), 8)

    def test_retire_stale_engineering_notes_on_content_change(self):
        notes = json.loads(pre.CONFIG.read_text("utf8"))
        packet = {"pilot": [{"key": k} for k in notes["pilot"]],
                  "references": [{"key": k, "status": "待补依据" if k in notes["alternatives"] else "候选定位"}
                                 for k in notes["questions"]]}
        with self.assertRaisesRegex(ValueError, "旧建议"):
            pre.validate_scope(packet, notes)
        packet["references"].pop()
        with self.assertRaisesRegex(ValueError, "审核对象"):
            pre.validate_scope(packet, notes)

    def test_backfill_requires_a_single_contiguous_match(self):
        quote = "ＡBC 试样一二三四"
        norm = pre.compact(quote)
        pages = {1: "无关", 2: pre.compact("aBC\n试样一二三四")}
        self.assertEqual(pre.check_page(quote, pages, None), (2, "补页匹配"))
        self.assertEqual(pre.check_page(quote, pages, 1), (None, "原页不符"))
        self.assertEqual(pre.check_page(quote, pages, 2), (2, "原页匹配"))
        for candidate in ({1: norm, 2: norm}, {1: norm + norm}, {1: norm[:3], 2: norm[3:]}):
            self.assertIsNone(pre.check_page(quote, candidate, None)[0])
        self.assertIsNone(pre.check_page("无关", pages, 1)[0])

    def test_untrusted_bytes_cannot_become_an_official_pdf(self):
        raw = b"%PDF-1.7 verified-example"
        source = {"pdf_sha256": pre.sha(raw)}
        self.assertEqual(pre.member_bytes(raw, source), raw)
        self.assertIsNone(pre.member_bytes(raw + b"!", source))
        with patch.object(pre.subprocess, "run") as tar:
            self.assertIsNone(pre.member_bytes(raw, dict(original_sha256="0" * 64, archive_member_sha256="1"*64)))
            tar.assert_not_called()
            tar.return_value.stdout = raw
            archive = b"RAR-test"
            meta = dict(original_sha256=pre.sha(archive), archive_member_sha256="2"*64)
            self.assertIsNone(pre.member_bytes(archive, meta))
            meta["archive_member_sha256"] = pre.sha(raw)
            self.assertEqual(pre.member_bytes(archive, meta), raw)

    def test_mirror_lookup_binds_url_size_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            url = "https://www.caac.gov.cn/test.pdf"
            key = hashlib.sha256(url.encode()).hexdigest()
            meta = directory / (key + ".json")
            raw = directory / (key + ".bin")
            data = b"%PDF-test"
            raw.write_bytes(data)
            fields = dict(request_url=url, url=url, original_sha256=pre.sha(data), size=len(data))
            meta.write_text(json.dumps(fields), "utf8")
            self.assertEqual(pre.mirror_bytes(directory, url), data)
            for broken in [dict(url=url + "x"), dict(size=2), dict(original_sha256="f"*64)]:
                meta.write_text(json.dumps(dict(fields, **broken)), "utf8")
                self.assertIsNone(pre.mirror_bytes(directory, url))

    def test_controlled_file_remains_navigation_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / ".cache/controlled-standards/HB-8605-2021.pdf"
            source.parent.mkdir(parents=True)
            with pymupdf.open() as pdf:
                for _ in range(25):
                    pdf.new_page()
                pdf.save(source)
            verifier = pre.Originals(root, {"sources": {}})
            doc = dict(source_id="CH01-S020", document_code="test", url="https://std.samr.gov.cn/test")
            obj = dict(status="仅导航", original_sha256=pre.sha(source.read_bytes()))
            outcome = verifier.audit(doc, obj)
            self.assertEqual(outcome["match"], "受控原件哈希吻合")
            self.assertEqual(outcome["pdf"], "")
            self.assertNotIn("quote", outcome)
            obj["original_sha256"] = "b" * 64
            self.assertEqual(verifier.audit(doc, obj)["match"], "受控原件待核")

    def test_actual_public_map_and_context_reject_withdrawn_or_amended_evidence(self):
        results = {r["name"]: r for r in pre.exercise()}
        self.assertEqual(len(results), 10)
        self.assertEqual([r["name"] for r in results.values() if r["passed"]], ["对照组"])
        for name in ["来源被撤销", "来源退回修改", "原件哈希变化", "来源文号换版", "证据定位变化", "章图被撤销"]:
            self.assertFalse(results[name]["context"])
            self.assertEqual(results[name]["nodes"], 0)
        self.assertEqual(results["首节点被拒绝"]["nodes"], 1)
        self.assertEqual(results["首节点被拒绝"]["relations"], 0)
        self.assertEqual(results["单条关系被拒绝"]["nodes"], 2)
        self.assertEqual(results["单条关系被拒绝"]["relations"], 0)

    def test_output_is_separate_and_tampering_or_input_drift_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            workbench = directory / "old"
            workbench.mkdir()
            (workbench / "references.csv").write_text("example", "utf8")
            with self.assertRaisesRegex(ValueError, "上版审核包"):
                pre.write_report(workbench, {})
            report = dict(data_signature="local-test", notes_sha256=pre.sha(pre.CONFIG.read_bytes()),
                          as_of=pre.date.today().isoformat())
            with patch.object(pre, "render", return_value="预审样例"), patch.object(pre, "data_signature",
                                                                                  return_value="local-test") as sig:
                pre.write_report(directory, report)
                self.assertEqual(pre.check_output(directory, directory), report)
                sig.return_value = "revised-test"
                with self.assertRaisesRegex(ValueError, "输入"):
                    pre.check_output(directory, directory)
                (directory / "preflight.html").write_text("changed", "utf8")
                with self.assertRaisesRegex(ValueError, "校验不符"):
                    pre.check_output(directory, directory)


if __name__ == "__main__":
    unittest.main()
