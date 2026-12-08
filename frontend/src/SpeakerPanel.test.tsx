import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {SpeakerPanel} from './components/SpeakerPanel';
import type {Roster} from './table';

const roster:Roster={players:[{id:'p',campaign_id:'c',label:'Private human',archived:false,version:1}],player_characters:[],sessions:[{id:'s',campaign_id:'c',title:'Room',enabled:true,version:1}],castings:[]};
let state:Record<string,unknown>,calls:{path:string;body:unknown;method?:string}[];
beforeEach(()=>{
 calls=[];state={profiles:[],samples:[1,2,3].map(i=>({id:String(i),player_id:'p',model_id:'model',sample_tag:i===1?'acting':'natural',state:'pending',quality:{voiced_seconds:8,duration_seconds:9}})),probes:[],runtime:{model_id:'model',state:'ready',detail:'CPU ready'}};
 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:RequestInit)=>{const body=options?.body?JSON.parse(options.body as string):undefined;calls.push({path,body,method:options?.method});if(path.endsWith('/speaker-profile')&&options?.method==='POST')state.profiles=[{player_id:'p',version:1,active_revision_id:'r'}];return {ok:true,json:async()=>structuredClone(state)};}));
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
async function open(){const detail=screen.getByText('Private voice enrollment & calibration').closest('details')!;detail.open=true;fireEvent(detail,new Event('toggle'));await screen.findByText('ready · CPU ready');}

it('requires enough selected audio and explicit confirmation before publishing',async()=>{
 render(<SpeakerPanel campaignId="c" sessionId="s" roster={roster} readOnly={false}/>);expect(fetch).not.toHaveBeenCalled();await open();
 fireEvent.change(screen.getByLabelText('Physical player'),{target:{value:'p'}});
 const publish=screen.getByRole('button',{name:'Publish speaker profile'}) as HTMLButtonElement;expect(publish.disabled).toBe(true);
 for(const label of ['acting · 8.0s speech · pending · 1','natural · 8.0s speech · pending · 2','natural · 8.0s speech · pending · 3'])fireEvent.click(screen.getByLabelText(label));
 expect(publish.disabled).toBe(true);fireEvent.click(screen.getByLabelText(/I confirm every selected clip/));expect(publish.disabled).toBe(false);fireEvent.click(publish);
 await screen.findByText(/Profile published/);expect(calls.find(c=>c.method==='POST')?.body).toEqual({sample_ids:['1','2','3'],expected_profile_version:0,confirm_speaker:true});
});

it('keeps held-out data out of calibration and retains manual fallback wording',async()=>{
 state.probes=[{id:'test',session_id:'s',expected_player_id:null,split:'held_out',model_id:'model',quality:{voiced_seconds:4}}];
 render(<SpeakerPanel campaignId="c" sessionId="s" roster={roster} readOnly={false}/>);await open();
 expect((screen.getByRole('button',{name:'Calibrate current table'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(screen.getByLabelText('Recording to identify'),{target:{value:'test'}});fireEvent.click(screen.getByRole('button',{name:'Identify held-out recording'}));
 await waitFor(()=>expect(calls.some(c=>c.path.endsWith('/speaker-identification')&&JSON.stringify(c.body)==='{"probe_id":"test","allow_anonymous":true}')).toBe(true));
 expect(screen.getByText(/manual speaker selection stays available/)).toBeTruthy();expect(screen.getByText(/Real-table recognition accuracy has not yet been measured/)).toBeTruthy();
});
