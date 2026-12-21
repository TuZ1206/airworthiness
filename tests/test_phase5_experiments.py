"""Fast offline tests for the synthetic phase-five experiments. No external dependencies or services."""
import copy
import unittest
from unittest.mock import patch

from experiments.phase5 import compose_lab, dify_trial, graph_trial
from experiments.phase5.fixtures import DATA, authorized


class Phase5Tests(unittest.TestCase):
    def test_source_and_edge_gates(self):
        sources, nodes, edges = authorized()
        self.assertEqual(set(sources), {"LAB-A", "LAB-B", "LAB-C"})
        self.assertEqual({n["id"] for n in nodes}, {"R", "P1", "P2", "V", "C1", "C2", "T"})
        self.assertEqual({e["id"] for e in edges}, {f"E{i}" for i in range(1, 9)})
        _, remaining, active = authorized(["LAB-A"])
        self.assertEqual({e["id"] for e in active}, {"E4", "E6"})
        self.assertEqual({n["id"] for n in remaining}, {"V", "C2", "T"})

    def test_sqlite_matches_all_four_oracles_before_and_after_withdrawal(self):
        _, nodes, edges = authorized()
        result = graph_trial.evaluate(graph_trial.sqlite_trial(nodes, edges), repeat=2)
        self.assertEqual(result["exact_matches"], 4)
        self.assertEqual(result["withdrawal_exact_matches"], 4)
        self.assertEqual(set(graph_trial.SQL), set(graph_trial.CYPHER))
        self.assertIn("edge:E8", result["results"][-1]["actual"])

    def test_non_synthetic_input_is_refused(self):
        sources = copy.deepcopy(DATA["sources"])
        sources[0][-1] = "https://example.org/test"
        with patch.dict(DATA, {"sources": sources}), self.assertRaises(ValueError):
            authorized()

    def test_metadata_round_trip_and_cleanup(self):
        fake = dify_trial.SyntheticContract()
        result = dify_trial.run_trial(fake, "mock")
        self.assertEqual(result["metadata_verified"], ["LAB-A", "LAB-B", "LAB-C"])
        self.assertEqual([row["kind"] for row in result["before"]], ["原词", "同义问法", "自然语言"])
        self.assertEqual(result["stale_raw_hits"], 0)
        self.assertTrue(fake.deleted)
        self.assertEqual(fake.docs, {})

    def test_stale_results_are_counted_and_blocked(self):
        result = dify_trial.run_trial(dify_trial.SyntheticContract(stale=True), "mock")
        self.assertEqual(result["stale_raw_hits"], 3)
        self.assertEqual(result["stale_verified_hits"], 0)
        invalid = dify_trial.run_trial(dify_trial.SyntheticContract(bad_metadata=True), "mock")
        self.assertEqual(invalid["target_hits"], 0)

    def test_indexing_error_still_deletes_only_fresh_dataset(self):
        fake = dify_trial.SyntheticContract()

        def failing(method, path, body=None):
            if path.endswith("/indexing-status"):
                return {"data": [{"id": path.split("/")[-2], "indexing_status": "error"}]}
            return fake(method, path, body)

        with self.assertRaises(RuntimeError):
            dify_trial.run_trial(failing, "mock")
        self.assertTrue(fake.deleted)

    def test_http_transport_rejects_redirects_and_does_not_print_key(self):
        with patch.object(dify_trial, "HTTPConnection") as conn:
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(RuntimeError) as error:
                dify_trial.request("POST", "/datasets", "mock-token", {})
            conn.assert_called_once_with("127.0.0.1", 18783, timeout=20)
            self.assertNotIn("mock-token", str(error.exception))
            conn.return_value.close.assert_called_once()

    def test_only_the_local_compose_gateway_is_published(self):
        raw = {"services": {"nginx": {"ports": ["80:80"]}, "plugin_daemon": {"ports": ["5003:5003"]},
                            "optional": {"profiles": ["unused"]}}, "volumes": {}}
        config = compose_lab.isolate(raw)
        self.assertEqual(set(config["services"]), {"nginx", "plugin_daemon"})
        self.assertNotIn("ports", config["services"]["plugin_daemon"])
        self.assertEqual(config["services"]["nginx"]["ports"], ["127.0.0.1:18783:80"])
        self.assertTrue(all(n["internal"] for n in config["networks"].values()))
        for bad in ({"network_mode": "host"}, {"volumes": ["/var/run/docker.sock:/var/run/docker.sock"]}):
            with self.assertRaises(ValueError):
                compose_lab.isolate({"services": {"nginx": bad}, "volumes": {}})
