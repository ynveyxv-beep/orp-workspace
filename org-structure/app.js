const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),fmt=v=>typeof v==='number'&&Number.isFinite(v)?new Intl.NumberFormat('ru',{maximumFractionDigits:2}).format(v):'Нет данных';
let variant=1,mode='plan',zoom=1,bindings={},opened=new Set(),measures=[];try{bindings=JSON.parse(localStorage.getItem('orp-canvas-bindings-v1')||'{}')}catch{}
let edits={org:{},staff:{},manual:{}};try{edits=JSON.parse(localStorage.getItem('orp-tree-edits-v2')||'null')||edits}catch{}
edits.calculator=edits.calculator||{};
const calculatorEngine=new PlanWorkbook(MODEL.calculator,edits.calculator);
const engine=new PlanWorkbook(MODEL.org,edits.org),sheet='Расчёт операций';const raw=(s,a)=>Object.hasOwn(edits.org,s+'!'+a)?edits.org[s+'!'+a]:MODEL.org[s]?.[a]?.value;const value=(s,a)=>engine.safe(s,a),num=v=>typeof v==='number'&&Number.isFinite(v);
const staffEngine=new PlanWorkbook(MODEL.staffing,edits.staff),staffSheet='Ежемесячная укомплектованность ';
const sourceRows=Object.entries(MODEL.org[sheet]).filter(([a,c])=>/^A\d+$/.test(a)&&c.value!==null).map(([a,c])=>({r:+a.slice(1),module:c.value,name:raw(sheet,'C'+a.slice(1))}));

