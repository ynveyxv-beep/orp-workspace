'use strict';
const $=id=>document.getElementById(id);
const node=(tag,text='',cls='')=>Object.assign(document.createElement(tag),{textContent:text,className:cls});
const api=path=>new URL('api/'+path,location.href);
const storageKey='transcription-job:'+location.pathname;
const formats=new Set(['aac','m4a','mp3','wav','flac','ogg','opus','webm']);
const labels={discussion:'Что обсудили',decisions:'Что решили',tasks:'Кто за что отвечает'};
let job=null,review=null,editing=null,busy=false,pending=false,maxBytes=256*1024*1024,pdfBlob=null,pdfRevision=-1,pdfRequest=null,timer,epoch=0;
let pdfDocument=null,pdfPage=1,renderTask=null,renderGeneration=0,pdfModuleAttempt=0;
const participantFields = {name:'ФИО', position:'Должность', department:'Подразделение / модуль', organization:'Организация'};
const maxParticipants = 50;
let participantRoster = {revision:0, entries:[]}, participantRows = [], savingParticipants = false;
function message(text,error=false){$('status').hidden=!text;$('status').textContent=text;$('status').classList.toggle('error',error)}
function button(text,cls,action){const b=node('button',text,cls);b.type='button';b.onclick=action;b.disabled=pending||savingParticipants;return b}
function setBusy(value){busy=value;$('pick').disabled=value||pending||savingParticipants;$('file-input').disabled=$('pick').disabled}
async function request(path,body){
  const response=await fetch(api(path),body===undefined?{cache:'no-store'}:body===null?{method:'POST'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if([401,403].includes(response.status))throw new Error('Войдите в рабочую область ОРП и обновите страницу.');
  let result;try{result=await response.json()}catch{throw new Error('Сервис временно недоступен. Повторите попытку.')}
  if(!response.ok)throw new Error(result.error||'Не удалось выполнить запрос.');return result;
}
function participantEntries() {
  return participantRows.map(row => Object.fromEntries(Object.keys(participantFields).map(field =>
    [field, (row[field] || '').trim().replace(/\s+/g, ' ')]))).filter(row => Object.values(row).some(Boolean));
}
function participantsDirty() {
  return JSON.stringify(participantEntries()) !== JSON.stringify(participantRoster.entries);
}
function participantStatus(text, error = false) {
  $('participants-status').textContent = text;
  $('participants-status').classList.toggle('error', error);
}
function syncParticipantControls() {
  $('add-participant').disabled = savingParticipants || participantRows.length >= maxParticipants;
  $('save-participants').hidden = !job;
  $('save-participants').disabled = pending || savingParticipants || !participantsDirty();
}
function participantInputChanged() {
  participantStatus(participantsDirty() ? (job ? 'Есть несохранённые изменения.' : 'Список сохранится при загрузке записи.') : '');
  syncParticipantControls();
  syncPdfDownload();
}
function drawParticipants() {
  $('participants-rows').replaceChildren(...participantRows.map((row, index) => {
    const group = node('div', '', 'participant-row');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', `Участник ${index + 1}`);
    for (const [field, labelText] of Object.entries(participantFields)) {
      const label = node('label', labelText);
      const input = node('input');
      input.type = 'text';
      input.value = row[field] || '';
      input.maxLength = 150;
      input.name = field;
      input.autocomplete = 'off';
      input.disabled = savingParticipants;
      input.oninput = () => {
        row[field] = input.value;
        if (field === 'name' || row.name?.trim()) group.querySelector('[name="name"]').removeAttribute('aria-invalid');
        participantInputChanged();
      };
      label.append(input);
      group.append(label);
    }
    const remove = node('button', 'Удалить', 'outline');
    remove.type = 'button';
    remove.disabled = savingParticipants;
    remove.setAttribute('aria-label', `Удалить участника ${index + 1}`);
    remove.onclick = () => {
      participantRows.splice(index, 1);
      drawParticipants();
      participantInputChanged();
      ($('participants-rows').children[index]?.querySelector('input') || $('add-participant')).focus();
    };
    group.append(remove);
    return group;
  }));
  syncParticipantControls();
}
async function saveParticipants() {
  if (!job || !participantsDirty() || savingParticipants || pending) return;
  const entries = participantEntries();
  const incomplete = participantRows.findIndex(row => !row.name?.trim() && Object.values(row).some(value => value.trim()));
  if (incomplete >= 0) {
    const input = $('participants-rows').children[incomplete].querySelector('[name="name"]');
    input.setAttribute('aria-invalid', 'true');
    participantStatus('Укажите ФИО участника или удалите строку.', true);
    focusElement(input);
    return;
  }
  const id = job.id, generation = epoch;
  savingParticipants = true;
  setBusy(busy);
  participantStatus('Сохраняем участников…');
  for (const element of $('participants-rows').querySelectorAll('input, button')) element.disabled = true;
  syncParticipantControls();
  if (review) renderReview();
  syncPdfDownload();
  try {
    const result = await request(`jobs/${id}/participants`, {revision:participantRoster.revision, entries});
    if (generation !== epoch) return;
    participantRoster = result.participants;
    participantRows = structuredClone(participantRoster.entries);
    if (result.review && (!review || result.review.revision > review.revision)) review = result.review;
    participantStatus('Список участников сохранён.');
  } catch (error) {
    if (generation === epoch) participantStatus(error.message, true);
  } finally {
    if (generation === epoch) {
      savingParticipants = false;
      setBusy(busy);
      drawParticipants();
      if (review) renderReview();
      syncPdfDownload();
    }
  }
}
function clearPdf(){
  renderGeneration++;renderTask?.cancel();renderTask=null;if(pdfDocument)pdfDocument.loadingTask.destroy().catch(()=>{});pdfDocument=null;
  if ($('pdf-dialog').open) $('pdf-dialog').close();
  $('expand-pdf').hidden = true;
  pdfRequest=null;pdfBlob=null;pdfRevision=-1;$('pdf-rendered').hidden=true;$('pdf-canvas').removeAttribute('data-ready');$('pdf-placeholder').hidden=false;$('download-pdf').disabled=true;$('retry-pdf').hidden=true;
}
async function renderPdfPage(number){
  if(!pdfDocument)return;const document=pdfDocument,generation=++renderGeneration;
  if(renderTask){const old=renderTask;renderTask=null;old.cancel();await old.promise.catch(()=>{})}
  const page=await document.getPage(number);if(document!==pdfDocument||generation!==renderGeneration)return;
  const paneWidth = $('pdf-rendered').clientWidth;
  const scale = $('pdf-dialog').open && paneWidth
    ? Math.max(1, paneWidth / page.getViewport({scale:1}).width)
    : 1.6;
  const viewport=page.getViewport({scale:scale*Math.min(devicePixelRatio||1,2)}),canvas=$('pdf-canvas');canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);
  renderTask=page.render({canvasContext:canvas.getContext('2d'),viewport});
  try{await renderTask.promise}catch(error){if(error.name==='RenderingCancelledException')return;throw error}
  if(document!==pdfDocument||generation!==renderGeneration)return;
  renderTask=null;pdfPage=number;canvas.dataset.ready=String(pdfRevision);$('pdf-page').textContent=number+' / '+document.numPages;$('pdf-prev').disabled=number<=1;$('pdf-next').disabled=number>=document.numPages;
}
function allConfirmed(){return review&&Object.values(review.sections).every(s=>s.confirmed)}

function showGuide(title, text, label, action) {
  $('workflow-guide').hidden = false;
  if ($('guide-title').textContent !== title) $('guide-title').textContent = title;
  if ($('guide-text').textContent !== text) $('guide-text').textContent = text;
  $('guide-action').hidden = !action;
  $('guide-action').textContent = label || '';
  $('guide-action').onclick = action || null;
}

function focusElement(element) {
  if (!element) return;
  element.focus({preventScroll:true});
  element.scrollIntoView({block:'center', behavior:'smooth'});
}

function updateGuide() {
  if (job?.state !== 'done' || !job.text?.trim()) {
    $('workflow-guide').hidden = true;
  } else if (!review) {
    showGuide('Расшифровка готова', 'Текст с таймкодами уже доступен.', 'Открыть текст', () => {
      $('transcript-panel').open = true;
      focusElement($('transcript-panel').querySelector('summary'));
    });
  } else if (editing) {
    showGuide('Редактирование свода', 'Сохраните правки и подтвердите раздел.');
  } else {
    const next = Object.keys(labels).find(key => !review.sections[key].confirmed);
    if (next) {
      showGuide('Свод готов к проверке', `Проверьте раздел «${labels[next]}» и нажмите «Подтвердить».`,
        'К разделу', () => focusElement(document.querySelector(`[data-section="${next}"] .confirm`)));
    } else if (participantsDirty()) {
      showGuide('Список участников изменён', 'Сохраните список, чтобы обновить итоговый PDF.',
        'К участникам', () => focusElement($('save-participants')));
    } else if (!$('download-pdf').disabled) {
      showGuide('Итоговый PDF готов', 'Все разделы подтверждены.', 'Скачать PDF', () => $('download-pdf').click());
    } else {
      showGuide('Все разделы подтверждены', 'Готовим итоговый PDF для скачивания.');
    }
  }
}

function busyLabel(text){$('empty-label').textContent=text;message(text)}
function fileDisplay(name,label){
  document.querySelector('.upload').classList.add('has-file');$('upload-plus').hidden=true;$('file-formats').hidden=false;$('file-formats').textContent=label;$('limits').hidden=true;$('file-name').textContent=name;$('pick').textContent='Заменить файл';
}
async function selectFile(file){
  if(busy||pending||savingParticipants||!file)return;
  if(!formats.has(file.name.split('.').pop().toLowerCase())){message('Выберите аудиофайл AAC, M4A, MP3, WAV, FLAC, OGG, OPUS или WebM.',true);return}
  if(!file.size||file.size>maxBytes){message('Файл пустой или превышает допустимый размер.',true);return}
  if(review&&!confirm('Загрузить новую запись? Текущий свод останется на сервере до истечения срока хранения.'))return;
  if (job) {
    participantRoster = {revision:0, entries:[]};
    participantRows = [];
    participantStatus('');
  }
  const generation=++epoch;clearTimeout(timer);sessionStorage.removeItem(storageKey);review=null;editing=null;job=null;clearPdf();$('review').hidden=true;$('empty').hidden=false;$('retry').hidden=true;$('transcript-panel').hidden=true;$('pdf-draft').hidden=true;$('pdf-empty').hidden=false;$('preview-badge').hidden=true;$('pdf-download-hint').hidden=true;
  drawParticipants();
  updateGuide();
  fileDisplay(file.name,'Загружаем аудиозапись…');setBusy(true);busyLabel('Загружаем аудиозапись…');$('progress').hidden=false;$('progress').value=0;
  const xhr=new XMLHttpRequest();xhr.open('POST',api('jobs'));xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.setRequestHeader('X-Filename',encodeURIComponent(file.name));
  xhr.upload.onprogress=e=>{if(e.lengthComputable)$('progress').value=100*e.loaded/e.total};
  xhr.onerror=()=>{if(generation!==epoch)return;setBusy(false);$('progress').hidden=true;message('Загрузка прервалась. Проверьте соединение и выберите файл повторно.',true)};
  xhr.onload=()=>{
    if(generation!==epoch)return;$('progress').hidden=true;
    let result;try{result=JSON.parse(xhr.responseText)}catch{result={error:'Сервис временно недоступен.'}}
    if(xhr.status!==202){setBusy(false);message([401,403].includes(xhr.status)?'Войдите в ОРП и обновите страницу.':result.error||'Не удалось загрузить файл.',true);return}
    job=result;sessionStorage.setItem(storageKey,job.id);syncParticipantControls();saveParticipants();poll(job.id,generation);
  };xhr.send(file);
}
async function poll(id,generation=epoch){
  if(generation!==epoch)return;
  try{
    const next=await request('jobs/'+id);if(generation!==epoch)return;job=next;
    if (!savingParticipants && !participantsDirty() && next.participants?.revision > participantRoster.revision) {
      participantRoster = next.participants;
      participantRows = structuredClone(participantRoster.entries);
      participantStatus('Список участников сохранён.');
      drawParticipants();
    }
    syncParticipantControls();
    fileDisplay(job.name,{queued:'В очереди на обработку',processing:'Распознаём запись…',done:'Аудиофайл обработан',failed:'Обработка не завершена'}[job.state]);
    if(job.state==='failed'){setBusy(false);message(job.error||'Не удалось обработать запись.',true);return}
    if(job.state!=='done'){busyLabel(job.state==='queued'?'Запись в очереди. Обработка начнётся автоматически.':'Распознаём запись…');timer=setTimeout(()=>poll(id,generation),2000);return}
    if(!job.text?.trim()){setBusy(false);busyLabel('В записи не обнаружена речь. Выберите другую запись.');return}
    $('transcript').value=job.timed_text||job.text;$('transcript-panel').hidden=false;
    updateGuide();
    if(job.protocol_state==='done'){
      const result=await request('jobs/'+id+'/review');if(generation!==epoch)return;
      if (!review || result.revision >= review.revision) review=result;
      setBusy(false);message('');renderReview();return;
    }
    if(job.protocol_state==='failed'){setBusy(false);message(job.protocol_error||'Не удалось сформировать краткий свод.',true);$('retry').hidden=false;$('empty-label').textContent='Не удалось сформировать краткий свод';return}
    if(job.protocol_state==='idle'||!job.protocol_state){await request('jobs/'+id+'/protocol',null);if(generation!==epoch)return}
    busyLabel('Формируем краткий свод по записи…');timer=setTimeout(()=>poll(id,generation),2000);
  }catch(error){
    if(generation!==epoch)return;setBusy(false);message(error.message,true);$('empty-label').textContent='Не удалось получить состояние записи';$('retry').hidden=false;
  }
}
function evidenceView(item) {
  if (!item.sources?.length) return null;
  const details = node('details', '', 'entry-sources');
  details.append(node('summary', 'Фрагменты и время'));
  for (const source of item.sources) {
    const block = node('div', '', 'entry-source');
    if (source.time) block.append(node('span', source.time, 'source-time'));
    block.append(node('p', source.text));
    details.append(block);
  }
  return details;
}

function entryView(item,key){
  const entry=node('div','','entry');entry.append(node('strong',item.title));if(item.description)entry.append(node('p',item.description));
  if(key==='tasks'){
    const meta=node('div','','entry-meta');for(const [title,value] of [['Ответственный',item.owner],['Срок',item.deadline]]){const box=node('div');box.append(node('small',title),node('span',value||'Не указан'));meta.append(box)}entry.append(meta);
  }
  const evidence = evidenceView(item);
  if (evidence) entry.append(evidence);
  return entry;
}
function renderReview(){
  if(!review)return;$('empty').hidden=true;const root=$('review');root.hidden=false;root.replaceChildren(node('p','КРАТКИЙ СВОД','eyebrow'),node('h3',review.meeting?.topic||review.title));
  for(const key of Object.keys(labels)){
    const section=node('section','','review-section');section.dataset.section=key;
    const head=node('div','','section-heading');head.append(node('h4',labels[key]));
    const value=review.sections[key];if(value.confirmed&&editing?.key!==key)head.append(node('span','Подтверждено','badge approved'));section.append(head);
    if(editing?.key===key){renderEditor(section,key)}else{
      if(!value.entries.length)section.append(node('p','Не зафиксировано.','no-entries'));
      value.entries.forEach(item=>section.append(entryView(item,key)));
      const actions=node('div','','section-actions');actions.append(button('Редактировать','outline',()=>{editing={key,entries:structuredClone(value.entries)};renderReview()}));
      if(!value.confirmed)actions.append(button('Подтвердить','confirm',()=>saveSection(key,value.entries,true)));section.append(actions);
    }root.append(section);
  }updatePreview();
}
function renderEditor(section,key){
  const form=node('form'),entries=node('div');
  function draw(){entries.replaceChildren();editing.entries.forEach((item,index)=>{
    const box=node('div','','entry-edit');
    function field(title,name,type='text'){
      const label=node('label',title),input=node(type==='textarea'?'textarea':'input');
      if(type!=='textarea')input.type='text';else input.rows=2;
      input.value=item[name]||'';input.maxLength=['owner','deadline'].includes(name)?200:name==='title'?4000:10000;input.required=name==='title';
      input.placeholder=name==='owner'?'Укажите ответственного':name==='deadline'?'Дата или срок из записи':'';
      input.oninput=()=>{item[name]=input.value};label.append(input);return label;
    }
    box.append(field(key==='tasks'?'Поручение':'Текст пункта','title','textarea'));
    if(key!=='tasks'||item.description)box.append(field('Описание','description','textarea'));
    if(key==='tasks'){const meta=node('div','','entry-meta');meta.append(field('Ответственный','owner'),field('Срок','deadline'));box.append(meta)}
    const evidence = evidenceView(item);
    if (evidence) box.append(evidence);
    const remove=button('Удалить пункт','remove',()=>{editing.entries.splice(index,1);draw()});remove.setAttribute('aria-label','Удалить пункт '+(index+1));box.append(remove);entries.append(box);
  })}draw();form.append(entries);
  const actions=node('div','','edit-actions'),right=node('div','','section-actions'),save=node('button','Сохранить','primary');save.type='submit';save.disabled=pending||savingParticipants;
  actions.append(button(key==='tasks'?'+ Добавить поручение':'+ Добавить пункт','soft',()=>{if(editing.entries.length>=100){message('Допустимо не больше 100 пунктов.',true);return}editing.entries.push({title:'',description:'',owner:'',deadline:''});draw();entries.lastElementChild?.querySelector('textarea')?.focus()}));
  right.append(button('Отмена','outline',()=>{editing=null;renderReview()}),save);actions.append(right);form.append(actions);section.append(form);
  form.onsubmit=e=>{e.preventDefault();saveSection(key,editing.entries,false)};
}
async function saveSection(key,entries,confirmed){
  if(pending||savingParticipants)return;pending=true;setBusy(busy);syncParticipantControls();message('');renderReview();const id=job.id,generation=epoch;
  try{
    const editable = entries.map(({sources, ...item}) => item);
    const result=await request('jobs/'+id+'/review',{revision:review.revision,section:key,entries:editable,confirmed});
    if(generation!==epoch)return;review=result;editing=null;
  }catch(error){if(generation===epoch)message(error.message,true)}
  finally{if(generation===epoch){pending=false;setBusy(busy);syncParticipantControls();renderReview()}}
}
function syncPdfDownload() {
  $('download-pdf').disabled = !(allConfirmed() && !editing && !pending && !savingParticipants && !participantsDirty() && pdfBlob && pdfRevision === review.revision);
  updateGuide();
}

async function updatePreview() {
  $('pdf-empty').hidden = !!review;
  $('pdf-draft').hidden = !review;
  syncPdfDownload();
  if (!review) return;

  const draft = !allConfirmed();
  const sections = Object.values(review.sections);
  const confirmed = sections.filter(section => section.confirmed).length;
  $('pdf-title').textContent = review.meeting?.topic || review.title;
  $('preview-badge').hidden = !draft && !editing;
  $('preview-badge').textContent = editing ? 'Сохранённая версия' : 'Черновик';
  $('pdf-download-hint').hidden = !draft;
  $('pdf-download-hint').textContent = `Подтверждено ${confirmed} из ${sections.length}. Подтвердите остальные разделы, чтобы скачать итоговый PDF.`;
  if (editing || pending) return;

  const id = job.id;
  const revision = review.revision;
  if (pdfRequest?.revision === revision || (pdfRevision === revision && pdfDocument)) return;
  if (pdfRevision !== revision) clearPdf();
  const request = {revision};
  pdfRequest = request;
  const isCurrent = () => pdfRequest === request && job?.id === id && review?.revision === revision;
  $('retry-pdf').hidden = true;
  $('pdf-preview-note').textContent = 'Готовим предпросмотр…';

  try {
    if (!pdfBlob) {
      const query = new URLSearchParams({revision: String(revision)});
      if (draft) query.set('preview', '1');
      const response = await fetch(api(`jobs/${id}/pdf?${query}`), {cache: 'no-store'});
      if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(error?.error || 'Не удалось сформировать PDF.');
      }
      if (!response.headers.get('Content-Type')?.includes('application/pdf')) {
        throw new Error('Сервис вернул ответ вместо PDF.');
      }
      const blob = await response.blob();
      if (!isCurrent()) return;
      pdfBlob = blob;
      pdfRevision = revision;
      syncPdfDownload();
    }

    const data = new Uint8Array(await pdfBlob.arrayBuffer());
    const pdfjs = await import(`./vendor/pdf.min.mjs?attempt=${pdfModuleAttempt}`).catch(error => {
      pdfModuleAttempt++;
      throw error;
    });
    if (!isCurrent()) return;
    pdfjs.GlobalWorkerOptions.workerSrc = new URL('vendor/pdf.worker.min.mjs', location.href).href;
    const loaded = await pdfjs.getDocument({data, isEvalSupported: false, useSystemFonts: false}).promise;
    if (!isCurrent()) {
      await loaded.loadingTask.destroy();
      return;
    }
    pdfDocument = loaded;
    await renderPdfPage(1);
    if (!isCurrent()) return;
    $('pdf-rendered').hidden = false;
    $('pdf-placeholder').hidden = true;
    $('expand-pdf').hidden = false;
    $('expand-pdf').hidden = false;
  } catch (error) {
    if (!isCurrent()) return;
    if (pdfDocument) pdfDocument.loadingTask.destroy().catch(() => {});
    pdfDocument = null;
    $('pdf-preview-note').textContent = pdfBlob ? 'Не удалось показать предпросмотр.' : error.message;
    $('retry-pdf').hidden = false;
  } finally {
    if (pdfRequest === request) pdfRequest = null;
  }
}
function download(blob,name){const url=URL.createObjectURL(blob),link=node('a');link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),2000)}

