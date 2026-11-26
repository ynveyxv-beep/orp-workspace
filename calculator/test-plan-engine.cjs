const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {PlanWorkbook}=require('./src/plan-engine.js');
const book=vm.runInNewContext(fs.readFileSync(__dirname+'/src/plan-template.js','utf8')+';PLAN_TEMPLATE');
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
let w=new PlanWorkbook(book);near(w.get('Расчёт свода','B3'),100000/12);near(w.get('Расчёт свода','B5'),100000/12*.92);
w=new PlanWorkbook(book,{B8:'Вручную',B25:1200,C25:null,B26:0});assert.equal(w.get('Расчёт свода','B3'),1200);assert.equal(w.get('Расчёт свода','C3'),null);near(w.get('Расчёт свода','B5'),1104);assert.equal(w.get('Расчёт свода','B4'),0);
w=new PlanWorkbook(book,{B8:'За срок',B9:5});near(w.get('Расчёт свода','B3'),20000);assert.equal(w.get('Расчёт свода','G3'),20000); // Source workbook uses the same 1<=term check in all twelve months.
w=new PlanWorkbook(book,{B6:null});near(w.get('Расчёт свода','N4'),23000);
w=new PlanWorkbook(book,{B8:'За срок',B9:0});assert.equal(w.get('Расчёт свода','B3'),0);
const fixture={Sheet:{A1:{value:2},A2:{value:3},A3:{value:null},B1:{formula:'SUM(A1:A3)'},B2:{formula:'SUMPRODUCT(A1:A2,A1:A2)'},B3:{formula:'IF(1=1,7,1/0)'},B4:{formula:'IFERROR(1/0,9)'},B5:{formula:'INDEX(A1:A2,2,1)'},B6:{formula:'SUM(OFFSET(A1,0,0,2,1))'},B7:{formula:'#REF!'},B8:{formula:'B8+1'},B9:{formula:'-2+3*4^2'},B10:{formula:'COUNT(A1:A3)'},B11:{formula:'AVERAGE(A1:A3)'}}};
w=new PlanWorkbook(fixture);for(const [cell,value] of Object.entries({B1:5,B2:13,B3:7,B4:9,B5:3,B6:5,B9:46,B10:2,B11:2.5}))assert.equal(w.get('Sheet',cell),value);assert.throws(()=>w.get('Sheet','B7'));assert.throws(()=>w.get('Sheet','B8'));
console.log('PASS: source workbook distribution, retention, missing/zero inputs, fallback foreign plan, lazy IF, Excel ranges, OFFSET, circular and broken references');
