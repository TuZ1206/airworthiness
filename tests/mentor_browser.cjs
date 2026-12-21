// Live loopback smoke test. Start start-phase5.ps1 first. Only the four public sample questions are submitted.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const base = 'http://127.0.0.1:5000';
const dest = process.argv[2] || '.cache/phase5/browser';
(async () => {
  fs.mkdirSync(dest, {recursive:true});
  const browser = await chromium.launch({channel:process.argv[3] || 'msedge', headless:true});
  const errors = [];
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(20000);
    page.on('pageerror', err => errors.push(String(err)));
    page.on('console', msg => {if (/Content Security Policy/.test(msg.text())) errors.push(msg.text())});
    page.on('request', r => {if (!r.url().startsWith(base + '/')) errors.push('External request')});
    for (const width of [1280, 375]) {
      await page.setViewportSize({width, height:900});
      await page.goto(base + '/mentor-demo');
      await page.locator('.case').first().waitFor();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (width===1280) {
        await page.pdf({path:path.join(dest, 'mentor.pdf'), printBackground:true, preferCSSPageSize:true});
      }
      await page.screenshot({path:path.join(dest,'mentor-'+width+'.png'),fullPage:true});
      for (const [n, expected] of ['25-613','25-605','25-571',null].entries()) {
        if(n) await page.goto(base + '/mentor-demo');
        await page.locator('.case').nth(n).click();
        const input = page.locator('#navigation-question');
        await input.waitFor();
        assert.ok((await input.inputValue()).length > 5);
        const reply = page.waitForResponse(r => r.url()===base+'/api/navigation' && r.request().method()==='POST');
        await input.press('Enter');
        const response = await reply;
        assert.strictEqual(response.request().postDataJSON().allow_external, false);
        const answer = await response.json();
        await page.locator('.question-summary').waitFor();
        assert.strictEqual(answer.navigation_only, true);
        assert.doesNotMatch(await page.locator('#navigation-results').innerText(), /null|undefined/);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        if(!expected) {
          assert.strictEqual(answer.items.length,0);
          assert.strictEqual(await page.locator('.question-card').count(),0);
          continue;
        }
        const row = answer.items[0];
        assert.strictEqual(row.locator,'clause-'+expected);
        if(n===0) {
          await page.screenshot({path:path.join(dest,'navigation-'+width+'.png')});
          if(row.pdf_url) {
            const pdf = await page.request.get(base + row.pdf_url.split('#')[0]);
            assert.strictEqual(pdf.status(),200);
            assert.equal((await pdf.body()).subarray(0,5).toString(),'%PDF-');
          }
        }
        await page.locator('.question-locate').first().click();
        await page.locator('#reading-clause-'+expected).waitFor({state:'visible'});
        assert.ok(page.url().endsWith(row.url));
        console.log(width, row.source_id,row.locator,row.pdf_url);
      }
      await page.goto(base + '/review-workbench');
      await page.locator('.item.active').waitFor();
      assert.equal(await page.locator('.item').count(),17);
      await page.locator('#refs').click();
      assert.equal(await page.locator('.item').count(),146);
    }
    assert.deepEqual(errors,[]);
    console.log('Live mentor, reader, abstention and review checks passed.');
  } finally { await browser.close(); }
})().catch(e => {console.error(e);process.exitCode=1});
