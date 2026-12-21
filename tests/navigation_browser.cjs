// Optional offline browser check. Run with Playwright on NODE_PATH and a local browser.
// node tests/navigation_browser.cjs [msedge|chrome|chromium]
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');

const web = path.resolve(__dirname, '../src/airworthiness/web');
const template = fs.readFileSync(path.join(web, 'templates/hall.html'), 'utf8')
  .replace(/\{\{ url_for\('static', filename='([^']+)'\) \}\}/g, '/static/$1');
const csp = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'";
const origin = 'http://localhost:48700';
const question = '材料强度性能和设计值应该查哪一条？';
const chapter = { id: 'ch01', title: '复合材料适航概述' };
const sample = {
  chapter_id: chapter.id, chapter_title: chapter.title, source_id: 'CH01-S008',
  title: '运输类飞机适航标准', document_code: 'CCAR-25', content_kind: 'fulltext',
  document_status: 'effective', review_status: 'pending', locator: 'clause-25-603',
  locator_label: '第 25.603 条', reason: '正文中出现材料强度及设计值相关表述。',
  quote: '材料的适用性和耐久性应通过经验或试验加以证明。',
  url: '/chapters/ch01?source=CH01-S008#reading-clause-25-603',
  pdf_url: '/api/documents/CH01-S008/original?index=0#page=26',
  official_url: 'https://www.caac.gov.cn/'
};
const documentData = {
  ...sample, url: sample.official_url, toc: [{ id: sample.locator, level: 2, text: sample.locator_label }],
  html: '<p>前文</p>'.repeat(18) + '<h2 id="clause-25-603">第 25.603 条</h2><p>' +
    sample.quote + '</p>' + '<p>后文</p>'.repeat(30)
};
const items = [
  sample, sample, { ...sample, source_id: 'CH02-S001' },
  { ...sample, source_id: 'CH01-S009', title: '复合材料历史文件', document_status: 'abolished',
    url: 'javascript:alert(1)', pdf_url: 'https://invalid.invalid/a.pdf', official_url: 'javascript:alert(1)' },
  { ...sample, source_id: 'CH01-S010', title: '材料验证指南', review_status: 'approved',
    locator: 'paragraph-d32fddf3ab--2', locator_label: '正文段落', pdf_url: '' },
  { ...sample, source_id: 'CH01-S011' }
];

async function exercise(browser, width, { hosted = false, enabled = false } = {}) {
  const page = await browser.newPage({ viewport: { width, height: 840 }, reducedMotion: 'reduce' });
  page.setDefaultTimeout(15000);
  const requests = [], posts = [], errors = [];
  let outcome = 'local';
  let release;
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => { if (/content security policy/i.test(message.text())) errors.push(message.text()); });
  await page.route('**/*', async route => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname;
    requests.push(p);
    if (url.origin !== origin) {
      errors.push('Unexpected network request: ' + url);
      return route.abort();
    }
    if (p === '/') {
      const body = hosted ? template.replace('<head>', '<head><meta name="airworthiness-mode" content="static">') : template;
      return route.fulfill({ contentType: 'text/html; charset=utf-8', headers: { 'Content-Security-Policy': csp }, body });
    }
    if (/^\/static\/[\w-]+\.(js|css)$/.test(p)) return route.fulfill({
      contentType: p.endsWith('.css') ? 'text/css; charset=utf-8' : 'application/javascript; charset=utf-8',
      body: fs.readFileSync(path.join(web, p), 'utf8')
    });
    if (p === '/api/navigation') {
      if (req.method() === 'GET') return route.fulfill({ json: { model_available: enabled, model: 'deepseek-flash' } });
      posts.push(req.postDataJSON());
      if (outcome === 'hold') await new Promise(resolve => { release = resolve; });
      if (outcome === 'bad') return route.fulfill({ status: 400, json: { error: '请输入有效问题。' } });
      return route.fulfill({ json: { mode: outcome, items: outcome === 'empty' ? [] : items,
        terms: ['材料', '设计值', '材料'], message: '请核对原文和适用范围。' } });
    }
    if (/^\/(?:api\/overview|data\/overview\.json(?:\.gz)?)$/.test(p))
      return route.fulfill({ json: { chapters: [chapter], totals: { sources: 1 } } });
    if (/^\/(?:api\/resources|data\/resources\.json(?:\.gz)?)$/.test(p))
      return route.fulfill({ json: { items: [sample], total: 1, page: 1, pages: 1, page_size: 20 } });
    if (p === '/api/chapters/ch01') return route.fulfill({ json: { ...chapter, sources: [sample] } });
    if (p === '/api/documents/CH01-S008') return route.fulfill({ json: documentData });
    errors.push('Unexpected endpoint: ' + p);
    return route.fulfill({ status: 404 });
  });
  const input = page.locator('#navigation-question');
  const consent = page.locator('.question-consent input');
  const submit = page.locator('.question-form button[type=submit]');
  const cards = page.locator('.question-card');
  const results = page.locator('#navigation-results');
  const feedback = page.locator('.question-feedback');
  const screenshot = async label => {
    if (process.env.NAV_SCREENSHOTS)
      await page.screenshot({ path: path.join(process.env.NAV_SCREENSHOTS, `nav-${width}-${label}.png`) });
  };
  try {
    await page.goto(origin + '/?ask=' + encodeURIComponent(question) + '#question-navigation');
    await page.locator('.resource-row').first().waitFor();
    await page.locator('.chapter-entry').first().waitFor();
    assert.equal(posts.length, 0);
    if (hosted) {
      assert.equal(await page.locator('#question-navigation,.local-tools').count(), 0);
      assert.ok(!requests.some(p => p.startsWith('/api/') || p.includes('question-navigation')));
      return;
    }
    await page.getByText(enabled ? /我同意仅本次/ : /改写未启用/).waitFor();
    assert.equal(await input.inputValue(), question);
    assert.equal(await input.getAttribute('maxlength'), '200');
    assert.equal(await consent.isEnabled(), enabled);
    assert.ok(!await consent.isChecked());
    for (const url of ['/mentor-demo', '/review-workbench'])
      assert.equal(await page.locator(`.local-tools a[href="${url}"]`).count(), 1);
    await page.evaluate(() => window.scrollTo(0, 0));
    await screenshot('home');
    if (enabled) await consent.check();
    await page.locator('.question-examples button').nth(1).click();
    assert.equal(await input.inputValue(), '制造工艺变更应查哪些文件？');
    assert.ok(!await consent.isChecked());
    await page.locator('.question-examples button').first().click();
    assert.equal(posts.length, 0);
    await input.press('Enter');
    await cards.first().waitFor();
    assert.deepEqual(posts, [{ question, allow_external: false }]);
    assert.equal(await cards.count(), 3);
    assert.equal(await cards.nth(0).locator('.question-locate').getAttribute('href'), sample.url);
    assert.equal(await cards.nth(0).getByText(/PDF 原件/).getAttribute('href'), sample.pdf_url);
    assert.equal(await cards.nth(0).getByText(/官方来源/).getAttribute('href'), sample.official_url);
    assert.equal(await cards.nth(0).locator('blockquote').innerText(), sample.quote);
    assert.match(await cards.nth(1).innerText(), /已废止 · 仅供历史查阅/);
    assert.equal(await cards.nth(1).locator('blockquote,a[target],a[href*="#"]').count(), 0);
    assert.equal(await page.locator('.question-terms span').count(), 2);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    await screenshot('matches');
    await cards.first().locator('.question-locate').click();
    const anchor = page.locator('#reading-clause-25-603');
    await anchor.waitFor();
    assert.equal(page.url(), origin + sample.url);
    await page.waitForFunction(() => {
      const { top, bottom } = document.querySelector(location.hash).getBoundingClientRect();
      return top >= 0 && bottom < innerHeight;
    });
    await page.goBack();
    await cards.first().waitFor();
    assert.equal(posts.length, 1);
    assert.ok(!await consent.isChecked());
    if (!enabled) return;
    outcome = 'fallback';
    await consent.check();
    assert.match(await submit.innerText(), /确认外发/);
    await submit.click();
    await results.getByText('已回到本机检索').waitFor();
    assert.deepEqual(posts.at(-1), { question, allow_external: true });
    assert.ok(!await consent.isChecked());
    await consent.check();
    await input.fill('变更？');
    assert.ok(!await consent.isChecked());
    outcome = 'empty';
    await submit.click();
    await results.getByText('未找到可推荐的资料').waitFor();
    assert.deepEqual(posts.at(-1), { question: '变更？', allow_external: false });
    await results.getByText('清除结果').click();
    assert.equal(await input.inputValue(), '');
    await input.fill('  ');
    await submit.click();
    assert.equal(posts.length, 3);
    await input.fill('错误输入');
    outcome = 'bad';
    await submit.click();
    await feedback.getByText('请输入有效问题。').waitFor();
    outcome = 'hold';
    await submit.click();
    await page.getByRole('button', { name: '取消检索' }).click();
    await feedback.getByText('已停止等待结果。').waitFor();
    assert.ok(await submit.isEnabled());
    assert.ok(!await results.isVisible());
  } catch (error) {
    console.error({ width, hosted, enabled, errors, requests, body: (await page.locator('body').innerText()).slice(0, 300) });
    throw error;
  } finally {
    release?.();
    await page.close();
    assert.deepEqual(errors, []);
  }
}

(async () => {
  const channel = process.argv[2] || 'msedge';
  const browser = await chromium.launch(channel === 'chromium' ? {} : { channel });
  try {
    await exercise(browser, 1280, { enabled: true });
    await exercise(browser, 375, { enabled: true });
    await exercise(browser, 320);
    await exercise(browser, 1280, { hosted: true });
    console.log('Question navigation passed desktop, phone, offline-only and static-site checks.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
