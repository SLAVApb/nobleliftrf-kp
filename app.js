"use strict";
const $ = id => document.getElementById(id);
const form = document.querySelector('form');
const fields = ['client','person','mail','phone','num','date','pay','ship','valid','manager','contact','seller','seller_brand','manager_email','seller_site','offer','trust'];
const draftKey = 'noblelift.kp.v1.draft';
let state, token, quote, pages = [], dirty = false, changeNumber = 0, pendingImport, materialIndex;
let catalogOffset = 0, searchGeneration = 0, searchTimer, busySaving = false;
let bindingProduct, bindingVersion;
const money = n => (n/100).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});
const el = (tag, text, cls) => {const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
const error = message => {$('app-error').textContent=message || '';};
const status = message => {$('app-message').textContent=message || '';};

async function api(path, body, raw=false) {
  const options = body === undefined ? {} : {method:'POST',headers:{'X-App-Token':token,'Content-Type':raw?'application/octet-stream':'application/json'},body:raw?body:JSON.stringify(body)};
  let response;
  try {response=await fetch('/api/v1'+path,options);} catch {throw new Error('Нет связи с локальным приложением. Запустите start.cmd и обновите страницу.');}
  const data=await response.json();
  if(!response.ok)throw new Error(data.error || 'Операция не выполнена.');
  return data;
}
function remember() {
  try {localStorage.setItem(draftKey,JSON.stringify({quote,dirty}));} catch {status('Черновик не удалось сохранить в браузере. Нажмите «Сохранить КП».');}
}
function changed() {dirty=true;changeNumber++;remember();status('Есть несохранённые изменения');renderPreview();}
function emptyQuote() {
  const date=new Date();
  const today=new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,10);
  return {id:crypto.randomUUID(),revision:0,client_id:'',fields:{...Object.fromEntries(fields.map(k=>[k,''])),...state.profile,date:today},items:[]};
}
function confirmLeave() {return !dirty || window.confirm('В текущем КП есть несохранённые изменения. Продолжить без их сохранения?');}
function imageNode(item, className='') {
  if(!item.photo)return el('div','Фото не выбрано', 'photo-missing');
  const image=el('img');image.src=item.photo;image.alt=item.model || item.name;image.className=className;return image;
}
function row(parent, ...values) {
  const tr=el(parent.tagName==='TBODY'?'tr':'div',undefined,parent.tagName==='TBODY'?'':'row');
  values.forEach(v=>tr.append(el(tr.tagName==='TR'?'td':'span',v)));parent.append(tr);return tr;
}
function totals() {return quoteTotals(quote);}
function renderPreview() {
  const t=renderQuote(quote,document.querySelector('article'));
  $('page-title').textContent=quote.fields.num || 'Новое предложение';
  $('error').textContent=t.valid?'':'Проверьте количество, скидку и сумму УТС.';
}
function renderEditor() {
  $('items').replaceChildren();
  quote.items.forEach((p,index)=>{
    const item=el('div',undefined,'item');item.dataset.index=index;
    const head=el('div',undefined,'row');head.append(el('strong',p.model || p.name));
    const remove=el('button','×');remove.type='button';remove.setAttribute('aria-label','Убрать из КП '+(p.model || p.name));
    remove.onclick=()=>{quote.items.splice(index,1);renderEditor();changed();$('add').focus();};head.append(remove);item.append(head);
    item.append(el('p','Розница · '+(p.price_cny || money(p.price_cny_cents))+' CNY × 15 = '+money(p.price_rub_cents)+' ₽'));
    const details=el('details');details.append(el('summary','Комплектация и источник цены'),el('p',p.name),el('p',p.variant),el('p',p.sheet+' · '+p.cell));item.append(details);
    if(p.warning)item.append(el('p',p.warning,'badge'));
    const media=el('div',undefined,'product-editor');
    const photo=el('div');photo.append(imageNode(p));
    const choose=el('button','Материалы с сайта', 'material-button');choose.type='button';choose.onclick=()=>openMaterials(index);photo.append(choose);media.append(photo);
    const content=el('div');const label=el('label','Краткое описание товара');label.htmlFor='description-'+index;
    const desc=el('textarea');desc.id=label.htmlFor;desc.rows=5;desc.maxLength=400;desc.value=p.description;desc.required=true;desc.dataset.field='description';
    const hint=el('p','До 400 символов. Текст появится в КП.','description-hint');hint.id=desc.id+'-hint';
    const warning=el('p','', 'description-error');warning.id=desc.id+'-error';warning.setAttribute('role','alert');
    const validate=()=>{const invalid=!desc.value.trim();desc.setCustomValidity(invalid?'Добавьте краткое описание товара.':'');desc.setAttribute('aria-describedby',hint.id+(invalid?' '+warning.id:''));if(invalid)desc.setAttribute('aria-invalid','true');else desc.removeAttribute('aria-invalid');warning.textContent=invalid?'Добавьте краткое описание товара.':'';};
    desc.addEventListener('input',validate);validate();content.append(label,desc,hint,warning);
    if(p.source_url){const source=el('a',p.source_title || 'Источник производителя','material-source');source.href=p.source_url;source.target='_blank';source.rel='noopener noreferrer';content.append(source);}
    media.append(content);item.append(media);
    const prices=el('div',undefined,'prices');
    for(const [key,title,value,min,max,step] of [['qty','Количество',p.qty,1,999,1],['discount_bp','Скидка, %',p.discount_bp/100,0,100,.01],['uts_cents','УТС за шт., ₽',p.uts_cents===null?'':p.uts_cents/100,0,99999999,.01]]) {
      const l=el('label',title),input=el('input');Object.assign(input,{type:'number',required:true,value,min,max,step});input.dataset.field=key;
      if(key==='uts_cents')input.placeholder='Укажите сумму или 0';
      l.append(input);prices.append(l);
    }
    item.append(prices);$('items').append(item);
  });
}
function populate() {fields.forEach(k=>$(k).value=quote.fields[k] || '');$('client-select').value=quote.client_id || '';renderEditor();renderPreview();}
function displayState() {
  const c=state.catalog;
  $('price-info').textContent=c?c.filename+' · '+c.count+' позиций · '+new Date(c.created).toLocaleDateString('ru-RU'):'Прайс ещё не загружен';
  $('sheet').replaceChildren(new Option('Все разделы',''));
  if(c)c.sheets.forEach(s=>$('sheet').add(new Option(s.sheet+' ('+s.count+')',s.sheet)));
  $('client-select').replaceChildren(new Option('Новый клиент',''));
  state.clients.forEach(c=>$('client-select').add(new Option(c.name,c.id)));
  if(quote)$('client-select').value=quote.client_id || '';
  const category=$('category').value;
  $('category').replaceChildren(new Option('Все категории',''));
  [...new Set((state.models || []).map(m=>m.category))].sort((a,b)=>a.localeCompare(b,'ru')).forEach(c=>$('category').add(new Option(c,c)));
  $('category').value=category;populateModels();
}
function populateModels() {
  const selected=$('model').value,category=$('category').value;
  $('model').replaceChildren(new Option('Все модели',''));
  (state.models || []).filter(m=>!category || m.category===category).sort((a,b)=>a.model.localeCompare(b.model)).forEach(m=>{
    $('model').add(new Option(m.model+' · '+(m.count?m.count+' исполн.':'нет проверенных цен'),m.model_id));
  });
  $('model').value=selected;
}
async function refreshState(){const s=await api('/state');state=s;token=s.token;displayState();}
function addProduct(p,version) {
  if(quote.items.length>=100){error('В КП допускается не более 100 позиций.');return;}
  quote.items.push({...p,product_id:p.id,catalog_version:version,qty:1,discount_bp:0,description:p.description || (p.kind==='option'?p.name.slice(0,400):''),photo:p.photo || '',source_url:p.source_url || '',source_title:p.source_title || ''});
  if(quote.items.length===1&&!quote.fields.offer){
    quote.fields.offer=p.model==='FE4P14QC'?'Вилочный электропогрузчик Noblelift FE4P14QC грузоподъёмностью 1,4 т. Комплектация, стоимость и условия поставки — ниже.':'Предлагаем '+(p.catalog_model || p.model || p.name)+'. Комплектация, стоимость и условия поставки — ниже.';
    $('offer').value=quote.fields.offer;
  }
  $('catalog-dialog').close();renderEditor();changed();$('items').lastElementChild.querySelector('textarea').focus();
}
async function searchCatalog(append=false) {
  const generation=++searchGeneration;
  if(!append){catalogOffset=0;$('options').replaceChildren();}
  $('catalog-count').textContent='Поиск исполнений…';
  const params=new URLSearchParams({q:$('search').value,sheet:$('sheet').value,kind:$('kind').value,category:$('category').value,model:$('model').value,review:$('review-only').checked?'1':'',offset:catalogOffset});
  const data=await api('/catalog?'+params);
  if(generation!==searchGeneration)return;
  $('catalog-count').textContent=data.count?'Найдено исполнений — '+data.count:'В действующем прайсе нет подходящих исполнений с подтверждённой связью. Проверьте фильтры и сводку импорта.';
  data.items.forEach(p=>{
    const entry=el('div',undefined,'catalog-entry');entry.append(imageNode(p));
    const content=el('div');content.append(el('strong',p.model || p.name),el('p',p.name),el('p',p.variant),el('span',money(p.price_rub_cents)+' ₽'));
    if(!p.photo&&p.kind!=='option')content.append(el('span','Материалы нужно выбрать','badge'));
    if(p.warning)content.append(el('span',p.warning,'badge'));
    if(p.category)content.append(el('p',[p.category,p.subcategory,p.catalog_model].filter(Boolean).join(' → ')));
    content.append(el('p',p.sheet+' · '+p.cell));entry.append(content);
    if(p.structure_status==='blocked')content.append(el('p',p.block_reason,'badge'));
    else {
      const needsLink=p.structure_status==='review';
      const add=el('button',needsLink?'Связать с моделью':'Добавить');
      add.onclick=()=>needsLink?openBinding(p,data.version):addProduct(p,data.version);entry.append(add);
    }
    $('options').append(entry);
  });
  catalogOffset+=data.items.length;$('more').hidden=catalogOffset>=data.count;
}
function openBinding(p,version){
  bindingProduct=p;bindingVersion=version;$('binding-error').textContent='';
  $('binding-source').textContent=p.name+' · '+p.variant+' · '+p.sheet+'!'+p.cell+' · '+money(p.price_rub_cents)+' ₽';
  $('binding-model').replaceChildren(new Option('Выберите модель',''));
  (state.models || []).forEach(m=>$('binding-model').add(new Option(m.category+' / '+m.model,m.model_id)));
  $('binding-dialog').showModal();
}
async function saveQuote() {
  if(busySaving)throw new Error('Дождитесь завершения сохранения.');
  busySaving=true;$('save').disabled=true;
  const captured=changeNumber;
  try {
    for(const input of document.querySelectorAll('#items input[type=number]')){
      if(input.value!==''&&!input.validity.valid){input.reportValidity();throw new Error('Проверьте количество, скидку и сумму УТС.');}
    }
    const saved=await api('/quotes',quote);
    if(captured===changeNumber){quote=saved;dirty=false;populate();}
    else {quote.revision=saved.revision;quote.fields.num=saved.fields.num;$('num').value=saved.fields.num;}
    remember();await refreshState();status(dirty?'КП сохранено. Последние изменения ещё не сохранены.':'КП '+saved.fields.num+' сохранено'+(saved.totals.complete?'':' как черновик'));
    return saved;
  } finally {busySaving=false;$('save').disabled=false;}
}
function showHistory() {
  const query=$('history-search').value.toLowerCase();$('history-list').replaceChildren();
  const list=state.quotes.filter(q=>(q.number+' '+q.client).toLowerCase().includes(query));
  if(!list.length)$('history-list').append(el('p','Сохранённых КП не найдено.'));
  list.forEach(q=>{
    const entry=el('div',undefined,'history-entry');entry.append(el('strong',q.number+' · '+(q.client || 'Клиент не указан')));
    entry.append(el('p',money(q.total_cents)+' ₽ · '+(q.complete?'Сохранено':'Черновик')+' · '+new Date(q.updated).toLocaleString('ru-RU')));
    const buttons=el('div',undefined,'actions');
    for(const copy of [false,true]){const button=el('button',copy?'Создать копию':'Открыть');button.onclick=guard(async()=>{
      if(!confirmLeave())return;
      quote=await api('/quotes/'+encodeURIComponent(q.id));
      if(copy){quote.id=crypto.randomUUID();quote.revision=0;quote.fields.num='';quote.fields.date=emptyQuote().fields.date;}
      dirty=copy;changeNumber++;populate();remember();$('history-dialog').close();status(copy?'Создана копия. Сохраните её под новым номером.':'Открыто '+q.number);
    });buttons.append(button);}
    entry.append(buttons);$('history-list').append(entry);
  });
}
function openMaterials(index) {materialIndex=index;$('material-search').value=quote.items[index].model || '';$('material-url').value='';$('material-error').textContent='';renderMaterials();$('material-dialog').showModal();}
function renderMaterials() {
  const search=$('material-search').value.toLowerCase();$('material-list').replaceChildren();
  const found=pages.filter(p=>(p.title+' '+p.models.join(' ')).toLowerCase().includes(search));
  found.slice(0,40).forEach(p=>{
    const entry=el('div',undefined,'catalog-entry');entry.append(imageNode({...p,model:p.title}));const text=el('div');text.append(el('strong',p.title));
    const link=el('a','Посмотреть источник');link.href=p.url;link.target='_blank';link.rel='noopener noreferrer';text.append(link);entry.append(text);
    const button=el('button','Использовать');button.onclick=()=>assignMaterial(p.url);entry.append(button);$('material-list').append(entry);
  });
  if(!found.length)$('material-list').append(el('p','Совпадений нет. Измените поиск или укажите адрес страницы производителя.'));
}
async function assignMaterial(url) {
  $('material-error').textContent='Загрузка материалов…';
  try {
    const item=quote.items[materialIndex];
    const material=await api('/materials',{version:item.catalog_version,product_id:item.product_id,url});
    Object.assign(item,material);renderEditor();changed();$('material-dialog').close();
  } catch(e){$('material-error').textContent=e.message;}
}
function importPreview(data) {
  const content=$('import-preview');content.replaceChildren();
  content.append(el('strong',data.filename),el('p',data.count+' позиций, '+data.with_materials+' с материалами производителя.'));
  if(data.structure){
    const s=data.structure;
    content.append(el('p','Структура: '+s.models+' моделей. Связано исполнений: '+(s.linked || 0)+'. Требуют привязки: '+(s.review || 0)+'. Служебных строк: '+(s.blocked || 0)+'.'));
    content.append(el('p','При новом прайсе проверяются описание и вариант исполнения. Изменённые и неоднозначные строки привязываются вручную в каталоге.'));
    if(s.reviews?.length){const d=el('details');d.append(el('summary','Исполнения без подтверждённой привязки'));const ul=el('ul');s.reviews.forEach(r=>ul.append(el('li',r.sheet+'!'+r.cell+' — '+r.reason)));d.append(ul);content.append(d);}
  }
  const summary=el('details');summary.append(el('summary','Разделы и количество позиций'));const list=el('ul',undefined,'import-sheets');
  data.sheets.forEach(s=>list.append(el('li',s.sheet+' — '+s.count)));summary.append(list);content.append(summary);
  if(data.issues.length){const details=el('details');details.append(el('summary','Замечания к исходному файлу — '+data.issues.length));const list=el('ul',undefined,'import-sheets');data.issues.forEach(i=>list.append(el('li',i.sheet+' · '+i.cell+' — '+i.reason)));details.append(list);content.append(details);}
}
function guard(fn){return async(...args)=>{error('');try{return await fn(...args);}catch(e){error(e.message);}};}
document.querySelectorAll('[data-close]').forEach(button=>button.onclick=()=>button.closest('dialog').close());
form.onsubmit=e=>e.preventDefault();
form.oninput=e=>{
  if(fields.includes(e.target.id))quote.fields[e.target.id]=e.target.value;
  else if(e.target.dataset.field){
    const p=quote.items[Number(e.target.closest('.item').dataset.index)],key=e.target.dataset.field;
    p[key]=key==='description'?e.target.value:e.target.value===''?null:key==='qty'?e.target.valueAsNumber:Math.round(e.target.valueAsNumber*100);
  } else return;
  changed();
};
$('client-select').onchange=()=>{
  const client=state.clients.find(c=>c.id===$('client-select').value);quote.client_id=client?.id || '';
  for(const [f,k] of [['client','name'],['person','person'],['mail','mail'],['phone','phone']])quote.fields[f]=client?.[k] || '';
  populate();changed();
};
$('client-save').onclick=guard(async()=>{const f=quote.fields;const client=await api('/clients',{id:quote.client_id,name:f.client,person:f.person,mail:f.mail,phone:f.phone});quote.client_id=client.id;await refreshState();remember();status('Клиент сохранён в справочник.');});
$('profile-save').onclick=guard(async()=>{await api('/profile',quote.fields);await refreshState();status('Типовые условия и реквизиты сохранены для новых КП.');});
$('save').onclick=guard(saveQuote);
$('new').onclick=()=>{if(!confirmLeave())return;quote=emptyQuote();dirty=false;changeNumber++;populate();remember();status('Создано новое предложение.');};
$('history').onclick=guard(async()=>{await refreshState();showHistory();$('history-dialog').showModal();});
$('history-search').oninput=showHistory;
$('add').onclick=guard(async()=>{$('catalog-dialog').showModal();await searchCatalog();});
$('search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(guard(()=>searchCatalog()),200);};
for(const id of ['sheet','kind','model'])$(id).onchange=guard(()=>searchCatalog());
$('review-only').onchange=guard(()=>searchCatalog());
$('category').onchange=guard(async()=>{$('model').value='';populateModels();await searchCatalog();});
$('binding-save').onclick=async()=>{
  try{
    if(!$('binding-model').value)throw new Error('Выберите модель структуры.');
    const assigned=await api('/structure/assign',{version:bindingVersion,product_id:bindingProduct.id,model_id:$('binding-model').value});
    $('binding-dialog').close();await refreshState();await searchCatalog();status(assigned.scope==='version'?'Связь сохранена для этой строки текущего прайса. Одинаковые описания в новом прайсе потребуют повторной проверки.':'Связь исполнения с моделью сохранена.');
  }catch(e){$('binding-error').textContent=e.message;}
};
$('more').onclick=guard(()=>searchCatalog(true));
$('material-search').oninput=renderMaterials;
$('material-load').onclick=()=>assignMaterial($('material-url').value);
$('import-open').onclick=()=>{pendingImport=null;$('activate').disabled=true;$('price-file').value='';$('import-preview').replaceChildren();$('import-message').textContent='';$('import-error').textContent='';$('import-dialog').showModal();};
$('import-report').onclick=()=>{if(!state.catalog){status('Сначала загрузите прайс.');return;}pendingImport=null;$('activate').disabled=true;$('price-file').value='';importPreview(state.catalog);$('import-message').textContent='Сведения о действующем прайсе.';$('import-error').textContent='';$('import-dialog').showModal();};
$('price-file').onchange=async()=>{
  const file=$('price-file').files[0];if(!file)return;
  $('activate').disabled=true;pendingImport=null;$('import-preview').replaceChildren();$('import-error').textContent='';$('import-message').textContent='Чтение Excel…';
  try {
    if(file.size>15*1024*1024)throw new Error('Допустим файл размером до 15 МБ.');
    const data=await api('/imports/preview?name='+encodeURIComponent(file.name),await file.arrayBuffer(),true);
    pendingImport=data.id;importPreview(data);$('activate').disabled=false;$('import-message').textContent='Прайс прочитан. Проверьте результат перед применением.';
  }catch(e){$('import-error').textContent=e.message;$('import-message').textContent='Текущий прайс сохранён.';}
};
$('activate').onclick=async()=>{
  $('activate').disabled=true;
  try{await api('/imports/activate',{id:pendingImport});await refreshState();$('import-dialog').close();status('Новый прайс активирован. Цены в открытом и сохранённых КП сохранены.');}
  catch(e){$('import-error').textContent=e.message;$('activate').disabled=false;}
};
$('print').onclick=guard(async()=>{
  if(!quote.items.length)throw new Error('Добавьте технику в КП.');
  if(!form.reportValidity())return;
  const missing=quote.items.find(p=>p.kind!=='option'&&!p.photo);
  if(missing)throw new Error('Выберите материалы производителя для '+(missing.model || missing.name)+'.');
  $('print').disabled=true;
  try{
    await saveQuote();
    await Promise.all([...document.querySelectorAll('article img')].map(i=>i.decode()));
    window.print();
  }finally{$('print').disabled=false;}
});
$('pdf').onclick=guard(async()=>{
  if(!quote.items.length)throw new Error('Добавьте технику в КП.');
  if(!form.reportValidity())return;
  $('pdf').disabled=true;
  try{
    const saved=await saveQuote();status('Создаётся PDF без колонтитулов браузера…');
    const response=await fetch('/api/v1/pdf',{method:'POST',headers:{'X-App-Token':token,'Content-Type':'application/json'},body:JSON.stringify({id:saved.id,revision:saved.revision})});
    if(!response.ok)throw new Error((await response.json()).error || 'Не удалось создать PDF.');
    const url=URL.createObjectURL(await response.blob()),link=el('a');
    link.href=url;link.download=saved.fields.num.replace(/[\\/:*?"<>|]/g,'-')+'.pdf';link.click();
    setTimeout(()=>URL.revokeObjectURL(url),60000);status('PDF создан. Сохраните скачанный файл.');
  }finally{$('pdf').disabled=false;}
});
window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
(async()=>{
  if(location.protocol==='file:'){error('Откройте start.cmd в папке приложения. Рабочая версия запускается через локальный сервер.');return;}
  try {
    await refreshState();pages=(await api('/official')).pages;
    let restored;
    try {restored=JSON.parse(localStorage.getItem(draftKey));}catch{}
    if(restored?.quote?.id&&Array.isArray(restored.quote.items)&&restored.quote.fields){
      quote=restored.quote;dirty=!!restored.dirty;
      if(!dirty&&quote.revision>0)quote=await api('/quotes/'+encodeURIComponent(quote.id));
    }
    else quote=emptyQuote();
    populate();status(dirty?'Восстановлен несохранённый черновик.':'Готово к работе.');
  }catch(e){error(e.message);}
})();
