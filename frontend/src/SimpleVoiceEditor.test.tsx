import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';

import {afterEach,beforeEach,expect,it,vi} from 'vitest';

import {SimpleVoiceEditor} from './components/SimpleVoiceEditor';

import type {CharacterRecord} from './library';

const character={id:'npc',campaign_id:'campaign',name:'Gundren Rockseeker',version:1,voice_revision_id:null} as CharacterRecord;

let setup:any,completed:boolean;

const assigned=vi.fn(),dirty=vi.fn();

const reply=(body:unknown,status=200)=>({ok:status<400,status,json:async()=>structuredClone(body)});

beforeEach(()=>{

 assigned.mockReset();dirty.mockReset();completed=true;

 setup={language:'pt-BR',voices:[{id:'pm_santa',name:'Santa',gender:'Masculine'},{id:'pm_alex',name:'Alex',gender:'Masculine'},{id:'pf_dora',name:'Dora',gender:'Feminine'}],asset:null,expected_character_version:1,expected_voice_revision_id:null,engine:'kokoro',reference_text:'',qwen_setup:{state:'ready',ready:true,detail:'Ready'},source:'builtin',builtin_voice:'pm_santa',asset_id:null,volume:1,playback_speed:1};

 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:{method?:string;body?:string})=>{

  if(path==='/api/characters/npc/voice-settings'&&options?.method==='PUT'){const body=JSON.parse(options.body!);setup={...setup,...body,expected_character_version:2,expected_voice_revision_id:'revision'};return reply({...character,version:2,voice_revision_id:'revision'});}

  if(path==='/api/characters/npc/voice-settings')return reply(setup);

  if(path==='/api/characters/npc/reference-transcript')return reply({asset_id:'asset',text:'Bom dia, aventureiros.'});

  if(path==='/api/voice-models/qwen3/setup')return reply({state:'ready',ready:true,detail:'Ready'});

  const job={id:'job',state:'queued',snapshot:{},metadata:{},audio_url:null,error:null};

  if(path==='/api/characters/npc/voice-draft-preview')return reply(job,202);

  if(path==='/api/speech/jobs/job')return reply(completed?{...job,state:'completed',audio_url:'/generated.wav'}:job);

  if(path==='/api/speech/jobs/job/cancel')return reply({...job,state:'cancelled'});

  return reply({detail:'Unexpected '+path},404);

 }));

 vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue();vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});

});

afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});

async function show(){render(<SimpleVoiceEditor character={character} readOnly={false} onAssigned={assigned} onDirty={dirty}/>);await screen.findByRole('radio',{name:'Santa Masculine'});}

it('defaults to one expression checkbox and saves disabling it only for this NPC',async()=>{
 await show();const flag=screen.getByRole('checkbox',{name:'Automatic voice expression'});
 expect((flag as HTMLInputElement).checked).toBe(true);
 expect(screen.queryByLabelText('Fixed tone')).toBeNull();
 fireEvent.click(flag);fireEvent.click(screen.getByRole('button',{name:'Save voice'}));
 await waitFor(()=>expect(assigned).toHaveBeenCalled());
 const saved=vi.mocked(fetch).mock.calls.find(([p,o])=>p==='/api/characters/npc/voice-settings'&&o?.method==='PUT')!;
 expect(JSON.parse(saved[1]!.body as string).automatic_expression).toBe(false);
 expect(setup.automatic_expression).toBe(false);
});

it('previews the unsaved expression setting without saving the NPC',async()=>{
 setup.automatic_expression=false;await show();
 fireEvent.click(screen.getByRole('checkbox',{name:'Automatic voice expression'}));
 fireEvent.click(screen.getByRole('button',{name:'Preview voice'}));
 await waitFor(()=>expect(vi.mocked(fetch).mock.calls.some(([p])=>p==='/api/characters/npc/voice-draft-preview')).toBe(true));
 const preview=vi.mocked(fetch).mock.calls.find(([p])=>p==='/api/characters/npc/voice-draft-preview')!;
 expect(JSON.parse(preview[1]!.body as string).automatic_expression).toBe(true);
 expect(assigned).not.toHaveBeenCalled();expect(setup.automatic_expression).toBe(false);
});



it('loads silently with one campaign language and no preset or reference controls',async()=>{

 await show();expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();expect(screen.getByText('Campaign language: Português (Brasil)')).toBeTruthy();expect((screen.getByRole('combobox',{name:'Voice model'}) as HTMLSelectElement).value).toBe('kokoro');expect(screen.queryByLabelText('Voice sample')).toBeNull();expect(screen.queryByText('New voice preset')).toBeNull();

});

it('previews an unsaved named voice without assigning or saving it',async()=>{

 await show();fireEvent.click(screen.getByRole('radio',{name:'Alex Masculine'}));fireEvent.click(screen.getByRole('button',{name:'Preview voice'}));

 await waitFor(()=>expect(HTMLMediaElement.prototype.play).toHaveBeenCalled());expect(assigned).not.toHaveBeenCalled();

 const calls=vi.mocked(fetch).mock.calls;expect(calls.some(([,o])=>o?.method==='PUT')).toBe(false);const body=JSON.parse(calls.find(([p])=>String(p).endsWith('/voice-draft-preview'))![1]!.body as string);expect(body.source).toBe('builtin');expect(body.builtin_voice).toBe('pm_alex');expect(body.asset_id).toBeNull();

});

