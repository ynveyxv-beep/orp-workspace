const WORKLOAD_DIRECTIONS=[{id:'kdp',sheet:'КДП'},{id:'vu',sheet:'ВУ.'},{id:'ig',sheet:'КДП ИГ.'},{id:'archive',sheet:'Копия Архив'},{id:'pay',sheet:'ОТ'},{id:'admin',sheet:'Расчет Админ. модуль'},{id:'operations',sheet:'Расчет Операц. модуль'}];
const finite=value=>typeof value==='number'&&Number.isFinite(value),sum=a=>a.length&&a.every(finite)?a.reduce((n,v)=>n+v,0):null;
function summarize(state){
 const calc=new PlanWorkbook(state.book,state.overrides),read=(s,a)=>calc.safe(s,a),raw=a=>Object.hasOwn(state.overrides,a)?state.overrides[a]:state.book['Общий свод']?.[a]?.value;
 const directions=WORKLOAD_DIRECTIONS.map((spec,i)=>{
  const cells=state.book[spec.sheet]||{},headers=Object.entries(cells).filter(([,c])=>c.value==='Время на 1 операцию, мин').sort((a,b)=>+a[0].match(/\d+/)[0]-+b[0].match(/\d+/)[0]);const ops=[];
  if(headers.length){const a=headers[0][0],normCol=a.match(/[A-Z]+/)[0],row=+a.match(/\d+/)[0],volumeCol=colName(colNumber(normCol)+13),labelCol=normCol==='F'?'B':'A';const next=Object.entries(cells).filter(([a,c])=>+a.match(/\d+/)[0]>row&&typeof c.value==='string'&&/Время за месяц|ПИК|ПРОГНОЗ/.test(c.value)).map(([a])=>+a.match(/\d+/)[0]);const end=next.length?Math.min(...next):row+100;
   for(let r=row+1;r<end;r++){const c=cells[normCol+r],title=cells[labelCol+r]?.value;if(!c||typeof title!=='string'||/ИТОГ|Всего/i.test(title)||/AVERAGE|SUM\(/i.test(c.formula||''))continue;const norm=read(spec.sheet,normCol+r),volume=read(spec.sheet,volumeCol+r);ops.push({title,minutes:finite(norm)?norm:null,volume:finite(volume)?volume:null,hours:finite(norm)&&finite(volume)?norm*volume/60:null});}
  }
  const fte=read('Общий свод','E'+(48+i)),manualLeaders=raw('L'+(6+i)),ratio=raw('K'+(6+i));
  return {id:spec.id,name:raw('H'+(6+i))||raw('A'+(48+i)),fte:finite(fte)?fte:null,peak:read('Общий свод','G'+(48+i)),leaders:finite(manualLeaders)?manualLeaders:finite(fte)&&finite(ratio)?fte*ratio:null,monthlyFte:Array.from({length:12},(_,m)=>read('Общий свод',colName(m+2)+(36+i))),operations:sum(ops.map(o=>o.volume)),hours:sum(ops.map(o=>o.hours)),operationDetails:ops};
 });
 return {directions,errors:[...calc.errors.entries()].map(([cell,message])=>({cell,message}))};
}
return {summarize,Engine:PlanWorkbook};
