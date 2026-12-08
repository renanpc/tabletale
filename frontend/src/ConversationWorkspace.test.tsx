import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {createRef} from 'react';
import {AutomaticMicrophone} from './audioCapture';
import type {ConversationHandle} from './components/ConversationWorkspace';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {ConversationWorkspace} from './components/ConversationWorkspace';
import {acceptsAudio,type Activation,type AudioEnvelope,type Turn,type Recording} from './conversations';
import type {CharacterRecord} from './library';
import {pendingRecordings} from './recordingOutbox';

// Component protocol tests use memory storage; the browser suite exercises real
// IndexedDB transactions, quota/backpressure, reload and acknowledgement loss.
const outbox=vi.hoisted(()=>new Map<string,unknown>());
vi.mock('./recordingOutbox',()=>({OUTBOX_LIMIT:4,pendingRecordings:vi.fn(async()=>[...outbox.values()]),savePendingRecording:vi.fn(async(item:{id:string})=>{outbox.set(item.id,item);}),removePendingRecording:vi.fn(async(_client:string,id:string)=>{outbox.delete(id);})}));

let active:Activation|null,turns:Turn[],delay:boolean,finishActivation:()=>void,failOnce:boolean;
let recordings:Recording[],prepState:string,replyChunks:AudioEnvelope[];
let scenes:typeof conv[];
let deleteFailure:boolean;let recordingAckLost=false;
let namedEvidence:boolean;
const character={id:'gundren',name:'Gundren',archived:false} as CharacterRecord;
const conv={id:'scene',character_id:'gundren',title:'Tavern',archived:false,version:1,draft:''};
const activation=():Activation=>({id:'active',client_id:'client',character_id:'gundren',conversation_id:'scene',generation:1,state:'ready',error:null,preparation:{state:'ready',detail:'Prepared'},config:{profile_revision_id:'profile',profile_revision:1,voice_revision_id:null,model:'local'}});
const response=(value:unknown)=>({ok:true,json:async()=>structuredClone(value)});
const writes=()=>vi.mocked(fetch).mock.calls.filter(([,o])=>o?.method&&o.method!=='GET');
let microphone:ReturnType<typeof vi.fn>,trackStop:ReturnType<typeof vi.fn>,captures:FakeRecorder[];
class FakeRecorder {
 state='inactive';mimeType='audio/webm';onstop:(()=>void)|null=null;ondataavailable:((e:{data:Blob})=>void)|null=null;
 constructor(){captures.push(this);}
 start(){this.state='recording';}
 stop(){this.state='inactive';this.ondataavailable?.({data:new Blob(['audio'])});this.onstop?.();}
}
beforeEach(()=>{
 outbox.clear();
 active=null;turns=[];recordings=[];prepState='ready';replyChunks=[];delay=false;failOnce=false;captures=[];sessionStorage.clear();localStorage.clear();
 scenes=[conv];recordingAckLost=false;deleteFailure=false;namedEvidence=false;
 vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue();vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});vi.spyOn(HTMLMediaElement.prototype,'load').mockImplementation(()=>{});
 trackStop=vi.fn();microphone=vi.fn(async()=>({getTracks:()=>[{stop:trackStop}]}));
 Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{getUserMedia:microphone}});vi.stubGlobal('MediaRecorder',FakeRecorder);
 vi.stubGlobal('fetch',vi.fn(async(path:string,options?:RequestInit)=>{
  const method=options?.method??'GET',body=options?.body&&typeof options.body==='string'?JSON.parse(options.body):{};
  if(path==='/api/characters/gundren/conversations'){
   if(method==='POST'){const created={...conv,title:body.title};scenes.push(created);return response(created);}
   return response(scenes);
  }
  if(path.startsWith('/api/conversations/')&&method==='DELETE'){
   if(deleteFailure)return {ok:false,status:409,json:async()=>({detail:'This conversation is still processing. Wait for its local workers to finish, then delete it again.'})};
   const id=path.split('/').at(-1);scenes=scenes.filter(c=>c.id!==id);turns=turns.filter(t=>t.conversation_id!==id);return response({deleted:true,deleted_files:2,cleanup_pending:0});
  }
  if(path.endsWith('/identity-impact'))return response({name_claims:namedEvidence?[{event_id:'claim',name:'Corvo',npc_name:'Gundren'}]:[],requires_policy:namedEvidence,expected_etag:'a'.repeat(64)});
  if(path.startsWith('/api/conversations/')&&path.endsWith('/turns'))return response(turns.filter(t=>t.conversation_id===path.split('/')[3]));
  if(path.startsWith('/api/coordinator/state'))return response({activation:active,generation:1,selection_sequence:0,conversation:conv,turns,recordings,events:[],cursor:0,worker:{phase:'idle',queued:0,queue_limit:4,preparations:active?{[active.id]:{state:prepState,detail:prepState==='ready'?'Prepared':'Preparing engines…'}}:{},transcription:{state:'unavailable',detail:'not loaded'}}});
  if(path==='/api/coordinator/activate'){
   if(delay)await new Promise<void>(resolve=>{finishActivation=resolve;});
   active={...activation(),client_id:body.client_id,preparation:{state:prepState,detail:'Preparing engines…'}};return response(active);
  }
  if(path.endsWith('/deactivate')){active=null;return response({state:'suspended'});}
  if(path.endsWith('/draft'))return response({saved:true});
  if(path.includes('/recordings?')){recordings=[{id:'recording',activation_id:'active',conversation_id:'scene',state:'review',original_text:'First sentence. Second sentence.',review_text:'First sentence. Second sentence.',error:null,turn_id:null}];return response(recordings[0]);}
  if(path.endsWith('/recordings/recording/submit')){turns=[{id:'turn',activation_id:'active',character_id:'gundren',conversation_id:'scene',user_text:body.text,original_transcript:recordings[0].original_text,recording_id:'recording',command_id:body.command_id,client_id:body.client_id,input_kind:'reviewed_audio',assistant_text:'Aye.',state:'completed',audio:replyChunks[0]??null,audio_chunks:replyChunks,error:null,played_seconds:0,playback_complete:false}];recordings=[];if(recordingAckLost){recordingAckLost=false;throw new Error('Recording ACK lost');}return response(turns[0]);}
  if(path.endsWith('/turns')&&method==='POST'){
   if(!turns.length)turns=[{id:'turn',activation_id:'active',character_id:'gundren',conversation_id:'scene',user_text:body.text,assistant_text:'Aye, welcome.',state:'completed',audio:replyChunks[0]??null,audio_chunks:replyChunks,error:null,played_seconds:0,playback_complete:false}];
   if(failOnce){failOnce=false;throw new Error('Response lost');}
   return response(turns[0]);
  }
  return response({});
 }));
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});
async function ready(){const view=render(<ConversationWorkspace character={character} readOnly={false}/>);await screen.findByRole('button',{name:'Resume conversation'});await waitFor(()=>expect((screen.getByRole('combobox',{name:'Saved conversation'}) as HTMLSelectElement).value).toBe('scene'));return view;}
async function activateUI(){fireEvent.click(screen.getByRole('button',{name:'Resume conversation'}));await screen.findByText('Activation acknowledged. Waiting for your scene or dialogue.');}

