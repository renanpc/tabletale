// Actual two-or-more-chunk browser continuation and final-word round-trip check.
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),origin='http://127.0.0.1:3004';
const browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
const page=await browser.newPage({viewport:{width:1360,height:1000}});page.setDefaultTimeout(15000);
const report={recorded_at:new Date().toISOString(),checks:[],media:[]};
try{
 const campaigns=await (await page.request.get(origin+'/api/campaigns')).json();const characters=await (await page.request.get(origin+`/api/campaigns/${campaigns[0].id}/characters`)).json();const char=characters.find(c=>c.name==='Gundren');
 const body=Object.fromEntries(['name','description','tags','favorite','draft_profile','response_overrides'].map(k=>[k,char[k]]));Object.assign(body,{expected_version:char.version,draft_profile:'You are Gundren. For this voice continuity check, repeat the paragraph requested by the GM exactly, preserving all sentences and their final words. Plain spoken text only.',response_overrides:{max_words:120,max_sentences:6}});
 const published=await page.request.post(origin+`/api/characters/${char.id}/publish`,{data:body});assert.ok(published.ok());
 await page.goto(origin);await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByLabel('New conversation title').fill('Multi-chunk continuity '+Date.now());await page.getByRole('button',{name:'New conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent==='Record speech'&&!b.disabled),null,{timeout:180000});await page.getByLabel('Review and correct transcripts before sending').check();
 const paragraph="Aye, I am hiring careful adventurers to escort my wagon of provisions and mining supplies along the road, keeping the cargo safe and delivering it to the merchant's store. Each reliable guard will receive ten gold pieces when the delivery arrives safely, and I expect everyone to watch for trouble and keep their promises. When the work is done, we can speak again about the next journey tomorrow.";
 await page.getByLabel('Scene or dialogue').fill('Repeat exactly: '+paragraph);await page.getByRole('button',{name:'Send message',exact:true}).click();
 let previous='';
 const deadline=Date.now()+180000;
 const client=await page.evaluate(()=>sessionStorage.getItem('rpg:client'));
 let state,turn;
 while(Date.now()<deadline){
  state=await (await page.request.get(origin+`/api/coordinator/state?client_id=${client}`)).json();turn=state.turns[0];
  const media=await page.getByLabel('NPC conversation audio').evaluate(p=>({src:p.currentSrc,paused:p.paused,currentTime:p.currentTime,duration:p.duration}));
  if(media.src&&media.src!==previous&&!media.paused){report.media.push(media);previous=media.src;console.log('CONTINUATION_CHUNK_PLAYING',report.media.length);}
  if(turn?.playback_complete)break;
  if(turn?.state==='failed')throw new Error(turn.error);
  await page.waitForTimeout(200);
 }
 assert.ok(turn?.playback_complete,'Every generated chunk must actually finish playing.');assert.ok(turn.audio_chunks.length>=2);assert.ok(report.media.length>=2);assert.equal(turn.audio_chunks.map(c=>c.text).join(''),turn.assistant_text);assert.ok(turn.audio_chunks.every(c=>c.playback_complete));
 const clip=turn.audio_chunks.at(-1),url=origin+`/api/activations/${state.activation.id}/turns/${turn.id}/audio?client_id=${client}&chunk_id=${clip.chunk_id}`;
 const audio=await page.request.get(url);assert.ok(audio.ok());
 const capture=await page.request.post(origin+`/api/activations/${state.activation.id}/recordings?client_id=${client}&command_id=${crypto.randomUUID()}`,{data:await audio.body(),headers:{'Content-Type':'application/octet-stream'}});assert.ok(capture.ok());
 const field=page.getByLabel('Corrected transcript',{exact:true});await field.waitFor({state:'visible',timeout:120000});report.round_trip=await field.inputValue();assert.match(report.round_trip,/tomorrow/i);
 report.turn={id:turn.id,text:turn.assistant_text,chunks:turn.audio_chunks,playback_complete:turn.playback_complete};report.checks=['real response split into multiple speech chunks','browser automatically plays every continuation in order','each chunk receives actual completion receipt','final audio transcribes through its final word tomorrow'];
 await page.getByRole('button',{name:'Discard recording',exact:true}).click();await page.getByRole('button',{name:'Suspend conversation',exact:true}).click();await page.getByRole('tab',{name:'Character voice',exact:true}).click();await page.getByRole('button',{name:'Release voice model',exact:true}).click();await page.getByText(/Voice model released/).waitFor();
 await writeFile(resolve(root,'docs/reports/milestone-04-continuation.json'),JSON.stringify(report,null,2));console.log('CONTINUATION_ACCEPTANCE_OK');
}catch(error){report.failure=String(error);await writeFile(resolve(root,'work/continuation-failed.json'),JSON.stringify(report,null,2));await page.screenshot({path:resolve(root,'work/continuation-failed.png'),fullPage:true});throw error;}
finally{await browser.close();}
