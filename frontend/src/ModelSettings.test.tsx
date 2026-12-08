import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {ModelConnections} from './components/ModelConnections';
import {ModelSelectionEditor} from './components/ModelSelectionEditor';
import {ConversationModel,ModelExecutionDetails} from './components/ConversationModel';
import type {Connections,ModelChoice,ModelSelection} from './models';

const local:ModelChoice={connection_id:'local',connection_revision_id:'local-r',provider:'lm_studio',mode:'local',endpoint:'http://127.0.0.1:1234',model:'saved-unavailable',options:{},selection_id:'selection',selection_version:1,source:'campaign'};
let data:Connections,campaign:ModelSelection,npc:ModelSelection,sent:{path:string;method:string;body:any}[],conflict:boolean,unavailable:boolean,access:any;
const response=(body:unknown,status=200)=>({ok:status<400,status,json:async()=>structuredClone(body)});
beforeEach(()=>{
 sent=[];conflict=false;unavailable=false;localStorage.clear();sessionStorage.clear();vi.spyOn(window,'confirm').mockReturnValue(true);
 access={state:'available',can_select:true,detail:'Usage available.',source:'balance',valid_for_seconds:60};
 data={can_manage_credentials:true,adapter_modes:{lm_studio:['local'],ollama:['local','cloud'],openai:['cloud'],anthropic:['cloud']},connections:[{id:'local',provider:'lm_studio',mode:'local',name:'LM Studio',active_revision_id:'local-r',version:1,revision:1,enabled:true,endpoint:local.endpoint,credential:{required:false,present:false,source:null,storage_available:true}}]};
 campaign={scope:'campaign',version:1,connection_id:'local',model:local.model,options:{},effective:{...local}};npc={scope:'npc',version:0,connection_id:null,model:null,options:{},effective:{...local}};
 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:RequestInit)=>{const method=options?.method??'GET',body=options?.body?JSON.parse(String(options.body)):undefined;sent.push({path,method,body});
  if(path==='/api/model-connections'){
   if(method==='POST'){const row={id:'cloud',active_revision_id:'cloud-r',revision:1,version:1,endpoint:'https://api.openai.com',...body,credential:{required:true,present:false,source:null,storage_available:true}};data.connections.push(row);return response(row,201);}return response(data);
  }
  if(path.startsWith('/api/model-credentials/')){const row=data.connections.find(r=>r.id===path.split('/')[3])!;row.version++;row.credential={...row.credential,present:method==='PUT',source:method==='PUT'?'windows':null};return response(row);}
  if(path.startsWith('/api/model-connections/')&&method==='PUT'){const row=data.connections.find(r=>r.id===path.split('/')[3])!;Object.assign(row,body,{version:row.version+1});return response(row);}
  if(path.includes('/catalogue'))return response({state:unavailable?'unavailable':'ready',models:unavailable?[]:[{id:'gpt-4.1-mini',usable:true,loaded:null},{id:'available-local',usable:true,loaded:false}],detail:unavailable?'Server is offline.':'Metadata only.'});
  if(path.includes('/capabilities'))return response({temperature:true,api_mode:'fixture',context_tokens:32768});
  if(path.includes('/availability?'))return response(access);
  if(path.endsWith('/check'))return response({state:'ready',generation_verified:false,detail:'Metadata only; no generation request.'});
  if(path.endsWith('/test-reply'))return response({state:'ready',text:'Conexão funcionando.',detail:'Neutral sample.'});
  if(path.endsWith('/model-selection')){
   const value=path.includes('/campaigns/')?campaign:npc;
   if(method==='PUT'){if(conflict)return response({detail:'Model selection changed. Reload before saving.'},409);Object.assign(value,body,{version:value.version+1});value.effective=body.connection_id?{...local,connection_id:body.connection_id,model:body.model,options:body.options}:campaign.effective;}
   return response(value);
  }
  if(path.endsWith('/model-executions'))return response([{attempt:1,state:'completed',selection:local,result:{model:'actual-model',api_mode:'responses',total_seconds:1.2,usage:{input_tokens:null,output_tokens:8}}}]);
  return response({detail:'Not found'},404);
 }));
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});

