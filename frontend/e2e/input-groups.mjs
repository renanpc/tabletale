// Real isolated HTTP/SQLite and headless Chrome; deterministic LM, no audio claims.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),fixture=resolve(root,'work',`input-group-browser-${randomUUID()}`),dist=resolve(fixture,'frontend');
await mkdir(fixture,{recursive:true});
const build=spawnSync(process.execPath,[resolve(root,'frontend/node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:resolve(root,'frontend'),windowsHide:true,encoding:'utf8'});assert.equal(build.status,0,build.stdout+build.stderr);
const socket=createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));const origin=`http://127.0.0.1:${port}`;
const source=`
import sys,httpx,uvicorn
from pathlib import Path
from rpg_platform.app import create_app
from rpg_platform.config import Settings
class Language:
    async def stream(self,config,history,text):
        assert 'PRIVATE_' not in str(config)+str(history)+text
        yield 'I heard: '+text.replace('\\n',' ')
class Transcriber:
    state='ready';detail='Typed browser test'
    async def prepare(self,language='en'):pass
    async def stop(self):pass
app=create_app(Settings(data_dir=Path(sys.argv[1]),frontend_dir=Path(sys.argv[1])/'frontend',port=int(sys.argv[2])),language_engine=Language(),transcriber=Transcriber(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))
@app.get('/fixture')
def identity():return {'root':sys.argv[1]}
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
`;
const host=spawn(resolve(root,'.venv/Scripts/python.exe'),['-c',source,fixture,String(port)],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let browser,page,logs='';host.stdout.on('data',d=>logs+=d);host.stderr.on('data',d=>logs+=d);const errors=[];
async function api(path,method='GET',body){const r=await fetch(origin+path,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});assert.ok(r.ok,`${path}: ${await r.clone().text()}`);return r.json();}
try{
 let id;for(let i=0;i<80;i++){if(host.exitCode!==null)throw new Error(logs);try{id=await api('/fixture');break;}catch{await new Promise(r=>setTimeout(r,100));}}assert.equal(id?.root,fixture);
 const campaign=await api('/api/campaigns','POST',{name:'Ordered group browser test'}),c=campaign.id;
 const npc=await api(`/api/campaigns/${c}/characters`,'POST',{name:'Gundren',template_id:'blank'});
 const conversation=await api(`/api/characters/${npc.id}/conversations`,'POST',{title:'Shared room'});
 const session=await api(`/api/campaigns/${c}/table-sessions`,'POST',{title:'Room'});await api(`/api/table-sessions/${session.id}`,'PUT',{title:'Room',enabled:true,expected_version:1});
 const castings=[];
 for(const suffix of ['A','B']){
  const player=await api(`/api/campaigns/${c}/players`,'POST',{label:`PRIVATE_HUMAN_${suffix}`}),pc=await api(`/api/campaigns/${c}/player-characters`,'POST',{name:`PRIVATE_TRUE_NAME_${suffix}`});
  castings.push(await api(`/api/table-sessions/${session.id}/castings`,'POST',{player_id:player.id,player_character_id:pc.id}));
 }
 browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
 page=await browser.newPage({viewport:{width:1365,height:1000}});page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(origin);await page.getByText('Players & characters · private GM roster',{exact:true}).click();await page.getByLabel('Speak as',{exact:true}).selectOption({label:'PRIVATE_HUMAN_A → PRIVATE_TRUE_NAME_A'});
 await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 const composer=page.getByLabel('Collect ordered contributions',{exact:true});await composer.locator(':scope > summary').click();
 await composer.getByLabel('Speaker for contribution 1',{exact:true}).selectOption(castings[0].id);await composer.getByLabel('Text for contribution 1',{exact:true}).fill('My name is Mira. What do you pay?');
 await composer.getByRole('button',{name:'Add contribution',exact:true}).click();await composer.getByLabel('Speaker for contribution 2',{exact:true}).selectOption(castings[1].id);await composer.getByLabel('Text for contribution 2',{exact:true}).fill('Meu nome é Rook. Where is the wagon going?');
 await composer.getByRole('button',{name:'Add contribution',exact:true}).click();await composer.getByLabel('Role for contribution 3',{exact:true}).selectOption('out_of_character');await composer.getByLabel('Text for contribution 3',{exact:true}).fill('PRIVATE_OOC_SECRET');
 let lost=false;await page.route('**/input-groups',async route=>{if(lost)return route.continue();lost=true;await route.fetch();await route.abort('failed');});
 await composer.getByRole('button',{name:'Send contributions together',exact:true}).click();await composer.getByRole('button',{name:'Retry unconfirmed group',exact:true}).waitFor();
 const original=(await api(`/api/conversations/${conversation.id}/turns`))[0];assert.equal(original.input_group.members.length,3);
 await page.reload();await page.getByRole('tab',{name:'Conversation',exact:true}).click();await page.getByRole('button',{name:'Resume conversation',exact:true}).click();
 await page.getByRole('button',{name:'Retry unconfirmed group',exact:true}).click();await page.getByText('Ordered contributions saved together.',{exact:true}).waitFor();
 let turns=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(turns.length,1);assert.equal(turns[0].id,original.id);
 const history=page.getByLabel('Conversation history',{exact:true});await history.getByLabel('Ordered input contributions').waitFor();assert.equal(await history.locator('ol > li').count(),3);
 assert.ok(!turns[0].assistant_text.includes('PRIVATE_'));assert.ok(turns[0].assistant_text.includes('What do you pay?')&&turns[0].assistant_text.includes('Where is the wagon going?'));
 await history.getByRole('button',{name:'Correct speaker / transcript',exact:true}).click();const editor=page.getByLabel('Correct ordered contributions',{exact:true});
 await editor.getByLabel('Text for contribution 1',{exact:true}).fill('My name is Luz. What do you pay?');await editor.getByLabel('Group correction reason',{exact:true}).fill('GM fixes the recognized name.');
 await editor.getByLabel('I will resolve the retained reply and affected dialogue as GM.',{exact:true}).check();await editor.getByRole('button',{name:'Apply group correction',exact:true}).click();await page.getByText('Group corrected. Review retained reply evidence, then explicitly retry if needed.',{exact:true}).waitFor();
 turns=await api(`/api/conversations/${conversation.id}/turns`);assert.equal(turns[0].input_group.revision,2);assert.equal(turns[0].assistant_text,original.assistant_text);assert.equal(turns[0].state,'interrupted');
 assert.deepEqual(turns[0].input_group.members.flatMap(m=>m.source.contributions.map(c=>c.id)),original.input_group.members.flatMap(m=>m.source.contributions.map(c=>c.id)));
 await history.getByRole('button',{name:'Retry reply',exact:true}).click();await page.waitForFunction(()=>document.querySelector('.turn-assistant')?.textContent.includes('My name is Luz.'));
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(fixture,'phone.png'),fullPage:true});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));assert.deepEqual(errors,[]);
 await page.getByRole('button',{name:'Delete conversation',exact:true}).click();await page.getByLabel('Acquaintance deletion impact').waitFor();await page.getByLabel('Acquaintance source deletion',{exact:true}).selectOption('keep');page.once('dialog',dialog=>dialog.accept());await page.getByRole('button',{name:'Delete conversation',exact:true}).click();await page.getByText('Deleted "Shared room".',{exact:true}).waitFor();
 const acquaintance=await api(`/api/characters/${npc.id}/personal-acquaintance`);assert.ok(!JSON.stringify(acquaintance).includes('What do you pay?'));assert.ok(acquaintance.contacts.some(c=>c.public.known_aliases.includes('Luz')));
 assert.equal(await page.evaluate(({cid,tid})=>sessionStorage.getItem(`rpg:group-draft:${cid}`)||sessionStorage.getItem(`rpg:group-correction:${tid}`),{cid:conversation.id,tid:original.id}),null);
 await writeFile(resolve(fixture,'report.json'),JSON.stringify({passed:true,errors,checks:['ordered independent manual assignments','mixed EN/Portuguese contributions','OOC privacy boundary','one reply for both questions','lost HTTP acknowledgement and reload reuse original command/activation','no duplicate introductions or reply','history shows every contribution','audited group correction keeps stable source IDs and retained reply','explicit retry uses corrected name','phone layout','deletion minimizes archived source receipts']},null,2));
 console.log(`Input group browser check passed: ${fixture}`);
}catch(error){if(page){await page.screenshot({path:resolve(fixture,'failure.png'),fullPage:true});await writeFile(resolve(fixture,'failure.html'),await page.content());}throw error;}finally{await browser?.close();if(host.exitCode===null){if(process.platform==='win32')spawnSync('taskkill.exe',['/PID',String(host.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else host.kill();}await writeFile(resolve(fixture,'server.log'),logs);}
