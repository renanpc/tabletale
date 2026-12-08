import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {DeleteCampaignDialog} from './components/DeleteCampaignDialog';

const campaign={id:'campaign',name:'Phandelver',version:1,description:'',archived:false};
const impact={name:'Phandelver',expected_version:1,expected_etag:'a'.repeat(64),counts:{characters:2,conversations:3,campaign_players:1},files:4};
let fail=false;
beforeEach(()=>{fail=false;vi.stubGlobal('fetch',vi.fn(async(_path:string,init?:RequestInit)=>({ok:!fail||init?.method!=='DELETE',json:async()=>init?.method==='DELETE'?fail?{detail:'Campaign contents changed.'}:{deleted:true,campaign_id:'campaign',character_ids:[],conversation_ids:[],cleanup_pending:0}:impact})));});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('requires the exact name and sends the reviewed version and content token',async()=>{
 const done=vi.fn(),close=vi.fn();render(<DeleteCampaignDialog campaign={campaign} onClose={close} onDeleted={done}/>);
 const input=await screen.findByLabelText('Type the campaign name to confirm');
 const button=screen.getByRole('button',{name:'Delete permanently'});
 expect((button as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(input,{target:{value:'phandelver'}});expect((button as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(input,{target:{value:'Phandelver'}});fireEvent.click(button);
 await waitFor(()=>expect(done).toHaveBeenCalledOnce());
 const call=vi.mocked(fetch).mock.calls.find(([,init])=>init?.method==='DELETE')!;
 expect(JSON.parse(call[1]!.body as string)).toEqual({expected_version:1,expected_etag:impact.expected_etag,confirm_name:'Phandelver'});
});
it('keeps the confirmation open after a conflict and allows reloading the preview',async()=>{
 fail=true;const done=vi.fn();render(<DeleteCampaignDialog campaign={campaign} onClose={vi.fn()} onDeleted={done}/>);
 fireEvent.change(await screen.findByLabelText('Type the campaign name to confirm'),{target:{value:'Phandelver'}});
 fireEvent.click(screen.getByRole('button',{name:'Delete permanently'}));
 expect(await screen.findByRole('alert')).toBeTruthy();expect(done).not.toHaveBeenCalled();
 fireEvent.click(screen.getByRole('button',{name:'Reload deletion preview'}));
 await waitFor(()=>expect((screen.getByLabelText('Type the campaign name to confirm') as HTMLInputElement).value).toBe(''));
});
