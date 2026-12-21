"""Check the immutable spot checks without private PDFs or network access."""
import copy
import unittest

from scripts import phase6_sources as checks


class SourceChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log, cls.risks, cls.refs = checks.read_inputs()

    def test_duplicate_registrations_do_not_inflate_page_coverage(self):
        counts = checks.validate(self.log, self.risks, self.refs)
        self.assertEqual([counts[k] for k in ("documents", "registrations", "flagged")], [24, 47, 272])
        self.assertEqual([counts[k] for k in ("locations", "pages", "visual_pages")], [419, 363, 236])
        self.assertEqual(counts["scopes"]["automated"], 127)
        self.assertEqual((counts["standards"], counts["standard_registrations"]), (13, 18))

    def test_ledger_drifts_and_unseen_scans_fail_closed(self):
        for issue in ("body", "duplicate", "promote", "standard"):
            with self.subTest(issue=issue):
                log = copy.deepcopy(self.log)
                d = next(doc for doc in log["documents"] if doc["source_id"] == "CH05-S013")
                if issue == "body":
                    d["body_sha256"] = "0" * 64
                elif issue == "duplicate":
                    d["samples"][1] = d["samples"][0]
                elif issue == "promote":
                    d["samples"][1]["scope"] = "scan_detail"
                else:
                    r = next(s for s in log["standards"] if s["access"] == "copyright_restricted")
                    r["pdf_sha256"] = "0" * 64
                with self.assertRaises(ValueError):
                    checks.validate(log, self.risks, self.refs)

    def test_exceptions_and_formula_locators(self):
        docs = {d["source_id"]: d for d in self.log["documents"]}
        self.assertEqual(self.log["table_candidates"]["408"]["E"][1], "§21.165 / §21.147")
        self.assertEqual(self.log["table_candidates"]["412"]["A"][0], "§21.125")
        self.assertEqual(docs["CH05-S013"]["samples"][-1]["dark_pixels_per_million"], 0)
        exponents = docs["CH08-S007"]["samples"][9]
        self.assertEqual(exponents["printed_page"], 9)
        self.assertIn("−5、−5、−7、−7、−9、−9", exponents["finding"])
        locations = {s["location"]: s["pdf_page"] for s in docs["CH02-S030"]["samples"]}
        self.assertEqual((locations["行 3591"], locations["行 6905"]), (55, 101))

    def test_public_view_has_no_paths_or_embedded_copies(self):
        stats = checks.validate(self.log, self.risks, self.refs)
        result = checks.render(self.log, self.refs, dict(stats, verified_local_pdfs=0), {})
        self.assertEqual(result.count("<tr data-scope="), 419)
        self.assertIn("GB/T 3362-2017", result)
        for pattern in ("file://", "data:image/", "application/pdf;base64", "D:/", "C:/"):
            self.assertNotIn(pattern, result)
        with self.assertRaises(ValueError):
            checks.remote("javascript:alert(0)", "不是官方链接")
