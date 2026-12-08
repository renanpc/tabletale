import {chromium} from 'playwright';
import {resolve} from 'node:path';
const root=resolve(import.meta.dirname,'../..'),browser=await chromium.launch({headless:true,executablePath:process.env.RPG_TEST_CHROME??'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-gpu']});
try{
 const page=await browser.newPage({viewport:{width:1440,height:1050}});await page.goto('http://127.0.0.1:3004');await page.getByRole('tab',{name:'Character profile',exact:true}).waitFor();await page.getByText('Campaign knowledge & memory',{exact:true}).click();
 await page.locator('.knowledge-columns').evaluate(el=>window.scrollTo(0,el.getBoundingClientRect().top+window.scrollY-30));await page.screenshot({path:resolve(root,'work/browser-evidence/milestone-06-knowledge-layout.png')});
 await page.getByText('Settings, diagnostics & portability',{exact:true}).click();await page.getByText('Export, import & backup',{exact:true}).click();await page.locator('.maintenance-panel').evaluate(el=>window.scrollTo(0,el.getBoundingClientRect().top+window.scrollY-30));await page.screenshot({path:resolve(root,'work/browser-evidence/milestone-06-portability-layout.png')});console.log('RELEASE_LAYOUT_CAPTURED');
}finally{await browser.close();}