function proof(label,s,a){return {label,value:value(s,a),formula:MODEL.org[s]?.[a]?.formula||'Исходное значение из Excel',refs:[{sheet:s,address:a}]};}
function aggregate(label,items,formula){const complete=items.length>0&&items.every(x=>num(x.value));return {label,value:complete?items.reduce((s,x)=>s+x.value,0):null,formula,parts:items};}
// Match by function and organisation as well as by module number.
function normalizedName(text){return String(text??'').toLowerCase().replaceAll('ё','е').replace(/\s+/g,' ').trim();}
function moduleKind(m){
 const name=normalizedName(m.name),match=name.match(/модул[ьяьи]?\s*\.?\s*(\d+)/),n=match?+match[1]:null;
 if(/support/.test(name))return 'support5';
 if(/административ/.test(name))return 'admin';
 if(/архив/.test(name))return 'archive9';
 if(/(^|\s)ву(\s|$)|воинск/.test(name))return 'vu'+(n||9);
 if(/оплата|(^|\s)от(\s|$)/.test(name)||n===3||(n===14&&/алдо/.test(name)))return /алдо|0[,.]5/.test(name)?'pay14':'pay3';
 if(/новгород/.test(name))return 'kdp-ng';
 if(/алма/.test(name))return 'kdp-alma';
 if(/алдо/.test(name))return 'kdp-aldom';
 if(/мдо/.test(name))return 'kdp-mdo';
 if(/цифровиз/.test(name)||n===1)return 'digital1';
 if(/методолог/.test(name)||n===10)return 'method10';
 if(/ссп|отпуска/.test(name))return 'ssp'+n;
 if(/операцион|\(шр\)/.test(name)||n===2)return 'operations2';
 if(n===4&&/ста|кдп|иг/.test(name))return 'ig-sta4';
 if(n===8)return 'ig8';
 return n?'kdp'+n:null;
}
function rowKind(r){
 const name=normalizedName(raw(sheet,'C'+r)),n=raw(sheet,'A'+r);
 if(name.includes('оплата'))return raw(sheet,'B'+r)===.5?'pay14':'pay3';
 if(name.includes('новгород'))return 'kdp-ng';
 if(name.includes('алма'))return 'kdp-alma';
 if(name.includes('алдо'))return 'kdp-aldom';
 if(name.includes('мдо'))return 'kdp-mdo';
 if(String(n).includes('Support'))return 'support5';
 if(String(n)==='4 СТА')return 'ig-sta4';
 return moduleKind({name:name+' Модуль '+n});
}
function groupFor(m){return MODEL.variants[variant].children.find(g=>leaves(g).some(x=>x.id===m.id));}
function sourceBlock(){return ({0:[2,30],1:[2,30],2:[34,61],3:[65,92],4:[96,123],5:[2,30]})[variant];}
function rowFor(m){
 if(bindings[m.id]!==undefined)return Number(bindings[m.id])||null;
 const block=sourceBlock(),kind=moduleKind(m);if(!kind)return null;
 let rows=sourceRows.filter(x=>x.r>=block[0]&&x.r<=block[1]&&rowKind(x.r)===kind);
 if(kind==='admin'&&rows.length>1){
  const g=groupFor(m),adminModules=MODEL.variants[variant].children.flatMap(leaves).filter(x=>moduleKind(x)==='admin');
  if(adminModules.length>1){const ric=/^риц|админ.*цифр/.test(normalizedName(g?.name));const selected=rows.filter(x=>(/^РП 3$/.test(raw(sheet,'T'+x.r)))===ric);if(selected.length===1)rows=selected;}
 }
 return rows.length===1?rows[0].r:null;
}
function tableSnapshot(m,index){
 const coordinates={0:[2,1],1:[2,2],2:[34,3],3:[34,101],4:[34,116]},pos=coordinates[index];if(!pos)return null;
 const candidates=[];
 for(const t of m.tables){
  const get=(r,c)=>t.cells.find(x=>x.row===r&&x.col===c)?.text;
  // Staffing positions are used only in tables explicitly headed Plan / Fact.
  if(index>=2&&!(get(2,3)==='План'&&get(2,101)==='Факт'&&get(2,116)?.includes('укомплектованности')))continue;
  const text=get(...pos);if(text==null||!/^\s*[+-]?\d[\d\s\u00a0]*(?:[,.]\d+)?%?\s*$/.test(text))continue;
  const value=Number(text.replace(/[\s\u00a0%]/g,'').replace(',','.'));if(!num(value))continue;
  candidates.push({value,table:t.id,text});
 }
 if(!candidates.length||!candidates.every(x=>x.value===candidates[0].value))return null;
 const c=candidates[0];return {value:c.value,snapshot:true,formula:'Сохранённое значение из таблицы этого модуля в исходном холсте, вариант «'+MODEL.variants[variant].name+'». Таблица '+c.table+', строка '+pos[0]+', столбец '+pos[1]+'. Формула в .holst не задана; это исходный снимок, а не пересчитанная формула Excel.'};
}
function staffingEntry(m){
 const kind=moduleKind(m);if(!kind)return null;
 const entries=Object.entries(MODEL.staffing[staffSheet]).filter(([a,c])=>typeof c.value==='string'&&/модул/i.test(c.value)&&moduleKind({name:c.value})===kind);
 if(entries.length!==1)return null;
 const [a]=entries[0],parts=a.match(/([A-Z]+)(\d+)/),row=+parts[2]+7;
 if(!String(MODEL.staffing[staffSheet]['A'+row]?.value).includes('Всего'))return null;
 const column=colNumber(parts[1]);return {plan:colName(column)+row,fact:colName(column+1)+row};
}
function staffingFact(m){
 const entry=staffingEntry(m);
 if(entry)return {label:'Занято',value:staffEngine.safe(staffSheet,entry.fact),formula:'Фактически занятые единицы: «Заполненность штата 30.11.2026.xlsx», лист «'+staffSheet+'», ячейка '+entry.fact+'.',refs:[{sheet:staffSheet,address:entry.fact,source:'staff'}]};
 const snapshot=tableSnapshot(m,3);return snapshot?{label:'Занято',...snapshot}:null;
}
function actualPopulation(m){
 const kind=moduleKind(m),keys={'kdp-ng':'Новгород','kdp-alma':'АлМа','kdp-aldom':'АлДом','kdp-mdo':'МДО','kdp14':'ГЭА','kdp15':'Дрейк','kdp16':'ЗЯ','kdp17':'АлДи','ssp5':5,'ssp12':5};
 const number=kind?.match(/^kdp(\d+)$/),key=keys[kind]??(number?+number[1]:null),s='Приёмы и штат';
 if(key==null)return null;
 // Only the numerical source table, not the organisation mapping printed below it.
 const refs=Object.keys(MODEL.org[s]).filter(a=>/^A\d+$/.test(a)&&raw(s,a)===key&&+a.slice(1)<60&&num(value(s,'C'+a.slice(1)))).map(a=>proof(raw(s,'B'+a.slice(1)),s,'C'+a.slice(1)));
 if(!refs.length)return null;
 const result=aggregate('Обслуживаемая численность',refs,'Фактическая численность 2026 года по закреплённым организациям, лист «Приёмы и штат», колонка C.');
 // The source assigns the SSP cluster to two modules; do not duplicate the whole cluster.
 if(/^ssp/.test(kind))return null;
 return result;
}
function baseMetrics(m){
 const labels=['Обслуживаемая численность','Типовые операции за год','План штата','Занято','Укомплектованность','Руководители'];
 const r=rowFor(m),entry=staffingEntry(m),baseline=variant===0||variant===5;
 const missing=(i,why)=>({label:labels[i],value:null,formula:why});
 const fromRow=(i,col)=>{const p=proof(labels[i],sheet,col+r);if(baseline){p.baseline=true;p.formula='Базовая расчётная строка первого варианта Excel. Для выбранного варианта отдельный блок в Excel отсутствует. '+p.formula;}return p;};
 const fallback=(i,p)=>num(p?.value)?p:tableSnapshot(m,i)?{label:labels[i],...tableSnapshot(m,i)}:p||missing(i,'В исходных источниках нет однозначной привязки этого показателя.');
 const served=mode==='plan'?fallback(0,r?fromRow(0,'J'):null):actualPopulation(m)||missing(0,'В книге нет однозначного распределения фактической численности этого направления между модулями. Плановая численность не выдаётся за факт.');
 const ops=mode==='plan'?fallback(1,r?fromRow(1,'O'):null):missing(1,'Подтверждённый фактический объём операций в источниках отсутствует. Плановые операции доступны в режиме «План».');
 let plan=r?fromRow(2,'D'):null;
 if(mode==='fact'||variant===0){plan=entry?{label:labels[2],value:staffEngine.safe(staffSheet,entry.plan),formula:'Штат по фактическому файлу заполненности на 30.11.2026.',refs:[{sheet:staffSheet,address:entry.plan,source:'staff'}]}:plan;}
 if(variant===5&&tableSnapshot(m,2))plan={label:labels[2],...tableSnapshot(m,2)};
 plan=fallback(2,plan);
 const fact=staffingFact(m)||missing(3,'В файле заполненности и таблице этого модуля нет однозначного факта занятых единиц.');
 const ratio=missing(4,'Укомплектованность рассчитывается из занятости и плана штата.');
 const leaders=r?fromRow(5,'G'):missing(5,'В Excel нет однозначной расчётной строки для руководителей этого модуля.');
 return [served,ops,plan,fact,ratio,leaders];
}

