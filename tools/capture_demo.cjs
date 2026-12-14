// Run demo.py first. Only the isolated demo at port 8770 is used.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const output=path.join(root,'docs/media');
(async()=>{
 fs.mkdirSync(output,{recursive:true});
 const browser=await chromium.launch({channel:'msedge'});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}});
  await page.goto('http://127.0.0.1:8770');
  await page.waitForFunction(()=>document.querySelector('#app-message').textContent.includes('Готово'));
  await page.click('#history');
  await page.locator('.history-entry').filter({hasText:'ДЕМО-0001'}).getByRole('button',{name:'Открыть',exact:true}).click();
  await page.waitForFunction(()=>!document.querySelector('#history-dialog').open);
  assert.equal(await page.inputValue('#client'),'ООО «Демо-Склад»');
  await page.screenshot({path:path.join(output,'demo-desktop.png'),fullPage:true});
  const download=page.waitForEvent('download',{timeout:60000});
  await page.click('#pdf');
  await(await download).saveAs(path.join(output,'demo-proposal.pdf'));
  await page.click('#add');
  await page.getByLabel('Категория',{exact:true}).selectOption('Тележки');
  await page.waitForFunction(()=>document.querySelector('#catalog-count').textContent.includes('Найдено'));
  await page.locator('#catalog-dialog').screenshot({path:path.join(output,'demo-catalog.png')});
  await page.keyboard.press('Escape');
  await page.setViewportSize({width:375,height:900});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:path.join(output,'demo-mobile.png'),fullPage:true});
  console.log('PASS demo: opened, PDF downloaded, desktop/catalog/mobile screenshots saved');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1;});
