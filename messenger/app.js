(()=>{
'use strict';
const $=id=>document.getElementById(id);
const svg=path=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+path+'</svg>';
const icons={search:svg('<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4 4"/>'),chat:svg('<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2V11.5A8.5 8.5 0 0 1 10.5 3h2a8.5 8.5 0 0 1 8.5 8.5Z"/><path d="M7 9h9M7 13h6"/>'),attach:svg('<path d="m8 13 6.5-6.5a3 3 0 0 1 4.2 4.2l-8 8a5 5 0 0 1-7-7l8-8"/>'),send:svg('<path d="m21 3-7 18-3-8L3 10 21 3ZM11 13l10-10"/>'),file:svg('<path d="M14 2H5v20h14V7l-5-5Z"/><path d="M14 2v5h5M8 12h8M8 16h6"/>'),back:svg('<path d="m15 6-6 6 6 6"/>')};
$('search-icon').innerHTML=icons.search;$('welcome-art').innerHTML=icons.chat;$('attach').innerHTML=icons.attach;$('send').innerHTML=icons.send;$('back').innerHTML=icons.back;
const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
const initials=name=>name.trim().split(/\s+/).slice(0,2).map(p=>p[0]||'').join('').toUpperCase();
const avatar=(name,group=false)=>el('span','avatar'+(group?' group':''),group?'ГР':initials(name));
const bytes=n=>n>=1048576?(n/1048576).toFixed(1)+' МБ':Math.max(1,Math.ceil(n/1024))+' КБ';
const time=s=>new Date(s*1000).toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
const day=s=>new Date(s*1000).toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
let state={me:null,users:[],rooms:[]},room=decodeURIComponent(location.hash.slice(1)),rows=[],hasOlder=false,rendered='',polling=false,mode='dm',selected=new Set(),sending=false,loadingOlder=false;
let toastTimer;const drafts=new Map();let draft={text:'',file:null,client:null};
function person(id){return state.users.find(u=>u.id===id)||{name:'Пользователь',login:''}}
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,6000)}
async function api(body=null,query=''){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),body?.file?120000:20000);
 try{const response=await fetch('/workspace-api/messenger'+query,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,signal:controller.signal,cache:'no-store'});let result;try{result=await response.json()}catch{throw Error('Сервер временно недоступен. Попробуйте ещё раз.')}
 if(!response.ok){if(response.status===403&&result.error==='Войдите в рабочую область')$('session-expired').hidden=false;throw Error(result.error||'Не удалось выполнить действие')}
 return result;
 }catch(error){if(error.name==='AbortError')throw Error('Сервер не ответил вовремя. Повторите отправку.');throw error}finally{clearTimeout(timer)}
}
function renderRooms(){
 const list=$('chat-list'),search=$('chat-search').value.trim().toLocaleLowerCase();list.replaceChildren();$('room-count').textContent=state.rooms.length;
 const filtered=state.rooms.filter(r=>r.title.toLocaleLowerCase().includes(search));
 if(!filtered.length){list.append(el('p','sidebar-empty',state.rooms.length?'Переписок с таким названием нет.':'Пока здесь тихо. Начните личную переписку или создайте группу.'));return}
 for(const r of filtered){const b=el('button','chat-item'+(r.id===room?' selected':''));b.type='button';b.setAttribute('aria-current',r.id===room?'true':'false');b.append(avatar(r.title,r.kind==='group'));
 const copy=el('div','chat-item-copy'),heading=el('div','chat-item-title'),preview=el('div','chat-item-preview');heading.append(el('strong','',r.title),el('time','',new Date(r.updated*1000).toDateString()===new Date().toDateString()?time(r.updated):new Date(r.updated*1000).toLocaleDateString('ru-RU',{day:'2-digit',month:'2-digit'})));preview.append(el('p','',r.preview));if(r.unread)preview.append(el('span','unread',r.unread>99?'99+':r.unread));copy.append(heading,preview);b.append(copy);b.onclick=()=>openRoom(r.id);list.append(b)}
}
function header(){const r=state.rooms.find(r=>r.id===room);if(!r)return;const av=$('room-avatar');av.textContent=r.kind==='group'?'ГР':initials(r.title);av.className='avatar'+(r.kind==='group'?' group':'');$('room-title').textContent=r.title;$('show-members').textContent=r.kind==='group'?r.members.length+' участника · Состав группы':'Личная переписка · Участники'}
function renderMessages(force=false){
 const signature=rows.map(m=>m.id).join(',')+':'+hasOlder;if(!force&&signature===rendered)return;rendered=signature;
 const box=$('messages'),atBottom=box.scrollHeight-box.scrollTop-box.clientHeight<100,oldHeight=box.scrollHeight,oldTop=box.scrollTop;box.replaceChildren();
 if(hasOlder){const b=el('button','older','Загрузить предыдущие сообщения');b.disabled=loadingOlder;b.onclick=older;box.append(b)}
 if(!rows.length)box.append(el('p','empty-conversation','Начните разговор — отправьте первое сообщение.'));
 let lastDay='';for(const m of rows){const d=day(m.created);if(d!==lastDay){const separator=el('div','day-divider');separator.append(el('span','',d));box.append(separator);lastDay=d}
 const own=m.author===state.me,row=el('div','message-row'+(own?' own':'')),bubble=el('div','bubble');if(!own){row.append(avatar(person(m.author).name));bubble.append(el('span','bubble-author',person(m.author).name))}
 if(m.text)bubble.append(el('p','bubble-text',m.text));if(m.file_id){const link=el('a','file-link');link.href='/workspace-api/messenger-file?id='+encodeURIComponent(m.file_id);link.download=m.file_name;const icon=el('span');icon.innerHTML=icons.file;const label=el('div');label.append(el('strong','',m.file_name),el('small','',bytes(m.file_size)+' · Скачать'));link.append(icon,label);bubble.append(link)}
 bubble.append(el('div','bubble-meta',time(m.created)));row.append(bubble);box.append(row)}
 if(loadingOlder)box.scrollTop=oldTop+box.scrollHeight-oldHeight;else if(force||atBottom)box.scrollTop=box.scrollHeight;
}
async function markRead(){const last=rows.at(-1)?.id,r=state.rooms.find(r=>r.id===room);if(!last||!r||last<=r.last_read||document.hidden)return;const target=room;try{await api({action:'read',room:target,last});if(room===target){r.last_read=last;r.unread=0;renderRooms()}}catch{}}
async function refresh(){
 if(polling||document.hidden)return;polling=true;const target=room;
 try{const data=await api(null,target?'?room='+encodeURIComponent(target):'');if(target!==room)return;state=data;const me=person(state.me);$('my-name').textContent=me.name;$('my-avatar').textContent=initials(me.name);renderRooms();header();
 if(target){const earliest=rows[0]?.id;const combined=new Map(rows.map(m=>[m.id,m]));for(const m of data.messages)combined.set(m.id,m);rows=[...combined.values()].sort((a,b)=>a.id-b.id);if(!earliest||data.messages[0]?.id<=earliest)hasOlder=data.hasOlder;renderMessages();await markRead()}
 $('connection').textContent='Обновлено в '+new Date().toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
 }catch(error){$('connection').textContent='Нет связи · повторяем';if(!state.me)toast(error.message);else if(target&&!state.rooms.some(r=>r.id===target)){room='';history.replaceState(null,'',location.pathname);showConversation(false);toast(error.message)}}finally{polling=false}
}
function showConversation(open){$('welcome').hidden=open;$('conversation').hidden=!open;document.querySelector('.messenger-shell').classList.toggle('room-open',open)}
async function openRoom(id){
 if(sending){toast('Дождитесь завершения отправки.');return}
 if(id===room&&rows.length){showConversation(true);return}
 if(room){draft.text=$('message').value;drafts.set(room,draft)}room=id;rows=[];rendered='';hasOlder=false;draft=drafts.get(room)||{text:'',file:null,client:null};history.replaceState(null,'','#'+encodeURIComponent(room));showConversation(true);$('message').value=draft.text;attachment();resize();header();renderMessages(true);renderRooms();
 if(!polling)await refresh();else setTimeout(refresh,100);if(innerWidth>650)$('message').focus();
}
async function older(){if(loadingOlder||!rows.length)return;loadingOlder=true;const target=room;try{const data=await api(null,'?room='+encodeURIComponent(target)+'&before='+rows[0].id);if(room!==target)return;const combined=new Map([...data.messages,...rows].map(m=>[m.id,m]));rows=[...combined.values()].sort((a,b)=>a.id-b.id);hasOlder=data.hasOlder;renderMessages()}catch(e){toast(e.message)}finally{loadingOlder=false}}
function resize(){$('message').style.height='auto';$('message').style.height=Math.min(160,$('message').scrollHeight)+'px'}
function attachment(){$('attachment').hidden=!draft.file;$('attachment-name').textContent=draft.file?draft.file.name+' · '+bytes(draft.file.size):''}
$('message').oninput=()=>{draft.text=$('message').value;draft.client=null;resize()};
$('message').onkeydown=event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();$('compose').requestSubmit()}};
$('compose').onsubmit=async event=>{event.preventDefault();if(sending||!room||(!draft.text.trim()&&!draft.file))return;const target=room;sending=true;$('send').disabled=true;$('attach').disabled=true;$('remove-file').disabled=true;$('message').disabled=true;draft.client ||= crypto.randomUUID();
 try{await api({action:'send',room:target,text:draft.text,client_id:draft.client,...(draft.file?{file:{name:draft.file.name,data:draft.file.data}}:{})});draft={text:'',file:null,client:null};drafts.set(room,draft);$('message').value='';attachment();resize();rendered='';await refresh();$('messages').scrollTop=$('messages').scrollHeight}
 catch(e){toast(e.message+' Сообщение осталось в поле ввода.')}finally{sending=false;$('send').disabled=false;$('attach').disabled=false;$('remove-file').disabled=false;$('message').disabled=false;$('message').focus()}};
