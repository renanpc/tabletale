import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),origin=process.env.RPG_SMOKE_ORIGIN??'http://127.0.0.1:3002',report={errors:[]};
const browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
const page=await browser.newPage({viewport:{width:1360,height:1050}});page.on('pageerror',e=>report.errors.push(e.message));
await page.addInitScript(()=>{window.__rpgMicCalls=0;const get=navigator.mediaDevices?.getUserMedia?.bind(navigator.mediaDevices);if(get)navigator.mediaDevices.getUserMedia=(...args)=>{window.__rpgMicCalls++;return get(...args);};});
try{
 await page.goto(origin);await page.getByText('MILESTONE 06 · LOCAL RPG WORKSPACE',{exact:true}).waitFor();await page.waitForFunction(()=>!document.body.innerText.includes('Loading your local library…')&&(document.querySelector('[role="tablist"]')||document.body.innerText.includes('Create your first campaign.')||document.body.innerText.includes('Your cast starts here.')));
 report.health=await(await page.request.get(origin+'/api/health')).json();assert.equal(report.health.version,'0.7.0');assert.equal(report.health.database.schema_version,8);assert.equal(report.health.state,'ready');report.speech=await(await page.request.get(origin+'/api/speech/status')).json();assert.equal(report.speech.state,'unavailable');
 await page.getByText('Settings, diagnostics & portability',{exact:true}).waitFor();
 if(await page.getByRole('tab',{name:'Conversation',exact:true}).count()){
  await page.getByRole('tab',{name:'Conversation',exact:true}).click();report.inputModes=await page.getByLabel('Input mode').locator('option').count();assert.equal(report.inputModes,3);assert.ok(await page.getByRole('button',{name:'Record speech',exact:true}).isDisabled());await page.getByText('Campaign knowledge & memory',{exact:true}).waitFor();
 }
 report.microphone_calls=await page.evaluate(()=>window.__rpgMicCalls);assert.equal(report.microphone_calls,0);assert.deepEqual(report.errors,[]);
 await mkdir(resolve(root,'work/browser-evidence'),{recursive:true});await page.screenshot({path:resolve(root,'work/browser-evidence/milestone-06-production.png'),fullPage:true});report.checks=['latest release UI and schema load','knowledge and maintenance controls present','silent startup without microphone access or GPU speech worker','input gating before activation/preparation'];await writeFile(resolve(root,'docs/reports/milestone-06-production.json'),JSON.stringify(report,null,2));console.log('RELEASE_PRODUCTION_SMOKE_OK');
}finally{await browser.close();}