function redrawPreview() {
  renderPdfPage(pdfPage).catch(() => message('Не удалось показать страницу PDF.', true));
}

function expandPdf() {
  const dialog = $('pdf-dialog');
  if (!pdfDocument || $('pdf-rendered').hidden || dialog.open) return;
  $('pdf-expanded-content').append($('pdf-rendered'));
  dialog.showModal();
  redrawPreview();
}

$('expand-pdf').onclick = expandPdf;
$('pdf-canvas').ondblclick = () => $('pdf-dialog').open ? $('pdf-dialog').close() : expandPdf();
$('close-pdf').onclick = () => $('pdf-dialog').close();
$('pdf-dialog').onclick = event => { if (event.target === event.currentTarget) event.currentTarget.close(); };
$('pdf-dialog').onclose = () => {
  $('pdf-rendered-home').append($('pdf-rendered'));
  redrawPreview();
  if (!$('expand-pdf').hidden) $('expand-pdf').focus({preventScroll:true});
};
$('download-pdf').onclick=()=>{if(!$('download-pdf').disabled)download(pdfBlob,review.title+'.pdf')};
$('retry-pdf').onclick=updatePreview;
$('pdf-prev').onclick=()=>renderPdfPage(pdfPage-1).catch(error=>message('Не удалось показать страницу PDF.',true));
$('pdf-next').onclick=()=>renderPdfPage(pdfPage+1).catch(error=>message('Не удалось показать страницу PDF.',true));
$('download-text').onclick=()=>download(new Blob([$('transcript').value],{type:'text/plain;charset=utf-8'}),job.name.replace(/\.[^.]+$/,'')+'.txt');
$('pick').onclick=()=>$('file-input').click();$('file-input').onchange=()=>{selectFile($('file-input').files[0]);$('file-input').value=''};
for(const name of ['dragenter','dragover'])$('drop-zone').addEventListener(name,e=>{e.preventDefault();if(!busy)$('drop-zone').classList.add('dragging')});
$('drop-zone').addEventListener('dragleave',e=>{if(!$('drop-zone').contains(e.relatedTarget))$('drop-zone').classList.remove('dragging')});
$('drop-zone').addEventListener('drop',e=>{e.preventDefault();$('drop-zone').classList.remove('dragging');selectFile(e.dataTransfer.files[0])});
$('retry').onclick=async()=>{if(!job)return;setBusy(true);$('retry').hidden=true;if(job.protocol_state==='failed'){try{await request('jobs/'+job.id+'/protocol',null);job.protocol_state='queued'}catch(error){setBusy(false);message(error.message,true);$('retry').hidden=false;return}}poll(job.id)};
$('add-participant').onclick = () => {
  participantRows.push({});
  drawParticipants();
  $('participants-rows').lastElementChild.querySelector('input').focus();
};
$('participants-form').onsubmit = event => {event.preventDefault();saveParticipants()};
window.addEventListener('beforeunload',event=>{if(editing||participantsDirty()){event.preventDefault();event.returnValue=''}});
request('limits').then(limits=>{maxBytes=limits.maxBytes;$('limits').textContent='До '+Math.round(maxBytes/1024/1024)+' МБ и '+limits.maxHours+' часов'}).catch(error=>message(error.message,true));
const previous=sessionStorage.getItem(storageKey);if(previous&&/^[A-Za-z0-9_-]{32}$/.test(previous)){setBusy(true);busyLabel('Проверяем состояние записи…');poll(previous)}
