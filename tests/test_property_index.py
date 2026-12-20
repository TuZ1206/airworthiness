import csv
import tempfile
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

from airworthiness.app import create_app
from airworthiness.property_index import FIELDS, entity_mappings, load_property_index
from airworthiness.static_export import _property_page
from tests.test_static_export import make_inputs, write_csv


class PropertyIndexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        make_inputs(self.root)
        self.path = self.root / "data/property-index/source-map.csv"
        with self.path.open(encoding="utf-8-sig") as stream:
            self.rows = list(csv.DictReader(stream))

    def test_card_chapters_come_from_visible_mappings_in_both_views(self):
        rows = self.rows
        for row in rows:
            row["property_id"] = "stiffness"
        rows[0]["mapping_status"] = "approved"
        rows[2]["mapping_status"] = "revoked"
        rows.append(dict(rows[2], property_id="manufacturing", mapping_status="pending"))
        write_csv(self.path, FIELDS, rows)
        client = create_app({"TESTING": True, "DATA_ROOT": self.root,
                             "DATABASE": self.root / "test.sqlite3"}).test_client()
        for html in [client.get("/properties-preview").data, _property_page(client, "/test")]:
            soup = BeautifulSoup(html, "html.parser", from_encoding="utf-8")
            links = {a["href"]: a.select_one(".chapters").get_text(strip=True)
                     for a in soup.select(".property-card")}
            self.assertEqual(links["#index-stiffness"], "第 1 章")
            self.assertEqual(links["#index-manufacturing"], "第 2 章")
            self.assertEqual(links["#index-general"], "暂无可浏览来源")
            self.assertEqual(len(soup.select("#index-stiffness li")), 2)
            self.assertNotIn(rows[2]["source_id"], soup.select_one("#index-stiffness").get_text())
            self.assertIn("归类已核验", soup.select_one("#index-stiffness").get_text())
            self.assertIn("待专业审核", soup.select_one("#index-stiffness").get_text())

    def test_withdrawn_mapping_is_not_inherited_by_terms(self):
        for state in ["rejected", "revoked", "update_required"]:
            self.rows[0]["mapping_status"] = state
            write_csv(self.path, FIELDS, self.rows)
            parsed = load_property_index(self.root, self.rows)
            self.assertEqual(entity_mappings(self.root, parsed), [])

    def test_reject_unknown_mapping_state_and_unexplained_decision(self):
        for state, note in [("not_a_state", "待核"), ("approved", " ")]:
            self.rows[0].update(mapping_status=state, mapping_note=note)
            write_csv(self.path, FIELDS, self.rows)
            with self.assertRaisesRegex(ValueError, "property review"):
                load_property_index(self.root, self.rows)
