// Explicit opt-in local preview playback measurement. Never opens campaign UI.
import {chromium} from 'playwright';
const origin=process.argv[2],job=process.argv[3],url=new URL(origin);
if(url.protocol!=='http:'||!['127.0.0.1','localhost','[::1]'].includes(url.hostname)||!/^[-a-f0-9]{36}$/.test(job))throw Error('Use a loopback origin and preview job UUID.');
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--autoplay-policy=no-user-gesture-required']});
try{
 const page=await browser.newPage();await page.route(origin+'/__probe_playback',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><title>Local preview playback probe</title>'}));await page.goto(origin+'/__probe_playback');
 const result=await page.evaluate(async path=>{const audio=new Audio(path),start=performance.now();let first,epoch;await new Promise((resolve,reject)=>{const deadline=setTimeout(()=>reject(Error('Preview playback timeout')),120000);audio.onplaying=()=>{if(first===undefined){first=performance.now();epoch=Date.now();}};audio.onended=()=>{clearTimeout(deadline);resolve();};audio.onerror=()=>{clearTimeout(deadline);reject(Error('Preview could not play'));};audio.play().catch(reject);});if(first===undefined)throw Error('No playing event observed');return {play_start_seconds:(first-start)/1000,first_playback_epoch_ms:epoch,after_first_play_seconds:(performance.now()-first)/1000};},'/api/speech/jobs/'+job+'/audio');console.log(JSON.stringify(result));
}finally{await browser.close();}
