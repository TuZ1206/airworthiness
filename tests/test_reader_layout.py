"""Reading presentation must not turn source layout artifacts into typography."""
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'src/airworthiness/web/static'


class ReaderLayoutTests(unittest.TestCase):
    def test_all_chapter_guides_skip_redundant_intro_and_notice(self):
        reader = (STATIC / 'hall-reader.js').read_text(encoding='utf-8')
        self.assertNotIn("class: 'reader-description'", reader)
        self.assertNotIn('章节导读 · 待专业审核', reader)
        self.assertNotIn('导读用于组织阅读线索。', reader)
        self.assertIn('isDoc ? documentNotice(doc) : null', reader)
        self.assertIn('renderChapterGuide(chapter)', reader)

    def test_home_removes_annotated_intro_and_summary_without_hiding_resources(self):
        home = (STATIC / 'hall-home.js').read_text(encoding='utf-8')
        css = (STATIC / 'hall.css').read_text(encoding='utf-8')
        for removed in ('从法规到验证，沿九章阅读。', '查阅资料、对照术语',
                        'collectionSummary', 'collection-summary', 'hero-description'):
            self.assertNotIn(removed, home)
        self.assertNotIn('.collection-summary', css)
        for preserved in ("class: 'page-width home-hero'", "class: 'search-section'",
                          "class: 'chapter-index'", "class: 'resource-area'"):
            self.assertIn(preserved, home)

    def test_pdf_and_official_link_states_share_one_reader_canvas(self):
        view = (STATIC / 'hall-document-view.js').read_text(encoding='utf-8')
        css = (STATIC / 'hall.css').read_text(encoding='utf-8')
        self.assertIn("const holder = el('div', { class: 'pdf-holder' })", view)
        self.assertIn("originalPane.append(el('div', { class: 'pdf-status'", view)
        self.assertIn("holder.append(el('div', { class: 'pdf-external-placeholder' }", view)
        self.assertIn('.pdf-holder { min-width: 0; height:', css)
        self.assertIn('.original-frame { display: block; width: 100%; height: 100%;', css)
        self.assertIn('.pdf-external-placeholder { min-height: 100%;', css)
        self.assertIn('.document-toolbar { display: grid;', css)

    def run_js(self, filename, check):
        self.assertTrue((STATIC / filename).is_file(), f'Missing reader module: {filename}')
        runner = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const code = fs.readFileSync(process.argv[1], 'utf8')
 .replace(/^import .*;\r?$/gm, '').replace(/^export .*;\r?$/gm, '');
const context = {URL, URLSearchParams};
vm.createContext(context); vm.runInContext(code, context);
"""
        result = subprocess.run([shutil.which('node'), '-e', runner + check, str(STATIC / filename)],
                                capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_page_and_directory_labels_are_not_large_body_headings(self):
        self.run_js('hall-content.js', r"""
assert.equal(typeof context.readingPresentation, 'function', 'Missing presentation classification');
assert.equal(context.readingPresentation('h2', 'reading-page-1', '第 1 页', false).className, 'source-page-label');
assert.equal(context.readingPresentation('h2', 'reading-toc-chapter-2', '第二章 民用航空器', false).className, 'source-directory-heading');
assert.equal(context.readingPresentation('h3', 'reading-clause-25', '第二十五条', false).className, '');
""")

    def test_web_directory_and_enumerated_lines_remain_vertical(self):
        self.run_js('hall-content.js', r"""
