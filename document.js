"use strict";
// Shared by the editor and the local PDF exporter. All commercial text uses textContent.
function quoteTotals(quote) {
  let goods=0,uts=0,savings=0,known=true,valid=true;
  const lines=quote.items.map(p=>{
    valid &&= Number.isInteger(p.qty)&&p.qty>=1&&p.qty<=999&&Number.isInteger(p.discount_bp)&&p.discount_bp>=0&&p.discount_bp<=10000;
    valid &&= p.uts_cents===null || (Number.isInteger(p.uts_cents)&&p.uts_cents>=0&&p.uts_cents<=9999999999);
    known &&= p.uts_cents!==null;
    const qty=Number.isInteger(p.qty)?p.qty:0, discount=Number.isInteger(p.discount_bp)?p.discount_bp:0;
    const base=p.price_rub_cents*qty;
    const sum=Number((BigInt(p.price_rub_cents)*BigInt(qty)*BigInt(10000-discount)+5000n)/10000n);
    const fee=(p.uts_cents || 0)*(p.qty || 0);
    goods+=sum;uts+=fee;savings+=base-sum;valid &&= Number.isSafeInteger(goods+savings+uts);
    return {...p,amount_cents:sum,uts_total_cents:fee};
  });
  return {lines,goods,uts,savings,total:goods+uts,vat:valid?Number((BigInt(goods)*22n+61n)/122n):0,known,valid};
}
function productSpecs(p) {
  const specs=[];
  let name=p.name || '';
  if(p.model&&name.startsWith(p.model))name=name.slice(p.model.length).replace(/^[\s·,]+/,'');
  const comfort=name.match(/Comfort package\s*:\s*(.*)/i);
  if(comfort)name=name.slice(0,comfort.index).replace(/[\s,]+$/,'');
  for(const part of name.split(/[,;]\s*/).filter(Boolean)) {
    let m;
    if((m=part.match(/^[TТ]wo[-\s]*stage\s*(FFL\s*(?:\(full free lift\))?\s*)?(\d+)\s*(?:mm)?$/i)))specs.push('Мачта: двухступенчатая'+(m[1]?', полный свободный ход':'')+', высота подъёма '+m[2]+' мм');
    else if((m=part.match(/^[TТ]hree[-\s]*stage\s*(FFL\s*(?:\(full free lift\))?\s*)?(\d+)\s*(?:mm)?$/i)))specs.push('Мачта: трёхступенчатая'+(m[1]?', полный свободный ход':'')+', высота подъёма '+m[2]+' мм');
    else if(/^pneumatic tyres\s*\(black\)$/i.test(part))specs.push('Шины: пневматические, чёрные');
    else if((m=part.match(/^fork length\s*(\d+)\s*mm$/i)))specs.push('Длина вил: '+m[1]+' мм');
    else specs.push(/[а-яё]/i.test(part)?part:'('+part+')');
  }
  if(comfort) {
    const translations={
      'headlights':'передние фары','brake light':'стоп-сигнал','reversing lamp':'фонарь заднего хода',
      'flasher':'проблесковый маячок','audible back-up alarm':'звуковой сигнал заднего хода',
      'left and right rear view mirror':'зеркала заднего вида слева и справа',
      'side of battery replacement':'боковая замена АКБ','parking brake (foot operated)':'стояночный тормоз ножной',
      'adjustable steering column':'регулируемая рулевая колонка'};
    const parts=comfort[1].replace(/[.\s]+$/,'').split(/,\s*/).filter(Boolean);
    specs.push('Комплектация Comfort: '+parts.map(v=>translations[v.trim().toLowerCase()] || '('+v+')').join(', '));
  }
  const variant=p.variant || '';
  const battery=variant.match(/([\d.,]+)\s*V\s*\/\s*([\d.,]+)\s*AH\s*[-–]\s*([\d.,]+)\s*V\s*\/\s*([\d.,]+)\s*A\b/i);
  if(battery) {
    const type=/li[-\s]?ion/i.test(variant)?'Li-Ion ': /lead[-\s]?acid/i.test(variant)?'свинцово-кислотная ':'';
    specs.push('АКБ: '+type+battery[1]+' В / '+battery[2]+' А·ч; зарядное устройство '+battery[3]+' В / '+battery[4]+' А');
    const rest=variant.replace(battery[0],'').replace(/с НДС|Li[-\s]?Ion|lead[-\s]?acid|Capacity\s*\/\s*Charger/gi,'').trim();
    if(rest)specs.push('Исполнение: ('+rest+')');
  } else if(variant&&variant!=='Стандартная комплектация')specs.push('Исполнение: '+variant);
  return specs;
}
function renderQuote(quote, article) {
  const find=id=>article.querySelector('#'+id), f=quote.fields,t=quoteTotals(quote);
  const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  const money=n=>(n/100).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});
  const line=(parent,...values)=>{const tab=parent.tagName==='TBODY',r=make(tab?'tr':'div',undefined,tab?'':'row');values.forEach(v=>r.append(make(tab?'td':'span',v)));parent.append(r);return r;};
  find('meta').textContent=(f.num?'№ '+f.num:'Номер будет назначен при сохранении')+(f.date?' · '+f.date.split('-').reverse().join('.'):'');
  find('who').textContent=f.client;
  find('details').textContent=[f.person,f.phone].filter(Boolean).join(' · ');
  find('offer-text').textContent=f.offer || '';find('offer-text').hidden=!f.offer;
  find('product-cards').replaceChildren();
  const tbody=article.querySelector('tbody');tbody.replaceChildren();
  quote.items.forEach((p,index)=>{
    const card=make('div',undefined,'product-card'),media=make('div',undefined,'product-media'),frame=make('div',undefined,'photo-frame');
    if(p.photo){const img=make('img');img.src=p.photo;img.alt=p.model || p.name;frame.append(img);}
    else frame.append(make('p','Фото не выбрано','photo-missing'));
    media.append(frame);
    if(p.photo)media.append(make('p','Изображение серии; исполнение — по спецификации.','photo-caption'));
    const content=make('div',undefined,'product-description');
    content.append(make('h3','Предложение: '+(p.catalog_model || p.model || p.name)),make('p',p.description,'product-intro'));
    const specs=make('ul',undefined,'specification');productSpecs(p).forEach(s=>specs.append(make('li',s)));content.append(specs);
    card.append(media,content);find('product-cards').append(card);
    const item=t.lines[index];
    line(tbody,(index+1)+'. '+(p.catalog_model || p.model || p.name),p.qty || '—',money(p.price_rub_cents),t.valid?money(item.amount_cents):'—');
    if(p.uts_cents===null)line(tbody,'Утилизационный сбор · уточняется',p.qty || '—','—','—');
    else if(p.uts_cents>0)line(tbody,'Утилизационный сбор без НДС',p.qty,money(p.uts_cents),money(item.uts_total_cents));
  });
  find('totals').replaceChildren();
  if(quote.items.length&&t.valid) {
    line(find('totals'),'Цена без скидки',money(t.goods+t.savings)+' ₽');
    const discounts=new Set(quote.items.map(p=>p.discount_bp));
    const rate=discounts.size===1&&quote.items[0].discount_bp?' · −'+quote.items[0].discount_bp/100+'%':'';
    if(t.savings)line(find('totals'),'Скидка партнёра'+rate,'−'+money(t.savings)+' ₽');
    if(t.uts)line(find('totals'),'Утилизационный сбор без НДС',money(t.uts)+' ₽');
    line(find('totals'),t.known?'Итого к оплате':'Предварительно, без неуказанного УТС',money(t.total)+' ₽').classList.add('sum');
    line(find('totals'),'В том числе НДС 22%',money(t.vat)+' ₽');
  }
  find('conditions').replaceChildren();
  for(const [label,k] of [['Оплата','pay'],['Доставка','ship'],['Срок действия КП','valid']])line(find('conditions'),label,f[k]);
  find('trust-text').replaceChildren();
  for(const part of (f.trust || '').split('\n').filter(Boolean))find('trust-text').append(make('p',part));
  find('trust-block').hidden=!f.trust;
  find('manager-contact').textContent=[f.manager,f.contact,f.manager_email,f.seller_site].filter(Boolean).join(' · ');
  find('seller-details').textContent=f.seller || '';
  return t;
}
