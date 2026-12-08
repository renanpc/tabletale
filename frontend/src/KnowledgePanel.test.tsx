import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {KnowledgePanel} from './components/KnowledgePanel';
import {MaintenancePanel} from './components/MaintenancePanel';
import type {CharacterRecord} from './library';
const chars=[{id:'gundren',name:'Gundren'},{id:'sildar',name:'Sildar'}] as CharacterRecord[];
beforeEach(()=>{sessionStorage.clear();localStorage.clear();vi.stubGlobal('fetch',vi.fn(async(path:string,options?:RequestInit)=>({ok:true,json:async()=>path.endsWith('/scene')?{position:0,label:'Before journey',version:1}:path==='/api/settings/runtime'?{current:{port:3002},etag:'new',environment_overrides:[],detail:'Restart to apply.'}:options?.method==='POST'?{id:'saved'}:[]})));});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});
it('creates an explicitly approved private entry with selected recipients and revision reason',async()=>{
 render(<KnowledgePanel campaignId="campaign" characters={chars}/>);fireEvent.click(screen.getByText('Campaign knowledge & memory'));await waitFor(()=>expect(screen.getByLabelText('Scene label')).toHaveProperty('value','Before journey'));
 fireEvent.change(screen.getByLabelText('Entry title'),{target:{value:'Private password'}});fireEvent.change(screen.getByLabelText('Knowledge text'),{target:{value:'Amber'}});
 fireEvent.change(screen.getByLabelText('Visibility'),{target:{value:'selected'}});fireEvent.click(screen.getByLabelText('Gundren'));fireEvent.change(screen.getByLabelText('Approval state'),{target:{value:'approved'}});fireEvent.click(screen.getByRole('button',{name:'Save knowledge revision'}));
 await waitFor(()=>expect(vi.mocked(fetch).mock.calls.some(([,o])=>o?.method==='POST')).toBe(true));
 const call=vi.mocked(fetch).mock.calls.find(([,o])=>o?.method==='POST')!;const body=JSON.parse(call[1]!.body as string);expect(body.recipients).toEqual(['gundren']);expect(body.status).toBe('approved');expect(body.change_note).toBeTruthy();
});
it('keeps a working knowledge draft across remounts',()=>{
 const first=render(<KnowledgePanel campaignId="campaign" characters={chars}/>);fireEvent.change(screen.getByLabelText('Entry title'),{target:{value:'Unfinished GM note'}});first.unmount();render(<KnowledgePanel campaignId="campaign" characters={chars}/>);expect(screen.getByLabelText('Entry title')).toHaveProperty('value','Unfinished GM note');
});
it('shows a validated import preview before enabling the apply action',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(path:string)=>({ok:true,json:async()=>path==='/api/imports/preview'?{id:'preview',sha256:'hash',name:'Phandelver copy',kind:'campaign',asset_count:3,collisions:12,counts:{characters:3},policy:'Import as a new campaign.'}:{current:{},etag:'new',environment_overrides:[],detail:'Restart'}})));
 render(<MaintenancePanel campaignId="campaign" characterId="gundren" onImported={()=>{}}/>);fireEvent.click(screen.getByText('Settings, diagnostics & portability'));fireEvent.click(screen.getByText('Export, import & backup'));
 expect(screen.queryByRole('button',{name:'Import as new campaign'})).toBeNull();fireEvent.change(screen.getByLabelText('Import campaign or character package'),{target:{files:[new File(['package'],'campaign.rpgcampaign')]}});
 const preview=await screen.findByRole('region',{name:'Import preview'});expect(within(preview).getByText(/12 existing identities/)).toBeTruthy();expect(within(preview).getByRole('button',{name:'Import as new campaign'})).toBeTruthy();
});
