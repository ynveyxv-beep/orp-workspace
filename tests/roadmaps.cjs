const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const {spawn}=require('node:child_process'),assert=require('node:assert/strict');
(async()=>{const child=spawn('python',['-u','tests/fixture_server.py'],{stdio:['ignore','pipe','pipe'],windowsHide:true});let browser;try{
const port=await new Promise((resolve,reject)=>{let buf='';child.stdout.on('data',d=>{buf+=d;if(/^\d+\r?\n/.test(buf))resolve(Number(buf.trim()))});child.on('exit',c=>reject(Error('Fixture '+c)));setTimeout(()=>reject(Error('Timeout')),15000).unref()});
const base='http://127.0.0.1:'+port;browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
assert.equal((await context.request.get(base+'/roadmaps/',{maxRedirects:0})).status(),302);assert.equal((await context.request.get(base+'/workspace-api/roadmaps')).status(),403);
await context.request.post(base+'/workspace-api/login',{data:{login:'integration',password:'Integration_test_2026'}});
await page.goto(base+'/');await page.getByRole('button',{name:'Меню рабочей области',exact:true}).click();await page.locator('#orp-navigation a[data-section=roadmaps]').click();await page.getByRole('button',{name:'Создать карту'}).click();await page.getByLabel('Название',{exact:true}).fill('Внедрение ОРП');await page.getByRole('button',{name:'Сохранить',exact:true}).click();await page.getByRole('heading',{name:'Внедрение ОРП'}).waitFor();
async function add(title,start,end,kind='stage',p='40'){
await page.getByRole('button',{name:kind==='stage'?'Добавить этап':'Контрольная точка',exact:true}).click();await page.getByLabel('Название',{exact:true}).fill(title);await page.getByLabel('Начало / дата точки').fill(start);
if(kind==='stage'){await page.getByLabel('Окончание').fill(end);await page.getByLabel('Готовность, %').fill(p)}
await page.getByLabel('Описание / критерий приёмки').fill('Контрольные расчёты совпадают с Excel');await page.getByRole('button',{name:'Сохранить',exact:true}).click();await page.locator('#modal').waitFor({state:'hidden'});
}
await add('Разработка','2027-01-15','2027-02-18');await add('Пилот','2027-02-19','2027-03-10');await add('Приёмка ВС','2027-03-11','2027-03-11','milestone');assert.equal(await page.locator('.g-row').count(),3);
for(const name of ['Недели','Дни','Месяцы']){await page.getByRole('button',{name,exact:true}).click();assert.equal(await page.getByRole('button',{name,exact:true}).getAttribute('aria-pressed'),'true');assert.ok(await page.locator('.tick').count()>0)}
await page.getByRole('button',{name:'Приёмка ВС',exact:true}).click();await page.getByLabel('Контрольная точка пройдена').check();await page.getByRole('button',{name:'Сохранить',exact:true}).click();await page.locator('#modal').waitFor({state:'hidden'});assert.equal(await page.locator('.milestone.done').count(),1);
await page.reload();await page.locator('.g-row').first().waitFor();assert.equal(await page.locator('.g-row').count(),3);assert.equal(await page.locator('.milestone.done').count(),1);
const saved=await(await context.request.get(base+'/workspace-api/roadmaps')).json(),m=saved.roadmaps[0];assert.equal((await context.request.post(base+'/workspace-api/roadmaps',{data:{action:'rename',roadmap:m.id,revision:1,title:'Stale'}})).status(),409);
assert.equal((await context.request.post(base+'/workspace-api/roadmaps',{data:{action:'save-item',roadmap:m.id,revision:m.revision,title:'Bad',kind:'milestone',starts:'2027-01-01',ends:'2027-01-02',progress:0}})).status(),400);
await page.screenshot({path:'tests/artifacts/roadmaps-preview.png',fullPage:true});await page.setViewportSize({width:390,height:844});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.deepEqual(errors,[]);
console.log('PASS: authenticated roadmap navigation, creation, stages, milestones, three scales, acceptance, persistence/reload, conflict409, validation400, mobile overflow, no JS errors');
}finally{if(browser)await browser.close();child.kill()}})().catch(e=>{console.error(e);process.exitCode=1});