it('configures llama.cpp locally with its root address and no API-key or billing fields',async()=>{
 data.adapter_modes.llama_cpp=['local'];
 render(<ModelConnections initialProvider="llama_cpp"/>);
 const address=await screen.findByLabelText('Server address');
 expect((address as HTMLInputElement).value).toBe('http://127.0.0.1:8080');
 expect(screen.queryByLabelText('API key')).toBeNull();
 fireEvent.change(address,{target:{value:'http://localhost:8090'}});
 fireEvent.click(screen.getByRole('button',{name:'Save connection'}));
 await screen.findByText('Connection updated.');
 const created=sent.find(r=>r.path==='/api/model-connections'&&r.method==='POST')!;
 expect(created.body).toEqual({provider:'llama_cpp',mode:'local',name:'llama.cpp',enabled:true,endpoint:'http://localhost:8090'});
 expect(sent.some(r=>r.path.includes('/model-credentials/'))).toBe(false);
});

it('configures Basalt locally with its root address and no API-key or billing fields',async()=>{
 data.adapter_modes.basalt=['local'];
 render(<ModelConnections initialProvider="basalt"/>);
 const address=await screen.findByLabelText('Server address');
 expect((address as HTMLInputElement).value).toBe('http://127.0.0.1:8080');
 expect(screen.queryByLabelText('API key')).toBeNull();
 fireEvent.change(address,{target:{value:'http://localhost:8090'}});
 fireEvent.click(screen.getByRole('button',{name:'Save connection'}));
 await screen.findByText('Connection updated.');
 const created=sent.find(r=>r.path==='/api/model-connections'&&r.method==='POST')!;
 expect(created.body).toEqual({provider:'basalt',mode:'local',name:'Basalt',enabled:true,endpoint:'http://localhost:8090'});
 expect(sent.some(r=>r.path.includes('/model-credentials/'))).toBe(false);
});

