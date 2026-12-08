import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {RecordHeldSource} from './components/RecordHeldSource';
import {SavedCaptureRecovery} from './components/SavedCaptureRecovery';
import {request} from './api';
import type {Activation,Recording,SavedRecovery,Turn} from './conversations';

vi.mock('./api',async()=>{const actual=await vi.importActual<typeof import('./api')>('./api');return {...actual,request:vi.fn()};});
const active={id:'active',client_id:'client',conversation_id:'scene'} as Activation;
const source={id:'original',conversation_id:'scene',state:'failed',turn_id:null,speaker:{capture:{table_session_id:'table'}}} as Recording;
const saved={held:true,reservation_id:'reservation',reason:'Repeat unclear speech',superseded_by:null,proposed:{members:[{id:'m',text:'My name is Mira.',attribution:null}],reason:'Repeat'}} as SavedRecovery;
const turn={id:'accepted',activation_id:active.id} as Turn;
const posts=()=>vi.mocked(request).mock.calls.filter(c=>c[2]==='POST');
beforeEach(()=>{sessionStorage.clear();vi.mocked(request).mockReset();vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?{held:false,created:true,reservation_id:'reservation',turn}:saved);});
afterEach(cleanup);

it('requires a reason and explicit consent before recording a whole-source repetition',()=>{
 const onRecord=vi.fn();render(<RecordHeldSource source={source} disabled={false} onRecord={onRecord}/>);fireEvent.click(screen.getByText('Recover this whole recording by repeating it'));
 expect((screen.getByRole('button',{name:'Record replacement for this held source'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(screen.getByLabelText('Reason for recording a replacement'),{target:{value:'Repeat after overlap.'}});fireEvent.click(screen.getByLabelText('Keep the complete original and record a separate repetition for review.'));fireEvent.click(screen.getByRole('button',{name:'Record replacement for this held source'}));
 expect(onRecord).toHaveBeenCalledWith({recording_id:source.id,reason:'Repeat after overlap.',confirm:true},'table');expect(posts()).toHaveLength(0);
});

it('does not make a submitted source or another repair attempt a new whole original',()=>{
 const {rerender}=render(<RecordHeldSource source={{...source,turn_id:'turn'}} disabled={false} onRecord={vi.fn()}/>);expect(screen.queryByText('Record replacement for this held source')).toBeNull();
 rerender(<RecordHeldSource source={{...source,repair_for:'root'}} disabled={false} onRecord={vi.fn()}/>);expect(screen.queryByText('Record replacement for this held source')).toBeNull();
});

it('records a fresh attempt against the original behind an already saved recovery',()=>{
 const onRecord=vi.fn();render(<RecordHeldSource source={{...source,id:'reviewed-attempt',state:'review',repair_for:'original-root',repair_reservation_id:'saved'}} disabled={false} onRecord={onRecord}/>);fireEvent.click(screen.getByText('Recover this whole recording by repeating it'));fireEvent.change(screen.getByLabelText('Reason for recording a replacement'),{target:{value:'Repeat more clearly.'}});fireEvent.click(screen.getByLabelText('Keep the complete original and record a separate repetition for review.'));fireEvent.click(screen.getByRole('button',{name:'Record replacement for this held source'}));expect(onRecord).toHaveBeenCalledWith({recording_id:'original-root',reason:'Repeat more clearly.',confirm:true},'table');
});

it('loads saved review without accepting it and commits only on explicit action',async()=>{
 const onSubmitted=vi.fn();render(<SavedCaptureRecovery reservationId="reservation" conversationId="scene" activation={active} clientId="client" disabled={false} onSubmitted={onSubmitted}/>);
 await screen.findByText('My name is Mira.');expect(posts()).toHaveLength(0);fireEvent.click(screen.getByRole('button',{name:'Commit saved recovery'}));await waitFor(()=>expect(onSubmitted).toHaveBeenCalledWith(turn));
 expect(posts()[0][0]).toBe('/api/activations/active/capture-recoveries/reservation/commit');expect(posts()[0][3]).toEqual({client_id:'client'});
});

it('keeps held recovery unaccepted when earlier sources still need review',async()=>{
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?{held:true,reservation_id:'reservation',held_reason:'An earlier capture is still unresolved.'}:saved);
 const onSubmitted=vi.fn();render(<SavedCaptureRecovery reservationId="reservation" conversationId="scene" activation={active} clientId="client" disabled={false} onSubmitted={onSubmitted}/>);await screen.findByText('My name is Mira.');fireEvent.click(screen.getByRole('button',{name:'Commit saved recovery'}));await screen.findByText('An earlier capture is still unresolved.');expect(onSubmitted).not.toHaveBeenCalled();expect(sessionStorage.getItem('rpg:capture-recovery-commit:scene:reservation')).toBeNull();
});

it('retries a lost commit acknowledgement against the exact original URI after resume',async()=>{
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>{if(method==='POST')throw Error('ACK lost');return saved;});
 const first=render(<SavedCaptureRecovery reservationId="reservation" conversationId="scene" activation={active} clientId="client" disabled={false} onSubmitted={vi.fn()}/>);await screen.findByText('My name is Mira.');fireEvent.click(screen.getByRole('button',{name:'Commit saved recovery'}));await screen.findByText('Error: ACK lost');const original=posts()[0];first.unmount();
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?{held:false,reservation_id:'reservation',created:false,turn}:saved);const onSubmitted=vi.fn();render(<SavedCaptureRecovery reservationId="reservation" conversationId="scene" activation={{...active,id:'resumed'}} clientId="client" disabled={false} onSubmitted={onSubmitted}/>);fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed recovery commit'}));await waitFor(()=>expect(onSubmitted).toHaveBeenCalledWith(turn));expect(posts()[1][0]).toBe(original[0]);expect(posts()[1][3]).toEqual(original[3]);
});

it('does not report acceptance to a different source view after unmount',async()=>{
 let finish:(value:unknown)=>void=()=>{};vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?new Promise(resolve=>{finish=resolve;}):saved);
 const onSubmitted=vi.fn();const view=render(<SavedCaptureRecovery reservationId="reservation" conversationId="scene" activation={active} clientId="client" disabled={false} onSubmitted={onSubmitted}/>);await screen.findByText('My name is Mira.');fireEvent.click(screen.getByRole('button',{name:'Commit saved recovery'}));await waitFor(()=>expect(posts()).toHaveLength(1));view.unmount();await act(async()=>finish({held:false,created:true,reservation_id:'reservation',turn}));expect(onSubmitted).not.toHaveBeenCalled();
});
