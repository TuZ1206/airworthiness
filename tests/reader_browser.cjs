/* Optional full-browser smoke checks. Launch via scripts/check_reader_browser.py. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const [root, mode, channel, screenshots] = process.argv.slice(2);
const suffix = mode === 'static' ? '/' : '';

async function check(browser) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(20000);
  const capture = async name => {
    if (screenshots) await page.screenshot({ path: path.join(screenshots, mode + '-' + name + '.png') });
  };
  await page.goto(root + '/quality' + suffix);
  await page.waitForSelector('.quality-metric');
  const qualityURL = mode === 'static' ? '/data/quality.json' : '/api/quality';
  const { metrics, gaps, extraction_risks } = await (await page.request.get(root + qualityURL)).json();
  const summary = await page.locator('.content-notice').innerText();
  assert.ok(summary.includes('可读正文 ' + metrics.readable + ' 条'), summary);
  assert.ok(summary.includes('术语定位 ' + metrics.term_hits + ' / ' + metrics.terms), summary);
  assert.equal(await page.locator('.gap-item').count(), gaps.length);
  const risks = page.locator('#extraction-risks .issue-item');
  assert.equal(await risks.count(), extraction_risks.length);
  await page.locator('#risk-search').fill('CH08-S007');
  assert.equal(await risks.count(), 1);
  assert.match(await risks.innerText(), /指数丢失/);
  await page.locator('#risk-search').clear();
  await capture('quality');

  const cases = [];
  for (const [status, label] of [['abolished', '已废止'], ['unknown', '效力未确认']]) {
    await page.goto(root + '/?status=' + status + '#resources');
    await page.waitForSelector('#resources .section-heading small:not(:empty)');
    await page.waitForSelector('#resources [aria-busy="false"]');
    const rows = page.locator('.resource-row');
    assert.equal(await rows.count(), metrics[status]);
    for (const row of await rows.all()) {
      const href = await row.locator('h3 a').getAttribute('href');
      const code = await row.locator('.source-version').innerText();
      assert.ok((await row.innerText()).includes(label));
      assert.match(await row.locator('.source-review').innerText(), /审核/);
      cases.push({ status, label, href, code });
    }
  }
  for (const { status, label, href, code } of cases) {
    await page.goto(new URL(href, root).href + '#reading-page-2');
    const warning = page.locator('.reading-inner > .source-status');
    await warning.waitFor();
    const visible = await warning.innerText();
    assert.ok(visible.includes(label) && visible.includes(code) && visible.includes('审核'), href);
    // Reader restoration uses two animation frames. Check the scrolled viewport.
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() =>
      requestAnimationFrame(() => requestAnimationFrame(done)))));
    const bounds = await warning.boundingBox();
    const header = await page.locator('.site-header').boundingBox();
    assert.ok(bounds.y >= header.height - 1 && bounds.y + bounds.height <= 844, href);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390, href);
    if (href.includes('CH03-S007') || href.includes('CH04-S011')) await capture(status);
  }

  await page.goto(root + (suffix ? '/properties/' : '/properties-preview'));
  for (const { label, href, code } of cases) {
    const links = page.locator('.property-group a[href="' + href + '"]');
    assert.ok(await links.count(), href);
    for (const item of await links.all()) {
      await item.evaluate(el => { el.closest('details').open = true; });
      assert.ok((await item.innerText()).includes(label), href);
      assert.ok((await item.innerText()).includes(code), href);
      assert.ok(await item.locator('.index-document').isVisible(), href);
    }
  }
  console.log(mode, 'checked', cases.length, 'noncurrent records and',
    await page.locator('.property-group li a').count(), 'property links');

  await page.setViewportSize({ width: 1280, height: 845 });
  await page.goto(root + '/chapters/ch08' + suffix + '?source=CH08-S007');
  assert.match(await page.locator('.reading-inner > .content-notice').innerText(), /指数丢失/);
  await capture('ocr');
  for (const q of ['复合材料', 'AP-21-11R2', '型号合格审定程序']) {
    const start = Date.now();
    await page.goto(root + '/?q=' + encodeURIComponent(q) + '#resources');
    await page.waitForSelector('.pagination');
    const count = await page.locator('#resources .section-heading small').innerText();
    const first = page.locator('.resource-row').first();
    assert.match(await first.locator('.source-effect').innerText(), /台账有效/);
    console.log(mode, q, count, Date.now() - start, 'ms');
  }
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch({ headless: true, channel: channel || undefined });
  try { await check(browser); } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