function metrics(m){const base=baseMetrics(m);if(mode==='fact'&&base[3].refs?.[0]?.source==='staff'){const ref=base[3].refs[0],parts=ref.address.match(/([A-Z]+)(\d+)/),address=colName(colNumber(parts[1])-1)+parts[2];base[2]={label:'План штата',value:staffEngine.safe(staffSheet,address),formula:'План штата текущего модуля из файла заполненности 30.11.2026',refs:[{sheet:staffSheet,address,source:'staff'}]};}const items=base.map((p,i)=>{const key=variant+'|'+mode+'|'+m.id+'|'+i;if(Object.hasOwn(edits.manual,key))p={label:p.label,value:edits.manual[key],formula:'Ручной ввод для этого модуля, варианта и режима',manual:true};return {...p,moduleId:m.id,metricIndex:i};});const plan=items[2],fact=items[3];const ratioKey=variant+'|'+mode+'|'+m.id+'|4',canCalculate=num(plan.value)&&plan.value>0&&num(fact.value);items[4]={label:'Укомплектованность',value:canCalculate?fact.value/plan.value*100:edits.manual[ratioKey]??null,manual:!canCalculate&&num(edits.manual[ratioKey]),unit:'%',formula:canCalculate?'Занято / план штата × 100%':'Нет исходных данных для автоматического расчёта. Можно заполнить план и занятость либо временно ввести процент вручную.',parts:[fact,plan],moduleId:m.id,metricIndex:4};return items;}
function numberButton(p){const index=measures.push(p)-1;if(p.moduleId&&(!num(p.value)||p.manual)){const key=variant+'|'+mode+'|'+p.moduleId+'|'+p.metricIndex;return `<div class="inline-wrap"><form class="inline-value" data-inline-key="${esc(key)}"><input type="number" min="0" step="any" aria-label="${esc(p.label)}" placeholder="Нет данных" value="${num(p.value)?p.value:''}" required><button type="submit" title="Сохранить значение" aria-label="Сохранить ${esc(p.label)}">✓</button></form><button class="value-info" data-proof="${index}" title="Порядок расчёта">i</button></div>`;}return `<button class="number" data-proof="${index}">${fmt(p.value)}${p.partial?' *':''}${p.unit&&num(p.value)?' '+p.unit:''}</button>`;}