assert.equal(typeof context.readingPresentation, 'function', 'Missing line presentation');
for (const raw of ['第一节　民用航空器国籍 \n　　　　第二节　民用航空器权利 \n　　　　第三节　民用航空器适航管理 ',
 '(一) 第一项；\n　　(二) 第二项。\n　　其余按原文执行。']) {
 const result = context.readingPresentation('p', 'reading-paragraph-123', raw, false);
 assert.equal(result.className, 'source-lines');
 assert.equal(result.lines.length, 3);
 assert.equal(result.lines.join('').replace(/\s/g,''), raw.replace(/\s/g,''));
 assert.ok(result.lines.every(line=>line===line.trim()));
}
assert.equal(context.readingPresentation('pre', 'code', 'a\n b', false).lines, undefined);
assert.equal(context.readingPresentation('p', 'raw', '中国\n民航', true).className, 'extracted-block');
""")

    def test_pdf_blank_line_fragments_only_reflow_unfinished_sentences(self):
        self.run_js('hall-content.js', r"""
assert.equal(context.extractedContinuation('(g) 本分部关于结冰条件下飞', '行的合格审定申请人。'), true);
assert.equal(context.extractedContinuation('(1) 在结冰条件下必须满足本分部要求。必须按附录C', '定义的冰积聚条件表明符合性'), true);
assert.equal(context.extractedContinuation('(2) 规定的重心限制与非结冰条件下的限制', '相比不得改变。'), true);
assert.equal(context.extractedContinuation('申请人。', '(1) 除25.121(a)'), false);
assert.equal(context.extractedContinuation('下一项要求', '(2) 在结冰条件下飞行'), false);
assert.equal(context.extractedContinuation('条款要求', '第25条 新的条款'), false);
assert.equal(context.extractedContinuation('目录项目', '〔交通运输部2016年修订〕'), false);
assert.equal(context.extractedContinuation('交通运输部规章', '正文开始'), false);
assert.equal(context.extractedContinuation('轮胎压强和摩擦系数表 10 20', '25 30'), false);
""")

    def test_extracted_numeric_columns_form_tables_without_guessing_other_text(self):
        self.run_js('hall-content.js', r"""
const source = `高度  蒸气压力      比湿度        相对密度
H          e         W           σ
(米)  (毫米汞柱)  (公斤水蒸气/公斤干燥空气)  (ρ/零高标准大气密度)
0        10.2                0.00849                    0.99508
250       9.21                0.00786                    0.97179
500       8.28                0.00727                    0.94886
- 8 -`;
const segments = context.extractedTableSegments(source);
assert.equal(segments[0].type, 'table');
assert.equal(segments[0].columns, 4);
assert.equal(segments[0].rows.length, 3);
assert.match(segments[0].headers[0], /高度.*H.*米/u);
assert.equal(segments[0].rows[2][0], '500');
assert.equal(segments[1].type, 'text');
assert.equal(segments[1].raw, '- 8 -');
assert.equal(context.extractedTableSegments('第25.605条  制造方法\n必须保证强度。')[0].type, 'text');
assert.equal(context.extractedTableSegments('0 10.2 0.00849 0.99508\n250 9.21 0.00786 0.97179\n500 8.28 0.00727 0.94886')[0].type, 'text');
assert.equal(context.denseUnstructuredNumbers('0 10.2 0.00849 0.99508\n250 9.21 0.00786 0.97179\n500 8.28 0.00727 0.94886'), true);
""")

    def test_pdf_private_glyphs_do_not_become_unchecked_legal_symbols(self):
        self.run_js('hall-content.js', r"""
assert.equal(context.readablePdfMarkers('\uf09f 条目； \uf0a8类型 \uf06f选项 \uf0fc已核对'),
 '• 条目； □类型 ○选项 ✓已核对');
assert.equal(context.unreliablePdfSymbols('VSR \uf8eb nZW W \uf8f6'), 2);
assert.equal(context.unreliablePdfSymbols('□ 合格证 □ 许可证'), 0, 'Real form boxes are not corruption');
assert.equal(context.unreliablePdfSymbols(context.readablePdfMarkers('\uf09f 计划性监督')), 0);
assert.equal(context.unreliablePdfSymbols('� 未识别字符'), 1);
assert.equal(context.unreliablePdfMathLayout('VSR 可表述为：\n        VCL MAX    VSR ≥\n            nZW'), true);
assert.equal(context.unreliablePdfMathLayout('第25.103条 失速速度\n申请人确定校正空速。'), false);
""")

    def test_pdf_first_for_all_records_and_text_search_override(self):
        self.run_js('hall-document-view.js', r"""
