import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),origin='http://127.0.0.1:3002',errors=[];
const browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
const page=await browser.newPage({viewport:{width:1360,height:1000}});page.on('pageerror',error=>errors.push(error.message));
try{
 await page.goto(origin);await page.getByText('MILESTONE 04 · LOCAL VOICE WORKSPACE',{exact:true}).waitFor();
 await page.waitForFunction(()=>!document.body.innerText.includes('Loading your local library…')&&(document.querySelector('[role="tablist"]')||document.body.innerText.includes('Create your first campaign.')||document.body.innerText.includes('Your cast starts here.')));
 let inputModes=0;
 if(await page.getByRole('tab',{name:'Conversation',exact:true}).count()){
  await page.getByRole('tab',{name:'Conversation',exact:true}).click();inputModes=await page.getByLabel('Input mode').locator('option').count();assert.equal(inputModes,3);
  assert.equal(await page.getByRole('button',{name:'Record speech',exact:true}).isDisabled(),true);
 }
 const health=await (await page.request.get(origin+'/api/health')).json(),features=await (await page.request.get(origin+'/api/foundation')).json(),speech=await (await page.request.get(origin+'/api/speech/status')).json();
 assert.equal(health.version,'0.5.0');assert.equal(health.database.schema_version,6);assert.equal(health.state,'ready');assert.equal(features.features.automatic_voice_detection,true);assert.equal(speech.state,'unavailable');assert.deepEqual(errors,[]);
 await mkdir(resolve(root,'work/browser-evidence'),{recursive:true});await page.screenshot({path:resolve(root,'work/browser-evidence/milestone-04-production.png'),fullPage:true});
 await writeFile(resolve(root,'docs/reports/milestone-04-production.json'),JSON.stringify({health,inputModes,speech_state:speech.state,errors,checks:['latest production UI loads','schema 6 ready','voice model remains unloaded at startup',...(inputModes?['three input modes available','recording disabled before acknowledgement/preparation']:['empty library displayed; workspace checks covered on isolated browser host'])]},null,2));console.log('PRODUCTION_BROWSER_SMOKE_OK');
}finally{await browser.close();}
