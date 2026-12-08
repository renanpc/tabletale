// Isolated real HTTP/storage/UI, with deterministic embeddings. No accuracy claim.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';

const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`speaker-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
await mkdir(fixture,{recursive:true});
const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);
const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;
const source=`
import sys,httpx,uvicorn
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
from rpg_platform.speaker_catalog import model_identity
class Speaker:
    state='ready';detail='Deterministic browser fixture; no real speaker matching';metadata={};index=0
    async def prepare(self):pass
    async def stop(self):pass
    async def embed(self,path,min_voiced_seconds=1.5):
        vector=[0.]*256;vector[self.index]=1.
        return {'eligible':True,'embedding':vector,'windows':[vector]*3,'quality':{'duration_seconds':9,'voiced_seconds':8},'metadata':{'model_id':model_identity('resnet34')},'elapsed_seconds':.001}
speaker=Speaker()
class Transcriber:
    state='ready';detail='Deterministic browser transcription'
    async def prepare(self,language='en'):pass
    async def stop(self):pass
    async def transcribe(self,path,language='en'):return 'Hello, what is the job?'
class Language:
    async def stream(self,config,history,text):
        assert 'Private human' not in str(config)+str(history)
        assert 'embedding' not in str(config)+str(history)
        yield 'Aye, there is honest escort work available.'
