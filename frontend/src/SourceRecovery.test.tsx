import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {SourceRecovery} from './components/SourceRecovery';
import {request} from './api';
import type {Activation,Recording,SourceRecovery as Recovery} from './conversations';
vi.mock('./api',async()=>{const original=await vi.importActual<typeof import('./api')>('./api');return {...original,request:vi.fn()};});
const activation={id:'active',conversation_id:'scene',client_id:'client'} as Activation;
const missing:Recovery={eligible:false,state:'missing_predecessor',legacy:false,chain_id:'chain',sequence:20,missing_sequences:[10],blocked_recording_ids:[],expected_etag:'a'.repeat(64),events:[]};
const recording={id:'recording',conversation_id:'scene',source_recovery:missing} as Recording;
const ready:Recovery={...missing,state:'ready',eligible:true,missing_sequences:[]};
beforeEach(()=>{sessionStorage.clear();vi.mocked(request).mockReset();vi.mocked(request).mockResolvedValue({event_id:'event',recovery:ready});});
afterEach(cleanup);

it('holds a missing upload until the GM records a reason and explicit acknowledgement',async()=>{
 const onDecided=vi.fn();render(<SourceRecovery recording={recording} activation={activation} clientId="client" disabled={false} onDecided={onDecided}/>);
 const button=screen.getByRole('button',{name:'Acknowledge missing capture'});expect((button as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(screen.getByLabelText('Source recovery reason'),{target:{value:'The lost recorder was checked; proceed with an audited gap.'}});
 fireEvent.click(screen.getByRole('checkbox'));fireEvent.click(button);await waitFor(()=>expect(onDecided).toHaveBeenCalledWith(ready));
 expect(vi.mocked(request).mock.calls[0][3]).toMatchObject({action:'gap_acknowledged',expected_etag:'a'.repeat(64),confirm:true});
});

it('retains the exact source decision across a lost acknowledgement and resumed activation',async()=>{
 vi.mocked(request).mockRejectedValueOnce(Error('Response lost'));const props={recording,activation,clientId:'client',disabled:false,onDecided:vi.fn()};
 const first=render(<SourceRecovery {...props}/>);fireEvent.change(screen.getByLabelText('Source recovery reason'),{target:{value:'GM checked saved uploads.'}});fireEvent.click(screen.getByRole('checkbox'));fireEvent.click(screen.getByRole('button',{name:'Acknowledge missing capture'}));await screen.findByText('Error: Response lost');
 const original=vi.mocked(request).mock.calls[0];first.unmount();
 render(<SourceRecovery {...props} activation={{...activation,id:'resumed'}} recording={{...recording,source_recovery:ready}}/>);
 fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed source decision'}));await waitFor(()=>expect(props.onDecided).toHaveBeenCalled());
 expect(vi.mocked(request).mock.calls[1][0]).toBe(original[0]);expect(vi.mocked(request).mock.calls[1][3]).toEqual(original[3]);
});

it('shows late recovery as current input and clears consent when the preview changes',()=>{
 const late={...missing,state:'late_source_review',late:true,missing_sequences:[]};const props={recording:{...recording,source_recovery:late},activation,clientId:'client',disabled:false,onDecided:vi.fn()};
 const view=render(<SourceRecovery {...props}/>);fireEvent.change(screen.getByLabelText('Source recovery reason'),{target:{value:'Recover delayed player question.'}});fireEvent.click(screen.getByRole('checkbox'));
 expect((screen.getByRole('button',{name:'Recover recording as current input'}) as HTMLButtonElement).disabled).toBe(false);
 view.rerender(<SourceRecovery {...props} recording={{...props.recording,source_recovery:{...late,expected_etag:'b'.repeat(64)}}}/>);
 expect((screen.getByRole('button',{name:'Recover recording as current input'}) as HTMLButtonElement).disabled).toBe(true);
});
