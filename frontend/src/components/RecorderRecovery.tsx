import {useEffect,useRef,useState} from 'react';
import {ApiError,request} from '../api';
import type {Activation} from '../conversations';

type Batch={recorder_client_id:string;expected_etag:string;previews:{recording_id:string;state:string;text:string;capture_sequence:number|null}[]};
type Pending={activation_id:string;body:{client_id:string;command_id:string;recorder_client_id:string;expected_etag:string;reason:string;confirm:true}};
export type HandoffResult={handoff_id:string;created:boolean;currently_active:boolean;activation:Activation;source_recording_ids:string[]};

export function RecorderRecovery({conversationId,activation,clientId,disabledReason,onBeforeTakeover,onRecovered,onLockChange}:{conversationId:string;activation:Activation|null;clientId:string;disabledReason:string;onBeforeTakeover:()=>void;onRecovered:(value:HandoffResult)=>void;onLockChange:(locked:boolean)=>void}){
 const key=`rpg:recorder-handoff:${conversationId}:${clientId}`;
 const alive=useRef(true);useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const [pending,setPending]=useState<Pending|null>(()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}});
 const [open,setOpen]=useState(!!pending),[batches,setBatches]=useState<Batch[]>([]),[selected,setSelected]=useState(''),[reason,setReason]=useState(pending?.body.reason??''),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const batch=batches.find(b=>b.recorder_client_id===selected);
 useEffect(()=>{onLockChange(!!pending);return()=>onLockChange(false);},[!!pending]);
 useEffect(()=>setConfirmed(false),[batch?.expected_etag]);
 async function refresh(){
  if(!activation||pending)return;
  try{const values=await request<Batch[]>(`/api/activations/${activation.id}/pending-recorder-sessions?client_id=${clientId}`);setBatches(values);setSelected(id=>values.some(v=>v.recorder_client_id===id)?id:values[0]?.recorder_client_id??'');setError('');}catch(e){setError(String(e));}
 }
 useEffect(()=>{if(open&&activation&&!pending)void refresh();},[open,activation?.id]);
 async function takeOver(){
  if(busy||!pending&&(!activation||!batch))return;
  setBusy(true);setError('');
  const command:Pending=pending??{activation_id:activation!.id,body:{client_id:clientId,command_id:crypto.randomUUID(),recorder_client_id:batch!.recorder_client_id,expected_etag:batch!.expected_etag,reason,confirm:true}};
  try{
   // The old activation is deliberately superseded by a committed handoff.
   // Keep its exact command until ownership/session storage is also confirmed.
   sessionStorage.setItem(key,JSON.stringify(command));setPending(command);onBeforeTakeover();
   const result=await request<HandoffResult>(`/api/activations/${command.activation_id}/take-over-recorder`,undefined,'POST',command.body);
   if(alive.current){onRecovered(result);sessionStorage.removeItem(key);setPending(null);}
  }catch(e){if(e instanceof ApiError&&e.status<500){sessionStorage.removeItem(key);setPending(null);setConfirmed(false);}setError(String(e));}finally{setBusy(false);}
 }
 return <details className="transcript-review" open={open} onToggle={e=>setOpen(e.currentTarget.open)} aria-label="Recover another recorder session"><summary>Recover recordings saved by another device</summary>
  <p>Take over the original recorder session for this conversation. Recordings, source clocks and command identities stay intact. The older controller stops; review the recovered words before sending them. Audio still outside the PC remains in the original browser’s outbox.</p>
  {error&&<p role="alert" className="error">{error}</p>}
  {pending&&<p role="status">Recorder handoff is unconfirmed. Retry the original request unchanged; it may already have succeeded on the PC. New input is locked until its outcome is confirmed.</p>}
  {!activation&&!pending&&<p>Start or resume this conversation to check PC-acknowledged recordings.</p>}
  {!!disabledReason&&!pending&&<p role="status">{disabledReason}</p>}
  {!pending&&<button type="button" disabled={!activation||busy} onClick={()=>void refresh()}>Refresh other recorder sessions</button>}
  <fieldset disabled={busy||!!pending||!!disabledReason||!activation}><legend>Explicit recorder takeover</legend>
   <label>Saved recorder session<select aria-label="Saved recorder session" value={selected} onChange={e=>{setSelected(e.target.value);setConfirmed(false);}}><option value="">Choose a recorder session</option>{batches.map((b,i)=><option key={b.recorder_client_id} value={b.recorder_client_id}>Recorder {i+1} · {b.previews.length} pending recording(s)</option>)}</select></label>
   {batch?.previews.map((source,i)=><p key={source.recording_id}>Capture {source.capture_sequence??i+1} · {source.state} · {source.text||'Original audio retained; no transcript yet.'}</p>)}
   {!batches.length&&!pending&&activation&&<p>No pending recordings from another recorder session were found.</p>}
   <label>Recorder takeover reason<textarea aria-label="Recorder takeover reason" rows={2} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label>
   <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I will take over the original recorder session and review its pending sources; the older controller will stop.</label>
  </fieldset>
  <button type="button" disabled={busy||!pending&&(!activation||!!disabledReason||!batch||!reason.trim()||!confirmed)} onClick={()=>void takeOver()}>{pending?'Retry unconfirmed recorder handoff':'Take over original recorder session'}</button>
 </details>;
}