function table(items){return `<table class="metrics"><tbody>${items.map(p=>`<tr><th>${esc(p.label)}</th><td>${numberButton(p)}</td></tr>`).join('')}</tbody></table>`;}
function leaves(g){return g.children.length?g.children.flatMap(leaves):[g];}
function sourceOptions(m){const selected=rowFor(m);return `<label class="binding">Строка источника<select data-bind="${m.id}"><option value="">Не привязана</option>${sourceRows.map(r=>`<option value="${r.r}" ${selected===r.r?'selected':''}>Модуль ${r.module} · ${esc(r.name)} · строка ${r.r}</option>`).join('')}</select></label>`;}
function moduleCard(m){const list=metrics(m);return `<article class="module"><header><small>МОДУЛЬ</small><h3>${esc(m.name)}</h3></header>${table(list)}<details open><summary>Дерево должностей и источник</summary>${sourceOptions(m)}<p class="muted">${rowFor(m)?'Расчётная модель: ОРГструктура 2027 цифры_2.xlsx, «Расчёт операций», строка '+rowFor(m):'Однозначная связь с расчётной строкой не найдена. Выберите её вручную.'}</p><div class="roles">${roleTree(m.cards)||'<p>Карточки состава в этом блоке холста отсутствуют.</p>'}</div>${m.tables.length?'<button class="flat" data-holst="'+m.id+'">Посмотреть исходную таблицу холста</button>':''}</details></article>`;}
function groupSummary(g){const modules=leaves(g),unique=[...new Map(modules.map(m=>[rowFor(m)?'row:'+rowFor(m):'id:'+m.id,m])).values()];const rows=unique.map(m=>metrics(m).map(p=>({...p,label:m.name+' — '+p.label})));const indices=[0,1,2,3,5];return indices.map(i=>{const parts=rows.map(r=>r[i]),known=parts.filter(p=>num(p.value));return {label:['Обслуживаемая численность','Типовые операции за год','План штата','Занято','Укомплектованность','Руководители'][i],value:known.length?known.reduce((sum,p)=>sum+p.value,0):null,partial:known.length<parts.length,formula:'Сумма по подчинённым модулям. Заполнено '+known.length+' из '+parts.length+'. Непривязанные пустые показатели не заменены нулём. Повторная расчётная строка учитывается один раз.',parts};});}

