// Actual browser microphone/PCM/outbox + HTTP/SQLite; deterministic analysis/LM.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`handoff-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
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
    async def transcribe_detailed(self,path,language='en'):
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

 const originalReview=page.getByLabel('Multi-speaker recording review',{exact:true});await originalReview.waitFor();const originalClient=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));const oldState=await api(`/api/coordinator/state?client_id=${originalClient}`),originalSource=oldState.recordings[0],oldActivation=oldState.activation;
 assert.equal((await api('/calls')).length,0);
 // A controller change must retain active table PCM outside the PC as well.
 await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(2200);
 const phoneContext=await browser.newContext({viewport:{width:390,height:844}}),phone=await phoneContext.newPage();phone.setDefaultTimeout(15000);phone.on('pageerror',e=>errors.push(String(e)));await phone.goto(origin);await phone.getByRole('tab',{name:'Conversation',exact:true}).click();await phone.getByRole('button',{name:'Resume conversation',exact:true}).click();
 const initiatingClient=await phone.evaluate(()=>sessionStorage.getItem('rpg:client'));assert.notEqual(initiatingClient,originalClient);await page.getByLabel('Pending recording uploads',{exact:true}).waitFor();
 const heldPrefix=await page.evaluate(()=>new Promise((resolve,reject)=>{const open=indexedDB.open('rpg-platform-audio-outbox',1);open.onerror=()=>reject(open.error);open.onsuccess=()=>{const db=open.result,request=db.transaction('recordings','readonly').objectStore('recordings').getAll();request.onsuccess=()=>{resolve(request.result.map(row=>({client_id:row.client_id,origin_activation_id:row.origin_activation_id,bytes:row.blob.size,clock:row.metadata?.frame_clock})));db.close();};request.onerror=()=>reject(request.error);};}));assert.equal(heldPrefix.length,1);assert.equal(heldPrefix[0].client_id,originalClient);assert.equal(heldPrefix[0].origin_activation_id,oldActivation.id);assert.equal(heldPrefix[0].clock.interrupted,true);assert.ok(heldPrefix[0].clock.end_frame-heldPrefix[0].clock.start_frame>heldPrefix[0].clock.sample_rate);assert.equal(heldPrefix[0].bytes,44+2*(heldPrefix[0].clock.end_frame-heldPrefix[0].clock.start_frame));
 const recovery=phone.getByLabel('Recover another recorder session',{exact:true});await recovery.locator(':scope > summary').click();await recovery.getByText('What do you pay? Onde fica a carroça?',{exact:false}).waitFor();
 await phone.getByLabel('Scene or dialogue',{exact:true}).fill('Unsent scene fragment');assert.equal(await recovery.getByRole('button',{name:'Take over original recorder session',exact:true}).isDisabled(),true);await phone.getByLabel('Scene or dialogue',{exact:true}).fill('');
 await recovery.getByLabel('Recorder takeover reason',{exact:true}).fill('PRIVATE_RECOVERY_REASON: continue on phone.');await recovery.getByLabel('I will take over the original recorder session and review its pending sources; the older controller will stop.',{exact:true}).check();
 let lost=false,originalBody;await phone.route('**/take-over-recorder',async route=>{if(lost){assert.deepEqual(route.request().postDataJSON(),originalBody);return route.continue();}lost=true;originalBody=route.request().postDataJSON();await route.fetch();await route.abort('failed');});await recovery.getByRole('button',{name:'Take over original recorder session',exact:true}).click();await recovery.getByRole('button',{name:'Retry unconfirmed recorder handoff',exact:true}).waitFor();assert.equal((await api('/calls')).length,0);
 let transferred=await api(`/api/coordinator/state?client_id=${originalClient}`);assert.equal(transferred.activation.client_id,originalClient);assert.notEqual(transferred.activation.id,oldActivation.id);assert.deepEqual(transferred.recordings[0],originalSource);
 const retryBlocked=await fetch(origin+`/api/activations/${oldActivation.id}/input-groups`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({client_id:originalClient,command_id:randomUUID(),members:[{id:randomUUID(),text:originalSource.analysis.transcript.text,source:{recording_id:originalSource.id,analysis_id:originalSource.analysis.id,word_ids:[0,1,2,3,4,5,6,7],review_confirmed:true}}]})});assert.equal(retryBlocked.status,409);
 await phone.reload();await phone.getByRole('tab',{name:'Conversation',exact:true}).click();await recovery.getByRole('button',{name:'Retry unconfirmed recorder handoff',exact:true}).click();await phone.waitForFunction(expected=>sessionStorage.getItem('rpg:client')===expected,originalClient);
 const recoveredReview=phone.getByLabel('Multi-speaker recording review',{exact:true});await recoveredReview.waitFor();await recoveredReview.getByLabel('Split before word in contribution 1',{exact:true}).selectOption('4');await recoveredReview.getByRole('button',{name:'Split contribution 1',exact:true}).click();for(let i=1;i<=2;i++){await recoveredReview.getByLabel(`Speaker for contribution ${i}`,{exact:true}).selectOption(castings[i-1].id);await recoveredReview.getByLabel(`I checked the transcript, boundaries, speaker and role for contribution ${i}`,{exact:true}).check();}
 await phone.screenshot({path:resolve(fixture,'phone-recovered-source.png'),fullPage:true});assert.ok(await phone.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await recoveredReview.getByRole('button',{name:'Send contributions together',exact:true}).click();await recoveredReview.waitFor({state:'hidden'});
 const phoneTiming=phone.getByLabel('NPC reply timing',{exact:true});await phoneTiming.getByRole('button',{name:'Answer pending input',exact:true}).click();await phoneTiming.getByText('0 unanswered input(s)',{exact:false}).waitFor();const calls=await api('/calls');assert.equal(calls.length,1);assert.equal(calls[0].text,'What do you pay?\nOnde fica a carroça?');assert.equal(new Set(calls[0].config.group_utterances.map(m=>m.speaker.contact_ref)).size,2);assert.ok(!JSON.stringify(calls).includes('PRIVATE_'));
 transferred=await api(`/api/coordinator/state?client_id=${originalClient}`);const activeId=transferred.activation.id;
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByText('Activation ended or another controller took over. Resume this conversation explicitly to take control.',{exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Send message',exact:true}).isDisabled(),true);assert.equal((await api(`/api/coordinator/state?client_id=${originalClient}`)).activation.id,activeId);await page.getByLabel('Pending recording uploads',{exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Download saved recording',exact:true}).isEnabled(),true);
 await phone.getByText('Players & characters · private GM roster',{exact:true}).click();await phone.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_A → PRIVATE_TRUE_NAME_A'});await phone.getByLabel('Identify speakers for this table · review before sending',{exact:true}).check();await phone.getByLabel('Multi-speaker recording review · keep every word and assign each voice',{exact:true}).check();await phone.getByRole('button',{name:'Record speech',exact:true}).click();await phone.waitForTimeout(3200);await phone.getByRole('button',{name:'Send speech',exact:true}).click();await recoveredReview.waitFor();const latest=(await api(`/api/coordinator/state?client_id=${originalClient}`)).recordings[0];assert.notEqual(latest.speaker.capture.frame_clock.stream_id,originalSource.speaker.capture.frame_clock.stream_id);assert.equal(latest.speaker.capture.origin_activation_id,activeId);assert.deepEqual(errors,[]);
 const report={passed:true,fixture,scope:'Two isolated headless Chrome contexts and real fake-device PCM/AudioWorklet/IndexedDB, HTTP and SQLite; deterministic ASR/segmenter/LM. No actual phone hardware or speaker-accuracy claim.',checks:['pending source received from original browser microphone','different device lists scoped PC-acknowledged sources','local unsent draft blocks takeover','handoff preserves original source/analysis/chain/frame fields','no automatic NPC greeting or source acceptance','old activation cannot accept source','lost committed handoff ACK and reload recover exact original command','new browser resumes original recorder and reviews all words independently','one group/reply covers both speakers with private canaries excluded','older browser remains superseded even after reload','new microphone starts a new stream in the resumed activation','phone viewport without horizontal overflow'],errors};await writeFile(resolve(fixture,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({fixture,checks:report.checks.length,errors}));
}catch(error){if(page)await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true}).catch(()=>{});console.error(logs.slice(-6000));throw error;}finally{await browser?.close();host.kill();}
