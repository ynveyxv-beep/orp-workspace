// Shared, permission-aware navigation. Load only in the top-level ORP application.
(function(){
 'use strict';
 if(location.protocol==='file:'||window.top!==window.self||globalThis.OrpNavigation)return;
 const routes=[['home','Главная','/'],['planner','Планировщик','/?section=planner'],['messenger','Мессенджер','/messenger/'],['orgStructure','Оргструктура','/org-structure/'],['calculatorPlan','Калькулятор 2.0','/calculator-plan/'],['calculator','Калькулятор 1.0','/calculator/'],['orbit','Орбита','/orbit/'],['transcription','Автопротоколирование','/transcription/'],['presentations','Презентации','/presentations/'],['roadmaps','Дорожные карты','/roadmaps/'],['ocr','OCR','/ocr/'],['profile','Личный кабинет','/profile/'],['admin','Администрирование','/admin/']];
 const element=(tag,text='',cls='')=>Object.assign(document.createElement(tag),{textContent:text,className:cls});
 const secondaryKeys=new Set(['roadmaps','ocr','profile','admin']);
 let state=null,root,panel,handle,pinList,links,secondary,monthLabel,days,closeTimer,clickOpen=false,suppressFocus=false,activeOverride=null,cssReady=false,keyboardFocus=false,revision=0;
 const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Moscow',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
 const today=Object.fromEntries(parts.filter(p=>p.type!=='literal').map(p=>[p.type,Number(p.value)])),month=new Date(today.year,today.month-1,1);
 function readPins(){try{const value=JSON.parse(localStorage.getItem('orp-workspace:pins:'+state.me));return Array.isArray(value)?value:[]}catch{return []}}
 function allowed(key){return !!state&&(key==='home'||key==='profile'||key==='messenger'||(key==='admin'?!!state.access.admin:state.sections.includes(key)))}
 function address(key,fallback){const value=state.apps?.[key]||fallback;try{const url=new URL(value,location.origin);return ['http:','https:'].includes(url.protocol)?url.href:new URL(fallback,location.origin).href}catch{return new URL(fallback,location.origin).href}}
 function currentSection(){if(activeOverride)return activeOverride;if(location.pathname==='/')return new URLSearchParams(location.search).get('section')==='planner'?'planner':'home';return routes.find(([key,,path])=>key!=='home'&&key!=='planner'&&location.pathname.startsWith(new URL(address(key,path)).pathname))?.[0]}
 function open(){if(!state||!root)return;clearTimeout(closeTimer);root.setAttribute('data-open','');panel.inert=false;handle.setAttribute('aria-expanded','true')}
 function close(returnFocus=false){if(!root)return;clearTimeout(closeTimer);clickOpen=false;root.removeAttribute('data-open');panel.inert=true;handle.setAttribute('aria-expanded','false');if(returnFocus){suppressFocus=true;handle.focus({preventScroll:true});suppressFocus=false}}
 function button(text,cls,action){const b=element('button',text,cls);b.type='button';b.onclick=action;return b}
 function mount(){
  if(root)return;
  if(!document.getElementById('orp-navigation-css')){const sheet=element('link');sheet.id='orp-navigation-css';sheet.rel='stylesheet';sheet.href='/workspace-api/navigation.css';sheet.onload=()=>{cssReady=true;if(state)root.hidden=false};document.head.append(sheet)}
  root=element('div');root.id='orp-navigation';root.hidden=true;
  handle=button('Меню','orp-nav-handle',()=>{if(clickOpen)close();else{clickOpen=true;open()}});handle.setAttribute('aria-label','Меню рабочей области');handle.setAttribute('aria-controls','orp-navigation-panel');handle.setAttribute('aria-expanded','false');
  panel=element('section','','orp-nav-panel');panel.id='orp-navigation-panel';panel.setAttribute('aria-label','Меню рабочей области');panel.inert=true;
  const heading=element('div','','orp-nav-heading');heading.append(element('span','Рабочая область ОРП'),button('Скрыть','orp-nav-close',()=>close(true)));
  links=element('nav','','orp-nav-links');links.id='orp-navigation-links';links.setAttribute('aria-label','Разделы рабочей области');
  const pins=element('section','','orp-nav-section');pins.append(element('h2','Закреплённые задачи'));pinList=element('ul','','orp-nav-pins');pins.append(pinList,button('Изменить','orp-nav-soft',choosePins));
  const calendar=element('section','','orp-nav-section orp-nav-calendar-section');calendar.append(element('h2','Календарь'));const box=element('div','','orp-nav-calendar-box'),monthRow=element('div','','orp-nav-month');
  const prev=button('‹','',()=>{month.setMonth(month.getMonth()-1);renderCalendar()});prev.setAttribute('aria-label','Предыдущий месяц');const next=button('›','',()=>{month.setMonth(month.getMonth()+1);renderCalendar()});next.setAttribute('aria-label','Следующий месяц');monthLabel=element('span');monthRow.append(prev,monthLabel,next);
  const table=element('table','','orp-nav-calendar');table.setAttribute('aria-label','Календарь');const head=element('thead'),row=element('tr');for(const day of ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'])row.append(element('th',day));head.append(row);days=element('tbody');table.append(head,days);box.append(monthRow,table);calendar.append(box);
  secondary=element('div','','orp-nav-secondary');panel.append(heading,links,pins,calendar,secondary);root.append(panel,handle);document.body.append(root);
  root.addEventListener('mouseenter',()=>{if(matchMedia('(hover:hover)').matches)open()});
  root.addEventListener('mouseleave',()=>{if(!clickOpen)closeTimer=setTimeout(()=>{if(!root.matches(':hover')&&(!keyboardFocus||!root.contains(document.activeElement)))close()},160)});
  root.addEventListener('focusin',()=>{if(!suppressFocus)open()});
  root.addEventListener('focusout',()=>{setTimeout(()=>{if(!clickOpen&&!root.matches(':hover')&&!root.contains(document.activeElement))close()},0)});
  document.addEventListener('pointerdown',event=>{keyboardFocus=false;if(root.hasAttribute('data-open')&&!root.contains(event.target)&&!document.getElementById('orp-pin-dialog')?.open)close()});
  document.addEventListener('keydown',event=>{if(event.key==='Tab')keyboardFocus=true;if(event.key==='Escape'&&root.hasAttribute('data-open')&&!document.querySelector('dialog[open]')){event.preventDefault();close(true)}});
  renderCalendar();
 }
 function renderCalendar(){
  monthLabel.textContent=new Intl.DateTimeFormat('ru',{month:'long',year:'numeric'}).format(month);days.replaceChildren();const start=(month.getDay()+6)%7,last=new Date(month.getFullYear(),month.getMonth()+1,0).getDate();
  for(let i=0;i<start+last;i+=7){const row=element('tr');for(let j=0;j<7;j++){const day=i+j-start+1,cell=element('td',day>0&&day<=last?String(day):'');if(day===today.day&&month.getMonth()===today.month-1&&month.getFullYear()===today.year)cell.dataset.today='';row.append(cell)}days.append(row)}
 }
 function renderPins(){
  pinList.replaceChildren();const pins=readPins().map(String),visible=(state.tasks||[]).filter(t=>pins.includes(String(t.id)));
  for(const task of visible){const li=element('li'),a=element('a',task.title);a.href='/?section=planner';li.append(a);pinList.append(li)}
  if(!visible.length)pinList.append(element('li',allowed('planner')?'Выберите задачи в планировщике':'Нет закреплённых задач'));
 }
 function choosePins(){
  if(!state)return;document.getElementById('orp-pin-dialog')?.remove();const dialog=element('dialog');dialog.id='orp-pin-dialog';const form=element('form'),note=element('p','Можно закрепить до четырёх задач.'),error=element('p','','orp-nav-error');error.setAttribute('role','alert');
  form.append(element('h2','Закреплённые задачи'),note);const selected=readPins().map(String),choices=[];
  for(const task of state.tasks||[]){const label=element('label','','orp-pin-choice'),input=element('input');input.type='checkbox';input.checked=selected.includes(String(task.id));label.append(input,element('span',task.title));form.append(label);choices.push({input,id:String(task.id)})}
  if(!choices.length)form.append(element('p','Задачи можно создать в планировщике.'));
  const actions=element('div','','orp-pin-actions'),save=element('button','Сохранить');save.type='submit';actions.append(button('Отмена','',()=>dialog.close()),save);form.append(error,actions);dialog.append(form);document.body.append(dialog);
  form.onsubmit=event=>{event.preventDefault();const pins=choices.filter(c=>c.input.checked).map(c=>c.id);if(pins.length>4){error.textContent='Выберите не больше четырёх задач.';return}try{localStorage.setItem('orp-workspace:pins:'+state.me,JSON.stringify(pins));renderPins();dialog.close()}catch{error.textContent='Не удалось сохранить выбор в этом браузере.'}};
  dialog.addEventListener('close',()=>{dialog.remove();if(root.hasAttribute('data-open'))root.querySelector('.orp-nav-soft').focus()},{once:true});dialog.showModal();
 }
 function update(next,active=null){
  revision++;
  mount();state=next;activeOverride=active;if(!state){root.hidden=true;close();return}root.hidden=!cssReady;
  for(const old of document.querySelectorAll('.org-app-rail,details#rail,nav.app-nav'))old.hidden=true;
  links.replaceChildren();const extra=element('nav','','orp-nav-links');extra.setAttribute('aria-label','Дополнительные разделы ОРП');
  for(const [key,label,path] of routes){if(!allowed(key))continue;const a=element('a',label);a.href=address(key,path);a.dataset.section=key;if(currentSection()===key)a.setAttribute('aria-current','page');a.addEventListener('click',()=>close());(secondaryKeys.has(key)?extra:links).append(a)}
  const account=element('div','','orp-nav-account');account.append(element('strong',state.profile?.display_label||''),element('span',state.positions?.[state.users?.find(u=>u.id===state.me)?.position]||''));
  secondary.replaceChildren(extra,button('Выйти','orp-nav-soft',async()=>{try{const response=await fetch('/workspace-api/logout',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:'{}'});if(response.ok)location.assign('/')}catch{}}),account);renderPins();
  const holder=document.querySelector('#account, .top .profile');
  if(holder&&state.profile){const a=element('a');a.href='/profile/';a.setAttribute('aria-label','Личный кабинет');a.style.cssText='display:flex;align-items:center;gap:9px;color:inherit;text-decoration:none';if(state.profile.avatar){const image=element('img');image.src=state.profile.avatar;image.alt='';image.style.cssText='width:34px;height:34px;object-fit:cover;border-radius:50%';a.append(image)}a.append(document.createTextNode(state.profile.display_label));const saved=holder.querySelector('#saved-status');holder.replaceChildren(...(saved?[saved,a]:[a]))}
  for(const a of document.querySelectorAll('nav a')){if(root.contains(a))continue;const url=new URL(a.href,location.href);if(url.origin!==location.origin)continue;const match=routes.find(([, ,path])=>new URL(path,location.origin).pathname===url.pathname&&new URL(path,location.origin).search===url.search),key=match?.[0];if(key==='calculatorPlan')a.textContent='Калькулятор 2.0';if(key==='calculator')a.textContent='Калькулятор 1.0';if(key&&!['home','profile'].includes(key))a.hidden=!allowed(key)}
  if(!allowed('calculator'))for(const b of document.querySelectorAll('[data-screen="superset"],[data-screen="dashboards"]'))b.hidden=true;
 }
 let requestPending=false;
 async function refresh(){if(requestPending)return;requestPending=true;const startedAt=revision;try{const response=await fetch('/workspace-api/state',{credentials:'same-origin',cache:'no-store'});if(response.ok){const result=await response.json();if(startedAt===revision)update(result,activeOverride)}else if(startedAt===revision&&[401,403].includes(response.status))update(null)}catch{}finally{requestPending=false}}
 globalThis.OrpNavigation={update,open,close,refresh};window.addEventListener('storage',event=>{if(state&&event.key==='orp-workspace:pins:'+state.me)renderPins()});window.addEventListener('focus',refresh);
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',refresh,{once:true});else refresh();
})();