it('saves a ready-made voice without an uploaded recording and preserves per-NPC scope',async()=>{

 await show();fireEvent.click(screen.getByRole('radio',{name:'Dora Feminine'}));fireEvent.click(screen.getByRole('button',{name:'Save voice'}));await waitFor(()=>expect(assigned).toHaveBeenCalledWith(expect.objectContaining({voice_revision_id:'revision'})));expect(JSON.parse(vi.mocked(fetch).mock.calls.find(([,o])=>o?.method==='PUT')![1]!.body as string).builtin_voice).toBe('pf_dora');

});

it('shows recording controls only when selected and blocks saving until a sample exists',async()=>{

 await show();fireEvent.change(screen.getByLabelText('Voice model'),{target:{value:'chatterbox'}});expect(screen.getByLabelText('Voice sample')).toBeTruthy();expect((screen.getByRole('button',{name:'Save voice'}) as HTMLButtonElement).disabled).toBe(true);expect((screen.getByRole('button',{name:'Preview voice'}) as HTMLButtonElement).disabled).toBe(true);fireEvent.click(screen.getByRole('button',{name:'Cancel'}));expect(screen.queryByLabelText('Voice sample')).toBeNull();

});

it('can cancel a pending preview and retains the unsaved choice',async()=>{

 completed=false;await show();fireEvent.click(screen.getByRole('radio',{name:'Alex Masculine'}));fireEvent.click(screen.getByRole('button',{name:'Preview voice'}));fireEvent.click(await screen.findByRole('button',{name:'Cancel preview'}));await screen.findByRole('button',{name:'Preview voice'});expect((screen.getByRole('radio',{name:'Alex Masculine'}) as HTMLInputElement).checked).toBe(true);expect(assigned).not.toHaveBeenCalled();

});



it('transcribes a retained sample for Qwen, preserves corrections across models, and saves only on request',async()=>{

 setup.asset={id:'asset',name:'sample.wav',normalized_url:'/sample.wav'};setup.asset_id='asset';

 await show();fireEvent.change(screen.getByLabelText('Voice model'),{target:{value:'qwen3'}});

 await waitFor(()=>expect((screen.getByLabelText('Words in the sample') as HTMLTextAreaElement).value).toBe('Bom dia, aventureiros.'));

 fireEvent.change(screen.getByLabelText('Words in the sample'),{target:{value:'Bom dia, meus amigos.'}});

 fireEvent.change(screen.getByLabelText('Voice model'),{target:{value:'kokoro'}});expect(screen.queryByLabelText('Words in the sample')).toBeNull();

 fireEvent.change(screen.getByLabelText('Voice model'),{target:{value:'chatterbox'}});expect(screen.queryByLabelText('Words in the sample')).toBeNull();

 fireEvent.change(screen.getByLabelText('Voice model'),{target:{value:'qwen3'}});expect((screen.getByLabelText('Words in the sample') as HTMLTextAreaElement).value).toBe('Bom dia, meus amigos.');

 expect(assigned).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Save voice'}));await waitFor(()=>expect(assigned).toHaveBeenCalled());

 const body=JSON.parse(vi.mocked(fetch).mock.calls.find(([,o])=>o?.method==='PUT')![1]!.body as string);expect(body.engine).toBe('qwen3');expect(body.reference_text).toBe('Bom dia, meus amigos.');

});

it('shows one-time setup for a missing Qwen model and keeps preview disabled',async()=>{

 setup.qwen_setup={state:'missing',ready:false,detail:'Download once.'};await show();

 fireEvent.change(screen.getByLabelText('Voice model'),{target:{value:'qwen3'}});expect(screen.getByRole('button',{name:'Set up model'})).toBeTruthy();expect((screen.getByRole('button',{name:'Preview voice'}) as HTMLButtonElement).disabled).toBe(true);

 fireEvent.click(screen.getByRole('button',{name:'Set up model'}));await waitFor(()=>expect(screen.queryByRole('button',{name:'Set up model'})).toBeNull());

 expect(assigned).not.toHaveBeenCalled();

});


it('keeps cancelled transcription results from overwriting typed corrections',async()=>{
 setup.asset={id:'asset',name:'sample.wav',normalized_url:'/sample.wav'};setup.asset_id='asset';
 const original=fetch;let release!:()=>void;const gate=new Promise<void>(resolve=>{release=resolve;});
 vi.stubGlobal('fetch',vi.fn(async(path:RequestInfo|URL,options?:RequestInit)=>{if(String(path).endsWith('/reference-transcript'))await gate;return original(path,options);}));
 await show();fireEvent.change(screen.getByLabelText('Voice model'),{target:{value:'qwen3'}});await screen.findByRole('button',{name:'Cancel transcription'});
 fireEvent.click(screen.getByRole('button',{name:'Cancel transcription'}));fireEvent.change(screen.getByLabelText('Words in the sample'),{target:{value:'My corrected sample.'}});release();
 await waitFor(()=>expect((screen.getByLabelText('Words in the sample') as HTMLTextAreaElement).value).toBe('My corrected sample.'));expect(assigned).not.toHaveBeenCalled();
});
