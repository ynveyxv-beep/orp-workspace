function sectionLink(key, node=make('a')) {
  node.href=key==='home'?'/':key==='planner'?'/?section=planner':state?.apps?.[key]||'/'+key+'/';
  node.textContent=sections[key][0];node.dataset.section=key;
  node.onclick=event=>{event.preventDefault();navigate(key)};
  if(page===key)node.setAttribute('aria-current','page');
  return node;
}
function render(){
  const root=$('view');
  document.body.classList.toggle('login-page',!state);
  document.body.classList.toggle('orp-workspace-page',!!state);
  globalThis.OrpNavigation?.update(state,page);
  $('topbar').hidden=!state;
  document.querySelectorAll('[data-section]').forEach(n=>{n.hidden=!sectionAllowed(n.dataset.section);n.removeAttribute('aria-current');if(page===n.dataset.section)n.setAttribute('aria-current','page')});
  if(!state){root.replaceChildren();loginScreen(root);return}
  $('topnav').replaceChildren(...['home','planner','orgStructure','calculatorPlan','calculator','orbit'].filter(sectionAllowed).map(key=>sectionLink(key)));
  if(!sectionAllowed(page)){root.replaceChildren(make('h1','Нет доступа к разделу'));return}
  root.replaceChildren();
  if(page==='home'){showHome(root);return}
  const [title,subtitle]=sections[page];
  root.append(make('h1',title),make('p',subtitle));
  const account=make('a',state.profile.display_label+' · Личный кабинет','account-link');account.href='/profile/';account.setAttribute('aria-label','Личный кабинет');root.prepend(account);
  if(page==='planner')showPlanner(root);
  if(page==='calculator'||page==='orbit')root.append(make('p','Адрес приложения пока не настроен.'));
}
function showHome(root){
  const hero=make('section','','home-hero'),intro=make('div');
  intro.append(make('p','РАБОЧАЯ ОБЛАСТЬ ОРП','eyebrow'),make('h1','Добрый день!'),make('p','Задачи, нагрузка и оргструктура отдела','description'));
  if(sectionAllowed('planner'))intro.append(button('Открыть планировщик','primary',()=>navigate('planner')));
  const profile=make('a','','hero-profile');profile.href='/profile/';profile.setAttribute('aria-label','Личный кабинет');
  profile.append(make('small','Ваш профиль'),make('strong',state.profile.display_label),make('span',state.positions[current().position]||current().position));
  hero.append(intro,profile);root.append(hero,make('h2','Рабочая панель','dashboard-heading'));
  const grid=make('div','','dashboard-grid');
  if(sectionAllowed('planner')){
    const overview=make('div','','task-overview'),row=make('div','','row');
    row.append(make('h2','Мои задачи'),button('Все задачи','soft-button',()=>navigate('planner')));overview.append(row);
    const board=make('div','','mini-kanban');
    const own=tasks.filter(t=>t.assignee===state.me);
    for(const stage of stageOrder){
      const lane=make('div','','mini-lane'),items=own.filter(t=>t.status===stage),heading=make('h3',statuses[stage]);heading.append(make('span',String(items.length)));lane.append(heading);
      for(const task of items.slice(0,2)){
        const card=button(task.title,'mini-task',()=>{navigate('planner');category='mine';render()});
        card.append(make('small',task.due?'Срок: '+new Intl.DateTimeFormat('ru',{dateStyle:'medium',timeZone:'Europe/Moscow'}).format(new Date(task.due+'T17:00:00+03:00')):'Без срока'));lane.append(card);
      }
      board.append(lane);
    }
    overview.append(board);grid.append(overview);
  }
  if(sectionAllowed('orgStructure')){
    const org=button('','org-feature',()=>navigate('orgStructure'));
    const structure=globalThis.ORP_HOME_STRUCTURE;
    org.title=structure?.variant||'Оргструктура';
    org.append(make('span','ОРГСТРУКТУРА','eyebrow'),make('strong','Структура отдела'),make('p','Направления, модули и роли'),make('small','План на конец 2027 года'),make('b',structure?.modules?new Intl.NumberFormat('ru').format(structure.modules)+' модуля':'Открыть структуру'));grid.append(org);
  }
  if(sectionAllowed('messenger')){
    const messenger=make('a','','messenger-feature');messenger.href='/messenger/';messenger.setAttribute('aria-label','Открыть мессенджер');
    const content=make('div');content.append(make('span','КОМАНДА ОРП','eyebrow'),make('strong','Мессенджер'),make('p','Личные переписки, группы и обмен файлами'));
    messenger.append(content,make('span','Открыть переписки →','messenger-open'));grid.append(messenger);
  }
  if(!grid.children.length){const empty=make('p','Доступные вам приложения находятся в меню разделов.');grid.append(empty)}
  root.append(grid);
  const shelf=make('section','','quick-links'),head=make('div','','row');head.append(make('h2','Быстрые ссылки'),button('+ Добавить ссылку','soft-button',addLink));shelf.append(head);
  const items=make('div','','grid');
  links.forEach((item,index)=>{
    const link=make('a',item.title,'link');link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';
    const row=make('div');row.append(link,button('Удалить','flat',()=>{links.splice(index,1);save('links',links);render()}));items.append(row);
  });shelf.append(items);root.append(shelf);
}
function loginScreen(root){
  const backdrop=make('div','','login-backdrop');backdrop.setAttribute('aria-hidden','true');
  for(const [name,cls] of [['login-grid','login-grid'],['login-accents','login-accents']]){const image=make('img','',cls);image.src='/workspace-assets/'+name+'.svg';image.alt='';backdrop.append(image)}
  const card=make('section','','login-card'),icon=make('div','','login-icon'),image=make('img');image.src='/workspace-assets/layers.svg';image.alt='';icon.append(image);
  card.append(icon,make('h1','Рабочая область ОРП'),make('p','Войдите в систему через корпоративный логин и пароль'));
  const form=make('form','','login-form');
  function credential(title,type,asset,autocomplete){
    const label=make('label',title),wrap=make('div','','login-input'),input=make('input'),icon=make('img','','input-icon');
    input.type=type;input.required=true;input.placeholder='Введите '+title.toLowerCase();input.autocomplete=autocomplete;input.name=type==='password'?'password':'login';input.maxLength=256;
    icon.src='/workspace-assets/'+asset+'.svg';icon.alt='';wrap.append(input,icon);label.append(wrap);form.append(label);return {input,wrap};
  }
  const login=credential('Логин','text','user','username'),password=credential('Пароль','password','lock','current-password');
  const toggle=button('','password-toggle',()=>{const show=password.input.type==='password';password.input.type=show?'text':'password';toggle.setAttribute('aria-label',show?'Скрыть пароль':'Показать пароль');toggle.setAttribute('aria-pressed',String(show))});toggle.setAttribute('aria-label','Показать пароль');toggle.setAttribute('aria-pressed','false');
  const eye=make('img');eye.src='/workspace-assets/eye.svg';eye.alt='';toggle.append(eye);password.wrap.append(toggle);
  const submit=make('button','Войти','login-submit'),message=make('p','','login-error');submit.type='submit';message.setAttribute('role','alert');
  form.append(submit,message);card.append(form);root.append(backdrop,card);
  form.onsubmit=async event=>{event.preventDefault();submit.disabled=true;message.textContent='';try{await api('login',{login:login.input.value,password:password.input.value});await refresh();returnToPresentation()}catch(error){message.textContent=error.message||'Не удалось войти. Проверьте соединение.'}finally{submit.disabled=false}};
}


