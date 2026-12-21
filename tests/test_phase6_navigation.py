"""Safety boundaries and literal paragraph recall, without a provider or secret."""
from contextlib import closing
from pathlib import Path
import sqlite3
import json
import tempfile
import unittest
from unittest.mock import Mock

from scripts import evaluate_navigation as evaluation
from airworthiness.navigation import Navigator, _abbreviations, _best_passage, _clip
from airworthiness.question_model import case_record, QuestionModel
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

    def test_date_context_beats_similar_earlier_paragraph(self):
        rows = [("paragraph-" + str(i), "", 7, 0, line, line)
                for i, line in enumerate(("2023年1月3日以后递交的结构载荷计划。",
                                         "2024年1月3日以后递交的结构载荷计划。"))]
        hit = focused(rows, "结构载荷计划中2024年1月3日的条件")
        self.assertEqual(hit[1], "paragraph-1")
        self.assertIn("2024年1月3日", hit[-1])

    def test_specific_acronym_question_prefers_relevant_usage(self):
        rows = [("paragraph-" + str(i), "", 3, 0, line, line.casefold())
                for i, line in enumerate(("测试简称的定义 FTC 是指飞行试验中心。",
                                         "在 FTC 完成相关载荷测量后记录数据。"))]
        match = _best_passage(rows, {"ftc"}, "", set(), {"ftc"}, ["载荷测", "荷测量", "记录", "数据"])
        self.assertEqual(match[1], "paragraph-1")

    def test_long_excerpt_is_verbatim_and_prefers_local_context(self):
        source = "核验标题\n" * 80 + "前言。核验标题下的试件不得破损。\n" + "无关段落。" * 70
        quote = _clip(source, {"核验标题", "试件", "破损"})
        self.assertIn(quote, source)
        self.assertIn("试件不得破损", quote)
        self.assertLessEqual(len(quote), 148)

    def test_blind_questions_cannot_reuse_existing_questions_or_go_online(self):
        with self.assertRaises(ValueError):
            evaluation.evaluate(Path.cwd(), live=True, suite="blind")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "data").mkdir()
            (root / ".cache/phase6").mkdir(parents=True)
            questions = {"positives": [["样题"]], "negatives": []}
            for key, (filename, _, _) in evaluation.SUITES.items():
                if key != "blind":
                    (root / "data" / filename).write_text(json.dumps(questions), encoding="utf-8")
            questions["positives"] = [["样 题"]] + [[str(i)] for i in range(39)]
            path = root / ".cache/phase6/fresh-blind.json"
            path.write_text(json.dumps(questions), encoding="utf-8")
            with self.assertRaises(ValueError):
                evaluation._questions(root, "blind")

    def test_operational_and_confidential_records_stop_before_lookup_or_export(self):
        transport = Mock()
        model = QuestionModel(transport=transport, env={})
        model._enabled, model._remaining = True, 2
        reader = Navigator(Path.cwd(), Path("unused-test.sqlite3"), model=model)
        reader.index = Mock()
        reader.index.load.return_value = ({}, {}, {}, [], [])
        for q in ("本次送检的零件序列号 X9 的失效位置", "昨天 123 航班拿到许可的时间",
                  "打开我们非公开的会议纪要", "查看保 密 合 同附件的实际金额"):
            self.assertTrue(case_record(q))
            self.assertEqual(model.expand(q, set(), True)[0], "fallback")
            response = reader.navigate(q, allow_external=True)
            self.assertFalse(response["items"])
            self.assertIn("个案", response["message"])
        transport.assert_not_called()
        self.assertEqual(model._remaining, 2)
        for q in ("航班放行的一般要求在什么位置", "试样编号的管理规定有哪些", "保密制度的公开法规"):
            self.assertFalse(case_record(q))