$('attach').onclick=()=>$('file').click();
$('file').onchange=async()=>{const file=$('file').files[0];$('file').value='';if(!file)return;if(!file.size||file.size>20*1024*1024){toast('Выберите непустой файл размером до 20 МБ.');return}const target=room;$('attach').disabled=true;try{const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(Error('Не удалось прочитать файл'));reader.readAsDataURL(file)});if(target!==room)return;draft.file={name:file.name,size:file.size,data};draft.client=null;attachment()}catch(e){toast(e.message)}finally{$('attach').disabled=false}};
$('remove-file').onclick=()=>{draft.file=null;draft.client=null;attachment()};$('chat-search').oninput=renderRooms;
$('back').onclick=()=>{if(sending)return;draft.text=$('message').value;drafts.set(room,draft);room='';history.replaceState(null,'',location.pathname);showConversation(false);renderRooms()};
function setMode(value){mode=value;selected.clear();$('choose-dm').setAttribute('aria-pressed',mode==='dm');$('choose-group').setAttribute('aria-pressed',mode==='group');$('group-label').hidden=mode!=='group';$('create-submit').textContent=mode==='group'?'Создать группу':'Открыть чат';$('create-error').textContent='';renderPeople()}
function renderPeople(){const box=$('people');box.replaceChildren();const search=$('people-search').value.trim().toLocaleLowerCase(),users=state.users.filter(u=>u.id!==state.me&&u.enabled&&u.name.toLocaleLowerCase().includes(search));
 for(const u of users){const label=el('label','person');label.append(avatar(u.name));const copy=el('div','person-copy');copy.append(el('strong','',u.name),el('small','',u.login));const input=el('input');input.type=mode==='dm'?'radio':'checkbox';input.name='member';input.value=u.id;input.checked=selected.has(u.id);input.onchange=()=>{if(mode==='dm')selected.clear();if(input.checked)selected.add(u.id);else selected.delete(u.id);renderPeople()};label.append(copy,input);box.append(label)}
 if(!users.length)box.append(el('p','sidebar-empty',state.users.filter(u=>u.enabled&&u.id!==state.me).length?'Коллеги не найдены':'В ОРП пока нет других активных пользователей. Добавьте коллег через управление пользователями.'));$('selected-count').textContent=selected.size?'Выбрано: '+selected.size:'Выберите коллегу';
}
function newChat(){if(!state.me){toast('Дождитесь подключения к ОРП.');return}setMode('dm');$('people-search').value='';$('group-name').value='';renderPeople();$('create-dialog').showModal()}
$('new-chat').onclick=newChat;$('start-chat').onclick=newChat;$('choose-dm').onclick=()=>setMode('dm');$('choose-group').onclick=()=>setMode('group');$('people-search').oninput=renderPeople;
$('create-form').onsubmit=async event=>{event.preventDefault();$('create-submit').disabled=true;$('create-error').textContent='';try{const data=await api({action:mode,members:[...selected],title:$('group-name').value});$('create-dialog').close();await openRoom(data.room)}catch(e){$('create-error').textContent=e.message}finally{$('create-submit').disabled=false}};
document.querySelectorAll('.close-dialog').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('show-members').onclick=()=>{const r=state.rooms.find(r=>r.id===room);if(!r)return;const list=$('members-list');list.replaceChildren();for(const id of r.members){const u=person(id),item=el('div','person'),copy=el('div','person-copy');copy.append(el('strong','',u.name+(id===state.me?' · Вы':'')),el('small','',u.login));item.append(avatar(u.name),copy);list.append(item)}$('members-dialog').showModal()};
document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh();markRead()}});
showConversation(Boolean(room));refresh();setInterval(refresh,3000);
})();
