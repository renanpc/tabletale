// Real isolated HTTP/SQLite and current UI. Deterministic language, no accuracy claim.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`acquaintance-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
await mkdir(fixture,{recursive:true});
const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);
const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;
const source=`
import sys,httpx,uvicorn
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
class Language:
    async def stream(self,config,history,text):
        assert 'PRIVATE_' not in str(config)+str(history)+text
        name=(config.get('speaker_context',{}).get('name_known_to_npc') or {}).get('value')
        yield ('Hello, '+name+'.') if name else 'Hello, traveler.'
app=create_app(Settings(data_dir=Path(sys.argv[1]),frontend_dir=Path(sys.argv[1])/'frontend',port=int(sys.argv[2])),language_engine=Language(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
@app.get('/fixture')
def identity():return {'root':sys.argv[1]}
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
`;
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-c',source,fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let browser,page,logs='';host.stdout.on('data',d=>logs+=d);host.stderr.on('data',d=>logs+=d);const errors=[];
async function api(path,method='GET',body){const r=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(r.ok,`${path}: ${await r.clone().text()}`);return r.json();}
try{
 let id;for(let i=0;i<80;i++){if(host.exitCode!==null)throw new Error(logs);try{id=await api('/fixture');break;}catch{await new Promise(r=>setTimeout(r,100));}}assert.equal(id?.root,fixture);
 const campaign=await api('/api/campaigns','POST',{name:'Acquaintance browser test'}),c=campaign.id;
 const npc=await api(`/api/campaigns/${c}/characters`,'POST',{name:'Gundren',template_id:'blank'}),absent=await api(`/api/campaigns/${c}/characters`,'POST',{name:'Sildar',template_id:'blank'});
 const conversation=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room'});
 const player=await api(`/api/campaigns/${c}/players`,'POST',{label:'PRIVATE_HUMAN'}),pc=await api(`/api/campaigns/${c}/player-characters`,'POST',{name:'PRIVATE_TRUE_NAME',notes:'PRIVATE_SHEET'});
 const otherPlayer=await api(`/api/campaigns/${c}/players`,'POST',{label:'PRIVATE_OTHER_HUMAN'}),otherPC=await api(`/api/campaigns/${c}/player-characters`,'POST',{name:'PRIVATE_OTHER_TRUE_NAME'});
 const session=await api(`/api/campaigns/${c}/table-sessions`,'POST',{title:'Room'});await api(`/api/table-sessions/${session.id}`,'PUT',{title:'Room',enabled:true,expected_version:1});
 await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:player.id,player_character_id:pc.id});
 await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:otherPlayer.id,player_character_id:otherPC.id});
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
 page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(origin);await page.getByText('Players & characters · private GM roster',{exact:true}).click();
 await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN → PRIVATE_TRUE_NAME'});
 await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 async function say(text,reply){const before=await page.locator('.turn-list > article').count();await page.getByLabel('Scene or dialogue').fill(text);await page.getByRole('button',{name:'Send message',exact:true}).click();await page.waitForFunction(({before,reply})=>{const turns=document.querySelectorAll('.turn-list > article');const last=turns[turns.length-1];return turns.length>before&&last?.querySelector('.turn-assistant')?.textContent.includes(reply)&&last?.querySelector('small')?.textContent.includes('completed');},{before,reply});}
 await say('My name is Mira.','Hello, Mira.');await say('Pode me chamar de Corvo.','Hello, Corvo.');
 assert.deepEqual((await api(`/api/characters/${absent.id}/personal-acquaintance`)).contacts,[]);
 await page.getByText('What this NPC knows about participants',{exact:true}).click();
 await page.getByRole('heading',{name:'Contact 1: Corvo',exact:true}).waitFor();await page.getByText('Introduction evidence and revisions',{exact:true}).click();
 await page.getByLabel('Reason for identity change').fill('GM removes an alias mistakenly attributed to this participant.');
 let failed=false;await page.route('**/identity-events/*/retcon',async route=>{if(failed)return route.continue();failed=true;await route.fetch();await route.abort('failed');});
 await page.locator('article').filter({hasText:'Reported name: Corvo'}).getByRole('button',{name:'Withdraw name claim',exact:true}).click();
 await page.getByRole('button',{name:'Retry saved identity change',exact:true}).waitFor();
 await page.getByRole('button',{name:'Retry saved identity change',exact:true}).click();
 await page.getByRole('heading',{name:'Contact 1: Mira',exact:true}).waitFor();
 let known=await api(`/api/characters/${npc.id}/personal-acquaintance`);assert.equal(known.contacts[0].events.filter(e=>e.kind==='retcon').length,1);
 await page.locator('article').filter({hasText:'Reported name: Mira'}).getByRole('button',{name:'Withdraw name claim',exact:true}).click();await page.getByRole('heading',{name:'Contact 1: Unnamed participant',exact:true}).waitFor();
 await say('Do you know my name?','Hello, traveler.');
 const transcript=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(transcript[1].user_text,'Pode me chamar de Corvo.');
 await say('Call me Rook.','Hello, Rook.');
 await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_OTHER_HUMAN → PRIVATE_OTHER_TRUE_NAME'});await say('My name is Mira.','Hello, Mira.');
 known=await api(`/api/characters/${npc.id}/personal-acquaintance`);const sourceContact=known.contacts[0].contact.id,targetContact=known.contacts[1].contact.id;
 await page.getByLabel('Reason for identity change').fill('GM reviewed mistaken contact separation.');
 await page.getByText('Merge or split NPC contacts · preview changes',{exact:true}).click();
 await page.getByLabel('Contact to merge',{exact:true}).selectOption(sourceContact);await page.getByLabel('Keep under contact',{exact:true}).selectOption(targetContact);
 await page.getByRole('button',{name:'Preview contact change',exact:true}).click();await page.getByLabel('Contact change preview').waitFor();
 assert.equal(await page.getByRole('button',{name:'Apply reviewed contact change',exact:true}).isDisabled(),true);
 await page.getByLabel('I reviewed the affected contacts and inputs').check();
 let mergeAckLost=false;await page.route('**/contact-relationships',async route=>{if(mergeAckLost)return route.continue();mergeAckLost=true;await route.fetch();await route.abort('failed');});
 await page.getByRole('button',{name:'Apply reviewed contact change',exact:true}).click();await page.getByRole('button',{name:'Retry saved identity change',exact:true}).waitFor();await page.getByRole('button',{name:'Retry saved identity change',exact:true}).click();
 await page.getByRole('heading',{name:'Contact 1: Mira',exact:true}).waitFor();known=await api(`/api/characters/${npc.id}/personal-acquaintance`);assert.equal(known.relationships.length,1);
 const link=known.relationships[0];await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN → PRIVATE_TRUE_NAME'});await say('Call me Corvo.','Hello, Corvo.');
 await page.getByLabel('Contact operation',{exact:true}).selectOption('unlink');await page.getByLabel('Merge to split',{exact:true}).selectOption(link.id);await page.getByRole('button',{name:'Preview contact change',exact:true}).click();await page.getByLabel('Contact change preview').waitFor();await page.getByLabel('I reviewed the affected contacts and inputs').check();await page.getByRole('button',{name:'Apply reviewed contact change',exact:true}).click();
 await page.getByRole('heading',{name:'Contact 1: Corvo',exact:true}).waitFor();await page.getByRole('heading',{name:'Contact 2: Mira',exact:true}).waitFor();
 // A new accepted sentence invalidates a reviewed impact token. A rejected
 // command must unlock the form so the GM can obtain a fresh preview.
 await page.getByLabel('Contact operation',{exact:true}).selectOption('link');await page.getByRole('button',{name:'Preview contact change',exact:true}).click();await page.getByLabel('Contact change preview').waitFor();await say('Hello again.','Hello, Corvo.');await page.getByLabel('I reviewed the affected contacts and inputs').check();await page.getByRole('button',{name:'Apply reviewed contact change',exact:true}).click();await page.getByRole('alert').filter({hasText:'Change rejected.'}).waitFor();assert.equal(await page.getByRole('button',{name:'Retry saved identity change',exact:true}).count(),0);
 known=await api(`/api/characters/${npc.id}/personal-acquaintance`);assert.equal(known.relationships.length,2);
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(fixture,'phone.png'),fullPage:true});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));assert.deepEqual(errors,[]);
 await page.getByRole('button',{name:'Delete conversation',exact:true}).click();await page.getByLabel('Acquaintance deletion impact').waitFor();
 assert.ok((await api(`/api/conversations/${conversation.id}/turns`)).length>0);
 await page.getByLabel('Acquaintance source deletion',{exact:true}).selectOption('keep');page.once('dialog',dialog=>dialog.accept());await page.getByRole('button',{name:'Delete conversation',exact:true}).click();await page.getByText('Deleted "Shared room".',{exact:true}).waitFor();
 known=await api(`/api/characters/${npc.id}/personal-acquaintance`);assert.ok(known.contacts[0].public.known_aliases.includes('Corvo'));assert.equal(known.contacts[0].events.some(e=>e.source_live),false);
 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,errors,checks:['English immediate introduction','Portuguese preferred alias','absent NPC privacy','evidence UI with source receipt','lost acknowledgement identity command idempotency','withdrawn raw history filtered from model projection','original transcript retained','merge impact preview and explicit review','merge lost acknowledgement idempotency','split preserves source-specific names','stale preview rejects and unlocks for recovery','phone layout','deletion impact and explicit acquaintance policy','archived receipts preserve only intended acquaintance']},null,2));
 console.log(`Acquaintance browser check passed: ${fixture}`);
}catch(error){if(page){await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true});await writeFile(resolve(fixture,'failure.html'),await page.content());}throw error;}finally{await browser?.close();if(host.exitCode===null){if(process.platform==='win32')spawnSync('taskkill.exe',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else host.kill();}await writeFile(resolve(fixture,'server.log'),logs);}
