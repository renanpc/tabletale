// Actual browser microphone/PCM/outbox + HTTP/SQLite; deterministic analysis/LM.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`source-frame-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
await mkdir(fixture,{recursive:true});
const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);
const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;
const source=`
import sys,httpx,uvicorn,soundfile as sf
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
class Language:
    async def stream(self,config,history,text):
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
@app.get('/fixture')
def identity():return {'root':sys.argv[1]}
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
`;
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-c',source,fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let browser,page,logs='';host.stdout.on('data',d=>logs+=d);host.stderr.on('data',d=>logs+=d);const errors=[];
async function api(path,method='GET',body){const r=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(r.ok,`${path}: ${await r.clone().text()}`);return r.json();}
try{
 let id;for(let i=0;i<80;i++){if(host.exitCode!==null)throw new Error(logs);try{id=await api('/fixture');break;}catch{await new Promise(r=>setTimeout(r,100));}}assert.equal(id?.root,fixture);
 const campaign=await api('/api/campaigns','POST',{name:'Frame ownership browser fixture'}),npc=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Gundren',template_id:'blank'}),conversation=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room'});
 const session=await api(`/api/campaigns/${campaign.id}/table-sessions`,'POST',{title:'Room'});await api(`/api/table-sessions/${session.id}`,'PUT',{title:'Room',enabled:true,expected_version:1});
 const castings=[];for(const suffix of ['A','B']){const player=await api(`/api/campaigns/${campaign.id}/players`,'POST',{label:`PRIVATE_HUMAN_${suffix}`}),pc=await api(`/api/campaigns/${campaign.id}/player-characters`,'POST',{name:`PRIVATE_TRUE_NAME_${suffix}`});castings.push(await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:player.id,player_character_id:pc.id}));}
 const wav=(start,end)=>{const mic=Buffer.alloc(44+(end-start)*2);mic.write('RIFF',0);mic.writeUInt32LE(mic.length-8,4);mic.write('WAVEfmt ',8);mic.writeUInt32LE(16,16);mic.writeUInt16LE(1,20);mic.writeUInt16LE(1,22);mic.writeUInt32LE(16000,24);mic.writeUInt32LE(32000,28);mic.writeUInt16LE(2,32);mic.writeUInt16LE(16,34);mic.write('data',36);mic.writeUInt32LE(mic.length-44,40);for(let i=start;i<end;i++)mic.writeInt16LE(Math.round(18000*Math.sin(i*.07)),44+(i-start)*2);return mic;};
 const fakeMicrophone=resolve(fixture,'microphone.wav');await writeFile(fakeMicrophone,wav(0,16000*9));
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-audio-capture=${fakeMicrophone}`]});page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(origin);await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_A → PRIVATE_TRUE_NAME_A'});await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await page.getByLabel('Identify speakers for this table · review before sending',{exact:true}).check();await page.getByLabel('Multi-speaker recording review · keep every word and assign each voice',{exact:true}).check();
 await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(4200);await page.getByRole('button',{name:'Send speech',exact:true}).click();
 const panel=page.getByLabel('Multi-speaker recording review',{exact:true});await panel.waitFor();const clientId=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));let state=await api(`/api/coordinator/state?client_id=${clientId}`);const actual=state.recordings[0],aid=state.activation.id,clock=actual.speaker.capture.frame_clock;
 assert.ok(clock.stream_id&&clock.end_frame>clock.start_frame);assert.equal(clock.sample_rate,24000);assert.equal(actual.source_frames.state,'distinct_frames');assert.equal(actual.analysis.transcript.sample_count,Math.ceil((clock.end_frame-clock.start_frame)*16000/clock.sample_rate));
 async function sendCurrent(recordingId){const form=page.getByLabel('Multi-speaker recording review',{exact:true});await form.waitFor();if(recordingId)await page.waitForFunction(id=>document.querySelector('[aria-label="Multi-speaker recording review"]')?.getAttribute('data-recording-id')===id,recordingId);await form.getByLabel('Text for contribution 1',{exact:true}).waitFor();for(let i=1;i<=await form.getByLabel(/Text for contribution/).count();i++){await form.getByLabel(`Speaker for contribution ${i}`,{exact:true}).selectOption(castings[Math.min(i-1,1)].id);await form.getByLabel(`I checked the transcript, boundaries, speaker and role for contribution ${i}`,{exact:true}).check();}await form.getByRole('button',{name:'Send contributions together',exact:true}).click();}
 await sendCurrent(actual.id);await panel.waitFor({state:'hidden'});
 const stream=randomUUID(),chain=randomUUID(),sequence=actual.speaker.capture.sequence+1;
 async function upload(seq,start,end){const metadata={table_session_id:session.id,sequence:seq,source:'upload',multi_speaker:true,chain_id:chain,previous_sequence:seq===sequence?null:sequence,frame_clock:{stream_id:stream,sample_rate:16000,start_frame:start,end_frame:end}};const params=new URLSearchParams({client_id:clientId,command_id:randomUUID(),capture:JSON.stringify(metadata)});const r=await fetch(`${origin}/api/activations/${aid}/recordings?${params}`,{method:'POST',body:wav(start,end)});assert.ok(r.ok,await r.clone().text());const result=await r.json();for(let i=0;i<100;i++){state=await api(`/api/coordinator/state?client_id=${clientId}`);const found=state.recordings.find(r=>r.id===result.id);if(found?.state==='review')return found;await page.waitForTimeout(100);}throw Error('Source review timeout');}
 const first=await upload(sequence,0,64000),later=await upload(sequence+1,32000,96000);assert.equal(later.source_frames.eligible,true);assert.equal(later.source_recovery.eligible,false);
 await page.getByLabel('Pending recording',{exact:true}).selectOption(first.id);await sendCurrent(first.id);await page.waitForFunction(id=>!Array.from(document.querySelector('[aria-label="Pending recording"]')?.options??[]).some(o=>o.value===id),first.id);
 await page.getByLabel('Pending recording',{exact:true}).selectOption(later.id);const frames=page.getByLabel('Original audio frame review',{exact:true});await frames.waitFor();await frames.getByText('Proven reused source words: 1, 2, 3, 4.',{exact:false}).waitFor();assert.equal(await panel.getByRole('button',{name:'Send contributions together',exact:true}).isDisabled(),true);
 await frames.getByLabel('Frame review reason',{exact:true}).fill('Verified the reused half against the original source.');await frames.getByLabel('I checked the original audio and boundary words; keep proven reused words inaudible and retain all new words.',{exact:true}).check();
 let lost=false;await page.route('**/review-frames',async route=>{if(lost)return route.continue();lost=true;await route.fetch();await route.abort('failed');});await frames.getByRole('button',{name:'Confirm original frame review',exact:true}).click();await frames.getByRole('button',{name:'Retry unconfirmed frame review',exact:true}).waitFor();
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await frames.getByRole('button',{name:'Retry unconfirmed frame review',exact:true}).click();await frames.getByText('Original frame review is recorded.',{exact:false}).waitFor();
 await panel.getByLabel('Text for contribution 2',{exact:true}).waitFor();assert.equal(await panel.getByLabel('Text for contribution 1',{exact:true}).inputValue(),'What do you pay?');assert.equal(await panel.getByLabel('Text for contribution 2',{exact:true}).inputValue(),'Onde fica a carroça?');
 const interruptsBefore=(await api(`/api/coordinator/state?client_id=${clientId}`)).events.filter(e=>e.kind==='turn.interrupted').length;
 await frames.getByText('Compare earlier accepted sources',{exact:true}).click();const priorAudio=frames.getByLabel('Earlier accepted source recording',{exact:true});await priorAudio.evaluate(async element=>{await element.play();});
 for(let i=0;i<50;i++){state=await api(`/api/coordinator/state?client_id=${clientId}`);if(state.events.filter(e=>e.kind==='turn.interrupted').length>interruptsBefore)break;await page.waitForTimeout(100);}assert.ok(state.events.filter(e=>e.kind==='turn.interrupted').length>interruptsBefore);await priorAudio.evaluate(element=>element.pause());
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(fixture,'phone-frame-review.png'),fullPage:true});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await sendCurrent(later.id);await panel.waitFor({state:'hidden'});
 const turns=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(turns.length,3);const accepted=turns[2];assert.equal(accepted.input_group.members[0].delivery.audible,false);assert.equal(accepted.input_group.members[1].delivery.audible??true,true);assert.equal(accepted.assistant_text,'I heard: Onde fica a carroça?');assert.deepEqual(accepted.input_group.members.flatMap(m=>m.source.contributions.flatMap(s=>s.source.word_ids)),[0,1,2,3,4,5,6,7]);assert.equal(await page.getByLabel('Source order recovery',{exact:true}).count(),0);assert.deepEqual(errors,[]);
 const report={passed:true,fixture,scope:'Real headless Chrome fake-device PCM/AudioWorklet/outbox + HTTP/SQLite; deterministic ASR/segmenter/LM. Controlled same-PCM overlap uploads; no actual player accuracy claim.',actual_browser_capture_clock:clock,checks:['original worklet stream/sample range retained in durable capture','24 kHz to 16 kHz sample count verified','pending source does not own words','source chain holds later recording','accepted source creates frame reuse review','lost frame-review ACK and reload reuse original command','proven reused words retained as inaudible source contributions','new words reach NPC exactly once','all original words retained in order','earlier-source playback confirms server interruption','phone layout without horizontal overflow'],errors};await writeFile(resolve(fixture,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({fixture,checks:report.checks.length,errors}));
}catch(error){if(page)await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true}).catch(()=>{});console.error(logs.slice(-6000));throw error;}finally{await browser?.close();host.kill();}
