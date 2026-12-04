const openInfoModules=new Set(), infoLayouts=new Map();let infoStack=10;const infoObservers=[];
let camera={x:30,y:30},sceneVariant=-1,visibleNodes=[],freeEdges=[],freeGeometry=new Map(),fitPending=true,supervisorLinks=[];
const BOARD_UNIT=.12;
function boardRect(bounds){const root=MODEL.variants[variant].bounds;return {x:(bounds.x-root.x)*BOARD_UNIT+60,y:(bounds.y-root.y)*BOARD_UNIT+60,w:bounds.width*BOARD_UNIT,h:bounds.height*BOARD_UNIT};}
function allFrames(f){return [f,...f.children.flatMap(allFrames)];}
function sourceFill(c){if(c.legend==='nohire')return '#eef0f3';if(c.legend==='matrix')return '#e58d7b';if(c.legend==='report')return '#bddcf5';const colors={pink4:'#fff0f4',yellow3:'#fff4c9',violet4:'#f1e7ff',green4:'#e8f4e3',blue4:'#dfedfc',white4:'#fff',mint4:'#e1f4ef',orange4:'#ffe8d4'};return colors[c.fill]||'#fff';}
function shortRole(text){return text.trim().match(/^(МС|СС|ВС|ГС|С)(?=\s|[.(]|$)/u)?.[1]||text;}
function canvasNode(card,toggle,moduleId,offsetY=0){const r=boardRect(card.bounds);r.y+=offsetY;const font=Math.max(10,(card.fontSize||24)*r.w/320);freeGeometry.set(card.id,r);visibleNodes.push(card);return `<article class="free-node" data-free-node="${card.id}" data-role-node="${card.id}" tabindex="0" role="button" ${moduleId?`data-open-module="${moduleId}"`:""} style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;background:${sourceFill(card)};font-size:${font}px" title="${esc(card.text)}"><div class="free-node-markers">${markers(card)}</div>${toggle?`<button class="free-toggle" data-toggle="${toggle}" aria-expanded="${opened.has(toggle)}">${opened.has(toggle)?'−':'+'}</button>`:''}<div class="node-text">${roleNodeMarkup(card)}</div></article>`;}
function floatingMetrics(m){const b=m.tables[0]?.bounds||m.bounds,r=boardRect(b),width=Math.max(250,Math.min(450,r.w));return `<section class="floating-metrics" data-module="${m.id}" style="left:${r.x}px;top:${r.y}px;width:${width}px"><h3 class="info-handle"><span>${esc(m.name)}</span><button type="button" class="info-close" aria-label="Закрыть карточку">Закрыть</button></h3><div class="info-content">${table(metrics(m))}<details><summary>Параметры расчёта</summary>${sourceOptions(m)}<p class="muted">${rowFor(m)?'Строка '+rowFor(m)+' расчётной книги'+((variant===0||variant===5)?' · базовый расчёт I варианта; отдельного блока этого варианта в Excel нет.':''):'Доступные показатели взяты из таблицы модуля в холсте или файла заполненности; для расчётной строки нужна явная привязка.'}</p>${m.tables.length?'<button class="flat" data-holst="'+m.id+'">Таблица из холста</button>':''}</details></div></section>`;}
function redrawFreeEdges(){
 let paths='';
 const hierarchyKeys=new Set(supervisorLinks.map(e=>e.from+'|'+e.to));
 for(const e of freeEdges){
  if(hierarchyKeys.has(e.from+'|'+e.to))continue;
  const a=freeGeometry.get(e.from),b=freeGeometry.get(e.to);if(!a||!b)continue;
  const x1=a.x+a.w/2,y1=a.y+a.h,x2=b.x+b.w/2,y2=b.y,mid=(y1+y2)/2;
  paths+=`<path d="M ${x1} ${y1} V ${mid} H ${x2} V ${y2}" marker-end="url(#arrowhead)"></path>`;
 }
 const boss=freeGeometry.get(supervisorLinks[0]?.from),targets=supervisorLinks.map(e=>freeGeometry.get(e.to)).filter(Boolean);
 if(boss&&targets.length){
  const x=boss.x+boss.w/2,bottom=boss.y+boss.h,first=Math.min(...targets.map(r=>r.y)),bus=Math.round((bottom+first)/2);
  const xs=targets.map(r=>r.x+r.w/2),left=Math.min(x,...xs),right=Math.max(x,...xs);
  paths+=`<path class="hierarchy-trunk" d="M ${x} ${bottom} V ${bus}"></path><path class="hierarchy-bus" d="M ${left} ${bus} H ${right}"></path>`;
  targets.forEach((r,i)=>{paths+=`<path class="hierarchy-branch" data-target="${supervisorLinks[i].to}" d="M ${r.x+r.w/2} ${bus} V ${r.y}" marker-end="url(#arrowhead)"></path>`;});
 }
 $('free-links').innerHTML=`<defs><marker id="arrowhead" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7" fill="#8fa6c7"/></marker></defs>`+paths;
}
function placeModuleLabels(){
 if(!$('canvas').getClientRects().length)return;
 const obstacles=[...freeGeometry.values()].map(r=>({x:r.x-6,y:r.y-6,w:r.w+12,h:r.h+12}));
 const hit=(a,b)=>a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y;
 for(const label of document.querySelectorAll('.source-frame>span,.source-frame>.module-label')){
  const frame=label.parentElement,fx=frame.offsetLeft,fy=frame.offsetTop,w=label.offsetWidth,h=label.offsetHeight;
  const fits=p=>!obstacles.some(o=>hit({x:fx+p.x-4,y:fy+p.y-4,w:w+8,h:h+8},o));
  const candidates=[{x:10,y:8}];
  for(let y=8;y<Math.min(frame.offsetHeight-h,320);y+=16)for(let x=10;x<=Math.max(10,frame.offsetWidth-w-10);x+=20)candidates.push({x,y});
  for(let y=-h-12;y>-h-260;y-=24)for(let x=10;x<=Math.max(10,frame.offsetWidth-w-10);x+=20)candidates.push({x,y});
  let choice=candidates.find(fits);
  for(let distance=40;!choice&&distance<=1800;distance+=40){for(let dx=-distance;dx<=distance;dx+=40){for(const dy of [-distance,distance]){const p={x:10+dx,y:8+dy};if(fx+p.x>=0&&fy+p.y>=0&&fits(p)){choice=p;break;}}if(choice)break;}for(let dy=-distance;!choice&&dy<=distance;dy+=40){for(const dx of [-distance,distance]){const p={x:10+dx,y:8+dy};if(fx+p.x>=0&&fy+p.y>=0&&fits(p)){choice=p;break;}}}}
  choice=choice||{x:10,y:8};
  label.style.left=choice.x+'px';label.style.top=choice.y+'px';
  obstacles.push({x:fx+choice.x-4,y:fy+choice.y-4,w:w+8,h:h+8});
 }
}
function applyCamera(){$('canvas').style.setProperty('--view-scale',zoom);$('canvas').style.zoom='1';$('canvas').style.transform=`translate(${camera.x}px,${camera.y}px) scale(${zoom})`;$('zoom-value').textContent=Math.round(zoom*100)+'%';}
function fitBoard(){const viewport=document.querySelector('.viewport');if(!viewport.clientWidth||!viewport.clientHeight)return;const rects=[...freeGeometry.values()];if(!rects.length)return;const minX=Math.min(...rects.map(r=>r.x)),minY=Math.min(...rects.map(r=>r.y)),maxX=Math.max(...rects.map(r=>r.x+r.w)),maxY=Math.max(...rects.map(r=>r.y+r.h));zoom=Math.min(1.3,Math.max(.05,Math.min((viewport.clientWidth-100)/(maxX-minX||1),(viewport.clientHeight-80)/(maxY-minY||1))));camera.x=(viewport.clientWidth-(maxX-minX)*zoom)/2-minX*zoom;camera.y=40-minY*zoom;applyCamera();}
function render(){const v=MODEL.variants[variant];if(sceneVariant!==variant){openInfoModules.clear();fitPending=true;sceneVariant=variant;}measures=[];visibleNodes=[];freeEdges=[];supervisorLinks=[];freeGeometry=new Map();$('variant').innerHTML=MODEL.variants.map((v,i)=>`<option value="${i}" ${variant===i?'selected':''}>${esc(v.name)}</option>`).join('');$('mode').value=mode;$('variant-title').textContent=v.name;$('period-note').textContent='';
 const bosses=v.cards.filter(c=>/3 уровня|начальник отдела/i.test(c.text));const boss=bosses[0]||v.cards[0];let nodes=boss?canvasNode(boss):'',frames='',metricsHtml='';
 for(const g of v.children){const manager=g.cards.find(c=>/РП|руководител/i.test(c.text))||g.cards[0]||{id:'manager-'+g.id,text:'Руководитель направления\n'+g.name,bounds:{...g.bounds,width:3500,height:1800}};nodes+=canvasNode(manager,g.id);if(boss)supervisorLinks.push({from:boss.id,to:manager.id});if(!opened.has(g.id))continue;
  const mr=freeGeometry.get(manager.id),subFrames=allFrames(g).filter(f=>f.id!==g.id);
  const firstModuleY=Math.min(...subFrames.map(f=>boardRect(f.bounds).y));
  const childOffset=Number.isFinite(firstModuleY)?Math.max(0,mr.y+mr.h+100-firstModuleY):0;
  for(const f of allFrames(g)){const r=boardRect(f.bounds);if(f.id===g.id)r.h+=childOffset;else r.y+=childOffset;frames+=`<div class="source-frame" data-frame-id="${f.id}" ${f.children.length?"":`data-open-module="${f.id}"`} style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px">${f.children.length?`<span>${esc(f.name)}</span>`:`<button class="module-label" data-open-module="${f.id}">${esc(f.name)}</button>`}</div>`;for(const c of f.cards)if(c.id!==manager.id)nodes+=canvasNode(c,null,f.children.length?null:f.id,childOffset);}

 }
 const ids=new Set(visibleNodes.map(n=>n.id));for(const e of MODEL.edges)if(ids.has(e.from)&&ids.has(e.to)&&e.from!==e.to)freeEdges.push(e);
 // Replace structural fallback connectors when the source has the corresponding arrow.
 freeEdges=freeEdges.filter(e=>!e.fallback||!freeEdges.some(x=>!x.fallback&&x.from===e.from&&x.to===e.to));
 const root=boardRect(v.bounds),width=Math.max(root.w+200,...[...freeGeometry.values()].map(r=>r.x+r.w+200)),height=Math.max(root.h+200,...[...freeGeometry.values()].map(r=>r.y+r.h+200));
 const sumY=height+100;metricsHtml+=`<section class="floating-summary" style="left:60px;top:${sumY}px;width:${Math.max(1200,root.w)}px"><h2>Свод по руководителям направлений</h2><p>Суммы известных показателей; * — неполные данные.</p><div class="summary-grid">${v.children.map(g=>`<article><h3>${esc(g.name)}</h3>${table(groupSummary(g))}</article>`).join('')}</div></section>`;
 $('canvas').innerHTML=frames+`<svg id="free-links" width="${width}" height="${height}" aria-hidden="true"></svg>`+nodes+metricsHtml;$('canvas').style.width=width+'px';$('canvas').style.height=(sumY+800)+'px';fitRoleCardText();placeModuleLabels();redrawFreeEdges();renderInfoPanel();applyCamera();if(fitPending&&$('canvas').getClientRects().length){fitPending=false;requestAnimationFrame(fitBoard);}}
function setZoom(next,x,y){const viewport=document.querySelector('.viewport'),rect=viewport.getBoundingClientRect(),px=x==null?viewport.clientWidth/2:x-rect.left,py=y==null?viewport.clientHeight/2:y-rect.top,old=zoom;zoom=Math.max(.04,Math.min(5,next));camera.x=px-(px-camera.x)*zoom/old;camera.y=py-(py-camera.y)*zoom/old;applyCamera();}
const viewport=document.querySelector('.viewport');let pan=null;
viewport.addEventListener('pointerdown',e=>{if(e.button!==0||e.target.closest('button,input,select,summary,a,details,[data-open-module],[data-role-node],.floating-metrics,.floating-summary'))return;pan={x:e.clientX,y:e.clientY,cx:camera.x,cy:camera.y};viewport.setPointerCapture(e.pointerId);viewport.classList.add('panning');e.preventDefault();});
viewport.addEventListener('pointermove',e=>{if(!pan)return;camera.x=pan.cx+e.clientX-pan.x;camera.y=pan.cy+e.clientY-pan.y;applyCamera()});
function stopPan(e){pan=null;viewport.classList.remove('panning');if(viewport.hasPointerCapture(e.pointerId))viewport.releasePointerCapture(e.pointerId)}viewport.addEventListener('pointerup',stopPan);viewport.addEventListener('pointercancel',stopPan);
$('fit-canvas').onclick=fitBoard;$('jump-summary').onclick=()=>{zoom=.7;camera.x=30;camera.y=40-(parseFloat(document.querySelector('.floating-summary').style.top)||0)*zoom;applyCamera()};
$('expand').onclick=()=>{MODEL.variants[variant].children.forEach(g=>opened.add(g.id));render();fitBoard()};$('collapse').onclick=()=>{opened.clear();render();fitBoard()};
$('zoom-in').onclick=()=>setZoom(zoom*1.2);$('zoom-out').onclick=()=>setZoom(zoom/1.2);
function infoKey(id){return variant+'|'+id;}
function clampInfo(layout){
 layout.x=Math.max(0,Math.min(layout.x,Math.max(0,viewport.clientWidth-80)));
 layout.y=Math.max(0,Math.min(layout.y,Math.max(0,viewport.clientHeight-42)));
}
function openModuleInfo(id){
 const key=infoKey(id);
 if(!infoLayouts.has(key)){
  const frame=[...document.querySelectorAll('.source-frame[data-open-module]')].find(n=>n.dataset.openModule===id);
  const rect=frame?.getBoundingClientRect(),vp=viewport.getBoundingClientRect();
  const w=Math.min(380,viewport.clientWidth-24),h=420;
  const pref={x:rect?rect.right-vp.left+14:30,y:rect?rect.top-vp.top:20};
  const limitX=Math.max(12,viewport.clientWidth-w-12),limitY=Math.max(12,viewport.clientHeight-h-12);
  pref.x=Math.max(12,Math.min(pref.x,limitX));pref.y=Math.max(12,Math.min(pref.y,limitY));
  const candidates=[pref];
  for(let y=16;y<=limitY;y+=50)for(let x=16;x<=limitX;x+=80)candidates.push({x,y});
  const existing=[...openInfoModules].map(n=>infoLayouts.get(infoKey(n))).filter(Boolean);
  const labels=[...document.querySelectorAll('.module-label,.source-frame>span')].map(n=>{const r=n.getBoundingClientRect();return {x:r.left-vp.left-32,y:r.top-vp.top-32,w:r.width+64,h:r.height+64};});
  const area=(a,b)=>Math.max(0,Math.min(a.x+w,b.x+b.w)-Math.max(a.x,b.x))*Math.max(0,Math.min(a.y+h,b.y+b.h)-Math.max(a.y,b.y));
  const ownLabel=[...document.querySelectorAll('.module-label')].find(n=>n.dataset.openModule===id)?.getBoundingClientRect();
  const own=ownLabel?{x:ownLabel.left-vp.left-40,y:ownLabel.top-vp.top-40,w:ownLabel.width+80,h:ownLabel.height+80}:null;
  const safe=candidates.filter(r=>!own||area(r,own)===0);
  const pool=safe.length?safe:candidates;
  const clear=pool.filter(r=>labels.every(o=>area(r,o)===0)&&existing.every(o=>area(r,o)===0));
  const placements=clear.length?clear:pool.filter(r=>!existing.some(o=>Math.abs(r.x-o.x)<20&&Math.abs(r.y-o.y)<20));
  placements.sort((a,b)=>{
   const score=r=>existing.reduce((n,o)=>n+area(r,o)*10,0)+labels.reduce((n,o)=>n+area(r,o)*100000,0)+(r.x-pref.x)**2+(r.y-pref.y)**2;
   return score(a)-score(b);
  });
  infoLayouts.set(key,{...(placements[0]||candidates[0]),w,h,z:++infoStack});
 }
 infoLayouts.get(key).z=++infoStack;
 openInfoModules.add(id);render();
}
function renderInfoPanel(){
 infoObservers.splice(0).forEach(o=>o.disconnect());
 let host=document.querySelector('.info-layer');
 if(!host){host=document.createElement('div');host.className='info-layer';viewport.append(host);}
 host.innerHTML='';
 for(const id of openInfoModules){
  const m=findModule(id);if(!m)continue;
  const layout=infoLayouts.get(infoKey(id));if(!layout)continue;
  host.insertAdjacentHTML('beforeend',floatingMetrics(m));
  const panel=host.lastElementChild;
  panel.style.left=layout.x+'px';panel.style.top=layout.y+'px';
  panel.style.width=layout.w+'px';panel.style.height=layout.h+'px';panel.style.zIndex=layout.z;
  panel.querySelector('.info-close').onclick=()=>{openInfoModules.delete(id);renderInfoPanel()};
  panel.addEventListener('pointerdown',()=>{layout.z=++infoStack;panel.style.zIndex=layout.z});
  panel.querySelector('.info-handle').addEventListener('pointerdown',e=>{
   if(e.button!==0||e.target.closest('button'))return;
   e.preventDefault();const handle=e.currentTarget,x=e.clientX,y=e.clientY,left=layout.x,top=layout.y;
   handle.setPointerCapture(e.pointerId);
   const move=ev=>{layout.x=left+ev.clientX-x;layout.y=top+ev.clientY-y;clampInfo(layout);panel.style.left=layout.x+'px';panel.style.top=layout.y+'px';};
   const stop=ev=>{handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',stop);handle.removeEventListener('pointercancel',stop);if(handle.hasPointerCapture(ev.pointerId))handle.releasePointerCapture(ev.pointerId);};
   handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',stop);handle.addEventListener('pointercancel',stop);
  });
  const observer=new ResizeObserver(()=>{layout.w=panel.offsetWidth;layout.h=panel.offsetHeight});
  observer.observe(panel);infoObservers.push(observer);
 }
}
document.addEventListener('click',e=>{
 const trigger=e.target.closest('[data-open-module]');if(!trigger||e.target.closest('.free-toggle,[data-role-node]'))return;
 openModuleInfo(trigger.dataset.openModule);
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!$('modal').open){
  const top=[...openInfoModules].sort((a,b)=>infoLayouts.get(infoKey(b)).z-infoLayouts.get(infoKey(a)).z)[0];
  if(top){openInfoModules.delete(top);renderInfoPanel();}
 }
 if((e.key==='Enter'||e.key===' ')&&e.target.matches('.free-node[data-open-module]:not([data-role-node])')){e.preventDefault();openModuleInfo(e.target.dataset.openModule);}
});
window.addEventListener('resize',()=>{for(const id of openInfoModules)clampInfo(infoLayouts.get(infoKey(id)));renderInfoPanel();});
render();
