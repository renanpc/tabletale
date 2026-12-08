import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {MultiSpeakerTranscript,detectedContributions,GroupSpeakerSummary} from './components/MultiSpeakerTranscript';
import type {Recording,Turn,GroupContribution} from './conversations';
import type {CampaignPlayers} from './campaignPlayers';

const players={campaign_id:'campaign',context_id:'context',voice_check_ready:false,players:[{id:'one',name:'Alex',character_name:'Mira',casting_id:'cast1',casting_version:1,role:'player_character',archived:false},{id:'two',name:'Bea',character_name:'Thorin',casting_id:'cast2',casting_version:1,role:'player_character',archived:false}]} as CampaignPlayers;
const source={id:'recording',state:'review',conversation_id:'conversation',speaker:{capture:{table_session_id:'context'}},analysis:{id:'analysis',transcript:{text:'What is the pay? Where are we going?',words:[]},diarization:{},draft:{automatic_acceptance:false,utterances:[{id:'line1',text:'What is the pay?',word_ids:[0,1,2,3],start_sample:0,end_sample:32000,state:'clean',decision:{state:'matched',suggested_selection:{table_session_id:'context',casting_id:'cast1',expected_casting_version:1,role:'player_character'}}},{id:'line2',text:'Where are we going?',word_ids:[4,5,6,7],start_sample:32000,end_sample:64000,state:'clean',decision:{state:'unknown',reason:'Confirm this voice.'}}]}}} as unknown as Recording;
beforeEach(()=>{sessionStorage.clear();vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});});afterEach(()=>{cleanup();vi.restoreAllMocks();});
function show(recording=source){const send=vi.fn(async(_members:GroupContribution[])=>true);render(<MultiSpeakerTranscript recording={recording} players={players} activationId="activation" clientId="client" npcName="Gundren" disabled={false} onSend={send} onPlay={vi.fn()}/>);return send;}
const card=(i:number)=>screen.getByRole('article',{name:`Speaker turn ${i}`});
function edit(i:number){fireEvent.click(within(card(i)).getByRole('button',{name:'Edit'}));}
function done(i:number){fireEvent.click(within(card(i)).getByRole('button',{name:'Done'}));}
const choose=(i:number,value:string)=>fireEvent.change(screen.getByLabelText(`Speaker for turn ${i}`),{target:{value}});

