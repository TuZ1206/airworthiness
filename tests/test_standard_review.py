import csv
import hashlib
import json
from pathlib import Path
import unittest

from airworthiness.access_notes import enrich_access_notes
from airworthiness.acquire import extract_html


ROOT = Path(__file__).resolve().parents[1]


class StandardReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {}
        for path in (ROOT / "data/chapters").glob("ch*/sources.csv"):
            with path.open(encoding="utf-8-sig", newline="") as stream:
                cls.sources.update({row["source_id"]: row for row in csv.DictReader(stream)})
        cls.review = json.loads((ROOT / "data/verification/standards-review.json").read_text(encoding="utf-8"))

    def test_each_registration_matches_its_edition_and_channel(self):
        seen = set()
        for standard in self.review["standards"]:
            for source in standard["sources"]:
                sid = source["source_id"]
                self.assertNotIn(sid, seen)
                seen.add(sid)
                row = self.sources[sid]
                self.assertEqual(row["url"], standard["status_url"])
                self.assertEqual(row["document_code"], standard["standard_code"])
                if standard["title"]:
                    self.assertEqual(row["title"], standard["title"])
                    self.assertEqual(row["publish_date"], standard["publish_date"])
                self.assertTrue(source["next_step"])
                record = dict(row, content_kind="metadata")
                enrich_access_notes(ROOT, [record])
                self.assertEqual(record["access_checked_at"], self.review["checked_at"])
                self.assertEqual(record.get("standard_access_url"), standard["access_url"])
                self.assertIn(source["next_step"], record["access_note"])
                if "original" in standard:
                    self.assertTrue(source["pdf_pages"])
                    self.assertTrue(set(source["pdf_pages"]) <= set(standard["original"]["visually_checked_pages"]))
                    self.assertIn(source["locator"], record["access_note"])
        self.assertEqual(seen, {sid for sid, doc in self.sources.items()
                                if doc["document_code"].startswith(("HB ", "GB/T "))})

    def test_disallow_wrong_edition_changed_url_and_readable_replacement(self):
        doc = self.sources["CH04-S011"]
        for changes in (dict(document_code="GB/T 36439-2018"),
                        dict(url=self.sources["CH04-S008"]["url"]), dict(content_kind="extracted")):
            row = dict(doc, **changes)
            enrich_access_notes(ROOT, [row])
            self.assertNotIn("standard_access_url", row)
            self.assertNotIn("access_note", row)

    def test_edition_notice_and_state_page_are_not_erroneous_downloads(self):
        manifest = json.loads((ROOT / "data/acquired/manifest.json").read_text(encoding="utf-8"))
        item, row = manifest["CH04-S011"], self.sources["CH04-S011"]
        self.assertEqual(item["landing_url"], row["url"])
        self.assertEqual(item["source_sha256"], row["sha256"])
        self.assertEqual(item["content_kind"], "metadata")
        data = (ROOT / item["path"]).read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), item["sha256"])
        for expected in ["2027-02-01", "GB/T 36439-2018", "GB/T 36439-2026"]:
            self.assertIn(expected, data.decode("utf-8"))
        self.assertNotIn("系统提示", data.decode("utf-8"))
        with (ROOT / "data/chapters/ch04/nodes.csv").open(encoding="utf-8-sig") as stream:
            node = next(r for r in csv.DictReader(stream) if r["node_id"] == "CH04-N007")
        self.assertEqual(node["name"], self.sources[node["source_id"]]["title"])

    def test_amendment_is_not_a_replacement_for_the_base_standard(self):
        gbt = next(x for x in self.review["standards"] if x["standard_code"] == "GB/T 3362-2017")
        self.assertEqual(gbt["implementation_date"], "2018-09-01")
        self.assertEqual(gbt["amendment"]["implementation_date"], "2021-02-01")
        self.assertNotEqual(gbt["status_url"], gbt["amendment"]["status_url"])

    def test_standard_parser_skips_login_bar_and_rejects_error_pages(self):
        url = self.sources["CH04-S011"]["url"]
        html = """<meta charset="utf-8"><div class="container">登录</div>
          <h4>标准题名</h4><span class="s-status">国家标准</span><span class="s-status">即将实施</span>
          <dt class="basicInfo-item name">标准号</dt><dd>GB/T 36439-2026</dd>
          <dt class="basicInfo-item name">实施日期</dt><dd>2027-02-01</dd>
          <dt class="basicInfo-item name">全部代替标准</dt><dd>GB/T 36439-2018</dd>"""
        result = extract_html(html.encode(), url)
        self.assertEqual(result.content_kind, "metadata")
        self.assertEqual(result.title, "标准题名")
        self.assertIn("GB/T 36439-2026 即将实施", result.markdown)
        self.assertIn("2027-02-01", result.markdown)
        self.assertIn("GB/T 36439-2018", result.markdown)
        self.assertNotIn("登录", result.markdown)
        for text in ["无法找到该页面", "为您找到相关结果约 0 个"]:
            raw = ('<meta charset="utf-8">' + text).encode()
            self.assertEqual(extract_html(raw, url).content_kind, "failed")
