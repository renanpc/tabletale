// Real storage/API/UI, isolated from the user's library and inference workers.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';

const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`table-browser-${randomUUID()}`);
await mkdir(fixture,{recursive:true});
const socket=createServer();await new Promise(resolve=>socket.listen(0,'127.0.0.1',resolve));const port=socket.address().port;await new Promise(resolve=>socket.close(resolve));
const origin=`http://127.0.0.1:${port}`;
const source=`
import sys, httpx, uvicorn
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
class Language:
    async def stream(self, config, history, text):
        assert 'private' not in str(history)
        assert 'PRIVATE_' not in str(history) + str(config)
        yield 'Aye, friend. There is honest work ahead.'
class Transcriber:
    state='ready'; detail='Browser fixture'
    async def prepare(self, language='en'): pass
    async def stop(self): pass
app=create_app(Settings(data_dir=Path(sys.argv[1]),port=int(sys.argv[2])),language_engine=Language(),transcriber=Transcriber(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
@app.get('/test-fixtures/identity')
def identity():return {'root':sys.argv[1]}
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
`;
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-c',source,fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});
let logs='',browser;host.stdout.on('data',data=>logs+=data);host.stderr.on('data',data=>logs+=data);
const errors=[];
async function api(path,method='GET',body){const response=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(response.ok,`${method} ${path}: ${await response.clone().text()}`);return response.json();}
try{
 let identity;for(let i=0;i<80;i++){if(host.exitCode!==null)throw new Error(logs);try{identity=await api('/test-fixtures/identity');break;}catch{await new Promise(resolve=>setTimeout(resolve,100));}}
 assert.equal(identity?.root,fixture);
 const campaign=await api('/api/campaigns','POST',{name:'Table foundations browser check'});
 const npc=await api(`/api/campaigns/${campaign.id}/characters`,'POST',{name:'Gundren',template_id:'blank'});
 const scene=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room'});
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
 const page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(15000);page.on('pageerror',error=>errors.push(String(error)));
 await page.goto(origin);
 await page.getByText('Players & characters · private GM roster',{exact:true}).click();
 await page.getByLabel('Private player label',{exact:true}).fill('PRIVATE_HUMAN_BROWSER');
 await page.getByRole('button',{name:'Add player',exact:true}).click();
 await page.getByLabel('Private character name',{exact:true}).fill('PRIVATE_PC_BROWSER');
 await page.getByLabel('Private character notes',{exact:true}).fill('PRIVATE_SHEET_BROWSER');
 await page.getByRole('button',{name:'Add player character',exact:true}).click();
 await page.getByLabel('New table title',{exact:true}).fill('The room table');
 await page.getByRole('button',{name:'Create table session',exact:true}).click();
 await page.getByLabel('Enable table speaker attribution',{exact:true}).check();
 await page.getByLabel('Player to cast',{exact:true}).selectOption({label:'PRIVATE_HUMAN_BROWSER'});
 await page.getByLabel('Current player character',{exact:true}).selectOption({label:'PRIVATE_PC_BROWSER'});
 await page.getByRole('button',{name:'Save portrayal',exact:true}).click();
 await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_BROWSER → PRIVATE_PC_BROWSER'});
 await page.getByLabel('NPC-visible speaker preview').filter({hasText:'New unnamed participant'}).waitFor();
 assert.ok(!(await page.getByLabel('NPC-visible speaker preview').innerText()).includes('PRIVATE_'));
 await page.getByRole('tab',{name:'Conversation',exact:true}).click();
 await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 await page.getByLabel('Scene or dialogue').fill('Hello, what work is available?');
 await page.getByRole('button',{name:'Send message',exact:true}).click();
 await page.locator('.turn-assistant').filter({hasText:'There is honest work ahead.'}).waitFor();
 let history=await api(`/api/conversations/${scene.id}/turns`);
 assert.equal(history[0].attribution.private.character_name,'PRIVATE_PC_BROWSER');
 assert.equal(history[0].attribution.public.name_known_to_npc,null);
 assert.ok(history[0].reply_to);
 assert.equal(await page.getByLabel('Review and correct transcripts before sending').isChecked(),true);
 assert.equal(await page.getByLabel('Review and correct transcripts before sending').isDisabled(),true);
 await page.getByLabel('This input is',{exact:true}).selectOption('out_of_character');
 await page.getByText('Manual table speaker selected · Out of character.',{exact:false}).waitFor();
 await page.getByLabel('Scene or dialogue').fill('PRIVATE_OOC_BROWSER');
 await page.getByRole('button',{name:'Send message',exact:true}).click();
 await page.waitForFunction(()=>document.querySelectorAll('.turn-user').length===2,undefined,{timeout:15000});
 history=await api(`/api/conversations/${scene.id}/turns`);
 assert.equal(history[1].state,'completed');assert.equal(history[1].assistant_text,'');
 await page.getByLabel('This input is',{exact:true}).selectOption('player_character');
 await page.getByLabel('Scene or dialogue').fill('Could you explain the payment?');
 await page.getByRole('button',{name:'Send message',exact:true}).click();
 await page.waitForFunction(()=>document.querySelectorAll('.turn-assistant').length===2,undefined,{timeout:15000});
 history=await api(`/api/conversations/${scene.id}/turns`);
 assert.equal(history[2].reply_to,history[0].reply_to);
 assert.equal(history[2].attribution.public.familiarity,'heard_before');
 await page.screenshot({path:resolve(fixture,'table-desktop.png'),fullPage:true});
 await page.setViewportSize({width:393,height:851});
 await page.getByLabel('Speak as').scrollIntoViewIfNeeded();
 await page.screenshot({path:resolve(fixture,'table-phone.png')});
 await page.reload();await page.getByText('Players & characters · private GM roster',{exact:true}).click();
 await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_BROWSER → PRIVATE_PC_BROWSER'});
 await page.getByLabel('NPC-visible speaker preview').filter({hasText:'Familiar unnamed participant'}).waitFor();
 assert.deepEqual(errors,[]);
 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,errors,checks:['private roster and PC creation','enabled table and casting','manual attribution persisted on accepted turn','NPC preview remains unnamed','OOC input produces no reply and does not poison later generation','table audio requires transcript review','familiar contact survives reload','desktop and phone layout']},null,2));
 console.log(`Table foundation browser checks passed: ${fixture}`);
}finally{
 await browser?.close();
 if(host.exitCode===null){if(process.platform==='win32')spawnSync('taskkill.exe',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else host.kill();}
 await writeFile(resolve(fixture,'server.log'),logs);
}
