// Read-only visual smoke against the actual deployed library. Never starts input.
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {chromium} from 'playwright';
const root=resolve(import.meta.dirname,'../..'),deployment=(await readFile(resolve(root,'work/application-design-deployment-current.txt'),'utf8')).trim();
const report=JSON.parse(await readFile(resolve(deployment,'report.json'),'utf8'));
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const errors=[];
try{
 const page=await browser.newPage({viewport:{width:1365,height:920}});page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(report.local_http);await page.getByRole('heading',{name:'NPCs',exact:true}).waitFor();await page.getByRole('button',{name:/Talk to Gundren/}).waitFor();
 await page.screenshot({path:resolve(deployment,'live-desktop.png'),fullPage:true});
 await page.getByRole('button',{name:/Edit Gundren/}).click();await page.getByLabel('Personality, history & intentions').waitFor();assert((await page.getByLabel('Personality, history & intentions').inputValue()).length>100);await page.waitForFunction(()=>!!document.querySelector('select[aria-label="NPC voice"]')?.value);
 await page.getByRole('button',{name:'Players',exact:true}).click();await page.locator('.player-card').first().waitFor();assert.equal(await page.locator('.player-card').count(),report.existing_campaign_players);
 await page.getByRole('button',{name:'Settings',exact:true}).click();assert.equal(await page.locator('.maintenance-panel').getAttribute('open'),'');
 await page.getByRole('button',{name:'NPCs',exact:true}).click();await page.setViewportSize({width:390,height:844});await page.screenshot({path:resolve(deployment,'live-phone-layout.png'),fullPage:true});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.equal(await page.locator('audio[aria-label="NPC conversation audio"]').count(),0);
 assert.deepEqual(errors,[]);
 await writeFile(resolve(deployment,'live-browser.json'),JSON.stringify({passed:true,scope:'Read-only actual-library Chromium smoke; no NPC turns or microphone recordings added.',checks:['published profile and assigned voice preserved in combined editor','two existing campaign players accessible in simplified Players page','progressive settings expanded','desktop and phone layout without overflow','silent startup without active conversation'],browserErrors:errors},null,2));
 console.log('LIVE_APPLICATION_DESIGN_OK');
}finally{await browser.close();}
