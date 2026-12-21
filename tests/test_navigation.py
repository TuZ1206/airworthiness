import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from airworthiness.app import create_app
from airworthiness.navigation import VOCABULARY
from airworthiness.navigation_index import _eligible
from airworthiness.question_model import ENDPOINT, MODEL, QuestionModel, _request

ROOT = Path(__file__).resolve().parents[1]
ENV = {"AIRWORTHINESS_NAV_MODE": "deepseek", "AIRWORTHINESS_KEYS_ROTATED": "1",
       "AIRWORTHINESS_DEEPSEEK_KEY": "test-only", "AIRWORTHINESS_NAV_MAX_CALLS": "2"}
GOOD = '{"intent":"条款","keywords":["材料设计值"]}'


class ModelTests(unittest.TestCase):
    def test_consent_rotation_and_budget_are_all_required(self):
        send = Mock(return_value=GOOD)
        for key in ENV:
            env = {k: v for k, v in ENV.items() if k != key}
            model = QuestionModel(env=env, transport=send)
            self.assertFalse(model.available)
            self.assertEqual(model.expand("设计", VOCABULARY, True)[0], "fallback")
        model = QuestionModel(env=ENV, transport=send)
        self.assertEqual(model.expand("设计", VOCABULARY)[0], "local")
        for secret in ("内部文件", "另附审核人张三", "受控标准", "a@example.org", "密码", "D:\\data", "保密"):
            self.assertEqual(model.expand(secret, VOCABULARY, True)[0], "fallback")
        send.assert_not_called()
        for _ in range(2):
            self.assertEqual(model.expand("设计", VOCABULARY, True), ("deepseek", "条款", ["材料设计值"]))
        self.assertFalse(model.available)
        self.assertEqual(model.expand("设计", VOCABULARY, True)[0], "fallback")
        self.assertEqual(send.call_count, 2)

    def test_no_live_http_in_mock_mode(self):
        send = Mock()
        model = QuestionModel(env={**ENV, "AIRWORTHINESS_NAV_MODE": "mock"}, transport=send)
        self.assertEqual(model.expand("材料设计值", VOCABULARY, True)[0], "mock")
        send.assert_not_called()

    def test_network_billing_and_hostile_response_fail_closed(self):
        for broken in (requests.Timeout(), requests.ConnectionError(), requests.HTTPError("402"),
                       '{"intent":"概念","keywords":["设计值"],"url":"https://bad.invalid"}',
                       '{"intent":"概念","keywords":["第25.99999条"]}', '{"intent":[],"keywords":[]}',
                       '{"intent":"结论","keywords":["设计值"]}', "", "x" * 1025, None):
            send = Mock(side_effect=broken) if isinstance(broken, Exception) else Mock(return_value=broken)
            model = QuestionModel(env=ENV, transport=send)
            self.assertEqual(model.expand("设计", VOCABULARY, True), ("fallback", "", []))

    @patch("airworthiness.question_model.requests.Session")
    def test_structured_question_only_no_ambient_authority(self, session):
        client = session.return_value.__enter__.return_value
        res = client.post.return_value.__enter__.return_value
        res.status_code = 200
        res.iter_content.return_value = [json.dumps(
            {"choices": [{"finish_reason": "stop", "message": {"content": GOOD}}]}).encode()]
        self.assertEqual(_request("设计值", {"材料设计值"}, "test-only"), GOOD)
        self.assertFalse(client.trust_env)
        self.assertEqual(client.post.call_args.args, (ENDPOINT,))
        kwargs = client.post.call_args.kwargs
        self.assertFalse(kwargs["allow_redirects"])
        payload = kwargs["json"]
        self.assertEqual(payload["model"], MODEL)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(payload["messages"][1], {"role": "user", "content": "设计值"})
        self.assertNotIn("test-only", str(payload))
        for code in (302, 402, 429, 500):
            res.status_code = code
            with self.assertRaises(ValueError):
                _request("设计值", VOCABULARY, "test-only")

    def test_revoked_rejected_and_stale_approvals_excluded(self):
        source = dict(source_id="example", document_status="effective", content_kind="fulltext",
                      body="示例", review_status="pending")
        self.assertTrue(_eligible(source, {}, {}))
        for state in ("revoked", "rejected", "update_required", "approved"):
            self.assertFalse(_eligible(source, {("source", "example"): {"review_status": state}}, {}))
            self.assertFalse(_eligible(dict(source, review_status=state), {}, {}))
        self.assertFalse(_eligible(dict(source, evidence_restricted=True), {}, {}))


class NavigationAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.app = create_app({"TESTING": True, "DATA_ROOT": ROOT, "DATABASE": Path(folder.name) / "api.sqlite3",
                              "QUESTION_MODEL": QuestionModel(env={})})
        cls.client = cls.app.test_client()

    def ask(self, question, **kwargs):
        res = self.client.post("/api/navigation", json={"question": question, **kwargs})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json["navigation_only"])
        return res.json

    def test_local_only_and_no_cross_origin(self):
        for path in ("/api/navigation", "/mentor-demo", "/review-workbench"):
            self.assertEqual(self.client.get(path, environ_base={"REMOTE_ADDR": "10.0.0.2"}).status_code, 403)
            self.assertEqual(self.client.get(path, base_url="http://other.invalid/").status_code, 403)
        for headers in ({"Origin": "https://other.invalid"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.client.post("/api/navigation", headers=headers, json={"question": "试验"}).status_code, 403)
        self.assertFalse(self.client.get("/api/navigation").json["model_available"])

    def test_invalid_input(self):
        for data in ([], {"question": " "}, {"question": "a\nb"}, {"question": "问" * 201},
                     {"question": "主题", "allow_external": "true"}, {"question": "条款", "context": "body"}):
            self.assertEqual(self.client.post("/api/navigation", json=data).status_code, 400)
        self.assertEqual(self.client.post("/api/navigation", data=b"x"*4097).status_code, 413)

    def test_catalog_change_demands_refresh(self):
        with patch("airworthiness.local_tools.catalog.input_fingerprint", return_value="changed"):
            self.assertEqual(self.client.post("/api/navigation", json={"question": "设计值"}).status_code, 409)

    def test_materials_locator_reopens_and_no_double_count(self):
        answer = self.ask("飞机复合材料的材料强度性能和设计值应该查什么法规？")
        top = answer["items"][0]
        self.assertEqual((top["chapter_id"], top["document_code"], top["locator"]), ("ch03", "CCAR-25-R4", "clause-25-613"))
        self.assertIn('id="clause-25-613"', self.client.get("/api/documents/" + top["source_id"]).json["html"])
        self.assertLessEqual(len(answer["items"]), 3)
        self.assertTrue(all(i["navigation_only"] and i["review_status"] == "pending" for i in answer["items"]))
        self.assertEqual(len({i["document_code"] for i in answer["items"]}), len(answer["items"]))

    def test_old_unknown_and_restricted(self):
        cases = json.loads((ROOT / "data/navigation-evaluation.json").read_text("utf8"))
        for q, reason in cases["negatives"]:
            with self.subTest(reason=reason):
                self.assertEqual(self.ask(q)["items"], [])

    def test_provider_failure_still_finds_same_local_clause(self):
        bad = QuestionModel(env=ENV, transport=Mock(side_effect=requests.Timeout("private")))
        with patch.object(self.app.extensions["question_navigator"], "model", bad):
            result = self.ask("材料强度性能和设计值应该查哪一条？", allow_external=True)
        self.assertEqual(result["mode"], "fallback")
        self.assertNotIn("private", str(result))
        self.assertEqual(result["items"][0]["locator"], "clause-25-613")

    def test_mentor_page_is_private(self):
        response = self.client.get("/mentor-demo")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn("/review-workbench", response.get_data(as_text=True))
