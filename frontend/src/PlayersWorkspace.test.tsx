import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {PlayersWorkspace} from './components/PlayersWorkspace';
import type {CampaignPlayers} from './campaignPlayers';

let data:CampaignPlayers;
const pending=[{id:'one',player_id:'p1',model_id:'current',state:'pending',quality:{voiced_seconds:6.048}},{id:'two',player_id:'p1',model_id:'current',state:'pending',quality:{voiced_seconds:7.443}}];
let samples:typeof pending;
const reload=vi.fn(async()=>data),talk=vi.fn();
const reply=(body:unknown,status=200)=>({ok:status<400,status,json:async()=>structuredClone(body)});
beforeEach(()=>{
 sessionStorage.clear();reload.mockClear();talk.mockClear();samples=structuredClone(pending);
 data={campaign_id:'campaign',context_id:'context',voice_check_ready:false,runtime:{state:'ready',detail:'Ready',model_id:'current'},players:[{id:'p1',name:'Morgan',character_name:'Thorin',archived:false,voice_saved:false,voice_version:0,voice_pending_clips:2,voice_pending_seconds:13.491,voice_pending_sample_ids:['one','two']},{id:'p2',name:'Sam',character_name:'',archived:false,voice_saved:false,voice_version:0}]} as CampaignPlayers;
 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:{method?:string;body?:unknown})=>{
  if(path==='/api/campaigns/campaign/speaker-enrollment')return reply({samples});
  if(path.startsWith('/api/players/p1/speaker-enrollments')&&options?.method==='POST'){
   const next={id:'three',quality:{voiced_seconds:8},player_id:'p1',model_id:'current',state:'pending'};samples.push(next);data.players[0]={...data.players[0],voice_pending_clips:3,voice_pending_sample_ids:['one','two','three']};return reply(next,201);
  }
  if(path==='/api/players/p1/speaker-profile')return reply({version:1});
  if(path==='/api/players/p1/speaker-enrollments'&&options?.method==='DELETE'){samples=[];data.players[0]={...data.players[0],voice_pending_clips:0,voice_pending_sample_ids:[]};return reply({discarded:2});}
  return reply({detail:'Unexpected '+path},404);
 }));
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.restoreAllMocks();});

it('selects a recognition model and reuses saved voices with one explicit action',async()=>{
 data.runtime={...data.runtime,model_key:'resnet34',models:[{key:'resnet34',label:'WeSpeaker ResNet34',installed:true},{key:'ecapa',label:'SpeechBrain ECAPA-TDNN',installed:true}]};
 const original=globalThis.fetch;
 const select=vi.fn(async(_path:string,_options?:RequestInit)=>reply({detail:'Saved voices reused.'}));
 vi.stubGlobal('fetch',vi.fn((path:string,options?:RequestInit)=>path==='/api/speaker-engine/model'?select(path,options):original(path,options)));
 render(<PlayersWorkspace data={data} readOnly={false} onReload={reload} onTalk={talk}/>);
 fireEvent.change(screen.getByLabelText('Recognition model'),{target:{value:'ecapa'}});
 expect(select).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Use model'}));
 await screen.findByText('Saved voices reused.');expect(select).toHaveBeenCalledTimes(1);
 expect(JSON.parse(String(select.mock.calls[0][1]?.body))).toEqual({model:'ecapa',expected_model_id:'current'});expect(reload).toHaveBeenCalled();
});
function show(){return render(<PlayersWorkspace data={data} readOnly={false} onReload={reload} onTalk={talk}/>);}

it('restores server clips on a new browser and requires explicit publication after enough speech',async()=>{
 samples.push({...pending[0],id:'other',player_id:'p2'},{...pending[0],id:'old',model_id:'old-model'});
 show();expect(screen.getByText('Setup unfinished · 2 clips · 13.5 seconds saved')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Continue voice setup'}));
 await screen.findByText(/2 clips saved · 13.5 \/ 20/);
 expect(screen.getByText(/Clip 3/)).toBeTruthy();expect(screen.queryByRole('button',{name:'Save voice'})).toBeNull();
 fireEvent.click(screen.getByRole('checkbox'));fireEvent.change(screen.getByLabelText('Player recording'),{target:{files:[new File(['speech'],'fresh.wav')]}});
 await screen.findByRole('button',{name:'Save voice'});
 expect(vi.mocked(fetch).mock.calls.filter(([p])=>String(p).endsWith('/speaker-profile'))).toHaveLength(0);
 fireEvent.click(screen.getByRole('button',{name:'Save voice'}));
 await waitFor(()=>expect(vi.mocked(fetch).mock.calls.find(([p])=>String(p).endsWith('/speaker-profile'))).toBeTruthy());
 const body=JSON.parse(vi.mocked(fetch).mock.calls.find(([p])=>String(p).endsWith('/speaker-profile'))![1]!.body as string);
 expect(body).toEqual({sample_ids:['one','two','three'],expected_profile_version:0,confirm_speaker:true});
});

it('uses current server clips even when browser storage is empty or corrupted',async()=>{
 sessionStorage.setItem('rpg:player-voice-setup:p1:current','not JSON');show();fireEvent.click(screen.getByRole('button',{name:'Continue voice setup'}));
 await screen.findByText(/2 clips saved · 13.5 \/ 20/);expect(screen.queryByRole('alert')).toBeNull();
});

it('does not silently reuse clips belonging to an already published voice',async()=>{
 data.players[0]={...data.players[0],voice_saved:true,voice_version:1,voice_pending_clips:0,voice_pending_sample_ids:[]};samples=samples.map(s=>({...s,state:'confirmed'}));
 show();fireEvent.click(screen.getByRole('button',{name:'Update voice'}));await screen.findByText(/0 clips saved · 0.0 \/ 20/);
});

it('discards only the selected unfinished clips after explicit confirmation',async()=>{
 vi.spyOn(window,'confirm').mockReturnValue(true);show();fireEvent.click(screen.getByRole('button',{name:'Continue voice setup'}));await screen.findByText(/2 clips saved · 13.5 \/ 20/);
 fireEvent.click(screen.getByRole('button',{name:'Discard clips and start again'}));await screen.findByText(/0 clips saved · 0.0 \/ 20/);
 const call=vi.mocked(fetch).mock.calls.find(([,o])=>o?.method==='DELETE');expect(JSON.parse(call![1]!.body as string)).toEqual({sample_ids:['one','two'],confirm_delete:true});
});

it('keeps recording disabled when saved progress cannot load and offers retry',async()=>{
 vi.mocked(fetch).mockResolvedValue(reply({detail:'Cannot read clips'},503) as Response);show();fireEvent.click(screen.getByRole('button',{name:'Continue voice setup'}));
 await screen.findByRole('button',{name:'Retry loading clips'});expect((screen.queryByRole('button',{name:'Record this clip'}) as HTMLButtonElement|null)).toBeNull();
});
