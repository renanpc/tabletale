import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work','streamed-speech-browser-'+randomUUID());await mkdir(fixture,{recursive:true});
const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',resolve(fixture,'frontend')],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);
const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;
const expressionFixture=process.env.RPG_E2E_EXPRESSION==='1';
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-m','tools.application_design_probe',fixture,String(port),...(expressionFixture?['--expression-fixture']:[])],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let logs='',browser,page;host.stdout.on('data',d=>logs+=d);host.stderr.on('data',d=>logs+=d);const errors=[],checks=[];
async function api(path,method='GET',body){const r=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(r.ok,`${path}: ${await r.clone().text()}`);return r.json();}
async function until(predicate){for(let i=0;i<200;i++){const value=await predicate();if(value)return value;await new Promise(r=>setTimeout(r,75));}throw Error('Timed out waiting for streaming condition');}
function audio(silent=false){const rate=16000,count=rate*10,b=Buffer.alloc(44+count*2);b.write('RIFF');b.writeUInt32LE(36+count*2,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(count*2,40);for(let i=0;i<count;i++)b.writeInt16LE(silent?0:Math.round(4000*Math.sin(i*.05)),44+i*2);return b;}
try{
 for(let i=0;i<100;i++){if(host.exitCode!==null)throw Error(logs);try{const f=await api('/fixture');assert.equal(f.root,fixture);break;}catch{await new Promise(r=>setTimeout(r,100));}}
 const campaign=await api('/api/campaigns','POST',{name:'Streaming check',language:'pt-BR'});let npc=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Gundren',template_id:'gundren'});
 const r=await fetch(origin+`/api/campaigns/${campaign.id}/voice-assets?filename=reference.wav`,{method:'POST',body:audio()});assert(r.ok);const asset=await r.json();
 console.log('STREAM_FIXTURE_READY');
 npc=await api(`/api/characters/${npc.id}/voice-settings`,'PUT',{expected_character_version:npc.version,expected_voice_revision_id:null,source:'recording',engine:'qwen3',asset_id:asset.id,reference_text:'Bom dia, aventureiros.'});
 const mic=resolve(fixture,'silence.wav');await writeFile(mic,audio(true));browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-audio-capture=${mic}`]});page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(20000);page.on('pageerror',e=>errors.push(String(e)));
 await page.addInitScript(()=>{
  const original=AudioContext.prototype.createBufferSource;
  window.__speechSchedule=[];
  window.__emptyNpcPlay=[];
  window.__microphoneSignals=[];
  // Real AudioWorklet intake, with a controllable local signal rather than
  // room audio. Silence during NPC playback; one spoken-length burst on resume.
  const getUserMedia=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia=async constraints=>{
   const device=await getUserMedia(constraints);
   const context=new AudioContext({sampleRate:24000}),source=context.createOscillator(),gain=context.createGain(),output=context.createMediaStreamDestination();
   gain.gain.value=0;source.frequency.value=220;source.connect(gain);gain.connect(output);source.start();await context.resume();
   const track=output.stream.getAudioTracks()[0],stop=track.stop.bind(track);let stopped=false;
   track.stop=()=>{if(stopped)return;stopped=true;stop();device.getTracks().forEach(t=>t.stop());source.stop();void context.close();};
   window.__microphoneSignals.push({gain,track});return output.stream;
  };
  const play=HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play=function(){if(this.getAttribute('aria-label')==='NPC conversation audio'&&!this.getAttribute('src'))window.__emptyNpcPlay.push(true);return play.call(this);};
  AudioContext.prototype.createBufferSource=function(){const node=original.call(this),start=node.start.bind(node);node.start=(time=0,...rest)=>{window.__speechSchedule.push({start:time,duration:node.buffer.duration,nodeRate:node.playbackRate.value,rate:this.sampleRate});return start(time,...rest);};return node;};
 });
 console.log('STREAM_BROWSER_READY');
 await page.goto(origin);await page.getByLabel('Choose campaign').selectOption(campaign.id);
 if(expressionFixture){
  assert.equal(npc.automatic_expression,true);const revision=npc.voice_revision_id;
  await page.getByRole('button',{name:'Edit Gundren',exact:true}).click();await page.getByRole('button',{name:'Add or customize local voices',exact:true}).click();
  const flag=page.getByRole('checkbox',{name:'Automatic voice expression',exact:true});assert.equal(await flag.isChecked(),true);
  await flag.uncheck();await page.getByRole('button',{name:'Save voice',exact:true}).click();await until(async()=>!(await api(`/api/characters/${npc.id}`)).automatic_expression);
  assert.equal((await api(`/api/characters/${npc.id}`)).voice_revision_id,revision);
  await flag.check();await page.getByRole('button',{name:'Preview voice',exact:true}).click();await page.getByRole('button',{name:'Stop preview',exact:true}).waitFor();
  assert.equal((await api(`/api/characters/${npc.id}`)).automatic_expression,false);await page.getByRole('button',{name:'Stop preview',exact:true}).click();
  await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:resolve(fixture,'expression-phone.png'),fullPage:true});await page.setViewportSize({width:1365,height:1000});
  await page.getByRole('button',{name:'Save voice',exact:true}).click();await until(async()=> (await api(`/api/characters/${npc.id}`)).automatic_expression);
  await page.getByRole('navigation',{name:'Application navigation'}).getByRole('button',{name:'NPCs',exact:true}).click();checks.push('One default-on NPC checkbox; Off/On persists without replacing the voice; unsaved preview stays isolated; phone layout fits.');
 }
 await page.locator(`[data-npc="${npc.id}"]`).hover();await page.getByRole('button',{name:'Play Gundren',exact:true}).click();await page.getByRole('status').filter({hasText:'Listening · microphone on'}).first().waitFor();
 await api('/fixture/stream/block','POST');await page.getByRole('button',{name:'Type instead',exact:true}).click();await page.getByLabel('Scene or dialogue').fill('Describe the job.');await page.getByRole('button',{name:'Send',exact:true}).click();
 await page.waitForFunction(()=>{const a=document.querySelector('[aria-label="Buffered NPC speech"]');return a?.dataset.playbackState==='playing'&&Number(a.dataset.playedSeconds)>.1;});
 const conversations=await api(`/api/characters/${npc.id}/conversations`),cid=conversations[0].id;let turns=await api(`/api/conversations/${cid}/turns`);assert.equal(turns[0].state,'synthesizing');assert.equal(turns[0].audio_chunks.length,1);assert.equal(turns[0].audio_chunks[0].text,'');
 assert.equal((await api(`/api/conversations/${cid}/pending-inputs`)).sources.length,1);checks.push('first partial audio plays before synthesis completes without resolving accepted input');
 await api('/fixture/stream/release','POST');await until(async()=>!(await api(`/api/conversations/${cid}/pending-inputs`)).sources.length);
 turns=await api(`/api/conversations/${cid}/turns`);assert.equal(turns[0].state,'completed');assert(turns[0].audio_chunks.length===2);assert(turns[0].audio_chunks.every(c=>c.playback_complete));assert.deepEqual(turns[0].audio_chunks.map(c=>c.sequence),turns[0].audio_chunks.map((_,i)=>i));const schedule=await page.evaluate(()=>window.__speechSchedule);assert.equal(schedule.length,2);assert(Math.abs(schedule[1].start-schedule[0].start-schedule[0].duration)<1/24000);assert.equal(await page.getByLabel('Buffered NPC speech').getAttribute('data-underruns'),'0');checks.push('real AudioContext schedules consecutive buffers within one sample, with no producer underrun; final piece fully acknowledged');
 if(expressionFixture){
  assert.equal(turns[0].context.voice_expression.tone,'warm');assert(!turns[0].assistant_text.includes('delivery'));
  const job=await api('/api/speech/jobs/'+turns[0].speech_job_id);assert.equal(job.snapshot.expression.tone,'warm');
  checks.push('Automatic delivery reaches the frozen speech job; JSON metadata is absent from spoken/displayed dialogue and source offsets.');
 }
 await page.locator('.quick-start-controls').getByRole('button',{name:'Pause conversation',exact:true}).click();
 await page.locator('.quick-start-controls').getByRole('button',{name:'Start conversation',exact:true}).click();
 await page.getByRole('status').filter({hasText:'Listening · microphone on'}).first().waitFor();
 assert.deepEqual(await page.evaluate(()=>window.__emptyNpcPlay),[],'A completed Web Audio stream must never resume through the empty HTML audio player.');
 checks.push('General Start after a fully heard streamed reply reopens listening without phantom HTML playback.');
 const client=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));
 await page.waitForTimeout(1000);await page.evaluate(()=>window.__microphoneSignals.at(-1).gain.gain.value=.18);
 await page.getByRole('status').filter({hasText:'Listening · receiving speech'}).first().waitFor();
 await page.waitForTimeout(650);await page.evaluate(()=>window.__microphoneSignals.at(-1).gain.gain.value=0);
 const captured=await until(async()=>{const s=await api('/api/coordinator/state?client_id='+client);return s.recordings?.find(r=>r.state==='review');});
 assert.equal(captured.original_text,'What is the job?');assert.equal(captured.speaker.capture.manual_role,undefined);assert.equal(captured.speaker.capture.manual_speaker,undefined);
 assert.deepEqual(captured.speaker.capture.recognition_modes,{single:true,multiple:true});assert.ok((await api('/fixture/recognition-calls')).diarize>0);
 await api(`/api/activations/${captured.activation_id}/recordings/${captured.id}/discard`,'POST',{client_id:client});
 await until(async()=>!(await api('/api/coordinator/state?client_id='+client)).recordings?.length);
 checks.push('After general resume, actual PCM reaches transcription and automatic recognition with both recognition options retained and no inherited GM/player choice.');
 await api('/fixture/stream/block','POST');await page.getByLabel('Scene or dialogue').fill('Tell me more.');await page.getByRole('button',{name:'Send',exact:true}).click();await until(async()=>{const t=await api(`/api/conversations/${cid}/turns`);return t.length===2&&t[1].audio_chunks.length;});
 await page.waitForFunction(()=>{const a=document.querySelector('[aria-label="Buffered NPC speech"]');return a?.dataset.playbackState==='playing'&&Number(a.dataset.playedSeconds)>.1;});
 const player=page.getByLabel('Buffered NPC speech');await page.getByRole('button',{name:'Pause Gundren',exact:true}).click();const at=await player.evaluate(a=>Number(a.dataset.playedSeconds));await page.waitForTimeout(300);assert(Math.abs(await player.evaluate(a=>Number(a.dataset.playedSeconds))-at)<.12);
 await page.getByRole('button',{name:'Resume Gundren',exact:true}).click();await page.waitForFunction(t=>{const a=document.querySelector('[aria-label="Buffered NPC speech"]');return a?.dataset.playbackState==='playing'&&Number(a.dataset.playedSeconds)>t+.1;},at);await api('/fixture/stream/release','POST');await until(async()=>!(await api(`/api/conversations/${cid}/pending-inputs`)).sources.length);checks.push('pause/resume preserves partial-clip playback and queued continuation');
 const other=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Sildar'});
 await api(`/api/characters/${other.id}/voice`,'PUT',{preset_id:npc.voice_preset_id,expected_version:other.version});
 // Refresh the library list, then start a gated reply and switch NPC while it plays.
 await page.reload();await page.locator(`[data-npc="${npc.id}"]`).hover();await page.getByRole('button',{name:'Play Gundren',exact:true}).click();
 await page.getByRole('status').filter({hasText:'Listening · microphone on'}).first().waitFor();
 await api('/fixture/stream/block','POST');await page.getByRole('button',{name:'Type instead',exact:true}).click();await page.getByLabel('Scene or dialogue').fill('I have another question.');await page.getByRole('button',{name:'Send',exact:true}).click();
 await page.waitForFunction(()=>{const a=document.querySelector('[aria-label="Buffered NPC speech"]');return a?.dataset.playbackState==='playing'&&Number(a.dataset.playedSeconds)>.1;});
 const beforeSwitch=await api(`/api/conversations/${cid}/turns`),last=beforeSwitch.at(-1);
 await page.locator(`[data-npc="${other.id}"]`).hover();await page.getByRole('button',{name:'Play Sildar',exact:true}).click();
 await until(async()=>{const t=await api(`/api/conversations/${cid}/turns`);return ['interrupted','obsolete'].includes(t.at(-1).state);});
 const stopped=(await api(`/api/conversations/${cid}/turns`)).find(t=>t.id===last.id);assert.equal(stopped.audio_chunks.length,1);assert.equal(stopped.audio_chunks[0].playback_complete,false);
 checks.push('switching NPC cancels the buffered old voice, rejects its late pieces and never confirms unplayed audio');
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:resolve(fixture,'phone-streaming.png'),fullPage:true});assert.deepEqual(errors,[]);
 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,fixture,checks,errors,scope:'Real isolated app HTTP/SQLite and headless Chrome media; gated deterministic streamed speech. Real Qwen tested separately.'},null,2));console.log('STREAMED_SPEECH_BROWSER_OK',fixture);
}catch(error){if(page){await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true}).catch(()=>{});await writeFile(resolve(fixture,'failure.json'),JSON.stringify({error:String(error),body:await page.locator('body').innerText()},null,2));}console.error(fixture);throw error;}
finally{await browser?.close();if(host.exitCode===null){if(process.platform==='win32')spawnSync('taskkill',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else host.kill();}}