const doc={source_id:'CH02-S006', content_kind:'extracted', document_code:'CCAR-21-R5', document_status:'effective'};
const originals=[{url:'/api/documents/CH02-S006/original',label:'原件'}];
assert.equal(context.initialDocumentMode(doc, originals), 'original');
assert.equal(context.initialDocumentMode(doc, originals, {search:'设计'}), 'text');
assert.equal(context.initialDocumentMode(doc, originals, {hash:'#reading-clause-1'}), 'text');
assert.equal(context.initialDocumentMode(doc, []), 'original');
assert.equal(context.initialDocumentMode({...doc, content_kind:'fulltext'}, originals), 'original');
assert.equal(context.initialDocumentMode({...doc, content_kind:'metadata'}, originals), 'original');
assert.equal(context.initialDocumentMode(doc, originals, {hash:'#chapter-graph'}), 'original');
assert.equal(context.canEmbedOriginal(doc), true);
assert.equal(context.canEmbedOriginal({...doc, document_code:'MD-AA-2017-01'}), true);
assert.equal(context.canEmbedOriginal({...doc, document_code:'CPG-13'}), true);
assert.equal(context.canEmbedOriginal({...doc, document_code:'HB 8605-2021'}), false);
assert.equal(context.canEmbedOriginal({...doc, document_status:'unknown'}), false);
""")

    def test_precise_text_fragments_normalize_without_capturing_unrelated_hashes(self):
        self.run_js('hall-document-view.js', r"""
for (const raw of ['clause-21-2a', 'paragraph-709773a54db9e727', 'page-146', 'chapter-1',
                   'section-2fad--2', 'toc-clause-123']) {
  for (const form of ['#' + raw, '#reading-' + raw, '#' + raw.replace('-', '%2D')]) {
    assert.equal(context.readingHash(form), '#reading-' + raw);
    assert.equal(context.initialDocumentMode({}, [], { hash: form }), 'text');
  }
}
for (const hash of ['#chapter-graph', '#knowledge-map', '#reading-reading-clause-9',
                    '#%ZZ', '#clause-4#bad', '#paragraph-1?source=CH01-S001']) {
  assert.equal(context.readingHash(hash), '');
  assert.equal(context.initialDocumentMode({}, [], { hash }), 'original');
}
""")

    def test_knowledge_links_use_reader_ids_and_navigation_only_stays_on_the_file(self):
        self.run_js('hall-document-view.js', r"""
const base = '/chapters/ch01?source=CH01-S001';
Object.assign(context, {
  list: x => x, el: (tag, props, child) => child, link: (text, href) => href,
  resourceURL: ({source_id}) => '/chapters/ch01?source=' + source_id
});
for (const name of ['hall-knowledge-map.js', 'hall-graph.js']) {
  const source = fs.readFileSync(process.argv[1].replace('hall-document-view.js', name), 'utf8');
  vm.runInContext(source.replace(/^import .*;\r?$/gm, '').replace(/^export .*;\r?$/gm, ''), context);
}
const row = {source_id:'CH01-S001', source_locator:'clause-35', quote:'原文'};
const chapter = {id:'ch01'};
const links = context.refLinks([row, {...row,source_locator:'reading-clause-35'},
  {...row,role:'navigation'}, {...row,source_locator:undefined}], chapter);
