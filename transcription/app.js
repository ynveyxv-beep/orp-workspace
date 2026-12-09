'use strict';
const $=id=>document.getElementById(id);
const node=(tag,text='',cls='')=>Object.assign(document.createElement(tag),{textContent:text,className:cls});
const api=path=>new URL('api/'+path,location.href);
const storageKey='transcription-job:'+location.pathname;
const formats=new Set(['aac','m4a','mp3','wav','flac','ogg','opus','webm']);
const labels={discussion:'Что обсудили',decisions:'Что решили',tasks:'Кто за что отвечает'};
let job=null,review=null,editing=null,busy=false,pending=false,maxBytes=256*1024*1024,pdfBlob=null,pdfUrl=null,pdfRevision=-1,timer,epoch=0;
let pdfDocument=null,pdfPage=1,renderTask=null,renderGeneration=0;
function message(text,error=false){$('status').hidden=!text;$('status').textContent=text;$('status').classList.toggle('error',error)}
function button(text,cls,action){const b=node('button',text,cls);b.type='button';b.onclick=action;b.disabled=pending;return b}
function setBusy(value){busy=value;$('pick').disabled=value;$('file-input').disabled=value}
async function request(path,body){
  const response=await fetch(api(path),body===undefined?{cache:'no-store'}:body===null?{method:'POST'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if([401,403].includes(response.status))throw new Error('Войдите в рабочую область ОРП и обновите страницу.');
  let result;try{result=await response.json()}catch{throw new Error('Сервис временно недоступен. Повторите попытку.')}
  if(!response.ok)throw new Error(result.error||'Не удалось выполнить запрос.');return result;
}
function clearPdf(){
  renderGeneration++;renderTask?.cancel();renderTask=null;if(pdfDocument)pdfDocument.loadingTask.destroy().catch(()=>{});pdfDocument=null;
  if(pdfUrl)URL.revokeObjectURL(pdfUrl);pdfBlob=null;pdfUrl=null;pdfRevision=-1;$('pdf-rendered').hidden=true;$('pdf-canvas').removeAttribute('data-ready');$('pdf-placeholder').hidden=false;$('download-pdf').disabled=true;
}
async function renderPdfPage(number){
  if(!pdfDocument)return;const document=pdfDocument,generation=++renderGeneration;
  if(renderTask){const old=renderTask;renderTask=null;old.cancel();await old.promise.catch(()=>{})}
  const page=await document.getPage(number);if(document!==pdfDocument||generation!==renderGeneration)return;
  const viewport=page.getViewport({scale:1.6*Math.min(devicePixelRatio||1,2)}),canvas=$('pdf-canvas');canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);
  renderTask=page.render({canvasContext:canvas.getContext('2d'),viewport});
  try{await renderTask.promise}catch(error){if(error.name==='RenderingCancelledException')return;throw error}
  if(document!==pdfDocument||generation!==renderGeneration)return;
  renderTask=null;pdfPage=number;canvas.dataset.ready=String(pdfRevision);$('pdf-page').textContent=number+' / '+document.numPages;$('pdf-prev').disabled=number<=1;$('pdf-next').disabled=number>=document.numPages;
}
function allConfirmed(){return review&&Object.values(review.sections).every(s=>s.confirmed)}
function busyLabel(text){$('empty-label').textContent=text;message(text)}
function fileDisplay(name,label){
  document.querySelector('.upload').classList.add('has-file');$('upload-plus').hidden=true;$('file-formats').hidden=false;$('file-formats').textContent=label;$('limits').hidden=true;$('file-name').textContent=name;$('pick').textContent='Заменить файл';
}
async function selectFile(file){
  if(busy||pending||!file)return;
  if(!formats.has(file.name.split('.').pop().toLowerCase())){message('Выберите аудиофайл AAC, M4A, MP3, WAV, FLAC, OGG, OPUS или WebM.',true);return}
  if(!file.size||file.size>maxBytes){message('Файл пустой или превышает допустимый размер.',true);return}
  if(review&&!confirm('Загрузить новую запись? Текущий свод останется на сервере до истечения срока хранения.'))return;
  const generation=++epoch;clearTimeout(timer);sessionStorage.removeItem(storageKey);review=null;editing=null;job=null;clearPdf();$('review').hidden=true;$('empty').hidden=false;$('retry').hidden=true;$('transcript-panel').hidden=true;$('pdf-draft').hidden=true;$('pdf-empty').hidden=false;
  fileDisplay(file.name,'Загружаем аудиозапись…');setBusy(true);busyLabel('Загружаем аудиозапись…');$('progress').hidden=false;$('progress').value=0;
  const xhr=new XMLHttpRequest();xhr.open('POST',api('jobs'));xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.setRequestHeader('X-Filename',encodeURIComponent(file.name));
  xhr.upload.onprogress=e=>{if(e.lengthComputable)$('progress').value=100*e.loaded/e.total};
  xhr.onerror=()=>{if(generation!==epoch)return;setBusy(false);$('progress').hidden=true;message('Загрузка прервалась. Проверьте соединение и выберите файл повторно.',true)};
  xhr.onload=()=>{
    if(generation!==epoch)return;$('progress').hidden=true;
    let result;try{result=JSON.parse(xhr.responseText)}catch{result={error:'Сервис временно недоступен.'}}
    if(xhr.status!==202){setBusy(false);message([401,403].includes(xhr.status)?'Войдите в ОРП и обновите страницу.':result.error||'Не удалось загрузить файл.',true);return}
    job=result;sessionStorage.setItem(storageKey,job.id);poll(job.id,generation);
  };xhr.send(file);
}
async function poll(id,generation=epoch){
  if(generation!==epoch)return;
  try{
    const next=await request('jobs/'+id);if(generation!==epoch)return;job=next;
    fileDisplay(job.name,{queued:'В очереди на обработку',processing:'Распознаём запись…',done:'Аудиофайл обработан',failed:'Обработка не завершена'}[job.state]);
    if(job.state==='failed'){setBusy(false);message(job.error||'Не удалось обработать запись.',true);return}
    if(job.state!=='done'){busyLabel(job.state==='queued'?'Запись в очереди. Обработка начнётся автоматически.':'Распознаём запись…');timer=setTimeout(()=>poll(id,generation),2000);return}
    if(!job.text?.trim()){setBusy(false);busyLabel('В записи не обнаружена речь. Выберите другую запись.');return}
    $('transcript').value=job.text;$('transcript-panel').hidden=false;
    if(job.protocol_state==='done'){
      const result=await request('jobs/'+id+'/review');if(generation!==epoch)return;
      review=result;setBusy(false);message('');renderReview();return;
    }
    if(job.protocol_state==='failed'){setBusy(false);message(job.protocol_error||'Не удалось сформировать краткий свод.',true);$('retry').hidden=false;$('empty-label').textContent='Не удалось сформировать краткий свод';return}
    if(job.protocol_state==='idle'||!job.protocol_state){await request('jobs/'+id+'/protocol',null);if(generation!==epoch)return}
    busyLabel('Формируем краткий свод по записи…');timer=setTimeout(()=>poll(id,generation),2000);
  }catch(error){
    if(generation!==epoch)return;setBusy(false);message(error.message,true);$('empty-label').textContent='Не удалось получить состояние записи';$('retry').hidden=false;
  }
}
function entryView(item,key){
  const entry=node('div','','entry');entry.append(node('strong',item.title));if(item.description)entry.append(node('p',item.description));
  if(key==='tasks'){
    const meta=node('div','','entry-meta');for(const [title,value] of [['Ответственный',item.owner],['Срок',item.deadline]]){const box=node('div');box.append(node('small',title),node('span',value||'Не указан'));meta.append(box)}entry.append(meta);
  }return entry;
}
function renderReview(){
  if(!review)return;$('empty').hidden=true;const root=$('review');root.hidden=false;root.replaceChildren(node('p','КРАТКИЙ СВОД','eyebrow'),node('h3',review.title));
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
    const remove=button('Удалить пункт','remove',()=>{editing.entries.splice(index,1);draw()});remove.setAttribute('aria-label','Удалить пункт '+(index+1));box.append(remove);entries.append(box);
  })}draw();form.append(entries);
  const actions=node('div','','edit-actions'),right=node('div','','section-actions'),save=node('button','Сохранить','primary');save.type='submit';save.disabled=pending;
  actions.append(button(key==='tasks'?'+ Добавить поручение':'+ Добавить пункт','soft',()=>{if(editing.entries.length>=100){message('Допустимо не больше 100 пунктов.',true);return}editing.entries.push({title:'',description:'',owner:'',deadline:''});draw();entries.lastElementChild?.querySelector('textarea')?.focus()}));
  right.append(button('Отмена','outline',()=>{editing=null;renderReview()}),save);actions.append(right);form.append(actions);section.append(form);
  form.onsubmit=e=>{e.preventDefault();saveSection(key,editing.entries,false)};
}
async function saveSection(key,entries,confirmed){
  if(pending)return;pending=true;$('pick').disabled=true;message('');renderReview();const id=job.id,generation=epoch;
  try{
    const result=await request('jobs/'+id+'/review',{revision:review.revision,section:key,entries,confirmed});
    if(generation!==epoch)return;review=result;editing=null;
  }catch(error){if(generation===epoch)message(error.message,true)}
  finally{if(generation===epoch){pending=false;$('pick').disabled=busy;renderReview()}}
}
async function updatePreview(){
  $('pdf-empty').hidden=!!review;$('pdf-draft').hidden=!review;if(review)$('pdf-title').textContent=review.title;
  const ready=allConfirmed()&&!editing&&!pending;$('download-pdf').disabled=!ready||pdfRevision!==review?.revision;
  $('preview-badge').hidden=!editing;$('preview-badge').textContent='До сохранения';
  if(!ready){if(!allConfirmed())clearPdf();return}
  if(pdfRevision===review.revision)return;
  const id=job.id,revision=review.revision,generation=epoch;
  try{
    const response=await fetch(api('jobs/'+id+'/pdf?revision='+revision),{cache:'no-store'});
    if(!response.ok){let error;try{error=(await response.json()).error}catch{}throw new Error(error||'Не удалось сформировать PDF.')}
    const blob=await response.blob();if(generation!==epoch||review.revision!==revision||editing)return;
    const pdfjs=await import('./vendor/pdf.min.mjs');pdfjs.GlobalWorkerOptions.workerSrc=new URL('vendor/pdf.worker.min.mjs',location.href).href;
    const loaded=await pdfjs.getDocument({data:new Uint8Array(await blob.arrayBuffer()),isEvalSupported:false,useSystemFonts:false}).promise;
    if(generation!==epoch||review.revision!==revision||editing){await loaded.loadingTask.destroy();return}
    if(pdfDocument)await pdfDocument.loadingTask.destroy();pdfDocument=loaded;pdfBlob=blob;pdfRevision=revision;
    await renderPdfPage(1);
    $('pdf-rendered').hidden=false;$('pdf-placeholder').hidden=true;$('download-pdf').disabled=false;
  }catch(error){if(generation===epoch)message(error.message,true)}
}
function download(blob,name){const url=URL.createObjectURL(blob),link=node('a');link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),2000)}
$('download-pdf').onclick=()=>{if(pdfBlob&&allConfirmed()&&!editing)download(pdfBlob,review.title+'.pdf')};
$('pdf-prev').onclick=()=>renderPdfPage(pdfPage-1).catch(error=>message('Не удалось показать страницу PDF.',true));
$('pdf-next').onclick=()=>renderPdfPage(pdfPage+1).catch(error=>message('Не удалось показать страницу PDF.',true));
$('download-text').onclick=()=>download(new Blob([job.text],{type:'text/plain;charset=utf-8'}),job.name.replace(/\.[^.]+$/,'')+'.txt');
$('pick').onclick=()=>$('file-input').click();$('file-input').onchange=()=>{selectFile($('file-input').files[0]);$('file-input').value=''};
for(const name of ['dragenter','dragover'])$('drop-zone').addEventListener(name,e=>{e.preventDefault();if(!busy)$('drop-zone').classList.add('dragging')});
$('drop-zone').addEventListener('dragleave',e=>{if(!$('drop-zone').contains(e.relatedTarget))$('drop-zone').classList.remove('dragging')});
$('drop-zone').addEventListener('drop',e=>{e.preventDefault();$('drop-zone').classList.remove('dragging');selectFile(e.dataTransfer.files[0])});
$('retry').onclick=async()=>{if(!job)return;setBusy(true);$('retry').hidden=true;if(job.protocol_state==='failed'){try{await request('jobs/'+job.id+'/protocol',null);job.protocol_state='queued'}catch(error){setBusy(false);message(error.message,true);$('retry').hidden=false;return}}poll(job.id)};
window.addEventListener('beforeunload',event=>{if(editing){event.preventDefault();event.returnValue=''}});
request('limits').then(limits=>{maxBytes=limits.maxBytes;$('limits').textContent='До '+Math.round(maxBytes/1024/1024)+' МБ и '+limits.maxHours+' часов'}).catch(error=>message(error.message,true));
const previous=sessionStorage.getItem(storageKey);if(previous&&/^[A-Za-z0-9_-]{32}$/.test(previous)){setBusy(true);busyLabel('Проверяем состояние записи…');poll(previous)}
