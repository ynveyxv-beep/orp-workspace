// Requires a running real ONLYOFFICE container and onlyoffice.local.json.
const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const {spawn,spawnSync}=require('node:child_process'),assert=require('node:assert/strict');
(async()=>{const child=spawn('python',['-u','tests/fixture_server.py'],{stdio:['ignore','pipe','pipe'],windowsHide:true,env:{...process.env,ORP_TEST_PORT:'18802',ORP_TEST_BIND:'0.0.0.0',ORP_ONLYOFFICE_APP_INTERNAL:'http://host.docker.internal:18802'}});let browser;let logs='';child.stderr.on('data',d=>logs+=d);try{
 const port=await new Promise((resolve,reject)=>{let buf='';child.stdout.on('data',d=>{buf+=d;if(/^\d+\r?\n/.test(buf))resolve(Number(buf.trim()))});child.on('exit',c=>reject(Error('Fixture '+c)));setTimeout(()=>reject(Error('Timeout')),15000).unref()});
 const base='http://127.0.0.1:'+port;browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});const context=await browser.newContext({viewport:{width:1600,height:1100}}),page=await context.newPage();
 assert.equal((await context.request.post(base+'/workspace-api/login',{data:{login:'integration',password:'Integration_test_2026'}})).status(),200);
 const created=await(await context.request.post(base+'/workspace-api/presentations',{data:{action:'create',title:'Проверка ONLYOFFICE',folder:'Тест'}})).json();assert.ok(created.id);
 await page.goto(base+'/presentations/?id='+created.id);await page.locator('.editor-surface[aria-busy=false]').waitFor({timeout:90000});
 console.log('READY: actual presentation editor opened');
 const frame=page.frames().find(f=>f.url().includes('presentationeditor/main'));
 assert.ok(frame,'presentation editor frame');
 await frame.locator('body').press('Control+m');await page.waitForTimeout(1500);await frame.locator('body').press('Control+s');
 let doc;
 for(let i=0;i<30;i++){const list=await(await context.request.get(base+'/workspace-api/presentations')).json();doc=list.documents.find(d=>d.id===created.id);if(doc.version>1)break;await page.waitForTimeout(1000)}
 await page.waitForFunction(()=>document.getElementById('server-save').textContent.includes('версия 2'),null,{timeout:15000});await page.screenshot({path:'tests/artifacts/onlyoffice-live.png',fullPage:true});
 assert.ok(doc.version>1,'real engine callback must save a new version');
 const file=await context.request.get(base+'/workspace-api/presentation-file?id='+created.id);assert.equal(file.status(),200);
 const slides=spawnSync('python',['-c',"import io,sys,zipfile,re;z=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read()));print(len([n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide[0-9]+.xml',n)]))"],{input:await file.body(),encoding:'utf8'});assert.equal(slides.status,0);assert.ok(Number(slides.stdout.trim())>=2,'saved PPTX includes the added slide');
 await page.getByRole('button',{name:'Вернуться к файлам',exact:true}).click();
 for(let i=0;i<30;i++){const list=await(await context.request.get(base+'/workspace-api/presentations')).json();doc=list.documents.find(d=>d.id===created.id);if(!doc.editing)break;await page.waitForTimeout(1000)}
 assert.equal(doc.editing,0);console.log('PASS: real ONLYOFFICE opened PPTX, added slide, force-save callback persisted version, PPTX download has added slide, final close');
 }catch(e){console.error(logs.slice(-3000));throw e}finally{if(browser)await browser.close();child.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
