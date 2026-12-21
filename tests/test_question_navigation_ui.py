"""The local question UI must route to real reader anchors without publishing the service."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from airworthiness import reading, static_export


STATIC = Path(__file__).resolve().parents[1] / "src/airworthiness/web/static"
SOURCE = {"chapter_id": "ch01", "source_id": "CH01-S008", "document_status": "effective",
          "review_status": "pending", "content_kind": "fulltext"}
DOCUMENT = "/chapters/ch01?source=CH01-S008"
PDF = "/api/documents/CH01-S008/original?index=1#page=45"


class LocalNavigationTests(unittest.TestCase):
    def test_service_and_tools_are_absent_from_published_assets(self):
        self.assertNotIn("question-navigation.js", static_export.STATIC_ASSETS)
        for filename in static_export.STATIC_ASSETS:
            if filename.endswith(".js"):
                js = (STATIC / filename).read_text(encoding="utf-8")
                for path in ("/api/navigation", "/review-workbench", "/mentor-demo"):
                    self.assertNotIn(path, js, filename)

    @staticmethod
    def links(items):
        script = r"""
const fs = require('node:fs'), vm = require('node:vm');
const context = vm.createContext({chapterURL: (id, sid) => '/chapters/' + id + '?source=' + sid});
for (const file of ['hall-document-view.js', 'question-navigation.js']) {
  const source = fs.readFileSync(file, 'utf8').replace(/^(?:import|export) .*;[\r]?$/gm, '');
  vm.runInContext(source, context);
}
const items = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(items.map(context.candidateLinks)));
"""
        result = subprocess.run(["node", "-e", script], cwd=STATIC, input=json.dumps(items),
                                encoding="utf-8", capture_output=True, check=True)
        return json.loads(result.stdout)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for client route validation")
    def test_reader_anchors_match_indexed_legal_text_and_repeated_passages(self):
        paragraph = "材料的适用性必须按照相关要求进行核对。"
        body = f"## 第25.603 条 材料\n\n{paragraph}\n\n{paragraph}"
        anchors = [p["id"] for p in reading.document_locations(body)]
        self.assertIn("clause-25-603", anchors)
        self.assertTrue(any(anchor.endswith("--2") for anchor in anchors))
        paths = self.links([dict(SOURCE, locator=anchor, pdf_url=PDF) for anchor in anchors])
        self.assertEqual(paths, [dict(precise=True, href=f"{DOCUMENT}#reading-{anchor}", pdf=PDF)
                                 for anchor in anchors])

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for client route validation")
    def test_untrusted_links_and_ineligible_passages_cannot_promote_evidence(self):
        base = dict(SOURCE, locator="clause-25-603", url="https://unexpected.invalid")
        cases = [{"document_status": "abolished"}, {"document_status": "unknown"},
                 {"review_status": "revoked"}, {"review_status": "rejected"}, {"review_status": "update_required"},
                 {"content_kind": "excerpt"}, {"content_kind": "metadata"}, {"evidence_restricted": True},
                 {"locator": "clause-4#bad"}, {"locator": "toc-clause-4"}]
        unsafe = ["https://unexpected.invalid/row.pdf", PDF.replace("S008", "S009"),
                  PDF + "#page=51", PDF.replace("45", "0"), PDF.replace("45", "bad")]
        links = self.links([dict(base, **case, pdf_url=unsafe[i % len(unsafe)]) for i, case in enumerate(cases)]
                           + [dict(base, chapter_id="ch09"), dict(base, source_id="CH01-S008?other")])
        self.assertEqual(links, [dict(precise=False, href=DOCUMENT, pdf="")] * len(cases) + [None, None])
