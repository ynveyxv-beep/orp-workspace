let roleBindings={};try{roleBindings=JSON.parse(localStorage.getItem('orp-role-raci-links-v1')||'{}')}catch{}
function cardsInVariant(){const all=[];function visit(f){all.push(...f.cards);f.children.forEach(visit)}visit(MODEL.variants[variant]);for(const g of MODEL.variants[variant].children)if(!g.cards.length)all.push({id:'manager-'+g.id,text:'Руководитель направления\n'+g.name,bounds:{...g.bounds,width:3500,height:1800}});return all;}
function roleRecord(card){
 const full=String(card.text||'').trim(),grade=full.match(/^(МС|СС|ВС|ГС|С)(?=\s|[.(]|$)/u)?.[1];
 let rest=grade?full.slice(grade.length).trim():full,role=rest,description='';
 const boundary=rest.search(/\s+(?:Управление,|Управляет|Координирует|Контролирует|Организует|Воинский уч[её]т,)/u);
 if(boundary>=0){role=rest.slice(0,boundary).trim();description=rest.slice(boundary).trim()}
 else if(rest.includes('\n')){const parts=rest.split('\n').map(s=>s.trim()).filter(Boolean);role=parts[0]||'';description=parts.slice(1).join('\n')}
 const binding=roleBindings[card.id],matrix=binding&&RACI_DATA.matrices.find(m=>m.id===binding.matrix),raciRole=matrix?.roles.find(r=>r.column===binding.column);
 const pdf=PDF_ROLE_DATA.roles[card.id];const record={grade:pdf?.grade||grade,role:pdf?.role||role||grade||full,description:pdf?pdf.description:description,full:pdf?.full||full,matrix,raciRole,pdf,qualifier:pdf?.qualifier||''};if(!record.description){const cut=record.role.search(/\s+(?:Организация и контроль|Управление,|Управляет|Координирует|Контролирует|Отвечает|Выполнение)/u);if(cut>0){record.description=record.role.slice(cut).trim();record.role=record.role.slice(0,cut).trim();}}if(!record.grade){const connected=autoRoleConnections(card,record),tasks=connected.tasks.filter(t=>!/^ув$/i.test(t.codes.trim())),blocks=[...new Set(tasks.map(t=>t.block||t.task).filter(Boolean))].slice(0,3);if(blocks.length)record.description=[record.description,'Основные задачи: '+blocks.join('; ')+'.'].filter(Boolean).join('\n');}return record;
}
function roleNodeMarkup(card){const p=roleRecord(card);if(!p.grade)return `<span class="position-role">${esc(p.role)}</span>${p.description?`<span class="position-description">${esc(p.description)}</span>`:''}`;return `<span class="position-grade">${esc(p.grade)}${p.qualifier?' '+esc(p.qualifier):''}</span>${p.role!==p.grade?`<span class="position-role">${esc(p.role)}</span>`:''}${p.description?`<span class="position-description">${esc(p.description)}</span>`:''}`;}
function assignedCode(value){return !!value&&!/^[\s—-]+$/.test(value);}
function sourceRoleLinks(){
 const cards=cardsInVariant(),map=new Map(cards.map(c=>[c.id,c]));
 const links=MODEL.edges.filter(e=>map.has(e.from)&&map.has(e.to)&&e.from!==e.to).map(e=>({...e,origin:'arrow'}));
 const add=(from,to)=>{if(map.has(from)&&map.has(to)&&from!==to&&!links.some(e=>e.from===from&&e.to===to))links.push({from,to,origin:'frame'})};
 const v=MODEL.variants[variant],boss=v.cards.find(c=>/3 уровня|начальник отдела/i.test(c.text))||v.cards[0];
 for(const g of v.children){
  const manager=g.cards.find(c=>/РП|руководител/i.test(c.text))||g.cards[0]||{id:'manager-'+g.id};
  if(boss)add(boss.id,manager.id);
  for(const module of leaves(g)){
   const ids=new Set(module.cards.map(c=>c.id)),roots=module.cards.filter(c=>c.id!==manager.id&&!links.some(e=>e.to===c.id&&ids.has(e.from)));
   const first=Math.min(...roots.map(c=>c.bounds.y));
   for(const c of roots)if(c.bounds.y<=first+Math.max(1,c.bounds.height*.2))add(manager.id,c.id);
  }
 }
 return links;
}
function openRoleProfile(id){
 const card=cardsInVariant().find(c=>c.id===id);if(!card)return;
 const p=roleRecord(card),all=cardsInVariant(),map=new Map(all.map(c=>[c.id,c]));
 const links=sourceRoleLinks(),unique=items=>[...new Set(items)];
 const parents=unique(links.filter(e=>e.to===id).map(e=>e.from)),children=unique(links.filter(e=>e.from===id).map(e=>e.to));
 const list=ids=>ids.length?'<ul class="profile-people">'+ids.map(i=>`<li><button class="profile-person" data-role-profile="${i}">${esc(roleRecord(map.get(i)).grade||'Руководитель')} — ${esc(roleRecord(map.get(i)).role)}</button></li>`).join('')+'</ul>':'<p class="muted">Прямые связи в холсте не заданы.</p>';
 const module=MODEL.variants[variant].children.flatMap(leaves).find(m=>m.cards.some(c=>c.id===id));
 const connections=autoRoleConnections(card,p),tasks=connections.tasks;
 const results=new Map();
 for(const task of tasks){if(!task.result||/^ув$/i.test(task.codes.trim()))continue;const key=normalizedName(task.result);if(!results.has(key))results.set(key,{text:task.result,refs:[]});results.get(key).refs.push(task.matrix.title+', строка '+task.row);}
 modal('Должность и роль',`<div class="role-profile"><div class="profile-heading"><span class="profile-grade">${esc(p.grade||'Руководитель')}${p.qualifier?'<small>'+esc(p.qualifier)+'</small>':''}</span><div><h3>${esc(p.role)}</h3><p>${esc(module?.name||connections.context?.group?.name||MODEL.variants[variant].name)}</p></div></div><section class="profile-description"><h3>Описание и зона ответственности</h3><p>${esc(p.description||p.role)}</p></section><div class="profile-columns"><section><h3>Руководитель и связи вверх</h3>${list(parents)}</section><section><h3>Подчинённые и связи вниз</h3>${list(children)}</section></div><section class="profile-results"><h3>Ожидаемые результаты</h3>${results.size?`<ul class="role-result-list">${[...results.values()].map(result=>`<li><p>${esc(result.text)}</p></li>`).join('')}</ul>`:`<p class="muted">${connections.matches.length?'Для этой роли в реестре не выделены отдельные ожидаемые результаты.':connections.ambiguous?'В RACI есть несколько разных функций с этой должностью; однозначное соответствие описанию роли пока не найдено.':'В RACI пока нет соответствующего описания этой роли.'}</p>`}</section>${tasks.length?`<details class="role-processes"><summary>Задачи и участие роли (${tasks.length})</summary><div class="profile-tasks">${tasks.map(t=>`<article><b>${esc(t.codes)}</b><div><p>${esc(t.task)}</p>${t.metric?`<p><strong>Контроль:</strong> ${esc(t.metric)}</p>`:''}<small>${esc(t.matrix.title)}, строка ${t.row}</small></div></article>`).join('')}</div></details>`:''}${module?`<button class="primary" id="profile-module">Показатели модуля</button>`:''}</div>`);
 if(module)$('profile-module').onclick=()=>{$('modal').close();openModuleInfo(module.id)};
}

document.addEventListener('click',e=>{const btn=e.target.closest('[data-role-profile]');if(btn){openRoleProfile(btn.dataset.roleProfile);return}const node=e.target.closest('[data-role-node]');if(node&&!e.target.closest('.free-toggle'))openRoleProfile(node.dataset.roleNode)});
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('[data-role-node]')){e.preventDefault();openRoleProfile(e.target.dataset.roleNode)}});

