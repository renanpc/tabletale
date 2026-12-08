// Read-only live UI smoke: never start the microphone, create a chat or submit speech.
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),folder=(await readFile(resolve(root,'work',process.env.RPG_E2E_DEPLOYMENT_POINTER??'quick-start-deployment-current.txt'),'utf8')).trim(),origin='http://127.0.0.1:3002';
const get=async path=>{const r=await fetch(origin+path);assert.ok(r.ok);return r.json();};
const campaigns=await get('/api/campaigns'),campaign=campaigns.find(c=>!c.archived);assert.ok(campaign);
const npcs=await get(`/api/campaigns/${campaign.id}/characters`),npc=npcs.find(n=>!n.archived);assert.ok(npc);
const statePath='/api/coordinator/state?client_id='+randomUUID();
const players=await get(`/api/campaigns/${campaign.id}/player-workspace`),stateBefore=await get(statePath);
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true}),errors=[],unexpectedWrites=[];
function trackRequests(page){page.on('request',r=>{if(!['GET','HEAD','OPTIONS'].includes(r.method())&&!new URL(r.url()).pathname.endsWith('/player-workspace'))unexpectedWrites.push({method:r.method(),path:new URL(r.url()).pathname});});}
try{
 const page=await browser.newPage({viewport:{width:1365,height:1000}});trackRequests(page);page.on('pageerror',e=>errors.push(String(e)));
 await page.addInitScript(({campaign,npc})=>{localStorage.setItem('rpg:last-campaign',campaign);sessionStorage.setItem('rpg:recover-character',npc);},{campaign:campaign.id,npc:npc.id});await page.goto(origin);
 const controls=page.locator('.quick-start-controls');await controls.getByRole('button',{name:'Start conversation',exact:true}).waitFor();await page.waitForFunction(()=>{const b=document.querySelector('button[aria-label="Talk as GM"]');return b&&!b.disabled;});assert.ok(await controls.getByRole('button',{name:'Talk as GM',exact:true}).isEnabled());
 for(const p of players.players.filter(p=>!p.archived))assert.ok(await controls.getByRole('button',{name:`Talk as ${p.name}`,exact:true}).isVisible());
 assert.ok(await controls.getByRole('checkbox',{name:'Single speaker',exact:true}).isChecked());assert.ok(await controls.getByRole('checkbox',{name:'Multiple speakers',exact:true}).isChecked());await page.screenshot({path:resolve(folder,'live-desktop.png'),fullPage:true});
 await page.setViewportSize({width:390,height:844});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:resolve(folder,'live-phone-size.png'),fullPage:true});
 const phone=JSON.parse(await readFile(resolve(root,'work/lan-phone/session.json'),'utf8')),context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:390,height:844}});await context.addCookies([{name:'rpg_lan',value:phone.access,domain:phone.host,path:'/',secure:true,httpOnly:true}]);
 const mobile=await context.newPage();trackRequests(mobile);mobile.on('pageerror',e=>errors.push(String(e)));await mobile.addInitScript(({campaign,npc})=>{localStorage.setItem('rpg:last-campaign',campaign);sessionStorage.setItem('rpg:recover-character',npc);},{campaign:campaign.id,npc:npc.id});await mobile.goto(`https://${phone.host}:3443`);await mobile.locator('.quick-start-controls').getByRole('button',{name:'Start conversation',exact:true}).waitFor();assert.ok(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await mobile.screenshot({path:resolve(folder,'live-https-phone.png'),fullPage:true});
 const stateAfter=await get(statePath);assert.equal(stateAfter.activation?.id,stateBefore.activation?.id);assert.deepEqual(errors,[]);assert.deepEqual(unexpectedWrites,[]);
 await writeFile(resolve(folder,'browser-report.json'),JSON.stringify({passed:true,scope:'Read-only live desktop, 390px and authenticated phone HTTPS UI. No microphone start or test dialogue in actual library.',campaign_player_buttons:players.players.filter(p=>!p.archived).length,independent_checkboxes:true,default_automatic:true,no_horizontal_overflow:true,unexpected_writes:unexpectedWrites,errors},null,2));console.log('LIVE_QUICK_START_UI_PASSED');
}finally{await browser.close();}
