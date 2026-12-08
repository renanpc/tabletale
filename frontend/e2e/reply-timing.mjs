// Real isolated HTTP/SQLite and headless Chrome; deterministic LM, no audio claims.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`reply-timing-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
await mkdir(fixture,{recursive:true});
const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);
const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;
const source=`
import sys,httpx,uvicorn
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
calls=[]
class Language:
    async def stream(self,config,history,text):
        calls.append({'text':text,'config':config,'history':history})
        assert 'PRIVATE_' not in str(config)+str(history)+text
        yield 'I heard: '+text.replace('\\n',' ')
class Transcriber:
    state='ready';detail='Typed browser test'
    async def prepare(self,language='en'):pass
    async def stop(self):pass
app=create_app(Settings(data_dir=Path(sys.argv[1]),frontend_dir=Path(sys.argv[1])/'frontend',port=int(sys.argv[2])),language_engine=Language(),transcriber=Transcriber(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
@app.get('/calls')
def read_calls():return calls
@app.get('/fixture')
def identity():return {'root':sys.argv[1]}
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
`;
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-c',source,fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let browser,page,logs='';host.stdout.on('data',d=>logs+=d);host.stderr.on('data',d=>logs+=d);const errors=[];
async function api(path,method='GET',body){const r=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(r.ok,`${path}: ${await r.clone().text()}`);return r.json();}
try{
 let id;for(let i=0;i<80;i++){if(host.exitCode!==null)throw new Error(logs);try{id=await api('/fixture');break;}catch{await new Promise(r=>setTimeout(r,100));}}assert.equal(id?.root,fixture);
 const campaign=await api('/api/campaigns','POST',{name:'Reply timing browser fixture'}),npc=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Gundren',template_id:'blank'}),conversation=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room'});
 const session=await api(`/api/campaigns/${campaign.id}/table-sessions`,'POST',{title:'Room'});await api(`/api/table-sessions/${session.id}`,'PUT',{title:'Room',enabled:true,expected_version:1});
 const castings=[];for(const suffix of ['A','B','C']){const player=await api(`/api/campaigns/${campaign.id}/players`,'POST',{label:`PRIVATE_HUMAN_${suffix}`}),pc=await api(`/api/campaigns/${campaign.id}/player-characters`,'POST',{name:`PRIVATE_TRUE_NAME_${suffix}`});castings.push(await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:player.id,player_character_id:pc.id}));}
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(origin);await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_A → PRIVATE_TRUE_NAME_A'});await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 const timing=page.getByLabel('NPC reply timing',{exact:true});await timing.waitFor();assert.equal((await api('/calls')).length,0);await timing.getByLabel('Reply mode',{exact:true}).selectOption('paused');await timing.getByText('NPC replies are paused.',{exact:false}).waitFor();
 const questions=['My name is Mira. What do you pay?','Onde fica a carroça?','When should we leave?'];
 const composer=page.getByLabel('Collect ordered contributions',{exact:true});await composer.locator(':scope > summary').click();
 for(let i=0;i<questions.length;i++){await composer.getByLabel('Speaker for contribution 1',{exact:true}).selectOption(castings[i].id);await composer.getByLabel('Text for contribution 1',{exact:true}).fill(questions[i]);await composer.getByRole('button',{name:'Send contributions together',exact:true}).click();await page.waitForFunction(count=>document.querySelectorAll('[aria-label="Conversation history"] article').length===count,i+1);}
 await timing.getByText('3 unanswered input(s)',{exact:false}).waitFor();assert.equal((await api('/calls')).length,0);
 let lost=false;await page.route('**/answer-pending',async route=>{if(lost)return route.continue();lost=true;await route.fetch();await route.abort('failed');});await timing.getByRole('button',{name:'Answer pending input',exact:true}).click();await timing.getByRole('button',{name:'Retry unconfirmed reply command',exact:true}).waitFor();
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await timing.getByRole('button',{name:'Retry unconfirmed reply command',exact:true}).click();await timing.getByText('A reply command is unconfirmed.',{exact:false}).waitFor({state:'hidden'});
 let calls=await api('/calls');assert.equal(calls.length,1);assert.equal(calls[0].text,questions.join('\n'));assert.equal(new Set(calls[0].config.group_utterances.map(m=>m.speaker.contact_ref)).size,3);assert.ok(!JSON.stringify(calls).includes('PRIVATE_'));
 let turns=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(turns.length,4);assert.equal(turns[3].input_kind,'reply_only');assert.equal(turns[3].user_text,'');await timing.getByText('0 unanswered input(s)',{exact:false}).waitFor();
 await timing.getByText('Resolve or reopen input explicitly',{exact:true}).click();await timing.getByLabel('Input resolution reason',{exact:true}).fill('The first question needs a clearer answer.');await timing.getByLabel('I confirm this change to unanswered input.',{exact:true}).check();
 let lostResolution=false;await page.route('**/inputs/*/resolve',async route=>{if(lostResolution)return route.continue();lostResolution=true;await route.fetch();await route.abort('failed');});await timing.getByRole('button',{name:'Reopen this input',exact:true}).first().click();await timing.getByRole('button',{name:'Retry unconfirmed reply command',exact:true}).waitFor();await timing.getByRole('button',{name:'Retry unconfirmed reply command',exact:true}).click();await timing.getByText('1 unanswered input(s)',{exact:false}).waitFor();
 await timing.getByRole('button',{name:'Answer pending input',exact:true}).click();await timing.getByText('0 unanswered input(s)',{exact:false}).waitFor();calls=await api('/calls');assert.equal(calls.length,2);assert.equal(calls[1].text,questions[0]);
 await timing.getByLabel('Reply mode',{exact:true}).selectOption('window');await timing.getByLabel('Collection window',{exact:true}).selectOption('1000');await page.waitForFunction(()=>document.querySelector('[aria-label="Collection window"]')?.value==='1000');
 const clientId=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));const active=(await api(`/api/coordinator/state?client_id=${clientId}`)).activation;
 for(let i=0;i<3;i++)await api(`/api/activations/${active.id}/input-groups`,'POST',{client_id:clientId,command_id:randomUUID(),close_now:false,members:[{id:randomUUID(),text:`Window question ${i}?`,attribution:{table_session_id:session.id,casting_id:castings[i].id,expected_casting_version:1,role:'player_character'}}]});
 for(let i=0;i<80;i++){calls=await api('/calls');if(calls.length===3)break;await page.waitForTimeout(100);}assert.equal(calls.length,3);assert.equal(calls[2].text,'Window question 0?\nWindow question 1?\nWindow question 2?');assert.ok(!JSON.stringify(calls).includes('PRIVATE_'));
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(fixture,'phone-reply-controls.png'),fullPage:true});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));assert.deepEqual(errors,[]);
 const report={fixture,origin,engine:'Deterministic typed fixture; no real-room or acoustic claim',checks:['silent activation','pause accepts 3 distinct speakers','one ordered answer for all 3 questions','lost answer ACK and reload reuse original command/activation','no duplicate introductions','reopen with reason and lost resolution ACK','bounded window coalesces automatic intake','private identity absent from model payload','phone viewport no horizontal overflow'],calls:calls.map(c=>({text:c.text,contacts:c.config.allowed_reply_contacts})),errors};await writeFile(resolve(fixture,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({fixture,checks:report.checks.length,errors}));
}catch(error){if(page)await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true}).catch(()=>{});console.error(logs.slice(-6000));throw error;}finally{await browser?.close();host.kill();}
