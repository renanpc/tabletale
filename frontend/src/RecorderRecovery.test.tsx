import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {RecorderRecovery} from './components/RecorderRecovery';
import {ApiError,request} from './api';
import type {Activation} from './conversations';

vi.mock('./api',async()=>{const original=await vi.importActual<typeof import('./api')>('./api');return {...original,request:vi.fn()};});
const active={id:'initiating-activation',client_id:'new-device',character_id:'npc',conversation_id:'scene'} as Activation;
const batches=[{recorder_client_id:'original-recorder',expected_etag:'etag',previews:[{recording_id:'source',state:'review',text:'My name is Mira.',capture_sequence:1}]}];
const result={handoff_id:'receipt',created:true,currently_active:true,activation:{...active,id:'original-recorder-new-activation',client_id:'original-recorder'},source_recording_ids:['source']};
const posts=()=>vi.mocked(request).mock.calls.filter(c=>c[2]==='POST');
function show(extra:Partial<React.ComponentProps<typeof RecorderRecovery>>={}){
 const onRecovered=vi.fn(),onBeforeTakeover=vi.fn(),onLockChange=vi.fn();const view=render(<RecorderRecovery conversationId="scene" activation={active} clientId="new-device" disabledReason="" onBeforeTakeover={onBeforeTakeover} onRecovered={onRecovered} onLockChange={onLockChange} {...extra}/>);
 const panel=screen.getByLabelText('Recover another recorder session');if(!panel.hasAttribute('open'))fireEvent.click(panel.querySelector('summary')!);
 return {view,onRecovered,onBeforeTakeover,onLockChange};
}
async function choose(){await screen.findByText('Capture 1 · review · My name is Mira.');fireEvent.change(screen.getByLabelText('Recorder takeover reason'),{target:{value:'Continue on my phone.'}});fireEvent.click(screen.getByLabelText('I will take over the original recorder session and review its pending sources; the older controller will stop.'));}
beforeEach(()=>{sessionStorage.clear();vi.mocked(request).mockReset();vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?result:batches);});
afterEach(cleanup);

it('requires a source preview, reason and explicit consent before changing recorder',async()=>{
 const shown=show();expect((screen.getByRole('button',{name:'Take over original recorder session'}) as HTMLButtonElement).disabled).toBe(true);await choose();fireEvent.click(screen.getByRole('button',{name:'Take over original recorder session'}));await waitFor(()=>expect(shown.onRecovered).toHaveBeenCalledWith(result));
 expect(posts()[0][0]).toBe('/api/activations/initiating-activation/take-over-recorder');expect(posts()[0][3]).toMatchObject({client_id:'new-device',recorder_client_id:'original-recorder',expected_etag:'etag',reason:'Continue on my phone.',confirm:true});expect(shown.onBeforeTakeover).toHaveBeenCalled();
});

it('recovers the exact original handoff command even after its active controller is gone',async()=>{
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>{if(method==='POST')throw Error('ACK lost');return batches;});
 const first=show();await choose();fireEvent.click(screen.getByRole('button',{name:'Take over original recorder session'}));await screen.findByText('Error: ACK lost');const command=posts()[0];expect(first.onLockChange).toHaveBeenLastCalledWith(true);first.view.unmount();
 vi.mocked(request).mockImplementation(async()=>({...result,created:false}));const resumed=show({activation:null,disabledReason:'Current activation ended.'});fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed recorder handoff'}));await waitFor(()=>expect(resumed.onRecovered).toHaveBeenCalled());expect(posts()[1][0]).toBe(command[0]);expect(posts()[1][3]).toEqual(command[3]);
});

it('retains the saved receipt request if switching local session storage fails',async()=>{
 show({onRecovered:()=>{throw Error('Session storage unavailable');}});await choose();fireEvent.click(screen.getByRole('button',{name:'Take over original recorder session'}));await screen.findByText('Error: Session storage unavailable');expect(sessionStorage.getItem('rpg:recorder-handoff:scene:new-device')).toContain('original-recorder');expect(screen.getByRole('button',{name:'Retry unconfirmed recorder handoff'})).toBeTruthy();
});

it('keeps new handoffs blocked while local unsent work needs recovery',async()=>{
 show({disabledReason:'Recover saved uploads first.'});await screen.findByText('Capture 1 · review · My name is Mira.');expect((screen.getByRole('button',{name:'Take over original recorder session'}) as HTMLButtonElement).disabled).toBe(true);expect(posts()).toHaveLength(0);
});

it('does not navigate a different scene when an old handoff finishes after unmount',async()=>{
 let finish:(value:unknown)=>void=()=>{};vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?new Promise(resolve=>{finish=resolve;}):batches);
 const shown=show();await choose();fireEvent.click(screen.getByRole('button',{name:'Take over original recorder session'}));await waitFor(()=>expect(posts()).toHaveLength(1));shown.view.unmount();await act(async()=>finish(result));expect(shown.onRecovered).not.toHaveBeenCalled();expect(sessionStorage.getItem('rpg:recorder-handoff:scene:new-device')).toBeTruthy();
});

it('unlocks a rejected stale command for a new explicit preview and confirmation',async()=>{
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>{if(method==='POST')throw new ApiError(409,'Pending recordings changed.');return batches;});show();await choose();fireEvent.click(screen.getByRole('button',{name:'Take over original recorder session'}));await screen.findByText('Error: Pending recordings changed.');expect(sessionStorage.getItem('rpg:recorder-handoff:scene:new-device')).toBeNull();expect((screen.getByRole('button',{name:'Take over original recorder session'}) as HTMLButtonElement).disabled).toBe(true);
});
