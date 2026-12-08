// Actual browser microphone/PCM/outbox + HTTP/SQLite; deterministic analysis/LM.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`overlap-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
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
 const review=page.getByLabel('Multi-speaker recording review',{exact:true});await review.waitFor();await review.getByLabel('Speaker for contribution 1',{exact:true}).selectOption(castings[0].id);await review.getByLabel('I checked the transcript, boundaries, speaker and role for contribution 1',{exact:true}).check();await review.getByRole('button',{name:'Send contributions together',exact:true}).click();await review.waitFor({state:'hidden'});

 let turns=await api(`/api/conversations/${conversation.id}/turns`);const original=turns[0];assert.equal((await api('/calls')).length,0);
 async function recordRepeat(){
  await page.getByRole('button',{name:'Record speech',exact:true}).click();await page.waitForTimeout(3600);await page.getByRole('button',{name:'Send speech',exact:true}).click();await review.waitFor();
  await review.getByLabel('Speaker for contribution 1',{exact:true}).selectOption(castings[1].id);await review.getByLabel('I checked the transcript, boundaries, speaker and role for contribution 1',{exact:true}).check();
 }
 await recordRepeat();await review.getByLabel('Link this recording as a replacement for unclear speech',{exact:true}).check();await review.getByLabel('Original speech to replace',{exact:true}).selectOption(original.id);await review.getByLabel(/Replace original words/).check();await review.getByLabel('Group correction reason',{exact:true}).fill('PRIVATE_REASON: uncertain overlap repeated separately.');await review.getByLabel('I will resolve the retained reply and affected dialogue as GM.',{exact:true}).check();
 let lost=false;await page.route('**/overlap-replacements',async route=>{if(route.request().method()!=='POST'||lost)return route.continue();lost=true;await route.fetch();await route.abort('failed');});await review.getByRole('button',{name:'Replace unclear speech with this recording',exact:true}).click();
 await page.waitForFunction(()=>[...Array(sessionStorage.length)].map((_,i)=>sessionStorage.key(i)).filter(k=>k?.startsWith('rpg:recording-group:')).some(k=>JSON.parse(sessionStorage.getItem(k)||'{}').pending?.operation==='replacement'));
 turns=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(turns.length,2);assert.equal(turns[0].input_group.revision,2);assert.equal(turns[0].input_group.members[0].delivery.audible,false);assert.equal((await api('/calls')).length,0);
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();const recovery=page.getByLabel('Unconfirmed source group recovery',{exact:true});await recovery.getByRole('button',{name:'Retry unconfirmed group',exact:true}).click();await recovery.waitFor({state:'hidden'});
 let links=await api(`/api/conversations/${conversation.id}/overlap-replacements`);assert.equal(links.length,1);assert.equal((await api(`/api/conversations/${conversation.id}/turns`)).length,2);
 await timing.getByRole('button',{name:'Answer pending input',exact:true}).click();await timing.getByText('0 unanswered input(s)',{exact:false}).waitFor();let calls=await api('/calls');assert.equal(calls.length,1);assert.equal(calls[0].text,'What do you pay? Onde fica a carroça?');assert.equal(new Set(calls[0].config.group_utterances.map(m=>m.speaker.contact_ref)).size,1);assert.ok(!JSON.stringify(calls).includes('PRIVATE_'));
 turns=await api(`/api/conversations/${conversation.id}/turns`);const previous=turns[1],heard=turns.at(-1).assistant_text;
 await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_B → PRIVATE_TRUE_NAME_B'});
 await page.getByLabel('Identify speakers for this table · review before sending',{exact:true}).check();await page.getByLabel('Multi-speaker recording review · keep every word and assign each voice',{exact:true}).check();
 await recordRepeat();await review.getByLabel('Link this recording as a replacement for unclear speech',{exact:true}).check();await review.getByLabel('Original speech to replace',{exact:true}).selectOption(previous.id);await review.getByLabel(/Replace original words/).check();await review.getByLabel('Group correction reason',{exact:true}).fill('PRIVATE_REASON: corrected repetition, keep heard reply.');await review.getByLabel('I will resolve the retained reply and affected dialogue as GM.',{exact:true}).check();
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(fixture,'phone-linked-repetition.png'),fullPage:true});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await review.getByRole('button',{name:'Replace unclear speech with this recording',exact:true}).click();await review.waitFor({state:'hidden'});
 turns=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(turns.at(-1).state,'interrupted');assert.equal(turns.at(-1).context.input_correction.mode,'retained_reply');assert.equal(turns.at(-2).assistant_text,heard);assert.equal((await api('/calls')).length,1);
 const audit=page.getByLabel('Linked repetition history',{exact:true});await audit.locator(':scope > summary').click();await audit.getByText('PRIVATE_REASON: corrected repetition, keep heard reply.',{exact:true}).waitFor();links=await api(`/api/conversations/${conversation.id}/overlap-replacements`);assert.equal(links.length,2);assert.deepEqual(errors,[]);
 const report={passed:true,fixture,scope:'Real headless Chrome fake-device microphone/worklet/IndexedDB, HTTP and SQLite with deterministic ASR/segmenter/LM. No actual player accuracy claim.',checks:['new recording explicitly linked to original complete source words','original retained inaudible with corrected revision','replacement independently assigned to another player','no paused model call','lost committed link ACK and reload recover exact original operation','one link/group after retry','NPC receives replacement once with one public contact','private reason/roster excluded from model','generated reply retained and later replacement held for explicit answer','visible private link audit','phone layout without horizontal overflow'],errors};await writeFile(resolve(fixture,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({fixture,checks:report.checks.length,errors}));
}catch(error){if(page)await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true}).catch(()=>{});console.error(logs.slice(-6000));throw error;}finally{await browser?.close();host.kill();}
