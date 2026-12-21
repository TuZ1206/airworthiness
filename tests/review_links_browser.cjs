/* Run via scripts/check_reader_browser.py --review-links [--site _site].
 * Exercise actual page navigation. Only the launch page is a fixture, built from
 * the twelve links in the professional review guide. The reader and APIs are real. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const [root, mode, channel, screenshots] = process.argv.slice(2);
const read = name => fs.readFileSync(path.join(__dirname, '..', name), 'utf8');
const review = read('docs/ch01-knowledge-review.md');
const map = JSON.parse(read('data/knowledge-maps/ch01.json'));
const references = [...map.nodes, ...map.relations].flatMap(x => x.source_refs).filter(x => x.role !== 'navigation');
const links = [...review.matchAll(/\]\((http:\/\/127\.0\.0\.1:5000\/chapters\/ch01\?source=CH01-S\d{3}#[a-z0-9-]+)\)/g)];
assert.equal(links.length, 12);
assert.equal(links.length, references.length);
const reader = sid => `${root}/chapters/ch01${mode === 'static' ? '/' : ''}?source=${sid}`;
const manifest = links.map(([, href], n) => {
  const { source_id: sid, source_locator: raw, quote } = references[n];
  const hash = '#reading-' + raw;
  assert.equal(href, 'http://127.0.0.1:5000/chapters/ch01?source=' + sid + hash);
  return { sid, hash, quote, href: reader(sid) + hash };
});

async function landing(page, ref) {
  try {
    await page.waitForFunction(({ hash, sid }) => {
      const el = document.getElementById(hash.slice(1));
      const text = document.getElementById('document-text');
      if (!el || !text?.contains(el) || text.hidden || location.hash !== hash ||
          new URLSearchParams(location.search).get('source') !== sid ||
          document.querySelector('.document-view')?.dataset.mode !== 'text') return false;
      const bounds = el.getBoundingClientRect();
      const header = document.querySelector('.site-header').getBoundingClientRect();
      return bounds.height > 0 && bounds.top >= header.bottom - 2 && bounds.top < innerHeight - 10 &&
        document.activeElement === el;
    }, ref);
    const text = await page.locator(ref.hash).evaluate(el => {
      // A clause heading's quotation is in its following body, not in the heading.
      let result = el.textContent;
      if (el.id.startsWith('reading-clause-')) {
        for (let node = el.nextElementSibling; node && !/^reading-(clause|chapter)-/.test(node.id); node = node.nextElementSibling)
          result += node.textContent;
      }
      return result.replace(/\s/g, '');
    });
    assert.ok(text.includes(ref.quote.replace(/\s/g, '')), 'short quote missing from the target passage');
  } catch (error) {
    const info = await page.evaluate(hash => {
      const el = document.getElementById(hash.slice(1));
      return { url: location.href, mode: document.querySelector('.document-view')?.dataset.mode,
        top: el?.getBoundingClientRect().top, active: document.activeElement.id, text: el?.textContent.slice(0, 120) };
    }, ref.hash);
    throw new Error(JSON.stringify({ ref, info }) + '\n' + error.message);
  }
}

async function historyChecks(page, width) {
  const [a, b] = manifest;
  await page.goto(reader(a.sid));
  await page.locator('.document-view[data-mode="original"]').waitFor();
  const original = page.locator('.view-button[aria-controls=document-original]');
  const toc = page.locator(`.toc-list a[href="${a.hash}"]`);
  if (width < 1024) await page.locator('.reader-sidebar > summary').click();
  await page.locator('.toc-disclosure > summary').click();
  await toc.click();
  await landing(page, a);
  const view = await page.locator('.document-view').elementHandle();
  await original.click();
  await page.locator('.document-view[data-mode="original"]').waitFor();
  // A same-document legacy hash from another tool must reveal the hidden text pane.
  await page.evaluate(raw => { location.hash = raw; }, b.hash.replace('reading-', ''));
  await landing(page, b);
  assert.ok(await view.evaluate(element => element.isConnected), 'same-page jump reloaded the reader');
  await page.goBack();
  await landing(page, a);
  await page.goForward();
  await landing(page, b);
  await page.goBack();
  await page.goBack();
  await page.locator('.document-view[data-mode="original"]').waitFor();
  assert.equal(page.url(), reader(a.sid));
  await page.goForward();
  await landing(page, a);
  // A prior visit to the same URL may have ended at the wrong scroll offset.
  await page.evaluate(({ sid, hash }) => {
    sessionStorage.setItem('airworthiness:reading:ch01:' + sid, JSON.stringify({ hash, top: 0, windowY: 0 }));
  }, a);
  await page.reload();
  await landing(page, a);
}

async function check(browser, width) {
  const page = await browser.newPage({ viewport: { width, height: 844 }, reducedMotion: 'reduce' });
  const errors = [];
  page.setDefaultTimeout(20000);
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    const url = new URL(request.url());
    if (mode === 'static' && /(?:\/api\/|\/question-navigation\.js)/.test(url.pathname)) errors.push(request.url());
  });
  await historyChecks(page, width);
  const launch = root + '/__review_links__';
  const rows = [...manifest, ...manifest.map(x => ({ ...x, href: x.href.replace('#reading-', '#') }))];
  const html = rows.map((r, i) => `<p><a id="link-${i}" href="${r.href}">${r.sid} ${i + 1}</a></p>`).join('');
  await page.route(launch, route => route.fulfill({ contentType: 'text/html', body: '<!doctype html>' + html }));
  for (const [i, ref] of rows.entries()) {
    await page.goto(launch);
    await page.locator('#link-' + i).click();
    await landing(page, ref);
    if (screenshots && [3, 5, 15, 17].includes(i))
      await page.screenshot({ path: path.join(screenshots, `${mode}-${width}-link-${i + 1}.png`) });
  }
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`${mode} ${width}px: 12 canonical and 12 legacy links, exact quotes, PDF switch, same-page and history passed`);
}

(async () => {
  const browser = await chromium.launch(channel ? { channel } : {});
  try {
    for (const width of [1366, 390]) await check(browser, width);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
