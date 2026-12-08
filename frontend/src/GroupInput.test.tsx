import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {GroupInput} from './components/GroupInput';
import {request} from './api';
import type {Activation,Turn,RecordingAnalysis,GroupContribution} from './conversations';
import type {TableSelection} from './table';

vi.mock('./api',async()=>{const original=await vi.importActual<typeof import('./api')>('./api');return {...original,request:vi.fn()};});
const active={id:'activation-original',conversation_id:'scene',character_id:'npc',client_id:'client'} as Activation;
const selection:TableSelection={table_session_id:'table',casting_id:'casting',expected_casting_version:3,role:'player_character'};
const response={id:'turn',activation_id:active.id,conversation_id:'scene',character_id:'npc',state:'queued',user_text:'Both questions.',assistant_text:'',attribution:null} as Turn;
const roster={players:[{id:'p',label:'Private human'}],player_characters:[{id:'pc',name:'Private character'}],castings:[{id:'casting',session_id:'table',player_id:'p',player_character_id:'pc',version:3}],sessions:[]};
const sent=()=>vi.mocked(request).mock.calls.filter(c=>c[2]==='POST');
function show(extra:Partial<React.ComponentProps<typeof GroupInput>>={}){
 const onSubmitted=vi.fn();const view=render(<GroupInput campaignId="campaign" npcId="npc" conversationId="scene" sessionId="table" activation={active} clientId="client" manual={selection} disabled={false} onSubmitted={onSubmitted} {...extra}/>);
 const details=screen.getByLabelText(extra.turn?'Correct ordered contributions':'Collect ordered contributions');
 if(!details.hasAttribute('open'))fireEvent.click(details.querySelector('summary')!);
 return {view,onSubmitted};
}
beforeEach(()=>{vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});sessionStorage.clear();vi.mocked(request).mockReset();vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?response:roster);});
afterEach(cleanup);

it('retains the whole-recovery body after lost ACK and confirms a held review without accepting input',async()=>{
 const words=['Repeat',' clearly.'].map((text,word_id)=>({word_id,text,start_sample:word_id*8000,end_sample:(word_id+1)*8000,timing:'word'}));
 const analysis={id:'repair-analysis',revision:1,transcript:{text:'Repeat clearly.',words,sample_rate:16000,sample_count:16000},draft:{utterances:[]},diarization:{}} as RecordingAnalysis;
 const initial:GroupContribution[]=[{id:'repair-span',text:'Repeat clearly.',attribution:null,role:'gm_narration',source:{recording_id:'repair-recording',analysis_id:analysis.id,word_ids:[0,1],review_confirmed:true}}];
 const wholeRecovery={original_recording_id:'failed-original',expected_etag:'original-hash',reservation_id:'previous-draft',reason:'Repeat unclear source.',original:{state:'cancelled',original_text:'',review_text:'',error:'ASR failed',has_word_analysis:false}};
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>{if(method==='POST')throw Error('Recovery ACK lost');return roster;});
 const first=show({initialMembers:initial,sourceAnalysis:analysis,wholeRecovery});
 expect(screen.queryByRole('button',{name:'Add contribution'})).toBeNull();
 fireEvent.click(screen.getByLabelText('I checked the full repetition. Resolve the original source and save this review; hold it until its source order is ready.'));fireEvent.click(screen.getByRole('button',{name:'Save complete recovery'}));await screen.findByText('Error: Recovery ACK lost');
 const original=sent()[0];expect(original[0]).toBe('/api/activations/activation-original/capture-replacements');expect(original[3]).toMatchObject({original_recording_id:'failed-original',expected_etag:'original-hash',supersedes_reservation_id:'previous-draft',confirm:true});first.view.unmount();
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?{held:true,reservation_id:'saved-review',held_reason:'Earlier source unresolved'}:roster);
 const onHeld=vi.fn();const restored=show({activation:{...active,id:'resumed'},onHeld});fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed group'}));await waitFor(()=>expect(onHeld).toHaveBeenCalledWith('saved-review'));expect(restored.onSubmitted).not.toHaveBeenCalled();expect(sent()[1][0]).toBe(original[0]);expect(sent()[1][3]).toEqual(original[3]);
});

