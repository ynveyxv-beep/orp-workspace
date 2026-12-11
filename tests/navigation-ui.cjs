const {chromium}=require(process.env.ORP_PLAYWRIGHT||require('node:path').join(__dirname,'artifacts/vm-check-runtime/node_modules/playwright'));
const {spawn}=require('node:child_process'),readline=require('node:readline'),fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{const child=spawn('python',['-u','tests/fixture_server.py'],{stdio:['ignore','pipe','pipe'],windowsHide:true});let browser;try{
 const port=await new Promise((resolve,reject)=>{let err='';child.stderr.on('data',d=>err+=d);readline.createInterface({input:child.stdout}).once('line',line=>resolve(Number(line)));child.once('exit',()=>reject(new Error(err)))}),base='http://127.0.0.1:'+port;
 browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await context.request.post(base+'/workspace-api/login',{data:{login:'integration',password:'Integration_test_2026'}});
 const state=await(await context.request.get(base+'/workspace-api/state')).json();for(let i=1;i<=5;i++)assert.equal((await context.request.post(base+'/workspace-api/tasks',{data:{action:'create',title:'Закрепление '+i,due:'2026-12-31',description:'',assignee:state.me,important:false}})).status(),200);
 const paths=[['/','home'],['/?section=planner','planner'],['/messenger/','messenger'],['/calculator-plan/','calculatorPlan'],['/org-structure/','orgStructure'],['/roadmaps/','roadmaps'],['/profile/','profile'],['/admin/','admin'],['/presentations/','presentations'],['/transcription/','transcription']];
 const expected=['Главная','Планировщик','Мессенджер','Оргструктура','Калькулятор 2.0','Калькулятор 1.0','Орбита','Автопротоколирование','Презентации'];
 for(const [path,key] of paths){
  await page.goto(base+path);const handle=page.getByRole('button',{name:'Меню рабочей области',exact:true});await handle.waitFor();await page.waitForFunction(()=>getComputedStyle(document.getElementById('orp-navigation')).position==='fixed');assert.equal(await page.locator('#orp-navigation').count(),1);
  assert.equal(await handle.getAttribute('aria-expanded'),'false');await handle.hover();await page.waitForFunction(()=>document.getElementById('orp-navigation').hasAttribute('data-open'));assert.deepEqual(await page.locator('#orp-navigation-links a').allTextContents(),expected);assert.equal(await page.locator('#orp-navigation [aria-current=page]').getAttribute('data-section'),key);
  if(key==='home'){await page.locator('#orp-navigation').getByRole('button',{name:'Изменить',exact:true}).click();const boxes=page.locator('#orp-pin-dialog input[type=checkbox]');for(let i=0;i<5;i++)await boxes.nth(i).check();await page.locator('#orp-pin-dialog').getByRole('button',{name:'Сохранить',exact:true}).click();await page.getByText('Выберите не больше четырёх задач.',{exact:true}).waitFor();await boxes.nth(4).uncheck();await page.locator('#orp-pin-dialog').getByRole('button',{name:'Сохранить',exact:true}).click();await page.locator('#orp-pin-dialog').waitFor({state:'detached'})}
  assert.equal(await page.locator('#orp-navigation .orp-nav-pins a').count(),4);
  await page.mouse.move(800,300);await page.waitForFunction(()=>!document.getElementById('orp-navigation').hasAttribute('data-open'));
  await handle.click();assert.equal(await handle.getAttribute('aria-expanded'),'true');await page.keyboard.press('Escape');assert.equal(await handle.getAttribute('aria-expanded'),'false');
  if(key==='home')await page.screenshot({path:'tests/artifacts/navigation-home-closed.png',fullPage:true});
  if(key==='presentations'){await page.mouse.move(800,300);await handle.hover();await page.waitForFunction(()=>Math.abs(document.getElementById('orp-navigation-panel').getBoundingClientRect().left)<1);await page.screenshot({path:'tests/artifacts/navigation-presentations-open.png',fullPage:true});await page.keyboard.press('Escape')}
 }
 // The same standalone component must mount in externally served app HTML too.
 for(const path of ['/orbit/','/calculator/','/ocr/']){
  await page.route(base+path,route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><body><main><h1>External app navigation contract</h1></main><script src="/workspace-api/navigation.js" defer></script></body></html>'}));
  await page.goto(base+path);await page.getByRole('button',{name:'Меню рабочей области',exact:true}).click();assert.equal(await page.locator('#orp-navigation-links a').count(),9);await page.keyboard.press('Escape');
 }
 await page.goto(base+'/');await page.getByRole('button',{name:'Меню рабочей области',exact:true}).click();await page.locator('#orp-navigation a[data-section=presentations]').click();await page.waitForURL(base+'/presentations/');await page.getByRole('button',{name:'Меню рабочей области',exact:true}).waitFor();
 await page.setViewportSize({width:390,height:844});await page.getByRole('button',{name:'Меню рабочей области',exact:true}).click();await page.waitForFunction(()=>Math.abs(document.getElementById('orp-navigation-panel').getBoundingClientRect().left)<1);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:'tests/artifacts/navigation-mobile.png',fullPage:true});
 await context.request.post(base+'/workspace-api/logout',{data:{}});await page.goto(base+'/');await page.getByRole('button',{name:'Войти',exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Меню рабочей области',exact:true}).count(),0);
 assert.deepEqual(errors,[]);console.log('PASS: identical drawer on ten ORP views and three external-app HTML contracts, hover/leave, click/Escape, current section, cross-page links, mobile, no menu before login, no JS errors');
 }finally{if(browser)await browser.close();child.kill()}
})().catch(error=>{console.error(error);process.exitCode=1});
