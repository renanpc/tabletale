import {useEffect,useRef,useState} from 'react';
import {ApiError,request} from '../api';
import type {Activation,Turn} from '../conversations';
import {npcSpeakerName,type PublicSpeaker} from '../table';

type Source={source_id:string;revision:number;status?:string;members:{speaker:PublicSpeaker;text:string}[]};
type Settings={mode:'immediate'|'window'|'paused';close_ms:number;version:number};
type Summary={sources:Source[];resolved:Source[];settings:Settings;characters:number;limits:{characters:number}};
type Command={activation_id:string;source_id?:string;body:{client_id:string;command_id:string;expected_source_revision?:number;action?:'dismissed'|'reopened';reason?:string;confirm?:true}};

export function ReplyTiming({conversationId,activation,clientId,disabled,onBeforeChange,onAnswered}:{conversationId:string;activation:Activation|null;clientId:string;disabled:boolean;onBeforeChange:()=>void;onAnswered:(turn:Turn)=>void}){
 const key=`rpg:reply-command:${conversationId}`;
 const [state,setState]=useState<Summary|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[reason,setReason]=useState(''),[confirmed,setConfirmed]=useState(false);
 const [pending,setPending]=useState<Command|null>(()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}});
 const alive=useRef(true);
 useEffect(()=>{alive.current=true;const controller=new AbortController();let timer:ReturnType<typeof setTimeout>;
  async function poll(){try{const value=await request<Summary>(`/api/conversations/${conversationId}/pending-inputs`,controller.signal);if(!controller.signal.aborted&&Array.isArray(value.sources)&&value.settings)setState(value);}catch(e){if(!controller.signal.aborted)setError(String(e));}if(!controller.signal.aborted)timer=setTimeout(()=>void poll(),1000);}
  void poll();return()=>{alive.current=false;controller.abort();clearTimeout(timer);};
 },[conversationId]);
 async function change(mode:Settings['mode'],close_ms=state?.settings.close_ms??600){
  if(!state)return;setBusy(true);setError('');if(mode==='paused')onBeforeChange();
  try{const settings=await request<Settings>(`/api/conversations/${conversationId}/reply-settings`,undefined,'PUT',{expected_version:state.settings.version,mode,close_ms});if(alive.current)setState(old=>old?{...old,settings}:old);}
  catch(e){if(alive.current)setError(String(e));}finally{if(alive.current)setBusy(false);}
 }
 async function send(source?:Source,action?:'dismissed'|'reopened'){
  if(!activation&&!pending)return;
  const command:Command=pending??{activation_id:activation!.id,...(source?{source_id:source.source_id}:{}),body:{client_id:clientId,command_id:crypto.randomUUID(),...(source?{expected_source_revision:source.revision,action,reason,confirm:true as const}:{})}};
  setBusy(true);setError('');
  try{
   try{sessionStorage.setItem(key,JSON.stringify(command));}catch{throw Error('Browser storage is unavailable. The reply command has not been sent.');}
   setPending(command);onBeforeChange();
   const base=`/api/activations/${command.activation_id}`;
   const result=await request<Turn>(command.source_id?`${base}/inputs/${command.source_id}/resolve`:`${base}/answer-pending`,undefined,'POST',command.body);
   sessionStorage.removeItem(key);if(!alive.current)return;setPending(null);setConfirmed(false);setReason('');if(!command.source_id)onAnswered(result);
   const refreshed=await request<Summary>(`/api/conversations/${conversationId}/pending-inputs`);if(alive.current)setState(refreshed);
  }catch(e){if(e instanceof ApiError&&e.status<500){sessionStorage.removeItem(key);if(alive.current)setPending(null);}if(alive.current)setError(String(e));}finally{if(alive.current)setBusy(false);}
 }
 if(!state)return error?<p role="alert">Reply controls: {error}</p>:null;
 const blocked=disabled||busy||!!pending;
 return <section className="transcript-review" aria-label="NPC reply timing"><h3>NPC reply timing</h3>
  <label>Reply mode<select aria-label="Reply mode" value={state.settings.mode} disabled={blocked} onChange={e=>void change(e.target.value as Settings['mode'])}><option value="immediate">Reply after each accepted input</option><option value="window">Collect automatic input briefly</option><option value="paused">Pause NPC replies · keep accepting input</option></select></label>
  {state.settings.mode==='window'&&<label>Collection window<select aria-label="Collection window" value={state.settings.close_ms} disabled={blocked} onChange={e=>void change('window',Number(e.target.value))}>{[0,300,600,1000,1500,2500].map(ms=><option key={ms} value={ms}>{ms} ms</option>)}</select></label>}
  <p>{state.sources.length} unanswered input(s) · {state.characters}/{state.limits.characters} characters. Interrupted or unplayed speech stays pending. A confirmed text reply or fully heard voice reply resolves its included input.</p>
  {state.settings.mode==='paused'&&<p role="status">NPC replies are paused. Accepted input is saved; use Answer pending input when everyone has finished.</p>}
  {state.settings.mode==='window'&&<p>Automatic accepted recordings use this window. Manually sending reviewed input closes it immediately. Multi-speaker recordings still require review.</p>}
  {error&&<p role="alert" className="error">{error}</p>}
  {pending&&<p role="status">A reply command is unconfirmed. Retry it unchanged to confirm the outcome.<button disabled={disabled||busy} onClick={()=>void send()}>Retry unconfirmed reply command</button></p>}
  <button disabled={blocked||!activation||!state.sources.length} onClick={()=>void send()}>Answer pending input</button>
  {!!state.sources.length&&<ol aria-label="Unanswered contributions">{state.sources.map(s=><li key={s.source_id}>{s.members.map((m,i)=><p key={i}><strong>{npcSpeakerName(m.speaker)}</strong>: {m.text}</p>)}<button disabled={blocked||!activation||!reason.trim()||!confirmed} onClick={()=>void send(s,'dismissed')}>Dismiss this input</button></li>)}</ol>}
  <details><summary>Resolve or reopen input explicitly</summary><p>Dismiss only input that no longer needs an answer. Reopen a delivered input when its question was missed. Original words, introductions and heard replies remain in the audit.</p>
   <fieldset disabled={blocked}><label>Input resolution reason<textarea aria-label="Input resolution reason" rows={2} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label><label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I confirm this change to unanswered input.</label></fieldset>
   <ul>{state.resolved?.map(s=><li key={s.source_id}><p>{s.status}: {s.members.map(m=>m.text).join(' ')}</p><button disabled={blocked||!activation||!reason.trim()||!confirmed} onClick={()=>void send(s,'reopened')}>Reopen this input</button></li>)}</ul>
  </details>
 </section>;
}
