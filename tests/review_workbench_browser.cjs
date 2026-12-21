/* Optional local browser smoke. Uses only a temporary browser profile and synthetic notes. */
const {chromium}=require('playwright'), assert=require('node:assert/strict');
const path=require('node:path'), fs=require('node:fs'), {pathToFileURL}=require('node:url');
(async()=>{
 const [source,output,channel='msedge']=process.argv.slice(2);
 const dest=source.startsWith('http')?source:pathToFileURL(path.resolve(source)).href;
 const browser=await chromium.launch({channel,headless:true});
 try{
 const ctx=await browser.newContext({viewport:{width:1440,height:1000}});
 const page=await ctx.newPage();page.setDefaultTimeout(9000); const errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 page.on('console',msg=>{if(msg.text().includes('Content Security Policy'))errors.push(msg.text())});
 await page.goto(dest);await page.waitForSelector('.item.active');
 assert.equal(await page.locator('.item').count(),17);
 const shot=async slug=>{if(output)await page.screenshot({path:path.join(output,slug+'.png')})};
 await shot('workbench');
 await page.click('#refs');assert.equal(await page.locator('.item').count(),146);
 await page.selectOption('#chapter','ch09');assert.equal(await page.locator('.item').count(),19);
 await page.selectOption('#state','缺公开正文');assert.equal(await page.locator('.item').count(),10);
 assert.equal(await page.locator('#action option[value="建议采纳"]').count(),0);
 await page.click('#clear');await page.fill('#q','CH08-S007');assert.equal(await page.locator('.item').count(),2);
 await page.fill('#q','KM-CH03-N001');assert.equal(await page.locator('.item').count(),1);
 assert.match(await page.locator('.evidence a').first().getAttribute('href'),/#reading-paragraph-/);
 await shot('candidate');
 await page.fill('#reviewer','测试人员（模拟）');await page.selectOption('#action','建议修改');
 await page.fill('#note','=1+1，仅作界面回归测试');await page.click('button[type=submit]');
 assert.equal(await page.locator('.record').count(),1);
 const downloads={};
 for(const ext of ['json','csv']){
  const [file]=await Promise.all([page.waitForEvent('download'),page.click('#'+ext)]);
  downloads[ext]=fs.readFileSync(await file.path(),'utf-8');
 }
 assert.equal(JSON.parse(downloads.json).events.length,1);
 assert.ok(downloads.csv.includes("'=1+1"));
 await page.reload();await page.waitForSelector('.item.active');
 assert.ok((await page.locator('#progress').innerText()).includes('1 条意见'));
 await page.click('#refs');await page.selectOption('#task','done');
 assert.equal(await page.locator('.item').count(),1);
 await page.selectOption('#action','撤回意见');await page.fill('#reviewer','测试人员（模拟）');
 await page.fill('#note','撤回模拟意见。');await page.click('button[type=submit]');
 assert.equal(await page.locator('.item').count(),0);
 const upload=async value=>page.setInputFiles('#upload',{name:'notes.json',mimeType:'application/json',buffer:Buffer.from(value)});
 await upload(downloads.json);await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('重复意见'));
 const altered=JSON.parse(downloads.json);altered.events[0].fingerprint='wrong';await upload(JSON.stringify(altered));
 await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('导入失败'));
 await page.setViewportSize({width:390,height:844});await page.click('#clear');
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390);
 await page.click('.item.active');await shot('workbench-mobile');
 assert.deepEqual(errors,[]);console.log('PASS: 17 targets, 146 refs, search/filter, restricted sources, deep links, notes/history, CSV/JSON, stale import, 390px');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
