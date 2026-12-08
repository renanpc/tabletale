// Actual browser microphone/PCM/outbox + HTTP/SQLite; deterministic analysis/LM.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`recording-group-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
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
 const campaign=await api('/api/campaigns','POST',{name:'Recording group browser test'}),c=campaign.id;
 const npc=await api(`/api/campaigns/${c}/characters`,'POST',{name:'Gundren',template_id:'blank'}),conversation=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room'});
 const session=await api(`/api/campaigns/${c}/table-sessions`,'POST',{title:'Room'});await api(`/api/table-sessions/${session.id}`,'PUT',{title:'Room',enabled:true,expected_version:1});
 const castings=[];for(const suffix of ['A','B']){const player=await api(`/api/campaigns/${c}/players`,'POST',{label:`PRIVATE_HUMAN_${suffix}`}),pc=await api(`/api/campaigns/${c}/player-characters`,'POST',{name:`PRIVATE_TRUE_NAME_${suffix}`});castings.push(await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:player.id,player_character_id:pc.id}));}
 const fakeMicrophone=resolve(fixture,'microphone.wav'),mic=Buffer.alloc(44+16000*9*2);mic.write('RIFF',0);mic.writeUInt32LE(mic.length-8,4);mic.write('WAVEfmt ',8);mic.writeUInt32LE(16,16);mic.writeUInt16LE(1,20);mic.writeUInt16LE(1,22);mic.writeUInt32LE(16000,24);mic.writeUInt32LE(32000,28);mic.writeUInt16LE(2,32);mic.writeUInt16LE(16,34);mic.write('data',36);mic.writeUInt32LE(mic.length-44,40);for(let i=0;i<16000*9;i++)mic.writeInt16LE(Math.round(18000*Math.sin(i*.07)),44+i*2);await writeFile(fakeMicrophone,mic);
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-audio-capture=${fakeMicrophone}`]});page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(origin);await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_A → PRIVATE_TRUE_NAME_A'});await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 await page.getByLabel('Identify speakers for this table · review before sending',{exact:true}).check();await page.getByLabel('Multi-speaker recording review · keep every word and assign each voice',{exact:true}).check();await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(4200);await page.getByRole('button',{name:'Send speech',exact:true}).click();
 const review=page.getByLabel('Multi-speaker recording review',{exact:true});await review.waitFor();const first=review.getByLabel('Text for contribution 1',{exact:true});assert.equal(await first.inputValue(),'What do you pay? Onde fica a carroça?');
 const clientId=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));let state=await api(`/api/coordinator/state?client_id=${clientId}`);const recording=state.recordings[0];assert.equal(recording.speaker.capture.multi_speaker,true);assert.equal(recording.analysis.transcript.words.length,8);
 const audio=await fetch(`${origin}/api/activations/${state.activation.id}/recordings/${recording.id}/source-audio?client_id=${clientId}`);assert.equal(audio.status,200);assert.ok(audio.headers.get('content-type').includes('audio/wav'));
 await review.getByLabel('Split before word in contribution 1',{exact:true}).selectOption('4');await review.getByRole('button',{name:'Split contribution 1',exact:true}).click();assert.equal(await review.getByLabel('Text for contribution 2',{exact:true}).inputValue(),'Onde fica a carroça?');
 await review.getByRole('button',{name:'Merge contribution 1 with next',exact:true}).click();assert.equal(await review.getByLabel('Text for contribution 2',{exact:true}).count(),0);await review.getByLabel('Split before word in contribution 1',{exact:true}).selectOption('4');await review.getByRole('button',{name:'Split contribution 1',exact:true}).click();
 await review.getByLabel('Speaker for contribution 1',{exact:true}).selectOption(castings[0].id);await review.getByLabel('Speaker for contribution 2',{exact:true}).selectOption(castings[1].id);
 const send=review.getByRole('button',{name:'Send contributions together',exact:true});assert.equal(await send.isDisabled(),true);for(let i=1;i<=2;i++)await review.getByLabel(`I checked the transcript, boundaries, speaker and role for contribution ${i}`,{exact:true}).check();
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(fixture,'phone-review.png'),fullPage:true});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 let lost=false;await page.route('**/input-groups',async route=>{if(lost)return route.continue();lost=true;await route.fetch();await route.abort('failed');});await send.click();await page.getByLabel('Unconfirmed source group recovery').waitFor();
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await page.getByRole('button',{name:'Retry unconfirmed group',exact:true}).click();await page.getByText('Saved recording group confirmed; no duplicate words were submitted.',{exact:true}).waitFor();
 const turns=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(turns.length,1);const turn=turns[0];assert.equal(turn.input_kind,'reviewed_audio_group');assert.equal(turn.input_group.members.length,2);assert.ok(turn.assistant_text.includes('What do you pay?')&&turn.assistant_text.includes('Onde fica a carroça?'));assert.ok(!turn.assistant_text.includes('PRIVATE_'));
 assert.deepEqual(turn.input_group.members.flatMap(m=>m.source.contributions.flatMap(c=>c.source.word_ids)),[0,1,2,3,4,5,6,7]);assert.deepEqual(errors,[]);
 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,scope:'actual browser fake-device microphone + AudioWorklet PCM + IndexedDB upload + real HTTP/SQLite, deterministic ASR/segmentation/matching/LM; no accuracy claim',errors,checks:['opt-in multi-speaker capture metadata','24k browser PCM normalized to shared 16k source clock','complete original transcript and source audio replay endpoint','manual split/merge retains every source-word ID','independent private speaker assignments after boundary review','mandatory review prevents accidental send','390-pixel review layout','lost acknowledgement and reload recover exact source-group request','one accepted group/reply without duplicate words','both directed questions reach model and private labels do not']},null,2));console.log(`Recording group browser check passed: ${fixture}`);
}catch(error){if(page){await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true});await writeFile(resolve(fixture,'failure.html'),await page.content());}throw error;}finally{await browser?.close();if(host.exitCode===null){if(process.platform==='win32')spawnSync('taskkill.exe',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else host.kill();}await writeFile(resolve(fixture,'server.log'),logs);}