function legacyRender(){measures=[];const v=MODEL.variants[variant];$('variant').innerHTML=MODEL.variants.map((v,i)=>`<option value="${i}" ${variant===i?'selected':''}>${esc(v.name)}</option>`).join('');$('mode').value=mode;$('variant-title').textContent=v.name;$('period-note').textContent=mode==='plan'?'План на конец 2027 года · формулы исходной расчётной модели':'Факт · исходная база 2026 года; фактический объём операций не задан';
 const boss=v.cards.find(c=>/3 уровня|начальник отдела/i.test(c.text));$('canvas').innerHTML=`<div class="boss"><small>РУКОВОДИТЕЛЬ ПРОЕКТА 3 УРОВНЯ</small><h2>${esc(boss?.text||'Начальник отдела ОРП')}</h2><p>Выберите руководителя направления, чтобы раскрыть подчинённые модули.</p></div><div class="connector"></div><div class="branches">${v.children.map(g=>{const manager=g.cards.find(c=>/РП|руководител/i.test(c.text));return `<section class="branch"><button class="manager ${opened.has(g.id)?'expanded':''}" data-toggle="${g.id}" aria-expanded="${opened.has(g.id)}"><span class="toggle">${opened.has(g.id)?'−':'+'}</span><small>РУКОВОДИТЕЛЬ НАПРАВЛЕНИЯ</small><h2>${esc(g.name)}</h2><p>${esc(manager?.text||'Состав направления — по исходному холсту')}</p><span>${leaves(g).length} блоков</span></button>${opened.has(g.id)?`<div class="modules">${leaves(g).map(moduleCard).join('')}</div>`:''}</section>`}).join('')}</div><section class="summary"><h2>Свод по руководителям направлений</h2><p class="muted">Сумма известных значений, включая ручной ввод. * — часть модулей не заполнена. Нажмите на число для состава суммы.</p><div class="summary-grid">${v.children.map(g=>`<article><h3>${esc(g.name)}</h3>${table(groupSummary(g))}</article>`).join('')}</div></section>`;$('canvas').style.zoom=zoom;}