it('keeps a linked repetition command and original target unchanged across reload',async()=>{
 const words=['Repeat',' clearly.'].map((text,word_id)=>({word_id,text,start_sample:word_id*8000,end_sample:(word_id+1)*8000,timing:'word'}));
 const analysis={id:'repeat-analysis',revision:1,transcript:{text:'Repeat clearly.',words,sample_rate:16000,sample_count:16000},draft:{utterances:[]},diarization:{}} as RecordingAnalysis;
 const source={recording_id:'original-recording',analysis_id:'original-analysis',word_ids:[0,1],review_confirmed:true};
 const original={...response,id:'original-turn',client_id:'client',attempt:2,input_group:{id:'original-group',revision:3,members:[{id:'m',member_key:'m',position:0,user_text:'Unclear speech.',original_text:'Unclear speech.',attribution:null,public:{role:'gm_narration'},delivery:{},source:{contributions:[{id:'original-contribution',text:'Unclear speech.',attribution:null,source}]}}]}} as Turn;
 const initial:GroupContribution[]=[{id:'repeat-contribution',text:'Repeat clearly.',attribution:null,role:'gm_narration',source:{...source,recording_id:'repeat-recording',analysis_id:analysis.id}}];
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>{if(method==='POST')throw Error('Link acknowledgement lost');return roster;});
 const first=show({initialMembers:initial,sourceAnalysis:analysis,replacementCandidates:[original]});fireEvent.click(screen.getByLabelText('Link this recording as a replacement for unclear speech'));fireEvent.change(screen.getByLabelText('Original speech to replace'),{target:{value:original.id}});fireEvent.click(screen.getByLabelText('Replace original words 1–2: Unclear speech.'));fireEvent.change(screen.getByLabelText('Group correction reason'),{target:{value:'Repeat overlap separately.'}});fireEvent.click(screen.getByLabelText('I will resolve the retained reply and affected dialogue as GM.'));fireEvent.click(screen.getByRole('button',{name:'Replace unclear speech with this recording'}));await screen.findByText('Error: Link acknowledgement lost');
 const command=sent()[0];expect(command[0]).toBe('/api/activations/activation-original/overlap-replacements');expect(command[3]).toMatchObject({original_turn_id:original.id,expected_attempt:2,expected_group_revision:3,superseded_contribution_ids:['original-contribution']});first.view.unmount();
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?{turn:response}:roster);
 const recovered=show({activation:{...active,id:'activation-resumed'}});fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed group'}));await waitFor(()=>expect(recovered.onSubmitted).toHaveBeenCalled());expect(sent()[1][0]).toBe(command[0]);expect(sent()[1][3]).toEqual(command[3]);
});

it('sends ordered contributions with independently selected speakers and roles',async()=>{
 const {onSubmitted}=show();await screen.findByRole('option',{name:'Private human → Private character'});
 fireEvent.change(screen.getByLabelText('Text for contribution 1'),{target:{value:'What do you pay?'}});
 fireEvent.change(screen.getByLabelText('Speaker for contribution 1'),{target:{value:'casting'}});
 fireEvent.click(screen.getByRole('button',{name:'Add contribution'}));
 fireEvent.change(screen.getByLabelText('Text for contribution 2'),{target:{value:'Private OOC remark.'}});
 fireEvent.change(screen.getByLabelText('Role for contribution 2'),{target:{value:'out_of_character'}});
 fireEvent.click(screen.getByRole('button',{name:'Send contributions together'}));await waitFor(()=>expect(onSubmitted).toHaveBeenCalledWith(response));
 const body=sent()[0][3] as {members:{text:string;attribution:TableSelection;role:string}[]};
 expect(body.members.map(m=>m.text)).toEqual(['What do you pay?','Private OOC remark.']);
 expect(body.members[0].attribution).toEqual(selection);expect(body.members[1].role).toBe('out_of_character');
 expect(JSON.stringify(body)).not.toContain('Private human');
});

