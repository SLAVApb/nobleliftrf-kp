const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const base='http://127.0.0.1:8766';
(async()=>{
 const browser=await chromium.launch({channel:'msedge'});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}});
  page.setDefaultTimeout(7000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(!r.url().startsWith(base))errors.push(r.url())});
  page.on('dialog',d=>d.accept());
  await page.goto(base);
  await page.waitForFunction(()=>document.querySelector('#app-message').textContent.includes('Готово'));
  const state=await (await page.request.get(base+'/api/v1/state')).json();
  const baselineFile=path.join(root,'verification/restart-check.json');
  if(require('node:fs').existsSync(baselineFile)){
   const baseline=JSON.parse(require('node:fs').readFileSync(baselineFile,'utf8'));
   assert(state.quotes.length>=baseline.quotes);assert(state.clients.length>=baseline.clients);
   const old=await(await page.request.get(base+'/api/v1/quotes/'+baseline.id)).json();
   assert.equal(old.totals.total_cents,baseline.total_cents);
   console.log('PASS persisted data after server process restart');
  }
  assert.equal((await page.request.post(base+'/api/v1/profile',{data:{seller:'bad'}})).status(),403);
  assert.equal((await page.request.get(base+'/data/quotes.sqlite3')).status(),404);
  assert.equal((await page.request.get(base+'/media/..%5cquotes.sqlite3')).status(),404);
  async function upload(name){
   await page.click('#import-open');await page.setInputFiles('#price-file',path.join(root,'verification/runtime',name));
   await page.waitForFunction(()=>!document.querySelector('#activate').disabled);await page.click('#activate');
   await page.waitForFunction(()=>!document.querySelector('#import-dialog').open);
  }
  await upload('test-price.xlsx');
  for(const [id,value] of Object.entries({client:'ООО «Учебный склад»',person:'Иван Примеров',mail:'demo@example.org',phone:'+7 000 000-00-00',pay:'Предоплата 100%',ship:'Самовывоз',valid:'10 дней',manager:'Анна Примерова',contact:'manager@example.org',seller:'ООО «Учебный продавец» · ИНН 0000000000'}))await page.fill('#'+id,value);
  await page.click('#client-save');await page.waitForFunction(()=>document.querySelector('#app-message').textContent.includes('Клиент сохранён'));
  await page.click('#profile-save');await page.waitForFunction(()=>document.querySelector('#app-message').textContent.includes('Типовые'));
  async function add(){await page.click('#add');await page.locator('#options .catalog-entry button').first().click();}
  await add();
  await page.getByRole('button',{name:'Материалы с сайта',exact:true}).click();
  await page.locator('#material-list button').first().click();
  await page.waitForFunction(()=>!document.querySelector('#material-dialog').open);
  const sums=async()=>(await page.locator('#totals').innerText()).replace(/\s/g,'');
  assert.match(await sums(),/2000,00/);assert.match(await sums(),/270,49/);
  await page.getByLabel('Количество',{exact:true}).fill('2');
  await page.getByLabel('Скидка, %',{exact:true}).fill('10');
  assert.match(await sums(),/3700,00/);assert.match(await sums(),/486,89/);
  const description=page.getByRole('textbox',{name:'Краткое описание товара',exact:true});
  await description.fill('   ');assert.equal(await description.getAttribute('aria-invalid'),'true');
  await description.fill('Учебная модель для проверки коммерческого предложения. Описание <текстом> без HTML-разметки.');
  assert.equal(await description.getAttribute('aria-invalid'),null);
  await page.getByLabel('Количество',{exact:true}).fill('0');
  await page.click('#save');await page.waitForFunction(()=>document.querySelector('#app-error').textContent.length>0);
  await page.getByLabel('Количество',{exact:true}).fill('2');
  await page.click('#save');await page.waitForFunction(()=>document.querySelector('#app-message').textContent.includes('сохранено'));
  const number=await page.inputValue('#num');assert(number);
  await page.reload();await page.waitForFunction(()=>document.querySelector('#num').value);
  assert.equal(await page.inputValue('#num'),number);assert.match(await sums(),/3700,00/);
  await page.evaluate(()=>{window.print=()=>{window.printRequested=true;};});
  await page.click('#print');await page.waitForFunction(()=>window.printRequested===true);
  await page.evaluate(()=>Promise.all([...document.querySelectorAll('article img')].map(i=>i.decode())));
  await page.pdf({path:path.join(root,'sample.pdf'),preferCSSPageSize:true,printBackground:true});
  await page.screenshot({path:path.join(root,'preview.png'),fullPage:true});
  for(const width of [1100,375,320]){
   await page.setViewportSize({width,height:900});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'page overflow '+width);
   assert(await page.locator('article').evaluate(e=>e.scrollWidth<=e.clientWidth),'preview overflow '+width);
  }
  await page.screenshot({path:path.join(root,'verification/working-mobile.png'),fullPage:true});
  await page.setViewportSize({width:1440,height:1100});
  await upload('test-price-new.xlsx');assert.match(await sums(),/3700,00/);
  await page.click('#import-report');await page.locator('#import-preview strong').waitFor();
  assert.match(await page.locator('#import-preview').innerText(),/test-price-new/);
  await page.locator('#import-dialog [data-close]').click();
  await page.click('#history');await page.getByRole('button',{name:'Создать копию',exact:true}).first().click();
  await page.waitForFunction(()=>!document.querySelector('#history-dialog').open);
  assert.equal(await page.inputValue('#num'),'');assert.match(await sums(),/3700,00/);
  await page.click('#save');await page.waitForFunction(()=>document.querySelector('#app-message').textContent.includes('сохранено'));
  assert.notEqual(await page.inputValue('#num'),number);
  await page.click('#new');
  assert.equal(await page.inputValue('#seller'),'ООО «Учебный продавец» · ИНН 0000000000');
  await page.selectOption('#client-select',{label:'ООО «Учебный склад»'});
  assert.equal(await page.inputValue('#mail'),'demo@example.org');
  await add();assert.match(await sums(),/3500,00/);
  await page.click('#import-open');
  await page.setInputFiles('#price-file',{name:'bad.xlsx',mimeType:'application/octet-stream',buffer:Buffer.from('bad')});
  await page.waitForFunction(()=>document.querySelector('#import-error').textContent.length>0);
  assert(await page.locator('#activate').isDisabled());await page.locator('#import-dialog [data-close]').click();
  assert.match(await sums(),/3500,00/);
  await add();await add();
  await page.evaluate(()=>Promise.all([...document.querySelectorAll('article img')].map(i=>i.decode())));
  await page.pdf({path:path.join(root,'verification/working-three-items.pdf'),preferCSSPageSize:true,printBackground:true});
  assert.deepEqual(errors,[]);
  console.log('PASS',browser.version(),'import/replace, clients/profile, save/reload/copy, validation, photos, PDF, widths, local requests');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
