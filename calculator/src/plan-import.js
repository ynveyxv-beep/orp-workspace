function xlsxReader(buffer) {
  const bytes=new Uint8Array(buffer);
  const zip=new DataView(buffer);
  const u16=i=>zip.getUint16(i,true);
  const u32=i=>zip.getUint32(i,true);
  const utf8=new TextDecoder();
  let end=bytes.length-22;
  for (;end>=Math.max(0,bytes.length-65557);end--) {
    if(u32(end)===0x06054b50 && end+22+u16(end+20)===bytes.length) break;
  }
  if(end<Math.max(0,bytes.length-65557)) throw new Error('Файл не распознан как .xlsx.');
  const entries=new Map();
  let pos=u32(end+16);
  for(let i=0;i<u16(end+10);i++) {
    if(u32(pos)!==0x02014b50) throw new Error('Структура .xlsx повреждена.');
    const nameLen=u16(pos+28);
    const name=utf8.decode(bytes.subarray(pos+46,pos+46+nameLen));
    entries.set(name,{method:u16(pos+10),compressed:u32(pos+20),size:u32(pos+24),offset:u32(pos+42)});
    pos+=46+nameLen+u16(pos+30)+u16(pos+32);
  }
  return async name=>{
    const entry=entries.get(name);
    if(!entry) return null;
    const {method,compressed,size,offset}=entry;
    if(size>8_000_000 || u32(offset)!==0x04034b50) throw new Error('Лист слишком велик или повреждён.');
    const start=offset+30+u16(offset+26)+u16(offset+28);
    const data=bytes.subarray(start,start+compressed);
    let result;
    if(method===0) result=data;
    else if(method===8) {
      const reader=new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
      const chunks=[];
      let length=0;
      while(true) {
        const {done,value}=await reader.read();
        if(done) break;
        length+=value.length;
        if(length>8_000_000 || length>size) {
          await reader.cancel();
          throw new Error('Лист слишком велик или повреждён.');
        }
        chunks.push(value);
      }
      result=new Uint8Array(await new Blob(chunks).arrayBuffer());
    } else throw new Error('Этот способ сжатия .xlsx не поддерживается.');
    if(result.length!==size) throw new Error('Структура .xlsx повреждена.');
    const doc=new DOMParser().parseFromString(utf8.decode(result),'application/xml');
    if(doc.querySelector('parsererror')) throw new Error('Структура .xlsx повреждена.');
    return doc;
  };
}
const tags=(node,name)=>Array.from(node.getElementsByTagNameNS('*',name));
const textRuns=node=>tags(node,'t').map(t=>t.textContent).join('');

async function importPlan(file){
 if(!file||!/\.xlsx$/i.test(file.name)||file.size>10000000)throw Error('Выберите .xlsx размером до 10 МБ');
 const read=xlsxReader(await file.arrayBuffer()),ss=await read('xl/sharedStrings.xml');
 const strings=ss?tags(ss,'si').map(textRuns):[];
 const workbook=await read('xl/workbook.xml'),rels=await read('xl/_rels/workbook.xml.rels');
 if(!workbook||!rels)throw Error('Нет структуры книги');
 const paths=new Map(tags(rels,'Relationship').map(r=>[r.getAttribute('Id'),r.getAttribute('Target')])),next={};
 for(const sheet of tags(workbook,'sheet')){
  const name=sheet.getAttribute('name'),target=paths.get(sheet.getAttribute('r:id'));
  if(!target||target.includes('..'))throw Error('Некорректная ссылка на лист');
  const path=target.startsWith('/')?target.slice(1):'xl/'+target,doc=await read(path);if(!doc)throw Error('Лист не найден: '+name);
  const cells={};for(const c of tags(doc,'c')){const address=c.getAttribute('r'),f=tags(c,'f')[0],v=tags(c,'v')[0],type=c.getAttribute('t');let value=v?.textContent??null;
   if(f?.getAttribute('t')==='shared')throw Error('Книга содержит общие формулы. Пересохраните её без сжатия общих формул.');
   if(type==='s')value=strings[Number(value)];else if(type==='inlineStr')value=textRuns(c);else if(value!==null&&type!=='e')value=Number(value);
   if(value!==null||f)cells[address]={value,...(f?{formula:f.textContent}:{})};
  }next[name]=cells;
 }
 if(!next['Общий свод']?.B5||!next['Общий свод']?.E48)throw Error('Нужна книга по структуре «Калькулятор готовый вариант», лист «Общий свод»');
 const probe=new PlanWorkbook(next);for(let i=0;i<7;i++)probe.safe('Общий свод','E'+(48+i));
 return next;
}
document.addEventListener('change',async e=>{if(e.target.id!=='plan-file')return;const file=e.target.files[0];if(!file)return;notify('Проверяем книгу…');try{const next=await importPlan(file);if(dirty&&!confirm('Заменить текущий расчёт без сохранения изменений?'))return;book=next;overrides={};engine=new PlanWorkbook(book,overrides);auditSource();importName=file.name;dirty=true;screen='calculator';draw();notify('Книга загружена. Проверьте расчёт и сохраните сценарий.');}catch(error){notify(error.message);}});
