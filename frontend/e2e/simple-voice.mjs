import assert from 'node:assert/strict';

import {spawn,spawnSync} from 'node:child_process';

import {randomUUID} from 'node:crypto';

import {mkdir,writeFile} from 'node:fs/promises';

import {createServer} from 'node:net';

import {resolve} from 'node:path';

import {chromium} from 'playwright';

const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work','simple-voice-browser-'+randomUUID());await mkdir(fixture,{recursive:true});

const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',resolve(fixture,'frontend')],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);

const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;

const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-m','tools.application_design_probe',fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let logs='',browser,page;host.stdout.on('data',d=>logs+=d);host.stderr.on('data',d=>logs+=d);const errors=[],checks=[];

async function api(path,method='GET',body){const r=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(r.ok,`${path}: ${await r.clone().text()}`);return r.json();}

function audio(){const rate=16000,count=rate*10,b=Buffer.alloc(44+count*2);b.write('RIFF');b.writeUInt32LE(36+count*2,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(count*2,40);for(let i=0;i<count;i++)b.writeInt16LE(Math.round(4000*Math.sin(i*.05)),44+i*2);return b;}

try{

 for(let i=0;i<100;i++){if(host.exitCode!==null)throw Error(logs);try{const f=await api('/fixture');assert.equal(f.root,fixture);break;}catch{await new Promise(r=>setTimeout(r,100));}}

 const campaign=await api('/api/campaigns','POST',{name:'Simple voices campaign',language:'pt-BR'});

 let npc=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Gundren',template_id:'gundren'});const other=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Sildar',template_id:'blank'});

 browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--mute-audio']});page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(20000);page.on('pageerror',e=>errors.push(String(e)));

 await page.goto(origin);await page.getByLabel('Choose campaign').selectOption(campaign.id);await page.getByRole('button',{name:'Edit Gundren',exact:true}).click();assert.equal(await page.getByLabel('Conversation language').count(),0);await page.getByRole('button',{name:'Add or customize local voices',exact:true}).click();

 await page.getByRole('radio',{name:'Santa Masculine',exact:true}).waitFor();await page.getByText('Campaign language: Português (Brasil)',{exact:true}).waitFor();assert.equal(await page.getByLabel('Voice sample',{exact:true}).count(),0);assert.equal(await page.getByText('New voice preset',{exact:true}).count(),0);

 await page.getByRole('radio',{name:'Alex Masculine',exact:true}).check();await page.getByRole('button',{name:'Preview voice',exact:true}).click();await page.waitForFunction(()=>{const a=document.querySelector('audio[aria-label="Voice preview"]');return a&&!a.paused&&a.currentTime>.05;});assert.equal((await api(`/api/characters/${npc.id}`)).voice_revision_id,null);assert.equal((await api(`/api/campaigns/${campaign.id}/voice-presets`)).length,0);checks.push('preview generates and plays audio without saving a preset or assignment');

 await page.getByRole('button',{name:'Save voice',exact:true}).click();await page.getByText('Voice saved for Gundren.',{exact:true}).waitFor();npc=await api(`/api/characters/${npc.id}`);assert(npc.voice_revision_id);assert.equal((await api(`/api/campaigns/${campaign.id}/voice-assets`)).length,0);assert.equal((await api(`/api/characters/${other.id}`)).voice_revision_id,null);checks.push('one Save assigns only this NPC with no recording required');

 await page.screenshot({path:resolve(fixture,'simple-voice-desktop.png'),fullPage:true});

 for(const width of [390,320]){await page.setViewportSize({width,height:900});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));}await page.screenshot({path:resolve(fixture,'simple-voice-phone.png'),fullPage:true});await page.setViewportSize({width:1365,height:1000});

 await page.getByLabel('Voice model',{exact:true}).selectOption('chatterbox');await page.getByLabel('Voice sample',{exact:true}).setInputFiles({name:'reference.wav',mimeType:'audio/wav',buffer:audio()});await page.getByText('Recording ready. Preview the voice before saving.',{exact:true}).waitFor();await page.getByRole('button',{name:'Save voice',exact:true}).click();await page.getByText('Voice saved for Gundren.',{exact:true}).waitFor();assert.equal((await api(`/api/characters/${npc.id}/voice-settings`)).source,'recording');checks.push('recording upload is processed automatically and saved through the same single action');

 await page.getByLabel('Voice model',{exact:true}).selectOption('qwen3');
 await page.waitForFunction(()=>document.querySelector('textarea[aria-label="Words in the sample"]')?.value==='Bom dia, aventureiros.');
 await page.getByLabel('Words in the sample',{exact:true}).fill('Bom dia, meus amigos.');
 await page.getByLabel('Voice model',{exact:true}).selectOption('chatterbox');assert.equal(await page.getByLabel('Words in the sample',{exact:true}).count(),0);
 await page.getByLabel('Voice model',{exact:true}).selectOption('qwen3');assert.equal(await page.getByLabel('Words in the sample',{exact:true}).inputValue(),'Bom dia, meus amigos.');
 await page.getByRole('button',{name:'Preview voice',exact:true}).click();await page.waitForFunction(()=>{const a=document.querySelector('audio[aria-label="Voice preview"]');return a&&!a.paused&&a.currentTime>.05;});
 assert.equal((await api(`/api/characters/${npc.id}/voice-settings`)).engine,'chatterbox');
 for(const width of [390,320]){await page.setViewportSize({width,height:900});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));}
 await page.screenshot({path:resolve(fixture,'qwen-voice-phone.png'),fullPage:true});await page.setViewportSize({width:1365,height:1000});await page.screenshot({path:resolve(fixture,'qwen-voice-desktop.png'),fullPage:true});
 await page.getByRole('button',{name:'Save voice',exact:true}).click();await page.getByText('Voice saved for Gundren.',{exact:true}).waitFor();
 const qwen=await api(`/api/characters/${npc.id}/voice-settings`);assert.equal(qwen.engine,'qwen3');assert.equal(qwen.reference_text,'Bom dia, meus amigos.');assert.equal((await api(`/api/characters/${other.id}`)).voice_revision_id,null);
 checks.push('Qwen local transcription, corrections, retained sample across models, unsaved preview and per-NPC save');
 await page.getByRole('button',{name:'Campaigns',exact:true}).click();await page.locator('.campaign-card').getByRole('button',{name:'Edit',exact:true}).click();await page.getByLabel('Campaign language',{exact:true}).selectOption('en');await page.getByRole('button',{name:'Save campaign',exact:true}).click();await page.getByRole('button',{name:'Edit Gundren',exact:true}).click();await page.getByRole('button',{name:'Add or customize local voices',exact:true}).click();await page.getByText('Campaign language: English',{exact:true}).waitFor();await page.getByLabel('Voice model',{exact:true}).selectOption('kokoro');await page.getByRole('radio',{name:'Michael Masculine',exact:true}).waitFor();assert.equal(await page.getByRole('radio',{name:'Santa Masculine',exact:true}).count(),0);assert.equal((await api(`/api/characters/${other.id}`)).effective_preferences.language,'en');checks.push('campaign edit changes every NPC language and filters voice choices; no NPC override');

 await page.getByText('More options',{exact:true}).click();await page.getByRole('slider',{name:'Speaking speed',exact:true}).fill('1.1');await page.getByRole('button',{name:'Save voice',exact:true}).click();await page.getByText('Voice saved for Gundren.',{exact:true}).waitFor();const saved=await api(`/api/characters/${npc.id}/voice-settings`);assert.equal(saved.playback_speed,1.1);assert.equal(saved.source,'builtin');assert.deepEqual(errors,[]);

 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,fixture,checks,browserErrors:errors,scope:'Real isolated app HTTP/SQLite and headless Chrome with deterministic speech fixture; no real-room recognition claim.'},null,2));console.log('SIMPLE_VOICE_BROWSER_OK',fixture);

}catch(error){if(page){await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true}).catch(()=>{});await writeFile(resolve(fixture,'failure.json'),JSON.stringify({error:String(error),body:await page.locator('body').innerText()},null,2));}console.error(fixture);throw error;}

finally{await browser?.close();if(host.exitCode===null){if(process.platform==='win32')spawnSync('taskkill',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else host.kill();}}