describe('safe conversation activation',()=>{
 it('starts a saved conversation and its microphone from one Play request; pause/resume reuses it',async()=>{
  const start=vi.spyOn(AutomaticMicrophone.prototype,'start').mockResolvedValue(),stop=vi.spyOn(AutomaticMicrophone.prototype,'stop');
  const ref=createRef<ConversationHandle>(),onStatus=vi.fn();
  const view=render(<ConversationWorkspace ref={ref} character={character} readOnly={false} simple playRequest={1} onStatus={onStatus}/>);
  await waitFor(()=>expect(start).toHaveBeenCalledOnce());expect(writes().filter(([path])=>path==='/api/coordinator/activate')).toHaveLength(1);
  act(()=>ref.current?.pause());await waitFor(()=>expect(onStatus.mock.lastCall?.[0].paused).toBe(true));expect(stop).toHaveBeenCalled();
  view.rerender(<ConversationWorkspace ref={ref} character={character} readOnly={false} simple playRequest={2} onStatus={onStatus}/>);
  await waitFor(()=>expect(start).toHaveBeenCalledTimes(2));expect(writes().filter(([path])=>path==='/api/coordinator/activate')).toHaveLength(1);
  expect(writes().filter(([path,o])=>path==='/api/characters/gundren/conversations'&&o?.method==='POST')).toHaveLength(0);
 });
 it('a late activation acknowledgement cannot reopen a microphone after Pause',async()=>{
  delay=true;const start=vi.spyOn(AutomaticMicrophone.prototype,'start').mockResolvedValue(),ref=createRef<ConversationHandle>(),onStatus=vi.fn();
  render(<ConversationWorkspace ref={ref} character={character} readOnly={false} simple playRequest={1} onStatus={onStatus}/>);
  await waitFor(()=>expect(writes().some(([path])=>path==='/api/coordinator/activate')).toBe(true));
  act(()=>ref.current?.pause());await act(async()=>finishActivation());await screen.findByText('Activation acknowledged. Waiting for your scene or dialogue.');
  expect(start).not.toHaveBeenCalled();expect(onStatus.mock.lastCall?.[0].paused).toBe(true);
 });
 it('failed preparation surfaces a paused recovery state and retries only on another Play',async()=>{
  prepState='failed';const start=vi.spyOn(AutomaticMicrophone.prototype,'start').mockResolvedValue(),onStatus=vi.fn();
  const view=render(<ConversationWorkspace character={character} readOnly={false} simple playRequest={1} onStatus={onStatus}/>);
  await screen.findByRole('alert');await waitFor(()=>expect(onStatus.mock.lastCall?.[0].paused).toBe(true));expect(start).not.toHaveBeenCalled();expect(writes().filter(([path])=>path==='/api/coordinator/activate')).toHaveLength(1);
  prepState='ready';view.rerender(<ConversationWorkspace character={character} readOnly={false} simple playRequest={2} onStatus={onStatus}/>);
  await waitFor(()=>expect(start).toHaveBeenCalledOnce());expect(writes().filter(([path])=>path==='/api/coordinator/activate')).toHaveLength(2);
 });
 it('microphone permission failure leaves a retryable Play control instead of retrying automatically',async()=>{
  const start=vi.spyOn(AutomaticMicrophone.prototype,'start').mockRejectedValueOnce(new Error('Permission denied')).mockResolvedValue(undefined),onStatus=vi.fn();
  const view=render(<ConversationWorkspace character={character} readOnly={false} simple playRequest={1} onStatus={onStatus}/>);
  await screen.findByRole('alert');await waitFor(()=>expect(onStatus.mock.lastCall?.[0].paused).toBe(true));expect(start).toHaveBeenCalledOnce();
  view.rerender(<ConversationWorkspace character={character} readOnly={false} simple playRequest={2} onStatus={onStatus}/>);
  await waitFor(()=>expect(start).toHaveBeenCalledTimes(2));
 });
 it('opens History without interrupting listening and keeps technical controls collapsed',async()=>{
  const start=vi.spyOn(AutomaticMicrophone.prototype,'start').mockResolvedValue(),stop=vi.spyOn(AutomaticMicrophone.prototype,'stop').mockImplementation(()=>{}),onStatus=vi.fn();
  render(<ConversationWorkspace character={character} readOnly={false} simple playRequest={1} onStatus={onStatus}/>);
  await waitFor(()=>expect(start).toHaveBeenCalledOnce());fireEvent.click(screen.getByRole('button',{name:'History'}));
  expect(onStatus.mock.lastCall?.[0].paused).toBe(false);expect(start).toHaveBeenCalledOnce();expect(stop).not.toHaveBeenCalled();
  expect(screen.getByRole('button',{name:'Reapply saved configuration'}).closest('details.history-more')?.hasAttribute('open')).toBe(false);
  expect(screen.getByText('More history options')).toBeTruthy();
 });
 it('pauses honestly after a coordinator disconnect and retries on Resume',async()=>{
  const start=vi.spyOn(AutomaticMicrophone.prototype,'start').mockResolvedValue();const onStatus=vi.fn();const original=fetch;let disconnect=false;
  vi.stubGlobal('fetch',vi.fn(async(path:RequestInfo|URL,options?:RequestInit)=>{if(String(path).startsWith('/api/coordinator/state')&&disconnect){disconnect=false;throw Error('Network disconnected');}return original(path,options);}));
  const view=render(<ConversationWorkspace character={character} readOnly={false} simple playRequest={1} onStatus={onStatus}/>);await waitFor(()=>expect(start).toHaveBeenCalledOnce());disconnect=true;await screen.findByRole('alert',{}, {timeout:2500});expect(onStatus.mock.lastCall?.[0].paused).toBe(true);view.rerender(<ConversationWorkspace character={character} readOnly={false} simple playRequest={2} onStatus={onStatus}/>);await waitFor(()=>expect(start).toHaveBeenCalledTimes(2),{timeout:2500});
 });
 it('recovers a lost recording acceptance ACK from the authoritative source/command snapshot and plays its reply once',async()=>{
  vi.spyOn(AutomaticMicrophone.prototype,'start').mockResolvedValue();recordingAckLost=true;replyChunks=[{chunk_id:'chunk',activation_id:'active',character_id:'gundren',conversation_id:'scene',turn_id:'turn',sequence:0,text:'Aye.',speech_job_id:'job',duration_seconds:1,volume:1,playback_speed:1}];
  render(<ConversationWorkspace character={character} readOnly={false} simple playRequest={1}/>);await waitFor(()=>expect(active).not.toBeNull());recordings=[{id:'recording',activation_id:'active',conversation_id:'scene',state:'review',original_text:'Both complete sentences.',review_text:'Both complete sentences.',error:null,turn_id:null}];
  await waitFor(()=>expect(turns).toHaveLength(1),{timeout:2500});await waitFor(()=>expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce(),{timeout:2500});expect(sessionStorage.getItem('rpg:voice-first-submit:recording')).toBeNull();expect(writes().filter(([path])=>String(path).endsWith('/recordings/recording/submit'))).toHaveLength(1);
 });
 it('cancels deletion without suspending the active conversation or microphone',async()=>{
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  await ready();await activateUI();fireEvent.click(screen.getByRole('button',{name:'Record speech'}));
  await waitFor(()=>expect(captures[0]?.state).toBe('recording'));
  const count=writes().length;fireEvent.click(screen.getByRole('button',{name:'Delete conversation'}));
  await waitFor(()=>expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Permanently delete "Tavern"?')));
  expect(writes()).toHaveLength(count);expect(trackStop).not.toHaveBeenCalled();expect(scenes).toHaveLength(1);
 });
 it('deletes the selected active conversation after confirmation and clears media and local drafts',async()=>{
  vi.spyOn(window,'confirm').mockReturnValue(true);
  await ready();await activateUI();
  fireEvent.change(screen.getByLabelText('Scene or dialogue'),{target:{value:'Old draft'}});
  sessionStorage.setItem('rpg:pending:scene',JSON.stringify({id:'command',text:'Old command'}));
  fireEvent.click(screen.getByRole('button',{name:'Record speech'}));await waitFor(()=>expect(captures[0]?.state).toBe('recording'));
  fireEvent.click(screen.getByRole('button',{name:'Delete conversation'}));
  await screen.findByText('Deleted "Tavern".');expect(trackStop).toHaveBeenCalled();expect(active).toBeNull();
  expect(sessionStorage.getItem('rpg:draft:scene')).toBeNull();expect(sessionStorage.getItem('rpg:pending:scene')).toBeNull();
  expect((screen.getByLabelText('Saved conversation') as HTMLSelectElement).value).toBe('');
  expect((screen.getByRole('button',{name:'Delete conversation'}) as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByRole('button',{name:'Start conversation'}) as HTMLButtonElement).disabled).toBe(false);
  const deletes=writes().filter(([,options])=>options?.method==='DELETE');expect(deletes).toHaveLength(1);
  expect(JSON.parse(deletes[0][1]!.body as string)).toEqual({expected_version:1,expected_identity_etag:'a'.repeat(64)});
  expect(writes().findIndex(([p])=>String(p).endsWith('/deactivate'))).toBeLessThan(writes().findIndex(([,o])=>o?.method==='DELETE'));
  expect(recordings).toHaveLength(0);
 });
 it('selects a remaining saved conversation without activating it after deletion',async()=>{
  vi.spyOn(window,'confirm').mockReturnValue(true);
  scenes=[conv,{...conv,id:'other',title:'Keep this scene'}];
  await ready();fireEvent.click(screen.getByRole('button',{name:'Delete conversation'}));await screen.findByText('Deleted "Tavern".');
  await waitFor(()=>expect((screen.getByLabelText('Saved conversation') as HTMLSelectElement).value).toBe('other'));
  expect(screen.queryByRole('option',{name:'Tavern'})).toBeNull();expect(screen.getByRole('option',{name:'Keep this scene'})).toBeTruthy();expect(active).toBeNull();
 });
 it('previews name dependencies and requires an explicit deletion policy',async()=>{
  namedEvidence=true;const confirm=vi.spyOn(window,'confirm').mockReturnValue(true);await ready();
  fireEvent.click(screen.getByRole('button',{name:'Delete conversation'}));
  await screen.findByLabelText('Acquaintance deletion impact');expect(confirm).not.toHaveBeenCalled();expect(scenes).toHaveLength(1);
  fireEvent.change(screen.getByLabelText('Acquaintance source deletion'),{target:{value:'keep'}});
  fireEvent.click(screen.getByRole('button',{name:'Delete conversation'}));await screen.findByText('Deleted "Tavern".');
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Gundren: Corvo'));
  const deletion=writes().find(([,options])=>options?.method==='DELETE')!;
  expect(JSON.parse(deletion[1]!.body as string)).toMatchObject({identity_policy:'keep',expected_identity_etag:'a'.repeat(64)});
 });
 it('finishes a committed deletion even when browser audio storage is unavailable',async()=>{
  vi.spyOn(window,'confirm').mockReturnValue(true);await ready();
  vi.mocked(pendingRecordings).mockRejectedValueOnce(new Error('Storage unavailable'));
  fireEvent.click(screen.getByRole('button',{name:'Delete conversation'}));
  await screen.findByText('Deleted "Tavern". Browser audio storage could not be checked; inspect saved uploads separately.');expect(scenes).toHaveLength(0);
 });
 it('keeps history listed and shows a retryable error when deletion is refused',async()=>{
  vi.spyOn(window,'confirm').mockReturnValue(true);deleteFailure=true;
  await ready();fireEvent.click(screen.getByRole('button',{name:'Delete conversation'}));
  expect((await screen.findByRole('alert')).textContent).toContain('still processing');
  expect(screen.getByRole('option',{name:'Tavern'})).toBeTruthy();expect(scenes).toHaveLength(1);
  await waitFor(()=>expect((screen.getByRole('button',{name:'Delete conversation'}) as HTMLButtonElement).disabled).toBe(false));
 });
 it.each([false,true])('starts directly from voice controls, creating a scene only when needed (existing=%s)',async(existing)=>{
  scenes=existing?[conv]:[];render(<ConversationWorkspace character={character} readOnly={false}/>);
  if(existing)await waitFor(()=>expect((screen.getByRole('combobox',{name:'Saved conversation'}) as HTMLSelectElement).value).toBe('scene'));
  fireEvent.click(await screen.findByRole('button',{name:'Start conversation'}));
  await screen.findByText('Activation acknowledged. Waiting for your scene or dialogue.');
  expect(writes().filter(([path])=>path==='/api/characters/gundren/conversations')).toHaveLength(existing?0:1);
  expect((screen.getByRole('button',{name:'Start listening'}) as HTMLButtonElement).disabled).toBe(false);
  expect(microphone).not.toHaveBeenCalled();expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
 });
 it('starts silently and gates recording and submission until acknowledgement',async()=>{
  delay=true;await ready();expect((screen.getByRole('button',{name:'Record speech'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Resume conversation'}));await waitFor(()=>expect(finishActivation).toBeTypeOf('function'));
  expect(microphone).not.toHaveBeenCalled();expect((screen.getByLabelText('Scene or dialogue') as HTMLTextAreaElement).disabled).toBe(true);
  finishActivation();await screen.findByText(/Activation acknowledged/);
  expect((screen.getByRole('button',{name:'Record speech'}) as HTMLButtonElement).disabled).toBe(false);expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
 });
 it('stops the recorder and discards its utterance when navigating away',async()=>{
  const view=await ready();await activateUI();fireEvent.click(screen.getByRole('button',{name:'Record speech'}));
  await waitFor(()=>expect(captures[0]?.state).toBe('recording'));view.unmount();
  expect(trackStop).toHaveBeenCalled();expect(writes().some(([p])=>String(p).includes('/audio-turns'))).toBe(false);
 });
 it('releases microphone tracks if permission resolves after a switch',async()=>{
  let release!:(v:unknown)=>void;microphone.mockImplementation(()=>new Promise(resolve=>{release=resolve;}));
  const view=await ready();await activateUI();fireEvent.click(screen.getByRole('button',{name:'Record speech'}));view.unmount();
  release({getTracks:()=>[{stop:trackStop}]});await waitFor(()=>expect(trackStop).toHaveBeenCalled());expect(captures).toHaveLength(0);
 });
 it('retries an unconfirmed message with the original command ID',async()=>{
  await ready();await activateUI();failOnce=true;
  fireEvent.change(screen.getByLabelText('Scene or dialogue'),{target:{value:'Guard the wagon.'}});fireEvent.click(screen.getByRole('button',{name:'Send message'}));
  await screen.findByRole('button',{name:'Retry pending message'});fireEvent.click(screen.getByRole('button',{name:'Retry pending message'}));
  await waitFor(()=>expect(screen.queryByRole('button',{name:'Retry pending message'})).toBeNull());
  const calls=writes().filter(([p])=>String(p).endsWith('/turns'));expect(calls).toHaveLength(2);expect(JSON.parse(calls[0][1]!.body as string).command_id).toBe(JSON.parse(calls[1][1]!.body as string).command_id);expect(turns).toHaveLength(1);
 });
 it('never autoplays historical audio recovered on reconnect',async()=>{
  active=activation();turns=[{id:'turn',activation_id:'active',character_id:'gundren',conversation_id:'scene',user_text:'Old scene',assistant_text:'Old reply',state:'completed',audio:{chunk_id:'clip',character_id:'gundren',conversation_id:'scene',activation_id:'active',turn_id:'turn',sequence:0,text:'Old reply',speech_job_id:'job',duration_seconds:1,volume:1,playback_speed:1},error:null,played_seconds:0,playback_complete:false}];
  await ready();await screen.findByText('Old reply',{exact:false});expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
 });
 it('rejects audio mismatched on activation, character, conversation or turn',()=>{
  const a=activation(),clip={activation_id:a.id,character_id:a.character_id,conversation_id:a.conversation_id,turn_id:'turn'} as AudioEnvelope;
  const list=[{id:'turn',character_id:a.character_id,conversation_id:a.conversation_id}] as Turn[];
  expect(acceptsAudio(clip,a,list)).toBe(true);
  for(const key of ['activation_id','character_id','conversation_id','turn_id'])expect(acceptsAudio({...clip,[key]:'other'},a,list)).toBe(false);
  expect(acceptsAudio({...clip,attempt:1},a,[{...list[0],attempt:2}])).toBe(false);
 });
 it.each([false,true])('ignores delayed polling from before the latest activation (failure=%s)',async(failure)=>{
  const original=fetch;let finish!:(value:unknown)=>void;let reject!:(error:Error)=>void;let first=true;
  vi.stubGlobal('fetch',vi.fn(async(path:RequestInfo|URL,options?:RequestInit)=>{
   if(String(path).startsWith('/api/coordinator/state')&&first){first=false;return new Promise((resolve,fail)=>{finish=resolve;reject=fail;});}
   return original(path,options);
  }));
  await ready();await activateUI();
  if(failure)reject(new Error('Old connection failure'));else finish(response({activation:null,selection_sequence:0,generation:0,turns:[],events:[],cursor:0,worker:{phase:'idle'}}));
  await waitFor(()=>expect((screen.getByRole('button',{name:'Record speech'}) as HTMLButtonElement).disabled).toBe(false));
  expect(screen.queryByText(/Activation ended or another tab/)).toBeNull();
 });
 it('recovers an unconfirmed typed command across a workspace reload',async()=>{
  const view=await ready();await activateUI();failOnce=true;
  fireEvent.change(screen.getByLabelText('Scene or dialogue'),{target:{value:'Keep this command.'}});fireEvent.click(screen.getByRole('button',{name:'Send message'}));await screen.findByRole('button',{name:'Retry pending message'});
  const originalCommand=JSON.parse(writes().find(([p])=>String(p).endsWith('/turns'))![1]!.body as string).command_id;
  view.unmount();await ready();await activateUI();await screen.findByRole('button',{name:'Retry pending message'});fireEvent.click(screen.getByRole('button',{name:'Retry pending message'}));
  await waitFor(()=>expect(screen.queryByRole('button',{name:'Retry pending message'})).toBeNull());
  const last=writes().filter(([p])=>String(p).endsWith('/turns')).at(-1)!;
  expect(JSON.parse(last[1]!.body as string).command_id).toBe(originalCommand);expect(turns).toHaveLength(1);
 });
 it('keeps input disabled until engines have actually prepared',async()=>{
  prepState='loading';await ready();await activateUI();
  expect((screen.getByRole('button',{name:'Record speech'}) as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByRole('button',{name:'Preparing voice engines…'}) as HTMLButtonElement).disabled).toBe(true);
  prepState='ready';await waitFor(()=>expect((screen.getByRole('button',{name:'Record speech'}) as HTMLButtonElement).disabled).toBe(false),{timeout:2000});
  expect((screen.getByRole('button',{name:'Start listening'}) as HTMLButtonElement).disabled).toBe(false);
  expect(screen.getByText('Engines ready. Start listening enables your microphone.')).toBeTruthy();
 });
 it('reviews and corrects the complete recorded transcript before one submission',async()=>{
  await ready();await activateUI();fireEvent.click(screen.getByLabelText('Review and correct transcripts before sending'));
  fireEvent.click(screen.getByRole('button',{name:'Record speech'}));await waitFor(()=>expect(captures[0]?.state).toBe('recording'));fireEvent.click(screen.getByRole('button',{name:'Send speech'}));
  const editor=await screen.findByLabelText('Corrected transcript',{}, {timeout:2500});expect((editor as HTMLTextAreaElement).value).toBe('First sentence. Second sentence.');expect(turns).toHaveLength(0);
  fireEvent.change(editor,{target:{value:'First point corrected. Second point complete.'}});fireEvent.click(screen.getByRole('button',{name:'Send transcript'}));
  await waitFor(()=>expect(turns).toHaveLength(1));expect(turns[0].original_transcript).toBe('First sentence. Second sentence.');expect(turns[0].user_text).toBe('First point corrected. Second point complete.');
 });
 it('plays every generated chunk in order without dropping the continuation',async()=>{
  replyChunks=[0,1].map(sequence=>({chunk_id:'chunk'+sequence,activation_id:'active',character_id:'gundren',conversation_id:'scene',turn_id:'turn',sequence,text:'Sentence '+sequence,speech_job_id:'job'+sequence,duration_seconds:1,volume:1,playback_speed:1}));
  await ready();await activateUI();fireEvent.change(screen.getByLabelText('Scene or dialogue'),{target:{value:'Tell me both points.'}});fireEvent.click(screen.getByRole('button',{name:'Send message'}));
  await waitFor(()=>expect(HTMLMediaElement.prototype.play).toHaveBeenCalledTimes(1),{timeout:2500});
  const player=screen.getByLabelText('NPC conversation audio');expect(player.getAttribute('src')).toContain('chunk_id=chunk0');fireEvent.ended(player);
  await waitFor(()=>expect(HTMLMediaElement.prototype.play).toHaveBeenCalledTimes(2));expect(player.getAttribute('src')).toContain('chunk_id=chunk1');
 });
 it('releases push-to-talk audio only after key up',async()=>{
  await ready();await activateUI();fireEvent.change(screen.getByLabelText('Input mode'),{target:{value:'ptt'}});
  const hold=screen.getByRole('button',{name:'Hold to speak'});fireEvent.keyDown(hold,{key:' ',repeat:false});await waitFor(()=>expect(captures[0]?.state).toBe('recording'));expect(recordings).toHaveLength(0);
  fireEvent.keyUp(hold,{key:' '});await waitFor(()=>expect(recordings).toHaveLength(1));expect(trackStop).toHaveBeenCalled();
 });
 it('reports microphone denial and keeps typed input usable',async()=>{
  microphone.mockRejectedValue(new Error('Microphone permission denied'));await ready();await activateUI();fireEvent.click(screen.getByRole('button',{name:'Record speech'}));
  await screen.findByRole('alert');expect((screen.getByLabelText('Scene or dialogue') as HTMLTextAreaElement).disabled).toBe(false);expect(captures).toHaveLength(0);
 });
 it('shows an explicit playback recovery control without confirming speech heard',async()=>{
  active=activation();turns=[{id:'turn',activation_id:'active',character_id:'gundren',conversation_id:'scene',user_text:'Hello',assistant_text:'Aye',state:'completed',audio:{chunk_id:'clip',activation_id:'active',character_id:'gundren',conversation_id:'scene',turn_id:'turn',sequence:0,text:'Aye',speech_job_id:'job',duration_seconds:1,volume:1,playback_speed:1},error:null,played_seconds:0,playback_complete:false}];
  await ready();await screen.findByRole('button',{name:'Replay reply'});fireEvent.error(screen.getByLabelText('NPC conversation audio'));await screen.findByRole('button',{name:'Retry playback'});expect(turns[0].playback_complete).toBe(false);
 });
});
