let connectedWorkload=null;
function loadDirectionForModule(m){const k=moduleKind(m)||'';return /^kdp|^ssp/.test(k)?'kdp':/^vu/.test(k)?'vu':k==='archive9'?'archive':/^pay/.test(k)?'pay':/^ig|^support/.test(k)?'ig':k==='admin'?'admin':k==='operations2'?'operations':null;}
function connectedDirections(){
 if(!connectedWorkload)return null;
 const rows=connectedWorkload.summary.directions;
 if(raciScope==='all')return rows;
 if(raciScope.startsWith('load:'))return rows.filter(r=>r.id===raciScope.slice(5));
 const m=MODEL.variants[variant].children.flatMap(leaves).find(m=>m.id===raciScope),id=m&&loadDirectionForModule(m);if(!id)return null;
 const siblings=MODEL.variants[variant].children.flatMap(leaves).filter(m=>loadDirectionForModule(m)===id);
 return siblings.length===1?rows.filter(r=>r.id===id):null;
}
function loadTotal(rows,field){return rows?.length&&rows.every(r=>num(r[field]))?rows.reduce((n,r)=>n+r[field],0):null;}
function renderLoadSummary(){
 if(!connectedWorkload)return;
 const scopeRows=connectedDirections(),rows=scopeRows||connectedWorkload.summary.directions;
 const fte=loadTotal(rows,'fte'),peak=loadTotal(rows,'peak'),leaders=loadTotal(rows,'leaders'),hours=loadTotal(rows,'hours');
 const article=document.createElement('section');article.className='connected-load-summary';article.innerHTML=`<div class="connected-load-heading"><h3>Плановая потребность по новому калькулятору нагрузки</h3><a href="/calculator-plan/#calculator">Изменить расчёт</a></div>${!scopeRows&&raciScope!=='all'?'<p>Потребность рассчитана по направлениям. FTE направления не распределяется автоматически между его отдельными модулями.</p>':''}<div class="connected-load-kpis">${[['Требуемый FTE',fte],['Руководители',leaders],['Пик FTE',peak],['Трудозатраты, часов',hours]].map(([label,n])=>`<div><span>${label}</span><strong>${fmt(n)}</strong></div>`).join('')}</div><details><summary>По направлениям</summary><table class="compact-table"><thead><tr><th>Направление</th><th>Требуемый FTE</th><th>Руководители</th><th>Пик FTE</th><th>Операции за год</th><th>Часы за год</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${esc(r.name)}</td><td>${fmt(r.fte)}</td><td>${fmt(r.leaders)}</td><td>${fmt(r.peak)}</td><td>${fmt(r.operations)}</td><td>${fmt(r.hours)}</td></tr>`).join('')}</tbody></table></details></div>`;
 const target=$('raci-content');if(raciTab==='metrics')target.insertBefore(article,target.querySelector('.raci-metrics-grid'));
}
const originalMetricResult=metricResult;
metricResult=function(row){
 const rows=connectedDirections();if(connectedWorkload&&rows&&mode==='plan'){
  const operations=loadTotal(rows,'operations'),fte=loadTotal(rows,'fte'),hours=loadTotal(rows,'hours'),leaders=loadTotal(rows,'leaders');
  if(row===3)return {value:num(operations)&&num(fte)&&fte>0?operations/fte:null,unit:'операций/FTE',label:'Плановая производительность',note:'План основных операций / требуемый FTE нового калькулятора.',formula:'План основных операций / неокруглённая потребность FTE по выбранным направлениям.'};
  if(row===4)return {value:num(hours)&&num(operations)&&operations>0?hours*60/operations:null,unit:'мин',label:'Нормативное время',note:'Средневзвешенное нормативное время операций.',formula:'Трудозатраты в часах × 60 / объём операций нового калькулятора.'};
  if(row===5)return {value:operations,unit:'операций',label:'План основных операций',note:'План выбранных направлений нового калькулятора.',formula:'Сумма годового объёма операций выбранных направлений.'};
  if(row===10)return {value:num(fte)&&num(leaders)&&fte+leaders>0?leaders/(fte+leaders)*100:null,unit:'%',label:'Плановая доля руководителей',note:'Ресурс руководителей / общий плановый ресурс.',formula:'Руководители / (требуемый FTE исполнителей + руководители) × 100%.'};
 }
 return originalMetricResult(row);
};
const originalMetricDisplayTitle=metricDisplayTitle;
metricDisplayTitle=function(row,title){if(connectedDirections()&&mode==='plan'&&row===10)return 'Плановая доля руководителей';return originalMetricDisplayTitle(row,title)};
const originalRenderRaci=renderRaci;renderRaci=function(){originalRenderRaci();renderLoadSummary()};
function installConnectedBook(){if(!connectedWorkload)return;MODEL.calculator=connectedWorkload.state.book;const patch=Object.fromEntries(Object.entries(connectedWorkload.state.overrides).map(([a,v])=>['Общий свод!'+a,v]));calculatorEngine.data=MODEL.calculator;calculatorEngine.overrides=patch;calculatorEngine.clear();metricNormCache.clear();}
const originalOrgRender=render;render=function(){if(connectedWorkload)installConnectedBook();originalOrgRender()};
function addWorkspaceNavigation(){
 const rail=document.createElement('div');rail.className='org-app-rail';rail.innerHTML='<details><summary>ОРП</summary><nav aria-label="Разделы рабочей области"><a href="/">Рабочая область</a><a href="/?section=planner">Планировщик</a><a href="/roadmaps/" data-workspace-link>Дорожные карты</a><a href="/calculator-plan/">Новый калькулятор нагрузки</a><a href="/org-structure/" aria-current="page">Оргструктура и RACI</a><a href="/orbit/" data-orbit-link>Орбита</a></nav></details>';document.body.append(rail);
 fetch('/workspace-api/apps',{credentials:'same-origin'}).then(r=>r.ok?r.json():null).then(apps=>{if(apps?.orbit)rail.querySelector('[data-orbit-link]').href=apps.orbit}).catch(()=>{});
}
async function refreshConnectedWorkload(){if(location.protocol==='file:')return;try{const data=await OrpWorkloadState.read(connectedWorkload?.revision);if(data.unchanged)return;connectedWorkload={...data,summary:OrpLoadModel.summarize(data.state)};installConnectedBook();if(!$('raci-view').hidden)renderRaci();}catch(error){if(error.status===403)location.assign('/');}}
if(location.protocol!=='file:'){addWorkspaceNavigation();refreshConnectedWorkload();setInterval(()=>{if(!document.hidden)refreshConnectedWorkload()},2000);window.addEventListener('focus',refreshConnectedWorkload);window.addEventListener('storage',e=>{if(e.key==='orp-workload-revision')refreshConnectedWorkload()});}

const originalConnectedDetail=metricDetail;metricDetail=function(row){const automatic=connectedDirections()&&mode==='plan'&&[3,4,5,10].includes(row),fields=metricFields[row];if(automatic)delete metricFields[row];try{return originalConnectedDetail(row)}finally{if(fields)metricFields[row]=fields}};