const autoRoleCache=new Map();
function roleContext(id){
 const v=MODEL.variants[variant];let found=null;
 function visit(frame,group){if(frame.cards.some(c=>c.id===id))found={frame,group};for(const child of frame.children)visit(child,group||child)}visit(v,null);
 if(!found){const group=v.children.find(g=>'manager-'+g.id===id);if(group)found={frame:group,group}}
 return found;
}
function matrixForModule(module){const kind=moduleKind(module);if(kind==='digital1')return '4';if(kind==='method10')return '2';if(kind==='admin')return '3';if(kind==='operations2')return '5';if(/^pay/.test(kind||''))return '7';if(/^vu|^archive/.test(kind||''))return '0';if(/^ig|^support/.test(kind||''))return '8';if(/^kdp|^ssp/.test(kind||''))return '6';return null;}
function assignmentGrade(title){const text=String(title).trim();return text.match(/^(МС|СС|ВС|ГС|С)(?=\s|[.(—-]|$)/u)?.[1]||(/начальник отдела/i.test(text)?'chief':/^РП|руководитель направления/i.test(text)?'RP':null)}
const roleFeaturePatterns=[/кэдо/,/аналитик/,/требован/,/разработ/,/поддерж/,/дмс/,/договор/,/рсо/,/обучен/,/аттест/,/отчет/,/бюджет/,/мчд/,/эцп/,/воин|(^|\s)ву(\s|$)/,/повест/,/вручен/,/сверк/,/прием/,/продлен/,/миграц/,/кадров|кдп/,/ссп/,/отпуск/,/прогульщ/,/табел/,/лна/,/законодат/,/методолог/,/студент|стажер/,/онбординг/,/маршрут/,/кандидат/,/данн/,/учет/,/support/,/тмц/,/корреспонден/,/архив/,/развити/,/регламент/,/автоматиз/];
function autoRoleConnections(card,p){
 const context=roleContext(card.id),key=variant+'|'+card.id;if(autoRoleCache.has(key))return autoRoleCache.get(key);
 const type=p.grade||(/начальник отдела|проекта 3 уровня/i.test(p.full)?'chief':/проекта 1 уровня|РП\s*1|руководител[ья]? направления/i.test(p.full)?'RP':null);
 let matrixIds=context?.frame.children.length?leaves(context.frame).map(matrixForModule):context?[matrixForModule(context.frame)]:[];
 if(type==='chief')matrixIds=RACI_DATA.matrices.map(m=>m.id);matrixIds=[...new Set(matrixIds.filter(Boolean))];
 const matches=[];let ambiguous=false;
 for(const id of matrixIds){
  const matrix=RACI_DATA.matrices.find(m=>m.id===id);let candidates=matrix.roles.filter(r=>assignmentGrade(r.title)===type);if(!candidates.length)continue;
  if(type==='МС'){
   const student=/студент|стажер/i.test(normalizedName(p.qualifier+' '+p.full.split('\n').slice(0,2).join(' ')));
   const separated=candidates.filter(r=>/студент|стажер/i.test(normalizedName(r.title))===student);if(separated.length)candidates=separated;
  }
  let selected=[];
  if(candidates.length===1)selected=candidates;
  else {
   const normalize=s=>normalizedName(s).replace(/[^а-яa-z0-9]/g,'');
   const exact=candidates.filter(r=>normalize(r.title)===normalize(p.grade+' '+p.role));
   if(exact.length)selected=exact;
   else if(new Set(candidates.map(r=>normalize(r.title))).size===1)selected=candidates;
   else{
    const title=normalizedName(p.role),full=normalizedName(p.full),features=roleFeaturePatterns.map((test,i)=>({i,weight:test.test(title)?3:test.test(full)?1:0})).filter(f=>f.weight);
    const ranked=candidates.map(r=>({r,score:features.reduce((n,f)=>n+(roleFeaturePatterns[f.i].test(normalizedName(r.title))?f.weight:0),0)})).sort((a,b)=>b.score-a.score);
    if(ranked[0].score>=3&&ranked[0].score-(ranked[1]?.score||0)>=2)selected=[ranked[0].r];else {const generic=candidates.filter(r=>normalizedName(r.title).replace(/[^а-я]/g,'')===type.toLowerCase());if(generic.length)selected=generic;else ambiguous=true;}
   }
  }
  if(selected.length)matches.push({matrix,columns:selected});
 }
 const kind=context?.frame.children.length?null:context&&moduleKind(context.frame);
 const tasks=[];
 for(const match of matches)for(const task of match.matrix.tasks){
  if(match.matrix.id==='0'&&kind){const direction=normalizedName(task.direction);if(/^vu/.test(kind)&&direction!=='ву')continue;if(kind==='archive9'&&direction==='ву')continue;}
  const assigned=match.columns.filter(c=>assignedCode(task.assignments[c.column]));if(!assigned.length)continue;
  tasks.push({...task,matrix:match.matrix,columns:assigned.map(c=>c.column),codes:[...new Set(assigned.map(c=>task.assignments[c.column]))].join('; ')});
 }
 const result={matches,tasks,ambiguous,context};autoRoleCache.set(key,result);return result;
}
const roleFontSizes=new Map();
function fitRoleCardText(){
 if(!$('canvas').getClientRects().length)return;
 for(const node of document.querySelectorAll('.free-node[data-role-node]')){
  const text=node.querySelector('.node-text');if(!text)continue;
  const upper=Number(node.dataset.roleBaseFont||parseFloat(node.style.fontSize)||10);node.dataset.roleBaseFont=upper;
  const key=node.dataset.roleNode+'|'+node.style.width+'|'+node.style.height+'|'+upper;
  if(roleFontSizes.has(key)){node.style.fontSize=roleFontSizes.get(key)+'px';continue;}
  let low=1.5,high=upper;
  const fits=size=>{node.style.fontSize=size+'px';const css=getComputedStyle(node),height=node.clientHeight-parseFloat(css.paddingTop)-parseFloat(css.paddingBottom),width=node.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight);return text.scrollHeight<=height+.8&&text.scrollWidth<=text.clientWidth+1;};
  if(!fits(upper)){for(let i=0;i<10;i++){const middle=(low+high)/2;if(fits(middle))low=middle;else high=middle}node.style.fontSize=low+'px';}
  roleFontSizes.set(key,parseFloat(node.style.fontSize));
 }
}