const $ = id => document.getElementById(id);
const make = (tag,text,cls) => Object.assign(document.createElement(tag),{textContent:text,className:cls||''});
const statuses = ['К выполнению','В работе','Готово','На проверке'];
const stageOrder=[0,1,3,2];
function nextStages(task){if(!can('planner','edit',state.me))return [];return ({0:[1],1:[0,3],3:[1,2],2:[1]})[task.status].filter(()=>[2,3].includes(task.status)?task.author===state.me:task.assignee===state.me)}
const sections = {presentations:['Презентации','Совместная работа со слайдами',''],profile:['Личный кабинет','Профиль и настройки',''],admin:['Администрирование','Пользователи, роли и доступы',''],home:['Главная','','⌂'],planner:['Планировщик','Задачи, сроки и приоритеты','▤'],roadmaps:['Дорожные карты','Этапы, сроки и контрольные точки',''],orgStructure:['Оргструктура','Организационная структура, роли и метрики',''],calculatorPlan:['Калькулятор 2.0','Планирование нагрузки по новой модели Excel',''],calculator:['Калькулятор 1.0','Показатели отдела и аналитика','▥'],orbit:['Орбита','Отдельный раздел рабочей области','◎'],ocr:['OCR','Обработка документов',''],transcription:['Автопротоколирование','Протоколы совещаний','']};
function load(key,fallback){try{return JSON.parse(localStorage.getItem('orp-workspace:'+key))??fallback}catch{return fallback}}
sections.messenger=['Мессенджер','Личные переписки, группы и обмен файлами',''];
function save(key,value){localStorage.setItem('orp-workspace:'+key,JSON.stringify(value))}
let tasks=[];
let pins=[];
let links=load('links',[]);
let page=new URLSearchParams(location.search).get('section')==='planner'?'planner':'home';
function button(text,cls,action){const node=make('button',text,cls);node.type='button';node.onclick=action;return node}
function navigate(key){if(key==='profile'){location.assign('/profile/');return}if(key==='admin'){location.assign('/admin/');return}if(!sectionAllowed(key))return;const url=key==='messenger'?'/messenger/':state?.apps?.[key];if(url){location.assign(url);return}page=key;if(key==='planner')category='mine';globalThis.OrpNavigation?.close();render()}
let state=null, category='mine';
const current=()=>state.users.find(user=>user.id===state.me);
function sectionAllowed(key){return !!state&&(key==='home'||key==='profile'||key==='messenger'||(key==='admin'?state.access.admin:state.sections.includes(key)))}
function can(resource,action,target=state?.me){if(state?.access?.admin)return true;return !!state?.access?.grants.some(g=>g.resource===resource&&g.action===action&&(g.scope==='all'||target===state.me||g.scope==='team'&&state.access.team.includes(target)||g.scope==='department'&&current().department!==null&&state.users.find(u=>u.id===target)?.department===current().department))}