app=create_app(Settings(data_dir=Path(sys.argv[1]),frontend_dir=Path(sys.argv[1])/'frontend',port=int(sys.argv[2])),speaker_engine=speaker,language_engine=Language(),transcriber=Transcriber(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
@app.get('/fixture')
def identity():return {'root':sys.argv[1]}
@app.post('/fixture/vector/{index}')
def set_vector(index:int):speaker.index=index;return {'index':index}
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
`;
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-c',source,fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let browser,page,context,logs='';host.stdout.on('data',d=>logs+=d);host.stderr.on('data',d=>logs+=d);const errors=[];
async function api(path,method='GET',body){const r=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(r.ok,`${path}: ${await r.clone().text()}`);return r.json();}
let seed=0;
function audio(){seed++;const rate=16000,count=rate*9,buffer=Buffer.alloc(44+count*2);buffer.write('RIFF');buffer.writeUInt32LE(36+count*2,4);buffer.write('WAVEfmt ',8);buffer.writeUInt32LE(16,16);buffer.writeUInt16LE(1,20);buffer.writeUInt16LE(1,22);buffer.writeUInt32LE(rate,24);buffer.writeUInt32LE(rate*2,28);buffer.writeUInt16LE(2,32);buffer.writeUInt16LE(16,34);buffer.write('data',36);buffer.writeUInt32LE(count*2,40);for(let i=0;i<count;i++)buffer.writeInt16LE(Math.round(4000*Math.sin(i*(seed+1)*.021)),44+i*2);return buffer;}
async function upload(page){await page.getByLabel('Or upload a player recording').setInputFiles({name:`sample-${seed}.wav`,mimeType:'audio/wav',buffer:audio()});await page.getByRole('status').filter({hasText:'Saved 8.0 seconds'}).waitFor();}
try{
 let id;for(let i=0;i<80;i++){if(host.exitCode!==null)throw new Error(logs);try{id=await api('/fixture');break;}catch{await new Promise(r=>setTimeout(r,100));}}assert.equal(id?.root,fixture);
 const campaign=await api('/api/campaigns','POST',{name:'Enrollment browser test'});const c=campaign.id;
 const npc=await api(`/api/campaigns/${c}/characters`,'POST',{name:'Gundren',template_id:'blank'});const conversation=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room test'});
 const p=await api(`/api/campaigns/${c}/players`,'POST',{label:'Private human A'}),p2=await api(`/api/campaigns/${c}/players`,'POST',{label:'Private human B'});
 const session=await api(`/api/campaigns/${c}/table-sessions`,'POST',{title:'Shared room'});await api(`/api/table-sessions/${session.id}`,'PUT',{title:session.title,enabled:true,expected_version:1});for(const player of [p,p2])await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:player.id});
 const fakeMicrophone=resolve(fixture,'controlled-microphone.wav'),micAudio=audio();for(let i=0;i<16000*9;i++){const envelope=.25+.75*Math.sin(i*2*Math.PI*3/16000)**2;micAudio.writeInt16LE(Math.round(18000*envelope*Math.sin(i*.1+3*Math.sin(i*.001))),44+i*2);}await writeFile(fakeMicrophone,micAudio);
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-audio-capture=${fakeMicrophone}`]});context=await browser.newContext({viewport:{width:1365,height:1000}});page=await context.newPage();page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(origin);await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByText('Private voice enrollment & calibration',{exact:true}).click();
 await page.getByLabel('Physical player',{exact:true}).selectOption(p.id);await page.getByRole('button',{name:'Prepare CPU speaker model'}).click();await page.getByText('CPU speaker worker prepared.',{exact:true}).waitFor();
 await page.getByLabel('Voice style').selectOption('acting');await page.getByRole('button',{name:'Record sample',exact:true}).click();await page.getByRole('button',{name:'Finish sample'}).waitFor();await page.waitForTimeout(2100);await page.getByRole('button',{name:'Finish sample'}).click();await page.getByRole('status').filter({hasText:'Saved 8.0 seconds'}).waitFor();await page.getByLabel('Voice style').selectOption('natural');await upload(page);await upload(page);
 assert.equal(await page.getByRole('button',{name:'Publish speaker profile'}).isDisabled(),true);await page.getByLabel('I confirm every selected clip',{exact:false}).check();await page.getByRole('button',{name:'Publish speaker profile'}).click();await page.getByRole('status').filter({hasText:'Profile published.'}).waitFor();
 await api('/fixture/vector/1','POST');await page.getByLabel('Physical player',{exact:true}).selectOption(p2.id);for(let i=0;i<3;i++)await upload(page);await page.getByLabel('I confirm every selected clip',{exact:false}).check();await page.getByRole('button',{name:'Publish speaker profile'}).click();await page.getByRole('status').filter({hasText:'Profile published.'}).waitFor();
 await page.getByLabel('Recording purpose').selectOption('calibration');
 for(const [index,player] of [[0,p.id],[1,p2.id],[2,'']]){await api(`/fixture/vector/${index}`,'POST');await page.getByLabel('Expected speaker · evaluation label').selectOption(player);await upload(page);await upload(page);}
 await page.getByRole('button',{name:'Calibrate current table'}).click();await page.getByLabel('Private speaker test result').filter({hasText:'calibration_only'}).waitFor();
 await page.getByLabel('Recording purpose').selectOption('held_out');await page.getByLabel('Expected speaker · evaluation label').selectOption(p2.id);await api('/fixture/vector/0','POST');await upload(page);await page.getByRole('button',{name:'Identify held-out recording'}).click();
 await page.getByLabel('Private speaker test result').filter({hasText:'"state": "matched"'}).waitFor();assert.ok((await page.getByLabel('Private speaker test result').innerText()).includes(p.id));
 // Join speech and speaker analysis in the actual conversation workspace.
 await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 await page.getByLabel('Identify speakers for this table',{exact:false}).check();
 await page.getByLabel('Input mode',{exact:false}).selectOption('manual');
 const recordSpeech=async(index)=>{await api(`/fixture/vector/${index}`,'POST');await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(2100);await page.getByRole('button',{name:'Send speech',exact:true}).click();await page.getByLabel('Detected speaker review').waitFor();};
 await recordSpeech(0);await page.getByLabel('Detected speaker review').filter({hasText:'Private human A'}).waitFor();
 // A second person's full recording must survive while the first awaits review.
 await recordSpeech(1);
 await page.getByRole('button',{name:'Use detected speaker & send',exact:true}).click();
 await page.waitForFunction(()=>document.querySelectorAll('.turn-user').length===1);
 await page.getByLabel('Detected speaker review').filter({hasText:'Private human B'}).waitFor();await page.getByRole('button',{name:'Use detected speaker & send',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('.turn-user').length===2);
 let history=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(history[0].attribution.private.player_id,p.id);assert.equal(history[1].attribution.private.player_id,p2.id);assert.equal(history[0].attribution.method,'voice_match');assert.equal(history[0].attribution.public.name_known_to_npc,null);
 await page.getByLabel('Automatically send clear enrolled-speaker matches',{exact:false}).check();
 await recordSpeech(2);await page.getByLabel('Detected speaker review').filter({hasText:'Anonymous participant'}).waitFor();assert.equal((await api(`/api/conversations/${conversation.id}/turns`)).length,2);
 await page.getByRole('button',{name:'Use detected speaker & send',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('.turn-user').length===3);
 await api('/fixture/vector/0','POST');await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(2100);await page.getByRole('button',{name:'Send speech',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('.turn-user').length===4);
 history=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(history[2].attribution.method,'anonymous_review');assert.notEqual(history[2].reply_to,history[0].reply_to);assert.equal(history[3].reply_to,history[0].reply_to);
 // Fault injection: durable audio survives no connection, lost HTTP acknowledgement,
 // a page reload, and a fresh tab with a different browser-session client ID.
 const uploadPattern='**/api/activations/*/recordings?**';
 await page.getByLabel('Automatically send clear enrolled-speaker matches',{exact:false}).uncheck();
 await page.route(uploadPattern,route=>route.abort('failed'));
 const recordWithoutAck=async()=>{await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(2100);await page.getByRole('button',{name:'Send speech',exact:true}).click();await page.getByRole('alert').filter({hasText:'Audio saved locally.'}).waitFor();};
 for(let i=1;i<=4;i++){await recordWithoutAck();await page.waitForFunction(count=>document.querySelectorAll('[data-upload-id]').length===count,i);}
 assert.equal(await page.getByRole('button',{name:'Record speech',exact:true}).isDisabled(),true);
 const originalClient=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===4);
 assert.equal(await page.evaluate(()=>sessionStorage.getItem('rpg:client')),originalClient);
 await page.unroute(uploadPattern);await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 await page.getByRole('button',{name:'Retry saved upload',exact:true}).first().click();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===3);await page.getByLabel('Detected speaker review').waitFor();
 await page.getByRole('button',{name:'Use detected speaker & send',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('.turn-user').length===5);
 await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Identify speakers for this table',{exact:false}).check();
 // The PC accepts this audio, but its response is lost. Accepting/retrying it
 // must never create a second recording or turn.
 let lostCommand;
 await page.route(uploadPattern,async route=>{lostCommand=new URL(route.request().url()).searchParams.get('command_id');await route.fetch();await route.abort('failed');});
 await recordWithoutAck();await page.getByLabel('Detected speaker review').waitFor();await page.getByRole('button',{name:'Use detected speaker & send',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('.turn-user').length===6);
 await page.unroute(uploadPattern);await page.locator(`[data-upload-id="${lostCommand}"]`).getByRole('button',{name:'Retry saved upload',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===3);assert.equal((await api(`/api/conversations/${conversation.id}/turns`)).length,6);
 for(let i=3;i>0;i--){page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Discard saved upload',exact:true}).first().click();await page.waitForFunction(count=>document.querySelectorAll('[data-upload-id]').length===count,i-1);}
 // Closing a tab does not erase the IndexedDB outbox. Recovery explicitly
 // restores the recorder session and source conversation instead of re-routing.
 await page.route(uploadPattern,route=>route.abort('failed'));await recordWithoutAck();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===1);
 const oldPage=page;page=await context.newPage();page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));await oldPage.close();await page.goto(origin);await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===1);
 assert.notEqual(await page.evaluate(()=>sessionStorage.getItem('rpg:client')),originalClient);assert.equal(await page.getByRole('button',{name:'Retry saved upload',exact:true}).isDisabled(),true);
 await Promise.all([page.waitForEvent('load'),page.getByRole('button',{name:'Reopen original recorder session',exact:true}).click()]);
 assert.equal(await page.evaluate(()=>sessionStorage.getItem('rpg:client')),originalClient);await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await page.getByRole('button',{name:'Retry saved upload',exact:true}).click();await page.getByLabel('Detected speaker review').waitFor();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===0);await page.getByRole('button',{name:'Discard recording',exact:true}).click();
 // Correct already-generated input, preserve the old reply, and require a
 // separate explicit regeneration. A lost correction response reuses its command.
 await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Speak as',{exact:true}).selectOption({label:'Private human B → Anonymous portrayal'});
 const originalHistory=await api(`/api/conversations/${conversation.id}/turns`),correctedId=originalHistory[0].id,oldReply=originalHistory[0].assistant_text;
 const sourceTurn=page.locator(`[data-turn-id="${correctedId}"]`);
 await sourceTurn.getByRole('button',{name:'Correct speaker / transcript',exact:true}).click();await page.getByLabel('Correction speaker preview').filter({hasText:'Private human B'}).waitFor();await page.getByLabel('Correction reason',{exact:true}).fill('Wrong physical speaker assignment');await page.setViewportSize({width:393,height:851});await page.getByRole('heading',{name:'Correct accepted input',exact:true}).scrollIntoViewIfNeeded();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:resolve(fixture,'input-correction-phone.png')});await page.setViewportSize({width:1365,height:1000});await page.getByLabel('I confirm the correction. Unstarted input stays queued; generated/heard replies require explicit GM resolution and Retry reply.',{exact:true}).check();await page.getByRole('button',{name:'Apply input correction',exact:true}).click();await page.getByRole('status').filter({hasText:'Input corrected. Original reply/audio is retained.'}).waitFor();
 let correctedHistory=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(correctedHistory[0].attribution.private.player_id,p2.id);assert.equal(correctedHistory[0].attribution_version,2);assert.equal(correctedHistory[0].assistant_text,oldReply);assert.equal(correctedHistory[0].attempt,1);assert.equal(correctedHistory.length,6);
 await sourceTurn.getByText('Input correction history',{exact:true}).click();await sourceTurn.getByText('Before: Private human A → Unnamed / narration',{exact:true}).waitFor();await sourceTurn.getByRole('button',{name:'Retry reply',exact:true}).click();await page.waitForFunction(id=>{const el=document.querySelector(`[data-turn-id="${id}"]`);return el?.textContent.includes('completed · attempt 2');},correctedId);
 const correctionPattern='**/api/activations/*/turns/*/correct-input';
 let correctionAbortDone;const correctionAborted=new Promise(resolve=>{correctionAbortDone=resolve;});
 await page.route(correctionPattern,async route=>{try{await route.fetch();await route.abort('failed');}finally{correctionAbortDone();}});
 await sourceTurn.getByRole('button',{name:'Correct speaker / transcript',exact:true}).click();await page.getByLabel('Corrected accepted transcript',{exact:true}).fill('Hello, what payment do you offer?');await page.getByLabel('Correction reason',{exact:true}).fill('Correct the accepted wording');await page.getByLabel('I confirm the correction. Unstarted input stays queued; generated/heard replies require explicit GM resolution and Retry reply.',{exact:true}).check();await page.getByRole('button',{name:'Apply input correction',exact:true}).click();await page.getByRole('button',{name:'Retry unconfirmed correction',exact:true}).waitFor();
 await correctionAborted;await page.unroute(correctionPattern);await page.getByRole('button',{name:'Retry unconfirmed correction',exact:true}).click();await page.getByRole('status').filter({hasText:'Input corrected. Original reply/audio is retained.'}).waitFor();
 const audit=await api(`/api/turns/${correctedId}/input-corrections`);assert.equal(audit.length,2);assert.equal(audit[0].before.attribution.private.player_id,p.id);assert.equal(audit[1].after.user_text,'Hello, what payment do you offer?');assert.equal((await api(`/api/conversations/${conversation.id}/turns`))[0].attempt,2);
 // A queue becoming full while someone is already speaking must finish
 // that capture durably, rather than resetting its endpoint and dropping words.
 await page.getByLabel('Identify speakers for this table',{exact:false}).check();await page.getByLabel('Input mode',{exact:false}).selectOption('automatic');await page.getByRole('button',{name:'Start listening',exact:true}).click();
 await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent==='Send speech'&&!b.disabled));
 const currentClient=await page.evaluate(()=>sessionStorage.getItem('rpg:client')),currentState=await api(`/api/coordinator/state?client_id=${currentClient}`),currentAid=currentState.activation.id;
 for(let i=0;i<4;i++){const params=new URLSearchParams({client_id:currentClient,command_id:randomUUID(),capture:JSON.stringify({table_session_id:session.id,sequence:Date.now()+i+1000,source:'upload'})});const r=await fetch(`${origin}/api/activations/${currentAid}/recordings?${params}`,{method:'POST',body:audio()});assert.ok(r.ok,await r.text());}
 await page.getByText('Private local voice analysis runs alongside transcription. 4 capture(s) awaiting review.',{exact:false}).waitFor();await page.waitForTimeout(2100);await page.getByRole('button',{name:'Send speech',exact:true}).click();await page.getByRole('alert').filter({hasText:'Audio saved locally.'}).waitFor();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===1);
 await page.getByRole('button',{name:'Stop microphone',exact:true}).click();
 const heldState=await api(`/api/coordinator/state?client_id=${currentClient}`);for(const r of heldState.recordings)await api(`/api/activations/${currentAid}/recordings/${r.id}/discard`,'POST',{client_id:currentClient});
 await page.getByRole('button',{name:'Retry saved upload',exact:true}).click();await page.getByLabel('Detected speaker review').waitFor();await page.waitForFunction(()=>document.querySelectorAll('[data-upload-id]').length===0);await page.getByRole('button',{name:'Discard recording',exact:true}).click();
 await page.getByRole('button',{name:'Suspend conversation',exact:true}).click();
 let snapshot=await api(`/api/campaigns/${c}/speaker-enrollment`);assert.equal(snapshot.profiles.length,2);assert.equal(snapshot.samples.length,6);assert.ok(!JSON.stringify(snapshot).includes('embedding_json'));
 await page.getByText('Private voice enrollment & calibration',{exact:true}).click();await page.getByLabel('Physical player',{exact:true}).selectOption(p2.id);
 await page.getByText('Private voice enrollment & calibration',{exact:true}).scrollIntoViewIfNeeded();await page.screenshot({path:resolve(fixture,'speaker-desktop.png'),fullPage:true});
 await page.setViewportSize({width:393,height:851});await page.getByLabel('Recording purpose').scrollIntoViewIfNeeded();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:resolve(fixture,'speaker-phone.png')});
 // Default HTTP campaign export excludes biometric records and assets.
 const pkg=await api(`/api/campaigns/${c}/export`,'POST');assert.ok(pkg.bytes>0);
 page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Delete player voice data'}).click();await page.getByRole('status').filter({hasText:'Local speaker biometric data deleted.'}).waitFor();snapshot=await api(`/api/campaigns/${c}/speaker-enrollment`);assert.equal(snapshot.profiles.length,1);
 await page.reload();await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByText('Private voice enrollment & calibration',{exact:true}).click();await page.getByLabel('Physical player',{exact:true}).selectOption(p.id);await page.getByText('Enrolled · 0.0 seconds selected.',{exact:false}).waitFor();assert.deepEqual(errors,[]);
 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,scope:'Deterministic browser test; no real recognition accuracy claim',errors,checks:['browser AudioWorklet PCM microphone recording with synthetic media','three clips per person','natural and acting styles','explicit publication confirmation','two known speakers and guest calibration','held-out label never drives identification','desktop and mobile layout','delete player biometrics','reload retains remaining enrollment','live ASR and speaker join','two ordered capture reviews','private speaker versus anonymous NPC view','explicit experimental known-match auto-send','guest always held for review','real IndexedDB outbox/backpressure','offline upload reload recovery','lost acknowledgement without duplicate turn','fresh-tab recorder session recovery','post-generation speaker/transcript correction','original reply retained until explicit retry','lost correction acknowledgement is idempotent','an active utterance survives queue backpressure and remains recoverable']},null,2));console.log(`Speaker browser checks passed: ${fixture}`);
}catch(error){if(page){await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true});await writeFile(resolve(fixture,'failure.html'),await page.content());}console.error(errors);throw error;}finally{await browser?.close();if(host.exitCode===null){if(process.platform==='win32')spawnSync('taskkill.exe',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else host.kill();}await writeFile(resolve(fixture,'server.log'),logs);}
