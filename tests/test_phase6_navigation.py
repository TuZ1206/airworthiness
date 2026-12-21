"""Safety boundaries and literal paragraph recall, without a provider or secret."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

from airworthiness.navigation import Navigator, _abbreviations
from airworthiness.passage_search import focused, install, search


class LocalReadingTests(unittest.TestCase):
    def test_off_topic_and_private_requests_stop_before_provider(self):
        model = Mock()
        reader = Navigator(Path.cwd(), Path("unused-test.sqlite3"), model=model)
        reader.index = Mock()
        reader.index.load.return_value = ({}, {}, {}, [], [])
        for message in ("请提供审核人员私人联系方式", "这批蜂窝芯的检验结果", "替本人签发适航许可证",
                        "能否带伤飞行", "想给全部机型开一个统一检修间隔", "查询酒店住宿"):
            with self.subTest(message=message):
                answer = reader.navigate(message, allow_external=True)
                self.assertFalse(answer["items"])
                self.assertTrue(answer["navigation_only"])
        model.expand.assert_not_called()

    def test_article_must_exist_and_reference_is_not_a_clause(self):
        rows = [
            ("paragraph-1", "", 1, 0, "第21.9条 声明", "第21.9条声明"),
            ("paragraph-2", "", 1, 0, "声明的处理包括下列内容", "声明的处理包括下列内容"),
            ("paragraph-3", "", 2, 0, "声明的处理包括下列内容", "声明的处理包括下列内容"),
        ]
        self.assertIsNone(focused(rows, "声明的处理", "21.99"))
        hit = focused(rows, "声明的处理", "21.9")
        self.assertEqual(hit[1:4], ("paragraph-2", "", 1))

    def test_phrase_index_enforces_candidate_set_and_treats_input_as_data(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "cache.sqlite3"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE passages (body_key,anchor,clause,page,attachment,quote,normalized)")
                for body in ("public", "withdrawn"):
                    text = "确定材料载荷分布与零部件的制造方法。"
                    db.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?)",
                               (body, "paragraph-21", "", 1, 0, text, text))
                install(db)
                capable = db.execute("SELECT 1 FROM sqlite_master WHERE name='passage_search'").fetchone()
            self.assertEqual(search(path, "材料载荷分布", {}), {})
            hits = search(path, '材料载荷分布 OR " * NEAR', {"unit": "public"})
            self.assertEqual(set(hits), {"public"} if capable else set())
            self.assertNotIn("withdrawn", hits)

    def test_technical_abbreviation_is_distinct_from_document_code(self):
        self.assertEqual(_abbreviations("ccar-26里dti是什么"), {"dti"})
        self.assertEqual(_abbreviations("ccar-25-r4的pdf在哪里"), set())