it('saves a write-only cloud key without retaining it in browser storage or returned UI',async()=>{
 render(<ModelConnections initialProvider="openai"/>);const key=await screen.findByLabelText('API key');fireEvent.change(key,{target:{value:'SYNTHETIC_SECRET'}});fireEvent.click(screen.getByRole('button',{name:'Save connection'}));
 await screen.findByText('API key saved on this PC');expect(screen.queryByDisplayValue('SYNTHETIC_SECRET')).toBeNull();expect(JSON.stringify(localStorage)+JSON.stringify(sessionStorage)).not.toContain('SYNTHETIC_SECRET');
 expect(sent.filter(r=>r.path.includes('/model-credentials/'))[0].body).toEqual({expected_version:1,key:'SYNTHETIC_SECRET'});expect(sent.filter(r=>r.path.endsWith('/test-reply'))).toHaveLength(0);
});
it('authoritatively hides API key editing on a phone while keeping connection status visible',async()=>{
 data.can_manage_credentials=false;render(<ModelConnections initialProvider="openai"/>);await screen.findByText('Manage API keys on your PC.');expect(screen.queryByLabelText('API key')).toBeNull();expect(screen.queryByRole('button',{name:'Save connection'})).toBeNull();
});
it('separates metadata checking from the explicitly acknowledged neutral test reply',async()=>{
 data.connections.push({...data.connections[0],id:'cloud',provider:'openai',mode:'cloud',endpoint:'https://api.openai.com',credential:{required:true,present:true,source:'windows',storage_available:true}});
 render(<ModelConnections initialProvider="openai" language="pt-BR"/>);fireEvent.click(await screen.findByRole('button',{name:'Test connection'}));await screen.findByText('Metadata only; no generation request.');expect(sent.some(r=>r.path.endsWith('/test-reply'))).toBe(false);
 fireEvent.click(screen.getByText('Test a reply'));fireEvent.change(screen.getByLabelText('Test model ID'),{target:{value:'gpt-4.1-mini'}});expect(screen.getByRole('button',{name:'Test reply'}).hasAttribute('disabled')).toBe(true);fireEvent.click(screen.getByLabelText('I understand this small test may incur API charges'));fireEvent.click(screen.getByRole('button',{name:'Test reply'}));await screen.findByText('Conexão funcionando.');expect(sent.find(r=>r.path.endsWith('/test-reply'))?.body).toEqual({expected_version:1,model:'gpt-4.1-mini',allow_billable:true,language:'pt-BR'});
});
it('keeps saved unavailable IDs and submits only scoped model choices',async()=>{
 unavailable=true;campaign.options={temperature:.4,max_output_tokens:256};render(<ModelSelectionEditor scope="campaign" id="camp" name="Phandelver" campaignName="Phandelver" onClose={()=>{}}/>);await screen.findByText(/Server is offline/);expect((screen.getByLabelText('Model') as HTMLSelectElement).value).toBe(local.model);fireEvent.click(screen.getByRole('button',{name:'Save campaign'}));await screen.findByText('Campaign model saved.');const save=sent.find(r=>r.method==='PUT'&&r.path.endsWith('/model-selection'));expect(save?.body).toEqual({expected_version:1,connection_id:'local',model:local.model,options:{temperature:.4,max_output_tokens:256}});
});
it('retains the unsaved choice on conflict and reloads only when requested',async()=>{
 render(<ModelSelectionEditor scope="campaign" id="camp" name="Phandelver" campaignName="Phandelver" onClose={()=>{}}/>);await screen.findByLabelText('Model');fireEvent.click(screen.getByText('Enter model ID'));fireEvent.change(screen.getByLabelText('Exact model ID'),{target:{value:'custom-model'}});conflict=true;fireEvent.click(screen.getByRole('button',{name:'Save campaign'}));await screen.findByRole('alert');expect((screen.getByLabelText('Exact model ID') as HTMLInputElement).value).toBe('custom-model');fireEvent.click(screen.getByRole('button',{name:'Reload saved choice'}));await waitFor(()=>expect((screen.getByLabelText('Exact model ID') as HTMLInputElement).value).toBe(local.model));
});
it('shows campaign inheritance and clears an NPC override without changing its profile or voice',async()=>{
 npc={...npc,version:1,connection_id:'local',model:'npc-only',effective:{...local,model:'npc-only',source:'npc'}};
 render(<ModelSelectionEditor scope="npc" id="npc" campaignId="camp" name="Gundren" campaignName="Phandelver" onClose={()=>{}}/>);const checkbox=await screen.findByLabelText('Use campaign model');fireEvent.click(checkbox);await screen.findByText(/LM Studio · saved-unavailable/);fireEvent.click(screen.getByRole('button',{name:'Save NPC'}));await screen.findByText('NPC model saved.');expect(sent.find(r=>r.method==='PUT')?.body).toEqual({expected_version:1,connection_id:null,model:null,options:{}});
});
it('keeps a campaign draft while connecting a missing provider and returning',async()=>{
 render(<ModelSelectionEditor scope="campaign" id="camp" name="Phandelver" campaignName="Phandelver" onClose={()=>{}}/>);fireEvent.change(await screen.findByLabelText('Provider'),{target:{value:'openai'}});fireEvent.click(screen.getByRole('button',{name:'Connect OpenAI'}));await screen.findByLabelText('API key');fireEvent.click(screen.getByRole('button',{name:'← Back'}));expect((await screen.findByLabelText('Provider') as HTMLSelectElement).value).toBe('openai');
});
it('clears unsaved flags when a nested connection editor unmounts',async()=>{
 const dirty=vi.fn();const view=render(<ModelSelectionEditor scope="campaign" id="camp" name="Phandelver" campaignName="Phandelver" onDirty={dirty} onClose={()=>{}}/>);fireEvent.change(await screen.findByLabelText('Provider'),{target:{value:'openai'}});fireEvent.click(screen.getByRole('button',{name:'Connect OpenAI'}));fireEvent.change(await screen.findByLabelText('API key'),{target:{value:'SYNTHETIC_UNSAVED'}});await waitFor(()=>expect(dirty).toHaveBeenLastCalledWith(true));view.unmount();expect(dirty).toHaveBeenLastCalledWith(false);
});
it('uses an explicit Ollama mode and never sends generation by changing it',async()=>{
 render(<ModelConnections initialProvider="ollama"/>);fireEvent.change(await screen.findByLabelText('Run Ollama'),{target:{value:'cloud'}});await screen.findByLabelText('API key');expect(screen.queryByLabelText('Server address')).toBeNull();expect(sent.some(r=>r.method==='POST')).toBe(false);
});
it('offers a model-only acknowledged application when the saved choice differs',async()=>{
 const apply=vi.fn().mockResolvedValue(undefined);render(<ConversationModel npcId="npc" active={{id:'activation',config:{model:'old',model_selection:{...local,model:'old'}}} as any} disabled={false} onApply={apply}/>);fireEvent.click(await screen.findByRole('button',{name:'Pause and apply model'}));await waitFor(()=>expect(apply).toHaveBeenCalledWith(local));
});
it('loads actual execution provenance on demand and labels missing usage honestly',async()=>{
 render(<ModelExecutionDetails turnId="turn" attempt={1} state="completed"/>);expect(sent).toHaveLength(0);fireEvent.click(screen.getByText('Model details'));await screen.findByText(/actual-model/);expect(screen.getByText(/input unknown \/ output 8 tokens/)).toBeTruthy();
});

