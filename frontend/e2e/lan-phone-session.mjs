// Real HTTP setup -> HTTPS session handoff. Never print the private access token.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),config=JSON.parse(await readFile(resolve(root,'work/lan-phone/session.json'),'utf8'));
const browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
try{
 const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,ignoreHTTPSErrors:true}),page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const origin=`https://${config.host}:3443`;
 assert.equal((await context.request.get(origin+'/api/health')).status(),401);
 await page.goto(`http://${config.host}:3080/setup/${config.access}`);
 await page.getByRole('link',{name:'Open TableTale (HTTPS)',exact:true}).click();
 await page.getByRole('link',{name:'TableTale home'}).waitFor();
 await page.getByRole('tab',{name:'Conversation',exact:true}).click();
 assert.equal(page.url(),origin+'/');
 const cookie=(await context.cookies()).find(c=>c.name==='rpg_lan');assert.ok(cookie?.secure&&cookie?.httpOnly);assert.equal(cookie.sameSite,'Lax');
 const health=await page.evaluate(async()=>{const r=await fetch('/api/health');return {status:r.status,...await r.json()};});assert.equal(health.status,200);assert.equal(health.application,'rpg-platform');
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).waitFor();
 const capabilities=await page.evaluate(()=>({secureContext:isSecureContext,microphoneAPI:!!navigator.mediaDevices?.getUserMedia}));assert.ok(capabilities.secureContext&&capabilities.microphoneAPI);assert.deepEqual(errors,[]);
 assert.equal((await context.request.get(origin+'/api/admin/shutdown')).status(),403);
 const report={checks:['fresh client rejected without session','HTTP setup link follows HTTPS login redirect successfully','session cookie Secure/HttpOnly/Lax','access token removed from address','same-origin API authorized','reload retains session','secure context and microphone API available','PC administration remains blocked'],capabilities,errors};
 await writeFile(resolve(root,'work/lan-phone/session-verification.json'),JSON.stringify(report,null,2));console.log('LAN_PHONE_SESSION_HANDOFF_OK');
}finally{await browser.close();}
