// Phone HTTPS path, real recording/STT/model/TTS/player; no physical microphone.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),config=JSON.parse(await readFile(resolve(root,'work/lan-phone/session.json'),'utf8')),origin=`https://${config.host}:3443`;
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,ignoreHTTPSErrors:true}),report={errors:[],turns:[]};let active,client,scene;
page.on('pageerror',e=>report.errors.push(e.message));
async function state(){const response=await page.request.get(origin+`/api/coordinator/state?client_id=${client}`);assert.ok(response.ok());return response.json();}
async function waitPlayed(){await page.waitForFunction(()=>[...document.querySelectorAll('.turn small')].some(el=>el.textContent.includes('Playback completed')),null,{timeout:150000});}
try{
 await page.goto(`http://${config.host}:3080/setup/${config.access}`);await page.getByRole('link',{name:'Open TableTale (HTTPS)',exact:true}).click();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByLabel('New conversation title').fill('GPU voice latency verification');await page.getByRole('button',{name:'New conversation',exact:true}).click();
 await page.getByRole('button',{name:'Start conversation',exact:true}).click();await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent==='Start listening'&&!b.disabled),null,{timeout:180000});
 client=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));active=(await state()).activation;scene=active.conversation_id;
 assert.match((await state()).worker.transcription.detail,/cuda/);
 const started=performance.now(),raw=await readFile(resolve(root,'work/voice-references/gm-turn.wav'));
 const response=await page.request.post(origin+`/api/activations/${active.id}/recordings?client_id=${client}&command_id=${crypto.randomUUID()}`,{data:raw});assert.ok(response.ok(),await response.text());
 await page.waitForFunction(()=>{const a=document.querySelector('audio[aria-label="NPC conversation audio"]');return a&&!a.paused&&a.currentTime>.1;},null,{timeout:150000});report.recording_to_first_playback_seconds=(performance.now()-started)/1000;
 await waitPlayed();let value=(await state()).turns.at(-1);assert.equal(value.state,'completed');assert.ok(value.playback_complete);assert.match(value.original_transcript,/wagon/i);assert.match(value.original_transcript,/supplies/i);report.turns.push({chunks:value.audio_chunks.length,all_played:value.audio_chunks.every(c=>c.playback_complete),timings:value.context.timings});
 // Require multiple complete sentences to verify automatic continuation too.
 await page.getByLabel('Scene or dialogue').fill('Repeat these exact three sentences for a voice check: I need reliable escorts for my wagon. Deliver the supplies safely to Barthen in Phandalin. Each adventurer receives ten gold pieces on delivery.');await page.getByRole('button',{name:'Send message',exact:true}).click();
 await page.waitForFunction(()=>document.querySelectorAll('.turn').length>=2,null,{timeout:30000});
 await page.waitForFunction(()=>{const turns=[...document.querySelectorAll('.turn')];return turns.at(-1)?.textContent.includes('Playback completed');},null,{timeout:150000});value=(await state()).turns.at(-1);assert.equal(value.state,'completed');assert.ok(value.playback_complete);assert.ok(value.audio_chunks.length>=2);assert.equal(value.audio_chunks.map(c=>c.text).join(''),value.assistant_text);report.turns.push({chunks:value.audio_chunks.length,all_played:value.audio_chunks.every(c=>c.playback_complete),timings:value.context.timings});assert.deepEqual(report.errors,[]);
 await writeFile(resolve(root,'work/lan-phone/latency-mobile-playback.json'),JSON.stringify(report,null,2));console.log('MOBILE_VOICE_LATENCY_OK',JSON.stringify(report));
}catch(error){await page.screenshot({path:resolve(root,'work/lan-phone/latency-failed.png'),fullPage:true});throw error;}finally{
 if(active){await page.request.post(origin+`/api/activations/${active.id}/deactivate`,{data:{client_id:client}}).catch(()=>{});}
 if(scene){const response=await page.request.get(origin+`/api/characters/${active.character_id}/conversations`);const item=(await response.json()).find(c=>c.id===scene);if(item)await page.request.put(origin+`/api/conversations/${scene}`,{data:{title:item.title,archived:true,expected_version:item.version}}).catch(()=>{});}
 await browser.close();
}