const username=id=>state.users.find(user=>user.id===id)?.login||'Не назначен';
async function api(path,body){
  const response=await fetch('/workspace-api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const result=await response.json();
  if(!response.ok)throw new Error(result.error);
  return result;
}
async function logout(){try{await api('logout',{});state=null;tasks=[];pins=[];category='mine';page='home';render()}catch(error){alert(error.message)}}
$('logout').onclick=logout;
async function refresh(){state=await api('state');pins=load('pins:'+state.me,[]);tasks=state.tasks.map(task=>({...task,id:String(task.id)}));render()}
async function change(payload){try{await api('tasks',payload);await refresh()}catch(error){alert(error.message);await refresh().catch(()=>{})}}
function returnToPresentation(){const next=new URLSearchParams(location.search).get('next');if(!next)return;try{const url=new URL(next,location.origin);if(url.origin===location.origin&&['/presentations/','/transcription/','/messenger/'].includes(url.pathname))location.replace(url.pathname+url.search)}catch{}}
function taskEditor(task,creating=false){
  const existing=Boolean(task&&!creating);
  const [a,title]=field('Название','text',true),[b,due]=field('Срок','date',false),[c,important]=field('Очень важная','checkbox',false);
  const assignee=make('select'),label=make('label','Исполнитель');
  label.append(assignee);
  const options=[{id:'',login:'Не назначен'},...state.users.filter(user=>state.access.assignable.includes(user.id)||existing&&user.id===task.assignee)];
  for(const user of options){const option=make('option',user.login);option.value=user.id;assignee.append(option)}
  const description=make('textarea');description.maxLength=10000;description.rows=5;description.value=task?.description||'';
  const descriptionLabel=make('label','Описание задачи');descriptionLabel.append(description);
  title.maxLength=200;title.value=task?.title||'';due.value=task?.due||'';important.checked=Boolean(task?.important);
  assignee.value=existing?task.assignee??'':state.me;
  form(existing?'Изменить задачу':'Новая задача',[a,descriptionLabel,b,label,c],async()=>{if(!title.value.trim()){title.setCustomValidity('Введите название задачи');title.reportValidity();return false}await api('tasks',{action:existing?'edit':'create',id:task?.id,title:title.value,description:description.value,due:due.value,assignee:assignee.value||null,important:important.checked});await refresh()});
  title.oninput=()=>title.setCustomValidity('');
}
function showPlanner(root){
  if(!state){loginScreen(root);return}
  const me=current(), row=make('div','','row');
  row.append(make('p',me.login+' · '+me.position+' — '+state.positions[me.position]),button('Выйти','flat',logout));
  root.append(row);if(can('planner','create'))root.append(button('+ Новая задача','primary',()=>taskEditor()));
  const tabs=make('nav','','planner-tabs');
  const options=[['mine','Мои задачи'],['list','Список моих задач'],['calendar','Календарь'],['shared','Общая таблица'],['open','Неназначенные']];
  if(state.access.admin||state.access.grants.some(g=>g.resource==='planner'&&g.action==='view'&&g.scope!=='own'))options.push(['all','Доступные задачи']);
  for(const [key,title] of options){const tab=button(title,category===key?'primary':'flat',()=>{category=key;render()});tab.setAttribute('aria-pressed',String(category===key));tabs.append(tab)}
  if(category==='all'&&!options.some(o=>o[0]==='all'))category='mine';
  root.append(tabs);
  if(category==='calendar'){showPersonalCalendar(root);return}
  const list=state.tasks.filter(task=>({mine:task.author===me.id||task.assignee===me.id,list:task.assignee===me.id,shared:task.published,open:task.assignee===null,all:true})[category]);
  const cards=make('div','','kanban');
  const lanes=new Map();
  for(const stage of stageOrder){
    const lane=make('section','','kanban-lane');
    const count=list.filter(task=>task.status===stage).length;
    lane.append(make('h3',statuses[stage]+' · '+count));
    lane.ondragover=event=>{if(event.dataTransfer.types.includes('text/plain'))event.preventDefault()};
    lane.ondrop=event=>{
      event.preventDefault();
      const task=list.find(task=>String(task.id)===event.dataTransfer.getData('text/plain'));
      if(task&&nextStages(task).includes(stage))change({id:task.id,action:'status',status:stage,expected_status:task.status});
    };
    cards.append(lane);lanes.set(stage,lane);
  }
  const table=make('table','','task-table'),header=table.createTHead().insertRow();
  for(const name of ['Задача','Срок','Исполнитель','Статус','Действия'])header.append(make('th',name));
  const rows=table.createTBody();
  for(const task of list){
    const tr=rows.insertRow(), cell=tr.insertCell(), actions=make('div','','task-actions');
    cell.append(make('strong',task.title));
    if(task.description)cell.append(make('p',task.description,'task-description'));
    if(task.important)cell.append(make('span','Очень важная','priority'));
    tr.insertCell().textContent=task.due||'—';
    tr.insertCell().textContent=username(task.assignee);
    const status=tr.insertCell();
    if(nextStages(task).length){
      const select=make('select');select.setAttribute('aria-label','Статус: '+task.title);
      for(const index of [task.status,...nextStages(task)]){const opt=make('option',statuses[index]);opt.value=index;select.append(opt)}
      select.value=task.status;select.onchange=()=>change({id:task.id,action:'status',status:Number(select.value),expected_status:task.status});status.append(select);
    }else status.textContent=statuses[task.status];
    tr.insertCell().append(actions);
    if(can('planner','edit',task.author))actions.append(button('Изменить','flat',()=>taskEditor(task)));
    if(can('planner','publish',task.author))actions.append(button(task.published?'Снять с публикации':'Опубликовать','flat',()=>change({id:task.id,action:'publish',published:!task.published})));
    if(task.assignee===null&&can('planner','create')){
      const own=state.claims.find(c=>c.task_id===task.id&&c.user_id===me.id);
      actions.append(own?make('span',own.state==='pending'?'Заявка подана':'Заявка отклонена'):button('Хочу взять','flat',()=>change({id:task.id,action:'claim'})));
      if(task.author===me.id)for(const claim of state.claims.filter(c=>c.task_id===task.id&&c.state==='pending')){
        const candidate=state.users.find(user=>user.id===claim.user_id);
        actions.append(make('span','Заявка: '+candidate.login));
        if(state.access.assignable.includes(candidate.id))actions.append(button('Одобрить','flat',()=>change({id:task.id,action:'approve',user:candidate.id})));
        actions.append(button('Отклонить','flat',()=>change({id:task.id,action:'reject',user:candidate.id})));
      }
    }
    if(category==='mine'){
      const card=make('article','','planner-card');
      const heading=make('h3');
      heading.append(...cell.childNodes);
      const details=make('p',username(task.assignee));
      card.append(heading,details,deadline(task),status.firstElementChild||make('p',status.textContent),actions);
      card.draggable=nextStages(task).length>0;
      card.ondragstart=event=>{if(event.target.closest('button,select,input')){event.preventDefault();return}event.dataTransfer.setData('text/plain',String(task.id))};
      lanes.get(task.status)?.append(card);
    }
  }
  if(category==='mine')root.append(cards);
  else if(!list.length)root.append(make('p',category==='mine'?'У вас пока нет задач. Нажмите «Новая задача».':'В этой таблице пока нет задач'));

  else {const scroll=make('div','','task-scroll');scroll.append(table);root.append(scroll)}
}
let personalMonth=new Date(new Date().getFullYear(),new Date().getMonth(),1);
let personalDay=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Moscow'}).format(new Date());
function dayKey(year,month,day){return year+'-'+String(month+1).padStart(2,'0')+'-'+String(day).padStart(2,'0')}
function showPersonalCalendar(root){
  const head=make('div','','row');
  head.append(button('Предыдущий месяц','flat',()=>{personalMonth.setMonth(personalMonth.getMonth()-1);render()}),
    make('h3',new Intl.DateTimeFormat('ru',{month:'long',year:'numeric'}).format(personalMonth)),
    button('Следующий месяц','flat',()=>{personalMonth.setMonth(personalMonth.getMonth()+1);render()}));
  const grid=make('div','','personal-calendar');
  for(const name of ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'])grid.append(make('strong',name));
  const year=personalMonth.getFullYear(),month=personalMonth.getMonth();
  for(let i=0;i<(personalMonth.getDay()+6)%7;i++)grid.append(make('span'));
  for(let day=1;day<=new Date(year,month+1,0).getDate();day++){
    const key=dayKey(year,month,day);
    const count=state.events.filter(e=>e.starts.slice(0,10)===key).length+
      state.tasks.filter(t=>t.assignee===state.me&&t.due===key).length;
    const cell=button(String(day)+(count?' · '+count:''),key===personalDay?'primary':'flat',()=>{personalDay=key;render()});
    cell.setAttribute('aria-label',key+', записей: '+count);grid.append(cell);
  }
  root.append(head,grid,make('h3',new Intl.DateTimeFormat('ru',{dateStyle:'long',timeZone:'UTC'}).format(new Date(personalDay))));
  const actions=make('div','','row');
  actions.append(button('Добавить задачу','flat',()=>taskEditor({due:personalDay},true)),button('Добавить встречу','primary',addMeeting));
  if(can('planner','create'))root.append(actions);root.append(make('p','Время встреч — московское.'));
  const tasks=state.tasks.filter(t=>t.assignee===state.me&&t.due===personalDay);
  const events=state.events.filter(e=>e.starts.slice(0,10)===personalDay);
  if(!tasks.length&&!events.length)root.append(make('p','На этот день записей нет.'));
  for(const task of tasks){const card=make('article','','planner-card');card.append(make('h3',task.title),make('p','Задача · '+statuses[task.status]),deadline(task));root.append(card)}
  for(const meeting of events){
    const card=make('article','','planner-card');
    card.append(make('h3',meeting.title),make('p','Встреча · '+meeting.starts.slice(11)+' МСК'),make('p',meeting.description,'task-description'),
      button('Удалить встречу','flat',async()=>{if(!confirm('Удалить встречу?'))return;try{await api('events',{action:'delete',id:meeting.id});await refresh()}catch(error){alert(error.message)}}));
    if(!can('planner','edit'))card.querySelector('button').hidden=true;root.append(card);
  }
}
function addMeeting(){
  const [a,title]=field('Название встречи','text',true),[b,starts]=field('Дата и время (МСК)','datetime-local',true);
  starts.value=personalDay+'T10:00';
  const label=make('label','Описание'),description=make('textarea');description.maxLength=10000;label.append(description);
  form('Новая встреча',[a,b,label],async()=>{await api('events',{action:'create',title:title.value,starts:starts.value,description:description.value});await refresh()});
}
function deadline(task){
  const box=make('div','','deadline');
  const bar=make('div','','deadline-track');
  const fill=make('div','','deadline-fill');
  bar.append(fill);
  const done=task.status===2;
  if(!task.due&&!done){box.append(make('p','Срок не задан'));return box}
  const end=task.due?Date.parse(task.due+'T17:00:00+03:00'):NaN;
  const remaining=end-Date.now();
  const start=task.created_at?task.created_at*1000:end-30*86400000;
  const total=end-start;
  const percent=done?100:total>0?Math.max(0,Math.min(100,100*remaining/total)):0;
  const tone=done?'done':percent>50?'blue':percent>=20?'yellow':'red';
  fill.classList.add(tone);
  fill.style.width=percent+'%';
  bar.setAttribute('role','progressbar');
  bar.setAttribute('aria-label',done?'Задача готова':'Доля оставшегося времени');
  bar.setAttribute('aria-valuenow',String(Math.round(percent)));
  const minutes=Math.floor(Math.abs(remaining)/60000);
  const hours=Math.floor(minutes/60);
  const duration=hours>=24?Math.floor(hours/24)+' дн. '+hours%24+' ч.':hours?hours+' ч.':Math.max(1,minutes)+' мин.';
  const status=done?'Готово':remaining<=0?'Просрочено на '+duration:'Осталось '+duration;
  box.append(make('strong',status),bar);
  if(task.due){
    const day=new Intl.DateTimeFormat('ru',{dateStyle:'medium',timeZone:'Europe/Moscow'}).format(new Date(end));
    box.append(make('p','До '+day+', 17:00 МСК'));
  }
  return box;
}
function form(title,fields,submit){
  const dialog=$('dialog'),body=make('form');
  body.append(make('h2',title),...fields);
  const foot=make('footer'),done=make('button','Сохранить','primary');
  done.type='submit';
  foot.append(button('Отмена','flat',()=>dialog.close()),done);body.append(foot);
  const error=make('p');
  error.setAttribute('role','alert');
  body.append(error);
  body.onsubmit=async event=>{
    event.preventDefault();
    done.disabled=true;
    error.textContent='';
    try{if(await submit()!==false){dialog.close();render()}}
    catch(failure){error.textContent=failure.message}
    finally{done.disabled=false}
  };
  dialog.replaceChildren(body);dialog.showModal();
}
function field(label,type,required){
  const wrapper=make('label',label);
  const input=make('input');input.type=type;input.required=required;wrapper.append(input);return [wrapper,input];
}
function addLink(){
  const [a,title]=field('Название','text',true),[b,url]=field('Адрес','url',true);
  url.placeholder='https://';
  url.oninput=()=>url.setCustomValidity('');
  form('Добавить ссылку',[a,b],()=>{if(!title.value.trim())return false;const parsed=new URL(url.value);if(!['http:','https:'].includes(parsed.protocol)){url.setCustomValidity('Введите адрес HTTP или HTTPS');url.reportValidity();return false}links.push({title:title.value.trim(),url:parsed.href});save('links',links)});
}
render();
refresh().catch(()=>{});
setInterval(()=>{if(state&&page==='planner'&&category==='mine'&&!$('dialog').open)render()},60000);
