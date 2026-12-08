// Isolated UI/API check. No real library, model server or voice workers are used.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';

const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`delete-check-${randomUUID()}`);
await mkdir(fixture,{recursive:true});
const socket=createServer();await new Promise(resolve=>socket.listen(0,'127.0.0.1',resolve));
const port=socket.address().port;await new Promise(resolve=>socket.close(resolve));
const url=`http://127.0.0.1:${port}`;
const source=`
import sys, asyncio, httpx, uvicorn
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
class Language:
    async def stream(self, config, history, text):
        yield 'Aye, this test reply should be removed with its conversation.'
class Transcriber:
    state='ready'; detail='Browser fixture; no microphone worker'
    async def prepare(self, language='en'): await asyncio.sleep(.6)
    async def stop(self): pass
app=create_app(Settings(data_dir=Path(sys.argv[1]), settings_path=Path(sys.argv[1])/'settings.toml', port=int(sys.argv[2])),
    language_engine=Language(), transcriber=Transcriber(),
    transport=httpx.MockTransport(lambda req: httpx.Response(200,json={'models':[]})))
@app.get('/test-fixtures/identity')
def identity(): return {'root':sys.argv[1]}
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
`;
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-c',source,fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});
let logs='';host.stdout.on('data',data=>logs+=data);host.stderr.on('data',data=>logs+=data);
const errors=[];let browser;
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function api(path,method='GET',body){
 const response=await fetch(url+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});
 assert.ok(response.ok,`${method} ${path}: ${response.status} ${await response.clone().text()}`);return response.json();
}
try{
 let identity;
 for(let i=0;i<80;i++){
  if(host.exitCode!==null)throw new Error(`Fixture failed: ${logs}`);
  try{identity=await api('/test-fixtures/identity');break;}catch{await delay(100);}
 }
 assert.equal(identity?.root,fixture);
 const campaign=await api('/api/campaigns','POST',{name:'Deletion browser check'});
 const character=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Gundren',template_id:'blank'});
 const chats=[];
 for(const title of ['Old tavern test','Archived test','Keep this session'])chats.push(await api(`/api/characters/${character.id}/conversations`,'POST',{title}));
 chats[1]=await api(`/api/conversations/${chats[1].id}`,'PUT',{title:chats[1].title,archived:true,expected_version:chats[1].version});
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
 const page=await browser.newPage({viewport:{width:1365,height:1000}});
 page.setDefaultTimeout(15000);
 page.on('pageerror',error=>errors.push(String(error)));
 await page.addInitScript(()=>{
  window.testMicrophoneDenied=true;
  navigator.mediaDevices.getUserMedia=async()=>{
   if(window.testMicrophoneDenied)throw new DOMException('Test microphone access denied','NotAllowedError');
   const context=new AudioContext(),oscillator=context.createOscillator(),gain=context.createGain(),output=context.createMediaStreamDestination();
   gain.gain.value=0;oscillator.connect(gain);gain.connect(output);oscillator.start();await context.resume();
   output.stream.getAudioTracks().forEach(track=>track.addEventListener('ended',()=>void context.close()));
   return output.stream;
  };
 });
 await page.goto(url);
 await page.getByLabel('Conversation language',{exact:true}).selectOption('pt-BR');
 await page.getByRole('button',{name:'Save draft',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('[aria-labelledby="character-heading"]')?.innerText.includes('Saved language: Português (Brasil)'),undefined,{timeout:15000});
 await page.reload();
 assert.equal(await page.getByLabel('Conversation language',{exact:true}).inputValue(),'pt-BR');
 await page.getByRole('tab',{name:'Conversation',exact:true}).click();
 await page.getByText('Conversation language: Português (Brasil)',{exact:true}).waitFor();
 const selector=page.getByLabel('Saved conversation');
 await selector.selectOption(chats[0].id);
 await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 assert.equal(await page.getByRole('button',{name:'Preparing voice engines…',exact:true}).isDisabled(),true);
 const listen=page.getByRole('button',{name:'Start listening',exact:true});
 await listen.click();
 await page.getByRole('alert').filter({hasText:'Automatic microphone could not start'}).waitFor();
 assert.equal(await listen.isEnabled(),true);
 await page.evaluate(()=>window.testMicrophoneDenied=false);
 await listen.click();
 await page.getByText('Listening. Speak all sentences, then pause or press Send speech.',{exact:true}).waitFor();
 assert.equal(await page.getByRole('button',{name:'Listening…',exact:true}).isDisabled(),true);
 assert.equal(await page.getByRole('alert').count(),0);
 await page.getByRole('button',{name:'Stop microphone',exact:true}).click();
 assert.equal(await listen.isEnabled(),true);
 await page.getByLabel('Scene or dialogue').fill('Describe the scene for this deletion test.');
 await page.getByRole('button',{name:'Send message',exact:true}).waitFor({state:'visible'});
 await page.waitForFunction(()=>!Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='Send message')?.disabled);
 await page.getByRole('button',{name:'Send message',exact:true}).click();
 await page.getByText('Aye, this test reply should be removed with its conversation.',{exact:false}).waitFor();
 page.once('dialog',dialog=>dialog.dismiss());
 await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
 assert.equal((await api(`/api/conversations/${chats[0].id}/turns`)).length,1);
 page.once('dialog',dialog=>{assert.ok(dialog.message().includes('Old tavern test'));void dialog.accept();});
 await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
 await page.getByText('Deleted "Old tavern test".',{exact:true}).waitFor();
 assert.equal((await fetch(`${url}/api/conversations/${chats[0].id}/turns`)).status,404);
 assert.equal(await page.locator('.turn-list .turn').count(),0);
 await selector.selectOption(chats[1].id);
 await page.setViewportSize({width:393,height:851});
 await page.getByRole('button',{name:'Delete conversation',exact:true}).scrollIntoViewIfNeeded();
 await page.screenshot({path:resolve(fixture,'mobile-delete-control.png')});
 page.once('dialog',dialog=>dialog.accept());
 await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
 await page.getByText('Deleted "Archived test".',{exact:true}).waitFor();
 assert.deepEqual((await api(`/api/characters/${character.id}/conversations`)).map(c=>c.id),[chats[2].id]);
 assert.equal(await selector.inputValue(),chats[2].id);
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();
 await page.waitForFunction(id=>document.querySelector('[aria-label="Saved conversation"]')?.value===id,chats[2].id);
 assert.equal(await selector.locator('option').count(),2);
 assert.equal((await api(`/api/characters/${character.id}`)).profile_revision_id,character.profile_revision_id);
 await page.screenshot({path:resolve(fixture,'after-delete.png'),fullPage:true});
 assert.deepEqual(errors,[]);
 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,checks:['Brazilian Portuguese language saved and retained after reload','conversation shows its selected language','listening unlocks after engine preparation','microphone denial can be retried','automatic listening starts with real Web Audio and the PCM worklet','microphone stops and can start again','cancel retains active history','confirmed active deletion','archived conversation deletion on phone viewport','other chat and profile retained','deletion persists after reload'],errors},null,2));
 console.log(`Conversation deletion browser checks passed. Evidence: ${fixture}`);
}finally{
 await browser?.close();
 if(host.exitCode===null){
  if(process.platform==='win32')spawnSync('taskkill.exe',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});
  else host.kill();
 }
 await writeFile(resolve(fixture,'server.log'),logs);
}
