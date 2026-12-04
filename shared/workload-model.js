globalThis.OrpLoadModel=(function(){
/* Restricted Excel formula interpreter: no eval, no executable workbook content. */
class FormulaError extends Error {}
const colNumber=s=>[...s.replaceAll('$','')].reduce((n,c)=>n*26+c.charCodeAt(0)-64,0);
const colName=n=>n?colName(Math.floor((n-1)/26))+String.fromCharCode(65+(n-1)%26):'';
function parseFormula(source,sheet){
 const tokens=source.match(/"(?:[^"]|"")*"|'(?:[^']|'')*'!\$?[A-Z]+\$?\d+|[\p{L}_][\p{L}\p{N}_.]*!\$?[A-Z]+\$?\d+|\$?[A-Z]+\$?\d+|\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?|[\p{L}_][\p{L}\p{N}_.]*|#[A-Z0-9/?!]+|<>|<=|>=|[()+*/^&=<>:,%-]/gu)||[];
 let p=0;
 const priorities={'=':1,'<>':1,'<':1,'>':1,'<=':1,'>=':1,'&':2,'+':3,'-':3,'*':4,'/':4,'^':5};
 function expr(min=0){let t=tokens[p++],node;
  if(t==='('){node=expr();if(tokens[p++]!==')')throw new FormulaError('Скобки');}
  else if(t==='-'||t==='+')node={unary:t,a:expr(5)};
  else if(t?.startsWith('"'))node={literal:t.slice(1,-1).replaceAll('""','"')};
  else if(/^\d/.test(t||''))node={literal:Number(t)};
  else if(t?.includes('#'))node={error:t};
  else if(tokens[p]==='('){p++;const args=[];if(tokens[p]!==')')do{args.push(expr());if(tokens[p]!==',')break;p++;}while(true);if(tokens[p++]!==')')throw new FormulaError('Аргументы');node={fn:t,args};}
  else if(/\d$/.test(t||'')){let split=t.lastIndexOf('!');node={ref:t.slice(split+1).replaceAll('$',''),sheet:split<0?sheet:t.slice(0,split).replace(/^'|'$/g,'').replaceAll("''", "'")};if(tokens[p]===':'){p++;node.end=tokens[p++].replaceAll('$','');}}
  else if(t==='TRUE'||t==='FALSE')node={literal:t==='TRUE'};
  else throw new FormulaError('Неизвестное выражение: '+t);
  if(tokens[p]==='%'){p++;node={op:'/',a:node,b:{literal:100}};}
  while(priorities[tokens[p]]>=min){const op=tokens[p++],priority=priorities[op];node={op,a:node,b:expr(priority+(op==='^'?0:1))};}
  return node;
 }
 const result=expr();if(p!==tokens.length)throw new FormulaError('Остаток формулы');return result;
}
class PlanWorkbook {
 constructor(data,overrides={}){this.data=data;this.overrides=overrides;this.cache=new Map();this.active=new Set();this.asts=new Map();this.errors=new Map();}
 clear(){this.cache.clear();this.errors.clear();}
 get(sheet,address){const key=sheet+'!'+address;if(this.cache.has(key))return this.cache.get(key);if(this.active.has(key))throw new FormulaError('Циклическая ссылка '+key);if(!this.data[sheet])throw new FormulaError('Нет листа '+sheet);this.active.add(key);
  try {const cell=this.data[sheet][address];let value;if(sheet==='Общий свод'&&Object.hasOwn(this.overrides,address))value=this.overrides[address];else if(cell?.formula){if(!this.asts.has(key))this.asts.set(key,parseFormula(cell.formula,sheet));value=this.eval(this.asts.get(key));}else value=cell?.value??null;
   if(typeof value==='string'&&/^#(REF|DIV|VALUE|NAME|N\/A|NUM)/.test(value))throw new FormulaError(value);if(typeof value==='number'&&!Number.isFinite(value))throw new FormulaError('Недопустимое число');this.cache.set(key,value);return value;
  }catch(e){this.errors.set(key,e.message);throw e;}finally{this.active.delete(key);}}
 safe(sheet,address){try{return this.get(sheet,address);}catch{return null;}}
 refs(node){const a=node.ref.match(/([A-Z]+)(\d+)/),b=(node.end||node.ref).match(/([A-Z]+)(\d+)/);if(!a||!b)throw new FormulaError('Диапазон');const result=[];for(let r=+a[2];r<=+b[2];r++)for(let c=colNumber(a[1]);c<=colNumber(b[1]);c++)result.push([node.sheet,colName(c)+r]);if(result.length>10000)throw new FormulaError('Большой диапазон');return result;}
 eval(n){const num=v=>{if(v==null||v==='')return 0;if(typeof v==='boolean')return +v;if(typeof v==='number')return v;throw new FormulaError('Ожидается число');},flat=a=>a.flat(Infinity);
  if(Object.hasOwn(n,'literal'))return n.literal;if(n.error)throw new FormulaError(n.error);
  if(n.ref){const refs=this.refs(n);return n.end?refs.map(([s,a])=>this.get(s,a)):this.get(n.sheet,n.ref);}
  if(n.unary)return (n.unary==='-'?-1:1)*num(this.eval(n.a));
  if(n.op){let a=this.eval(n.a),b=this.eval(n.b);if(n.op==='&')return String(a??'')+String(b??'');if(['=','<>','<','>','<=','>='].includes(n.op)){if(a==null)a=typeof b==='string'?'':0;if(b==null)b=typeof a==='string'?'':0;if(typeof a==='string')a=a.toLowerCase();if(typeof b==='string')b=b.toLowerCase();return {'=':()=>a===b,'<>':()=>a!==b,'<':()=>a<b,'>':()=>a>b,'<=':()=>a<=b,'>=':()=>a>=b}[n.op]();}a=num(a);b=num(b);if(n.op==='/'&&!b)throw new FormulaError('#DIV/0!');return {'+':()=>a+b,'-':()=>a-b,'*':()=>a*b,'/':()=>a/b,'^':()=>a**b}[n.op]();}
  const args=n.args,ev=i=>this.eval(args[i]);
  if(n.fn==='IF')return ev(0)?ev(1):args[2]?ev(2):false;
  if(n.fn==='IFERROR'){try{return ev(0);}catch{return ev(1);}}
  if(n.fn==='ISNUMBER'){try{return typeof ev(0)==='number';}catch{return false;}}
  if(n.fn==='CHOOSE')return this.eval(args[num(ev(0))]);
  if(n.fn==='COLUMN')return colNumber(args[0].ref.match(/[A-Z]+/)[0]);
  if(n.fn==='OFFSET'){const base=args[0],a=base.ref.match(/([A-Z]+)(\d+)/);let r=+a[2]+num(ev(1)),c=colNumber(a[1])+num(ev(2));if(r<1||c<1)throw new FormulaError('#REF!');if(args.length>3){const height=num(ev(3)),width=args.length>4?num(ev(4)):1;if(height<1||width<1||height*width>10000)throw new FormulaError('#REF!');const out=[];for(let y=0;y<height;y++)for(let x=0;x<width;x++)out.push(this.get(base.sheet,colName(c+x)+(r+y)));return out;}return this.get(base.sheet,colName(c)+r);}
  const values=args.map(a=>this.eval(a)),ns=flat(values).filter(v=>typeof v==='number');
  switch(n.fn){case 'SUM':return ns.reduce((a,b)=>a+b,0);case 'COUNT':return ns.length;case 'MAX':return ns.length?Math.max(...ns):0;case 'AVERAGE':if(!ns.length)throw new FormulaError('#DIV/0!');return ns.reduce((a,b)=>a+b,0)/ns.length;
   case 'AND':return flat(values).every(Boolean);case 'OR':return flat(values).some(Boolean);case 'TRIM':return String(values[0]??'').trim().replace(/ +/g,' ');case 'INT':return Math.floor(num(values[0]));case 'ROUNDUP':{let k=10**num(values[1]);return Math.sign(num(values[0]))*Math.ceil(Math.abs(num(values[0]))*k)/k;}
   case 'SUMPRODUCT':{const arrays=values.map(v=>Array.isArray(v)?v:[v]);if(arrays.some(v=>v.length!==arrays[0].length))throw new FormulaError('Размер SUMPRODUCT');return arrays[0].reduce((sum,_,i)=>sum+arrays.reduce((p,a)=>p*(typeof a[i]==='number'?a[i]:0),1),0);}
   case 'MATCH':{if(values[2]!==0)throw new FormulaError('Поддерживается точное MATCH');const index=values[1].findIndex(v=>String(v).toLowerCase()===String(values[0]).toLowerCase());if(index<0)throw new FormulaError('#N/A');return index+1;}
   case 'INDEX':{const refs=this.refs(args[0]),start=args[0].ref.match(/([A-Z]+)(\d+)/),end=(args[0].end||args[0].ref).match(/([A-Z]+)(\d+)/),width=colNumber(end[1])-colNumber(start[1])+1;let index=(num(values[1])-1)*width+(values.length>2?num(values[2])-1:0);if(index<0||!refs[index])throw new FormulaError('#REF!');return values[0][index];}
   default:throw new FormulaError('Функция '+n.fn+' не поддерживается');
  }
 }
}
if(typeof module!=='undefined')module.exports={PlanWorkbook,parseFormula};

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

})();
if(typeof module!=="undefined")module.exports=globalThis.OrpLoadModel;