assert.deepEqual([...links], [base+'#reading-clause-35',base+'#reading-clause-35',base,base]);
const record = { ...row, source_status:'effective', review_status:'approved', source_locator:'clause-35|原文' };
assert.equal(context.graphSourceURL(record, chapter), base+'#reading-clause-35');
assert.equal(context.graphSourceURL({...record,review_status:'pending'}, chapter), base);
assert.equal(context.graphSourceURL({...record,source_locator:'按章节核对'}, chapter), base);
""")

    def test_only_fixed_local_original_urls_can_enter_pdf_frame(self):
        self.run_js('hall-document-view.js', r"""
const source='CH02-S006', good='/api/documents/CH02-S006/original';
assert.equal(context.isOriginalPath(source, good),true);
assert.equal(context.isOriginalPath(source, good+'?index=1'),true);
for(const path of ['//evil.test/pdf','https://evil.test/pdf','javascript:alert(1)',
 '/api/documents/CH02-S007/original',good+'?index=-1',good+'?index=1&redirect=x',good+'/../evil']) {
 assert.equal(context.isOriginalPath(source,path),false,path);
}
assert.equal(context.isOriginalPath('../secret',good),false);
""")

    def test_pages_pdf_paths_are_separate_and_remote_official_pdfs_remain_link_only(self):
        self.run_js('hall-document-view.js', r"""
assert.equal(typeof context.isStaticOriginalPath,'function');
const base='/airworthiness', good=base+'/originals/CH02-S006/0.pdf';
assert.equal(context.isStaticOriginalPath('CH02-S006',good,base),true);
for(const path of [good+'?redirect=evil',good+'/../x','https://evil.test/x.pdf',
 '//evil.test/x.pdf','/originals/CH02-S006/0.pdf',base+'/originals/CH02-S007/0.pdf']) {
 assert.equal(context.isStaticOriginalPath('CH02-S006',path,base),false,path);
}
const doc={source_id:'CH02-S006',content_kind:'extracted',deployment_mode:'static',
 document_code:'CCAR-21-R5',document_status:'effective',
 body_provenance:{url:'https://www.caac.gov.cn/document.pdf',originals:[
 {url:'https://www.caac.gov.cn/document.pdf',label:'主文'},
 {url:'javascript:alert(1)'},{url:'https://evil.test/test.pdf'}]}};
assert.equal(context.officialPDFs(doc).length,1);
assert.equal(context.initialDocumentMode(doc,[{url:good}],{base}), 'original');
assert.equal(context.initialDocumentMode({...doc,deployment_mode:'offline'},[{url:good}],{base}), 'original');
assert.equal(context.initialDocumentMode(doc,[{url:'https://www.caac.gov.cn/document.pdf'}],{base}), 'original');
assert.equal(context.isOfficialPDFPath('https://www.caac.gov.cn/document.pdf'), true);
assert.equal(context.isOfficialPDFPath('https://xxgk.mot.gov.cn/file.PDF'), true);
for (const url of ['http://www.caac.gov.cn/document.pdf','https://evil.test/document.pdf',
 'https://www.caac.gov.cn.evil.test/document.pdf','https://www.caac.gov.cn/document.pdf?redirect=1',
 'https://www.caac.gov.cn/document.pdf#x','javascript:alert(1)']) {
 assert.equal(context.isOfficialPDFPath(url), false, url);
}
assert.equal(context.pdfCandidates(doc,[],base).files.length,1);
assert.equal(context.pdfCandidates(doc,[],base).verifiedFiles.length,0);
assert.equal(context.pdfCandidates(doc,[],base).files[0].url,'https://www.caac.gov.cn/document.pdf');
assert.equal(context.pdfCandidates({...doc,static_originals:[{url:good,label:'已校验'}]},[],base).files[0].url,good);
assert.equal(context.pdfCandidates({...doc,document_code:'GB/T 1447-2005',static_originals:[{url:good}]},[],base).verifiedFiles.length,0);
assert.equal(context.pdfCandidates({...doc,body_provenance:{url:'https://evil.test/file.pdf'}},[],base).files.length,0);
""")


if __name__ == '__main__':
    unittest.main()