it('shows complete turns together, prefills recognized names and uses one send for the recording',async()=>{
 const send=show();expect(screen.getAllByRole('article')).toHaveLength(2);expect(within(card(1)).getByText('Alex · Mira')).toBeTruthy();expect(screen.queryByLabelText('Speaker for turn 1')).toBeNull();expect(screen.queryByRole('button',{name:'Next phrase'})).toBeNull();expect(screen.queryByRole('checkbox')).toBeNull();expect(screen.getByRole('button',{name:'Send to Gundren'}).hasAttribute('disabled')).toBe(true);
 choose(2,'two');edit(2);fireEvent.change(screen.getByLabelText('Words in turn 2'),{target:{value:'Where does this road lead?'}});expect(screen.getByRole('button',{name:'Send to Gundren'}).hasAttribute('disabled')).toBe(true);done(2);fireEvent.click(screen.getByRole('button',{name:'Send to Gundren'}));
 await waitFor(()=>expect(send).toHaveBeenCalledOnce());expect(send.mock.calls[0][0][1].text).toBe('Where does this road lead?');expect(send.mock.calls[0][0].map(m=>m.source!.word_ids)).toEqual([[0,1,2,3],[4,5,6,7]]);
});
it('keeps unknown participants distinct and sends their original source mappings',async()=>{
 const send=show();edit(1);choose(1,'unknown');done(1);choose(2,'unknown');fireEvent.click(screen.getByRole('button',{name:'Send to Gundren'}));await waitFor(()=>expect(send).toHaveBeenCalledOnce());expect(send.mock.calls[0][0].map(m=>m.attribution?.unidentified_span_id)).toEqual(['line1','line2']);
});
it('builds automatic contributions from original evidence rather than merged review cards',()=>{
 const value=structuredClone(source);value.analysis!.draft.review_turns=[{...value.analysis!.draft.utterances[0],word_ids:[0,1,2,3,4,5,6,7]}];
 const members=detectedContributions(value,true);expect(members).toHaveLength(2);expect(members.every(m=>m.source?.automatic&&!m.source.review_confirmed)).toBe(true);
});
it('shows all accepted people instead of falling back to a GM label',()=>{
 const turn={input_group:{members:[{attribution:{private:{player_label:'Alex',character_name:'Mira'}}},{attribution:{private:{player_label:'Bea',character_name:'Thorin'}}}]}} as Turn;
 render(<GroupSpeakerSummary turn={turn} onShow={vi.fn()}/>);expect(screen.getByText('Alex → Mira · Bea → Thorin')).toBeTruthy();
});
function timedSource(){const value=structuredClone(source),terms=['What',' is',' the',' pay?',' Where',' are',' we',' going?'];value.analysis!.transcript.words=terms.map((text,i)=>({text,word_id:i,start_sample:i*8000,end_sample:(i+1)*8000,timing:'word',transcript_segment:i<4?0:1}));return value;}
it('keeps split controls behind Edit and preserves every word on split',async()=>{
 const send=show(timedSource());expect(screen.queryByText('Another speaker in this turn?')).toBeNull();edit(1);fireEvent.click(screen.getByRole('button',{name:'Another speaker in this turn?'}));fireEvent.click(screen.getByRole('button',{name:'New speaker starts at the'}));
 expect(screen.getAllByRole('article')).toHaveLength(3);choose(1,'one');choose(2,'unknown');choose(3,'two');fireEvent.click(screen.getByRole('button',{name:'Send to Gundren'}));await waitFor(()=>expect(send).toHaveBeenCalledOnce());const sent=send.mock.calls[0][0];expect(sent.map(m=>m.source!.word_ids)).toEqual([[0,1],[2,3],[4,5,6,7]]);expect(sent[1].attribution?.unidentified_source?.word_ids).toEqual([2,3]);
});
it('undo restores edited wording and keeping for later retains the entire draft',()=>{
 show(timedSource());edit(1);fireEvent.change(screen.getByLabelText('Words in turn 1'),{target:{value:'A carefully edited question?'}});fireEvent.click(screen.getByRole('button',{name:'Another speaker in this turn?'}));fireEvent.click(screen.getByRole('button',{name:'New speaker starts at the'}));fireEvent.click(screen.getByRole('button',{name:'Undo split or join'}));expect(screen.getByText('A carefully edited question?')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Keep for later'}));expect(screen.getByText('Your recording is saved. Nothing has been sent.')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Continue review'}));expect(screen.getByText('A carefully edited question?')).toBeTruthy();expect(JSON.parse(sessionStorage.getItem('rpg:multi-speaker-draft:recording:analysis')!).members).toHaveLength(2);
});
it('does not split one complete source turn merely because it has several sentences',()=>{
 const value=timedSource(),first=value.analysis!.draft.utterances[0];value.analysis!.draft.utterances=[{...first,text:value.analysis!.transcript.text,word_ids:[0,1,2,3,4,5,6,7],end_sample:64000}];show(value);expect(screen.getAllByRole('article')).toHaveLength(1);expect(screen.getByText('What is the pay? Where are we going?')).toBeTruthy();expect(value.analysis!.draft.utterances).toHaveLength(1);
});
it('joining retains edited text and asks for one explicit speaker',()=>{
 show(timedSource());edit(2);fireEvent.change(screen.getByLabelText('Words in turn 2'),{target:{value:'An edited second question?'}});fireEvent.click(screen.getByRole('button',{name:'Join with previous'}));expect(screen.getAllByRole('article')).toHaveLength(1);expect(screen.getByText('What is the pay? An edited second question?')).toBeTruthy();expect((screen.getByLabelText('Speaker for turn 1') as HTMLSelectElement).value).toBe('');
});
it('reloads a frozen request without regrouping or allowing edits',async()=>{
 const value=timedSource(),pending=detectedContributions(value);sessionStorage.setItem('rpg:multi-speaker-submit:recording:analysis',JSON.stringify({activation_id:'activation',body:{members:pending}}));const send=show(value);expect(screen.getByLabelText('Speaker for turn 2').hasAttribute('disabled')).toBe(true);expect(within(card(1)).getByRole('button',{name:'Edit'}).hasAttribute('disabled')).toBe(true);fireEvent.click(screen.getByRole('button',{name:'Retry sending'}));await waitFor(()=>expect(send).toHaveBeenCalledWith(pending));
});
it('uses grouped backend review turns without altering the automatic evidence',async()=>{
 const value=timedSource();value.analysis!.draft.review_turns=[{...value.analysis!.draft.utterances[0],id:'whole',text:value.analysis!.transcript.text,word_ids:[0,1,2,3,4,5,6,7],decision:{state:'uncertain'}}];const send=show(value);expect(screen.getAllByRole('article')).toHaveLength(1);choose(1,'one');fireEvent.click(screen.getByRole('button',{name:'Send to Gundren'}));await waitFor(()=>expect(send).toHaveBeenCalledOnce());expect(send.mock.calls[0][0][0].source?.word_ids).toEqual([0,1,2,3,4,5,6,7]);expect(value.analysis!.draft.utterances).toHaveLength(2);
});
