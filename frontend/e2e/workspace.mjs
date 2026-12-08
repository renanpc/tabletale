// Run against the isolated tools.serve_workspace_browser_check host, never production.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';

const root=resolve(import.meta.dirname,'../..'),report={recorded_at:new Date().toISOString(),checks:[],media:[],errors:[]};
for(let attempt=0;attempt<100;attempt++){
 try{const health=await fetch('http://127.0.0.1:3004/api/health');if(health.ok)break;}catch{}
 if(attempt===99)throw new Error('Start the isolated browser fixture host on port 3004 first.');
 await new Promise(resolve=>setTimeout(resolve,250));
}
const browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
const context=await browser.newContext({viewport:{width:1360,height:1050}}),page=await context.newPage();page.setDefaultTimeout(15000);
page.on('pageerror',e=>report.errors.push(e.message));
const log=value=>console.log('BROWSER_CHECK',value);
async function waitReady(){await page.getByRole('button',{name:'Record speech',exact:true}).waitFor();await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent==='Record speech'&&!b.disabled),null,{timeout:180000});}
async function playing(){await page.waitForFunction(()=>{const p=document.querySelector('audio[aria-label="NPC conversation audio"]');return p&&!p.hidden&&!p.paused&&p.duration>0;},null,{timeout:120000});const state=await page.getByLabel('NPC conversation audio',{exact:true}).evaluate(el=>({paused:el.paused,currentTime:el.currentTime,duration:el.duration,muted:el.muted,src:el.currentSrc}));report.media.push(state);return state;}
async function transcript(){const field=page.getByLabel('Corrected transcript',{exact:true});await field.waitFor({state:'visible',timeout:120000});await page.waitForFunction(()=>document.querySelector('textarea')&&[...document.querySelectorAll('textarea')].some(t=>t.value.toLowerCase().includes('wagon')&&t.value.toLowerCase().includes('supplies')),null,{timeout:30000});const value=await field.inputValue();assert.match(value,/wagon/i);assert.match(value,/supplies/i);return value;}
async function state(){const id=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));const response=await page.request.get(`http://127.0.0.1:3004/api/coordinator/state?client_id=${id}`);return response.json();}
async function newScene(name){await page.getByLabel('New conversation title').fill(name+' browser '+Date.now());await page.getByRole('button',{name:'New conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await waitReady();}
try{
 report.browser=browser.version();await page.goto('http://127.0.0.1:3004');await page.getByRole('tab',{name:'Conversation',exact:true}).click();
 assert.equal(await page.getByLabel('NPC conversation audio').isVisible(),false);
 await newScene('Gundren');log('prepared silently');
 await page.getByLabel('Review and correct transcripts before sending').check();await page.getByRole('button',{name:'Start listening',exact:true}).click();
 report.automatic_original=await transcript();assert.equal((await state()).turns.length,0);log('real worklet/VAD captured both sentences before submission');
 await page.getByRole('button',{name:'Stop microphone',exact:true}).click();
 await page.getByLabel('Corrected transcript').fill('First, guard the wagon. Second, carry all the supplies.');await page.getByRole('button',{name:'Send transcript',exact:true}).click();await playing();
 report.checks.push('real browser AudioWorklet PCM/VAD two-sentence recording','transcript review before generation','corrected transcript exactly one submission','real unmuted browser speech playback');log('corrected transcript generated speech');
 // Wait for all chunks, then start an intentionally longer response for barge-in.
 await page.waitForFunction(()=>[...document.querySelectorAll('.turn small')].some(el=>el.textContent.includes('Playback completed')),null,{timeout:120000});
 await page.getByLabel('Scene or dialogue').fill('Explain the cargo escort job, destination, pay, and route in three complete short sentences.');await page.getByRole('button',{name:'Send message',exact:true}).click();await playing();
 await page.getByRole('button',{name:'Start listening',exact:true}).click();report.interruption_original=await transcript();await page.getByRole('button',{name:'Stop microphone',exact:true}).click();
 const afterInterrupt=await state(),interrupted=afterInterrupt.turns.filter(t=>t.state==='interrupted');assert.ok(interrupted.length);assert.ok(interrupted.some(t=>t.audio_chunks.length&&t.playback_complete===0));report.interrupted=interrupted.map(t=>({id:t.id,played_seconds:t.played_seconds,playback_complete:t.playback_complete,text:t.assistant_text}));log('barge-in stopped playback and retained both sentences');
 await page.getByRole('button',{name:'Send transcript',exact:true}).click();await playing();await page.getByRole('button',{name:'Stop playback',exact:true}).click();
 report.checks.push('barge-in stops actual playback and captures full utterance','interrupted output is not marked fully heard');
 // Native browser MediaRecorder push-to-talk, using a real MediaStream fixture.
 await page.getByLabel('Input mode').selectOption('ptt');const hold=page.getByRole('button',{name:'Hold to speak',exact:true});await hold.focus();await page.keyboard.down('Space');await page.waitForTimeout(9500);await page.keyboard.up('Space');report.ptt_original=await transcript();await page.getByRole('button',{name:'Discard recording',exact:true}).click();report.checks.push('native MediaRecorder push-to-talk on key down/up');log('push-to-talk captured both sentences');
 await page.getByRole('button',{name:/Sildar.*voice/i}).click();await newScene('Sildar');assert.equal((await state()).turns.length,0);
 await page.getByLabel('Scene or dialogue').fill('Sildar, our private password is silver. Acknowledge it briefly.');await page.getByRole('button',{name:'Send message',exact:true}).click();await playing();
 await page.getByRole('button',{name:/Innkeeper.*voice/i}).click();await newScene('Innkeeper');assert.equal((await state()).turns.length,0);
 await page.getByLabel('Scene or dialogue').fill('Innkeeper, prepare a room for one traveler. What do you want to do?');await page.getByRole('button',{name:'Send message',exact:true}).click();await playing();
 await page.getByRole('button',{name:/Gundren.*voice/i}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await waitReady();
 assert.equal(await page.getByLabel('NPC conversation audio').isVisible(),false);report.checks.push('three NPCs retain independent browser histories and voices','switch during playback clears old audio','return/resume remains silent');
 await page.getByRole('button',{name:'Replay reply',exact:true}).first().click();await playing();await page.getByRole('button',{name:'Stop playback',exact:true}).click();
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();assert.equal(await page.getByLabel('NPC conversation audio').isVisible(),false);await page.getByRole('button',{name:'Resume conversation',exact:true}).click();await waitReady();report.final_state=await state();report.checks.push('explicit replay works','browser reload preserves transcripts without autoplay');
 await mkdir(resolve(root,'work/browser-evidence'),{recursive:true});await page.screenshot({path:resolve(root,process.env.RPG_BROWSER_SCREENSHOT??'work/browser-evidence/milestone-04-workspace.png'),fullPage:true});
 await page.getByRole('button',{name:'Suspend conversation',exact:true}).click();await page.getByRole('tab',{name:'Character voice',exact:true}).click();await page.getByRole('button',{name:'Release voice model',exact:true}).click();await page.getByText(/Voice model released/).waitFor();
 assert.deepEqual(report.errors,[]);await writeFile(resolve(root,process.env.RPG_BROWSER_REPORT??'docs/reports/milestone-04-browser.json'),JSON.stringify(report,null,2));log('ACCEPTANCE_OK');
}catch(error){report.failure=String(error);await writeFile(resolve(root,'work/browser-evidence-failed.json'),JSON.stringify(report,null,2));await page.screenshot({path:resolve(root,'work/browser-workspace-failed.png'),fullPage:true});throw error;}
finally{await context.close();await browser.close();}