it('restores a lost acknowledgement and retries the exact body against its original activation',async()=>{
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>{if(method==='POST')throw Error('Lost acknowledgement');return roster;});
 const first=show();fireEvent.change(screen.getByLabelText('Text for contribution 1'),{target:{value:'My name is Mira.'}});
 fireEvent.click(screen.getByRole('button',{name:'Send contributions together'}));await screen.findByText('Error: Lost acknowledgement');
 const original=sent()[0];first.view.unmount();
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?response:roster);
 const second=show({activation:{...active,id:'activation-resumed'}});
 expect(screen.getByLabelText('Text for contribution 1').closest('fieldset')!.disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed group'}));await waitFor(()=>expect(second.onSubmitted).toHaveBeenCalled());
 const retry=sent()[1];expect(retry[0]).toBe(original[0]);expect(retry[3]).toEqual(original[3]);
});

it('requires explicit group correction confirmation and keeps all source contribution identities',async()=>{
 const contribution={id:'source-id',text:'My name is Mira.',attribution:selection,role:null};
 const turn={...response,attempt:2,input_group:{id:'g',revision:4,members:[{id:'m',member_key:'key',position:0,user_text:contribution.text,original_text:contribution.text,attribution:null,public:{role:'player_character'},delivery:{},source:{contributions:[contribution]}}]}} as Turn;
 const {onSubmitted}=show({turn});fireEvent.change(screen.getByLabelText('Text for contribution 1'),{target:{value:'My name is Corvo.'}});
 fireEvent.change(screen.getByLabelText('Group correction reason'),{target:{value:'Correct name recognition.'}});
 expect((screen.getByRole('button',{name:'Apply group correction'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('checkbox',{name:'I will resolve the retained reply and affected dialogue as GM.'}));
 vi.mocked(request).mockImplementation(async(_path,_signal,method)=>method==='POST'?{turn:response}:roster);
 fireEvent.click(screen.getByRole('button',{name:'Apply group correction'}));await waitFor(()=>expect(onSubmitted).toHaveBeenCalled());
 expect(sent()[0][0]).toBe('/api/activations/activation-original/input-groups/turn/correct');
 expect(sent()[0][3]).toMatchObject({expected_attempt:2,expected_group_revision:4,confirm_retcon:true,members:[{id:'source-id',text:'My name is Corvo.'}]});
 expect(screen.queryByRole('button',{name:'Remove contribution 1'})).toBeNull();
});

it('retains accepted boundary edits and retries their original operation after a lost acknowledgement',async()=>{
 const words=['What',' do',' you',' pay?'].map((text,word_id)=>({word_id,text,start_sample:word_id*8000,end_sample:(word_id+1)*8000,timing:'word'}));
 const analysis={id:'analysis',revision:1,transcript:{text:'What do you pay?',words,sample_rate:16000,sample_count:32000},diarization:{},draft:{utterances:[]}} as RecordingAnalysis;
 const contribution={id:'original-span',text:'What do you pay?',attribution:selection,role:null,source:{recording_id:'recording',analysis_id:analysis.id,word_ids:[0,1,2,3],review_confirmed:true}};
 const turn={...response,attempt:1,input_group:{id:'g',revision:1,members:[{id:'m',member_key:'key',position:0,user_text:contribution.text,original_text:contribution.text,attribution:null,public:{role:'player_character'},delivery:{},source:{contributions:[contribution]}}]}} as Turn;
 vi.mocked(request).mockImplementation(async(path,_signal,method)=>{if(method==='POST')throw Error('Boundary ACK lost');if(path.includes('source-analyses'))return [{recording_id:'recording',analysis,frames:{excluded_word_ids:[]}}];return roster;});
 const first=show({turn});fireEvent.click(await screen.findByRole('button',{name:'Enable accepted boundary editing'}));fireEvent.change(screen.getByLabelText('Split before word in contribution 1'),{target:{value:'2'}});fireEvent.click(screen.getByRole('button',{name:'Split contribution 1'}));
 for(let i=1;i<=2;i++)fireEvent.click(screen.getByLabelText(`I checked the transcript, boundaries, speaker and role for contribution ${i}`));
 fireEvent.change(screen.getByLabelText('Group correction reason'),{target:{value:'Restore voice boundary.'}});fireEvent.click(screen.getByLabelText('I will resolve the retained reply and affected dialogue as GM.'));fireEvent.click(screen.getByRole('button',{name:'Apply boundary revision'}));await screen.findByText('Error: Boundary ACK lost');
 const original=sent()[0];expect(original[0]).toContain('/activation-original/input-groups/turn/revise-boundaries');expect((original[3] as {members:GroupContribution[]}).members.flatMap(m=>m.source!.word_ids)).toEqual([0,1,2,3]);first.view.unmount();
 vi.mocked(request).mockImplementation(async(path,_signal,method)=>method==='POST'?{turn:response}:path.includes('source-analyses')?[{recording_id:'recording',analysis,frames:{excluded_word_ids:[]}}]:roster);
 const restored=show({turn,activation:{...active,id:'activation-resumed'}});fireEvent.click(screen.getByRole('button',{name:'Retry unconfirmed group'}));await waitFor(()=>expect(restored.onSubmitted).toHaveBeenCalled());expect(sent()[1][0]).toBe(original[0]);expect(sent()[1][3]).toEqual(original[3]);
});

it('splits and merges source words without dropping IDs and requires fresh review after any edit',async()=>{
 const words=['What',' do',' you',' pay?'].map((text,word_id)=>({word_id,text,start_sample:word_id*8000,end_sample:(word_id+1)*8000,timing:'word'}));
 const analysis={id:'analysis',revision:1,transcript:{text:'What do you pay?',words,sample_rate:16000,sample_count:32000},diarization:{},draft:{utterances:[]}} as RecordingAnalysis;
 const initial:GroupContribution[]=[{id:'source',text:'What do you pay?',attribution:null,role:'gm_narration',source:{recording_id:'recording',analysis_id:'analysis',word_ids:[0,1,2,3],review_confirmed:false}}];
 const {onSubmitted}=show({initialMembers:initial,sourceAnalysis:analysis,storageKey:'source-draft'});
 expect((screen.getByRole('button',{name:'Send contributions together'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(screen.getByLabelText('Split before word in contribution 1'),{target:{value:'2'}});fireEvent.click(screen.getByRole('button',{name:'Split contribution 1'}));
 expect((screen.getByLabelText('Text for contribution 1') as HTMLTextAreaElement).value).toBe('What do');expect((screen.getByLabelText('Text for contribution 2') as HTMLTextAreaElement).value).toBe('you pay?');
 fireEvent.click(screen.getByRole('button',{name:'Merge contribution 1 with next'}));
 expect(screen.queryByLabelText('Text for contribution 2')).toBeNull();
 fireEvent.click(screen.getByRole('checkbox',{name:'I checked the transcript, boundaries, speaker and role for contribution 1'}));
 fireEvent.change(screen.getByLabelText('Text for contribution 1'),{target:{value:'What do you pay us?'}});
 expect((screen.getByRole('button',{name:'Send contributions together'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('checkbox',{name:'I checked the transcript, boundaries, speaker and role for contribution 1'}));fireEvent.click(screen.getByRole('button',{name:'Send contributions together'}));await waitFor(()=>expect(onSubmitted).toHaveBeenCalled());
 expect(sent()[0][3]).toMatchObject({members:[{text:'What do you pay us?',source:{word_ids:[0,1,2,3],review_confirmed:true}}]});
});