function addCloud(){data.connections.push({...data.connections[0],id:'cloud',provider:'openai',mode:'cloud',endpoint:'https://api.openai.com',credential:{required:true,present:true,source:'windows',storage_available:true}});}

it('blocks exhausted cloud selection before save and performs no implicit generation',async()=>{
 addCloud();access={state:'exhausted',can_select:false,source:'provider_error',detail:'No cloud usage available.'};
 render(<ModelSelectionEditor scope="campaign" id="camp" name="Phandelver" campaignName="Phandelver" onClose={()=>{}}/>);fireEvent.change(await screen.findByLabelText('Provider'),{target:{value:'openai'}});await screen.findByRole('option',{name:'gpt-4.1-mini'});fireEvent.change(screen.getByLabelText('Model'),{target:{value:'gpt-4.1-mini'}});await screen.findByText('No usage available');
 expect(screen.getByRole('button',{name:'Save campaign'}).hasAttribute('disabled')).toBe(true);expect(sent.some(r=>r.path.endsWith('/test-reply'))).toBe(false);expect(sent.some(r=>r.method==='PUT')).toBe(false);
});

it('requires acknowledged access testing when balance is unknown and invalidates proof on another model',async()=>{
 addCloud();access={state:'unknown',can_select:false,source:'unverified',detail:'Usage is not verified.'};
 render(<ModelSelectionEditor scope="campaign" id="camp" name="Phandelver" campaignName="Phandelver" onClose={()=>{}}/>);fireEvent.change(await screen.findByLabelText('Provider'),{target:{value:'openai'}});await screen.findByRole('option',{name:'gpt-4.1-mini'});fireEvent.change(screen.getByLabelText('Model'),{target:{value:'gpt-4.1-mini'}});await screen.findByText('Usage is not verified.');expect(screen.getByRole('button',{name:'Check access'}).hasAttribute('disabled')).toBe(true);
 expect(screen.getByRole('button',{name:'Save campaign'}).hasAttribute('disabled')).toBe(true);fireEvent.click(screen.getByLabelText('Allow one small access test that may incur API charges'));access={state:'available',can_select:true,source:'generation_test',detail:'Access test passed.',valid_for_seconds:300};fireEvent.click(screen.getByRole('button',{name:'Check access'}));await screen.findByText('Access test passed.');await waitFor(()=>expect(screen.getByRole('button',{name:'Save campaign'}).hasAttribute('disabled')).toBe(false));expect(sent.filter(r=>r.path.endsWith('/test-reply'))).toHaveLength(1);
 access={state:'unknown',can_select:false,source:'unverified',detail:'Other model is unverified.'};fireEvent.change(screen.getByLabelText('Exact model ID'),{target:{value:'another-model'}});expect(screen.getByRole('button',{name:'Save campaign'}).hasAttribute('disabled')).toBe(true);await screen.findByText('Other model is unverified.');expect(sent.filter(r=>r.path.endsWith('/test-reply'))).toHaveLength(1);
});

it('checks usage when returning an NPC to an inherited cloud campaign model',async()=>{
 addCloud();campaign.effective={...local,connection_id:'cloud',provider:'openai',mode:'cloud',model:'gpt-4.1-mini'};npc={...npc,version:1,connection_id:'local',model:local.model};access={state:'exhausted',can_select:false,source:'balance',detail:'Credits exhausted.'};
 render(<ModelSelectionEditor scope="npc" id="npc" campaignId="camp" name="Gundren" campaignName="Phandelver" onClose={()=>{}}/>);fireEvent.click(await screen.findByLabelText('Use campaign model'));await screen.findByText('Credits exhausted.');expect(screen.getByRole('button',{name:'Save NPC'}).hasAttribute('disabled')).toBe(true);expect(sent.some(r=>r.method==='PUT')).toBe(false);
});
