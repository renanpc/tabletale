// Actual browser microphone/PCM/outbox + HTTP/SQLite; deterministic analysis/LM.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`capture-recovery-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
await mkdir(fixture,{recursive:true});
const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);
const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;
const source=`
import sys,httpx,uvicorn,soundfile as sf
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
calls=[]
class Language:
    async def stream(self,config,history,text):
        calls.append({'config':config,'history':history,'text':text})
        assert 'PRIVATE_' not in str(config)+str(history)+text
        yield 'I heard: '+text.replace('\\n',' ')
class Transcriber:
    state='ready';detail='Deterministic browser source words'
    async def prepare(self,language='en'):pass
    async def stop(self):pass
    attempts=0
    async def transcribe_detailed(self,path,language='en'):
        self.attempts+=1
        if self.attempts==1:raise RuntimeError('No usable original words: fixture failure.')
        info=sf.info(path);assert info.samplerate==16000 and info.channels==1
        words=['What',' do',' you',' pay?',' Onde',' fica',' a',' carroça?'];count=info.frames
        return {'text':''.join(words),'sample_rate':16000,'sample_count':count,'alignment_complete':True,'segments':[],
                'words':[{'word_id':i,'text':w,'start_sample':round(i*count/8),'end_sample':round((i+1)*count/8),'timing':'word','probability':.99} for i,w in enumerate(words)]}
class Speaker:
    state='ready';detail='Deterministic one-label segmentation fixture';metadata={}
    async def prepare(self):pass
    async def stop(self):pass
    async def diarize(self,path):
        count=sf.info(path).frames
        return {'sample_rate':16000,'sample_count':count,'segments':[{'start_sample':0,'end_sample':count,'speaker':0,'state':'clean'}]}
    async def embed(self,path,**kwargs):return {'eligible':False,'reason':'Synthetic browser fixture: assign manually.','quality':{}}
app=create_app(Settings(data_dir=Path(sys.argv[1]),frontend_dir=Path(sys.argv[1])/'frontend',port=int(sys.argv[2])),language_engine=Language(),transcriber=Transcriber(),speaker_engine=Speaker(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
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
 const campaign=await api('/api/campaigns','POST',{name:'Boundary revision browser fixture'}),npc=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Gundren',template_id:'blank'}),conversation=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room'});
 const session=await api(`/api/campaigns/${campaign.id}/table-sessions`,'POST',{title:'Room'});await api(`/api/table-sessions/${session.id}`,'PUT',{title:'Room',enabled:true,expected_version:1});
 const castings=[];for(const suffix of ['A','B','C']){const player=await api(`/api/campaigns/${campaign.id}/players`,'POST',{label:`PRIVATE_HUMAN_${suffix}`}),pc=await api(`/api/campaigns/${campaign.id}/player-characters`,'POST',{name:`PRIVATE_TRUE_NAME_${suffix}`});castings.push(await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:player.id,player_character_id:pc.id}));}
 const fakeMicrophone=resolve(fixture,'microphone.wav'),mic=Buffer.alloc(44+16000*9*2);mic.write('RIFF',0);mic.writeUInt32LE(mic.length-8,4);mic.write('WAVEfmt ',8);mic.writeUInt32LE(16,16);mic.writeUInt16LE(1,20);mic.writeUInt16LE(1,22);mic.writeUInt32LE(16000,24);mic.writeUInt32LE(32000,28);mic.writeUInt16LE(2,32);mic.writeUInt16LE(16,34);mic.write('data',36);mic.writeUInt32LE(mic.length-44,40);for(let i=0;i<16000*9;i++)mic.writeInt16LE(Math.round(18000*Math.sin(i*.07)),44+i*2);await writeFile(fakeMicrophone,mic);
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-audio-capture=${fakeMicrophone}`]});page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(origin);await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_A → PRIVATE_TRUE_NAME_A'});await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 const timing=page.getByLabel('NPC reply timing',{exact:true});await timing.getByLabel('Reply mode',{exact:true}).selectOption('paused');await timing.getByText('NPC replies are paused.',{exact:false}).waitFor();
 await page.getByLabel('Identify speakers for this table · review before sending',{exact:true}).check();await page.getByLabel('Multi-speaker recording review · keep every word and assign each voice',{exact:true}).check();await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(4200);await page.getByRole('button',{name:'Send speech',exact:true}).click();


 const clientId=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));let state;
 for(let i=0;i<100;i++){state=await api(`/api/coordinator/state?client_id=${clientId}`);if(state.recordings[0]?.state==='failed')break;await page.waitForTimeout(100);}
 const original=state.recordings[0],aid=state.activation.id;assert.equal(original.state,'failed');assert.ok(!original.analysis);assert.equal((await api('/calls')).length,0);
 const originalUrl=`/api/activations/${aid}/recordings/${original.id}/source-audio?client_id=${clientId}`,originalBytes=Buffer.from(await (await fetch(origin+originalUrl)).arrayBuffer());
 const waiting=[];
 for(let i=1;i<=4;i++){
  const capture={table_session_id:session.id,sequence:original.speaker.capture.sequence+i,source:'upload',multi_speaker:true,chain_id:randomUUID(),previous_sequence:null};
  const params=new URLSearchParams({client_id:clientId,command_id:randomUUID(),capture:JSON.stringify(capture)});const r=await fetch(`${origin}/api/activations/${aid}/recordings?${params}`,{method:'POST',body:mic});assert.ok(r.ok,await r.clone().text());const pending=await r.json();
  let value;for(let n=0;n<100;n++){value=(await api(`/api/coordinator/state?client_id=${clientId}`)).recordings.find(r=>r.id===pending.id);if(value?.state==='review')break;await page.waitForTimeout(100);}assert.equal(value?.state,'review');waiting.push(value);
 }
 await page.waitForFunction(()=>document.querySelector('[aria-label="Pending recording"]')?.options.length===5);assert.equal(await page.getByRole('button',{name:'Record speech',exact:true}).isDisabled(),true);
 const repeat=page.getByLabel('Repeat held recording',{exact:true});await repeat.locator(':scope > summary').click();await repeat.getByLabel('Reason for recording a replacement',{exact:true}).fill('PRIVATE_RECOVERY_REASON: repeat all voices separately.');await repeat.getByLabel('Keep the complete original and record a separate repetition for review.',{exact:true}).check();
 assert.equal(await repeat.getByRole('button',{name:'Record replacement for this held source',exact:true}).isEnabled(),true);await repeat.getByRole('button',{name:'Record replacement for this held source',exact:true}).click();await page.waitForTimeout(4200);await page.getByRole('button',{name:'Send speech',exact:true}).click();
 const review=page.getByLabel('Multi-speaker recording review',{exact:true});await review.getByRole('button',{name:'Save complete recovery',exact:true}).waitFor();state=await api(`/api/coordinator/state?client_id=${clientId}`);const replacement=state.recordings.find(r=>r.repair_for===original.id);assert.ok(replacement?.analysis);assert.equal(state.pending_capture_count,5);assert.notEqual(replacement.speaker.capture.frame_clock.stream_id,original.speaker.capture.frame_clock.stream_id);
 await review.getByLabel('Split before word in contribution 1',{exact:true}).selectOption('4');await review.getByRole('button',{name:'Split contribution 1',exact:true}).click();for(let i=1;i<=2;i++){await review.getByLabel(`Speaker for contribution ${i}`,{exact:true}).selectOption(castings[i-1].id);await review.getByLabel(`I checked the transcript, boundaries, speaker and role for contribution ${i}`,{exact:true}).check();}
 await review.getByLabel('Text for contribution 1',{exact:true}).fill('Meu nome é João.');await review.getByLabel('I checked the transcript, boundaries, speaker and role for contribution 1',{exact:true}).check();await review.getByLabel('I checked the full repetition. Resolve the original source and save this review; hold it until its source order is ready.',{exact:true}).check();
 let savedBody,lostSave=false;await page.route('**/capture-replacements',async route=>{if(lostSave){assert.deepEqual(route.request().postDataJSON(),savedBody);return route.continue();}lostSave=true;savedBody=route.request().postDataJSON();const response=await route.fetch();assert.equal(response.status(),200,await response.text());const value=await response.json();assert.equal(value.held,true);await route.abort('failed');});await review.getByRole('button',{name:'Save complete recovery',exact:true}).click();
 const unconfirmed=page.getByLabel('Unconfirmed source group recovery',{exact:true});await unconfirmed.waitFor();assert.equal((await api('/calls')).length,0);await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await unconfirmed.getByRole('button',{name:'Retry unconfirmed group',exact:true}).click();await unconfirmed.waitFor({state:'hidden'});
 let after=(await api(`/api/coordinator/state?client_id=${clientId}`));const saved=after.recordings.find(r=>r.id===replacement.id);assert.ok(saved.repair_reservation_id);assert.ok(!after.recordings.some(r=>r.id===original.id));assert.equal(after.pending_capture_count,4);assert.equal((await api('/calls')).length,0);
 // Move a saved review to a different browser. It must keep its original source scope.
 const phoneContext=await browser.newContext({viewport:{width:390,height:844}}),phone=await phoneContext.newPage();phone.setDefaultTimeout(15000);phone.on('pageerror',e=>errors.push(String(e)));await phone.goto(origin);await phone.getByRole('tab',{name:'Conversation',exact:true}).click();await phone.getByRole('button',{name:'Resume conversation',exact:true}).click();const handoff=phone.getByLabel('Recover another recorder session',{exact:true});await handoff.locator(':scope > summary').click();await handoff.getByLabel('Recorder takeover reason',{exact:true}).fill('PRIVATE_PHONE_REASON');await handoff.getByLabel('I will take over the original recorder session and review its pending sources; the older controller will stop.',{exact:true}).check();await handoff.getByRole('button',{name:'Take over original recorder session',exact:true}).click();await phone.waitForFunction(expected=>sessionStorage.getItem('rpg:client')===expected,clientId);
 const phoneReview=phone.getByLabel('Multi-speaker recording review',{exact:true}),choose=async id=>{await phone.getByLabel('Pending recording',{exact:true}).selectOption(id);await phoneReview.locator(`[aria-label="Saved whole-recording recovery"]`).count();await phone.waitForTimeout(200);};
 await choose(replacement.id);const savedPanel=phone.getByLabel('Saved whole-recording recovery',{exact:true});await savedPanel.getByText('Meu nome é João.',{exact:true}).waitFor();await savedPanel.getByRole('button',{name:'Commit saved recovery',exact:true}).click();await savedPanel.getByRole('status').filter({hasText:'earlier capture'}).waitFor();assert.equal((await api('/calls')).length,0);
 for(const source of waiting){
  await choose(source.id);await phoneReview.getByLabel('I checked the transcript, boundaries, speaker and role for contribution 1',{exact:true}).check();await phoneReview.getByRole('button',{name:'Send contributions together',exact:true}).click();await phone.waitForFunction(id=>!Array.from(document.querySelector('[aria-label="Pending recording"]')?.options??[]).some(o=>o.value===id),source.id);
 }
 const phoneTiming=phone.getByLabel('NPC reply timing',{exact:true});await phoneTiming.getByRole('button',{name:'Answer pending input',exact:true}).click();await phoneTiming.getByText('0 unanswered input(s)',{exact:false}).waitFor();let calls=await api('/calls');assert.equal(calls.length,1);assert.ok(!JSON.stringify(calls).includes('João'));
 await choose(replacement.id);let lostCommit=false,commitPath;await phone.route('**/capture-recoveries/*/commit',async route=>{if(lostCommit){assert.equal(new URL(route.request().url()).pathname,commitPath);return route.continue();}lostCommit=true;commitPath=new URL(route.request().url()).pathname;const response=await route.fetch();assert.equal(response.status(),200,await response.text());assert.ok((await response.json()).turn);await route.abort('failed');});await savedPanel.getByRole('button',{name:'Commit saved recovery',exact:true}).click();
 const unconfirmedCommit=phone.getByLabel('Unconfirmed recovery commits',{exact:true});await unconfirmedCommit.waitFor();await phone.reload();await phone.getByRole('tab',{name:'Conversation',exact:true}).click();await phone.getByRole('button',{name:'Resume conversation',exact:true}).click();await unconfirmedCommit.getByRole('button',{name:'Retry unconfirmed recovery commit',exact:true}).click();await unconfirmedCommit.waitFor({state:'hidden'});assert.equal((await api('/calls')).length,1);
 await phoneTiming.getByRole('button',{name:'Answer pending input',exact:true}).click();await phoneTiming.getByText('0 unanswered input(s)',{exact:false}).waitFor();calls=await api('/calls');assert.equal(calls.length,2);assert.equal(calls[1].text,'Meu nome é João.\nOnde fica a carroça?');assert.equal(new Set(calls[1].config.group_utterances.map(m=>m.speaker.contact_ref)).size,2);assert.ok(!JSON.stringify(calls).includes('PRIVATE_'));
 const finalState=await api(`/api/coordinator/state?client_id=${clientId}`),input=finalState.turns.find(t=>t.user_text==='Meu nome é João.\nOnde fica a carroça?');assert.ok(input);assert.equal(finalState.recordings.length,0);const sources=await api(`/api/activations/${finalState.activation.id}/turns/${input.id}/source-analyses?client_id=${clientId}`);assert.equal(sources.at(-1).whole_source_superseded,true);const raw=await fetch(`${origin}/api/activations/${finalState.activation.id}/recordings/${sources.at(-1).recording_id}/source-audio?client_id=${clientId}`);assert.deepEqual(Buffer.from(await raw.arrayBuffer()),originalBytes);
 await phone.screenshot({path:resolve(fixture,'phone-recovered-conversation.png'),fullPage:true});assert.ok(await phone.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));assert.deepEqual(errors,[]);
 const report={passed:true,fixture,scope:'Two isolated Chrome contexts, actual fake-device PCM/AudioWorklet/outbox, HTTP and SQLite. Deterministic ASR failure/analysis/LM; manual name correction. No actual room, phone hardware or speaker-accuracy claim.',checks:['zero-word original audio retained','four later reviews fill ordinary intake','one explicit replacement still records through PCM','all words independently split and assigned to two castings','complete held review does not introduce a name or invoke model','lost save ACK and reload recover identical original operation','saved recovery survives cross-browser recorder takeover','commit remains held behind earlier source order','four earlier sources accepted before later introduction','lost accepted commit ACK survives reload without duplicate input','one subsequent reply includes both replacement speakers','private reasons and roster excluded from model','original raw bytes replay from accepted source history','phone viewport without overflow'],errors};await writeFile(resolve(fixture,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({fixture,checks:report.checks.length,errors}));
}catch(error){if(browser)for(const [i,context] of browser.contexts().entries())for(const p of context.pages()){await p.screenshot({path:resolve(fixture,'failure-context-'+i+'.png'),fullPage:true}).catch(()=>{});await writeFile(resolve(fixture,'failure-context-'+i+'.txt'),await p.locator('body').innerText()).catch(()=>{});}if(page)await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true}).catch(()=>{});console.error(logs.slice(-6000));throw error;}finally{await browser?.close();host.kill();}