function detail(p,depth=0){return `<section class="calc-step"><h3>${esc(p.label)}: ${p.manual?'✎ ':''}${fmt(p.value)}${p.partial?' *':''}${p.unit||''}</h3><p>${esc(p.formula)}</p>${(p.refs||[]).map(r=>trace(r.sheet,r.address,0,r.source)).join('')}${depth<3?(p.parts||[]).slice(0,100).map(x=>detail(x,depth+1)).join(''):''}</section>`;}
function trace(s,a,depth,source){const model=source==='staff'?MODEL.staffing:MODEL.org,calc=source==='staff'?staffEngine:engine;const c=model[s]?.[a];let html=`<div class="trace"><b>${esc(source==='staff'?'Заполненность штата 30.11.2026.xlsx / '+s:s)}!${esc(a)}</b> = ${fmt(calc.safe(s,a))}<p>${esc(c?.formula||'Исходное значение')}</p>${!c?.formula?editField(source==='staff'?'staff':'org',s,a,calc.safe(s,a)):''}`;if(c?.formula&&depth<3){try{const ast=parseFormula(c.formula,s),refs=[];function collect(n){if(n.ref)refs.push(...engine.refs(n));if(n.a)collect(n.a);if(n.b)collect(n.b);(n.args||[]).forEach(collect);}collect(ast);html+=refs.slice(0,16).map(([rs,ra])=>trace(rs,ra,depth+1,source)).join('');if(refs.length>16)html+='<p>Показаны первые 16 зависимостей этой формулы.</p>';}catch(e){html+='<p>'+esc(e.message)+'</p>';}}return html+'</div>';}
function modal(title,content){$('modal-title').textContent=title;$('modal-body').innerHTML=content;$('modal').showModal();}
function findModule(id){for(const v of MODEL.variants)for(const g of v.children){const found=leaves(g).find(m=>m.id===id);if(found)return found;}}
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.toggle){opened.has(b.dataset.toggle)?opened.delete(b.dataset.toggle):opened.add(b.dataset.toggle);render();}if(b.dataset.proof!==undefined)openMeasure(measures[+b.dataset.proof]);if(b.dataset.holst){const m=findModule(b.dataset.holst);modal('Исходные значения холста',`<p>Это сохранённые значения из .holst. Формулы этих таблиц в файле не заданы; они не считаются пересчитанным фактом или планом.</p>`+m.tables.map(t=>'<div class="source-cells">'+t.cells.map(c=>`<p><b>Строка ${c.row}, столбец ${c.col}</b> · ${esc(c.text)}</p>`).join('')+'</div>').join(''));}});
$('variant').onchange=e=>{variant=+e.target.value;opened.clear();render()};$('mode').onchange=e=>{mode=e.target.value;render()};$('expand').onclick=()=>{MODEL.variants[variant].children.forEach(g=>opened.add(g.id));render()};$('collapse').onclick=()=>{opened.clear();render()};$('zoom-in').onclick=()=>{zoom=Math.min(1.5,zoom+.1);$('canvas').style.zoom=zoom};$('zoom-out').onclick=()=>{zoom=Math.max(.4,zoom-.1);$('canvas').style.zoom=zoom};$('close').onclick=()=>$('modal').close();
document.addEventListener('change',e=>{if(e.target.dataset.bind){bindings[e.target.dataset.bind]=e.target.value;try{localStorage.setItem('orp-canvas-bindings-v1',JSON.stringify(bindings));}catch{}render();}});
$('sources').onclick=()=>modal('Источники и методика',`<p>Дерево, карточки и обозначения сохранены из исходного холста. Данные первого калькулятора полностью включены в этот файл: 15 листов книги «ОРГструктура 2027 цифры_2.xlsx».</p><p>Описания должностей и ролей перенесены из PDF «Орг. структура _как будет_.pdf». Для I варианта и 1/1 сопоставлены все карточки. В других вариантах используются только однозначные совпадения; прочие описания остаются из их собственных карточек холста.</p><p><b>План:</b> обслуживаемая численность — колонка J листа «Расчёт операций», операции — O, штат — D, руководители — G. Используется расчётный блок выбранного варианта. Привязка учитывает назначение модуля и организацию, а не только номер.</p><p><b>Факт занятости:</b> агрегированные итоги файла заполненности на 30.11.2026. Если однозначной строки нет, доступный факт берётся из таблицы именно этого модуля в исходном холсте. Для таких значений порядок расчёта показывает, что это сохранённый снимок без формулы.</p><p><b>Фактическая численность:</b> колонка C листа «Приёмы и штат» для однозначно закреплённых организаций. Подтверждённого фактического количества операций в источниках нет: оно не подменяется планом.</p><p>Для структуры «23 модуля» и варианта «1/1» в Excel нет отдельных расчётных блоков. Там используется соответствующая строка базового первого варианта; это отмечено в источнике показателя. Собственный план штата из таблицы варианта «1/1» имеет приоритет над базовым.</p><p>Все исходные формулы и ручные правки сохранены. Изменения числовых исходных ячеек пересчитывают связанные результаты и своды. Матрицы рисков доступны отдельно как исходные справочные материалы.</p>`);
$('risks').onclick=()=>{const html=Object.entries(MODEL.risks).map(([name,sheets])=>`<details><summary>${esc(name)}</summary>${Object.entries(sheets).map(([name,cells])=>{const rows=[...new Set(Object.keys(cells).map(a=>+a.match(/\d+/)[0]))].sort((a,b)=>a-b);return '<h3>'+esc(name)+'</h3>'+rows.map(r=>'<p>'+Object.entries(cells).filter(([a,c])=>+a.match(/\d+/)[0]===r&&typeof c.value==='string').map(([a,c])=>esc(c.value)).join(' · ')+'</p>').join('');}).join('')}</details>`).join('');modal('Риски и последствия — материалы из Excel',html);};

