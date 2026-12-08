import {useEffect,useState} from 'react';
import {ApiError,request} from '../api';
import type {Activation,Recording,SourceRecovery as Recovery} from '../conversations';

type Action='gap_acknowledged'|'late_as_current'|'legacy_order_confirmed';
type Pending={activation_id:string;body:{client_id:string;command_id:string;action:Action;expected_etag:string;reason:string;confirm:true}};

export function SourceRecovery({recording,activation,clientId,disabled,onDecided}:{recording:Recording;activation:Activation;clientId:string;disabled:boolean;onDecided:(value:Recovery)=>void}){
 const key=`rpg:source-recovery:${recording.conversation_id}:${recording.id}`;
 const [pending,setPending]=useState<Pending|null>(()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}});
 const state=recording.source_recovery;
 const [reason,setReason]=useState(pending?.body.reason??''),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 useEffect(()=>{setConfirmed(false);},[state?.expected_etag]);
 const action:Action|undefined=state?.state==='missing_predecessor'?'gap_acknowledged':state?.late&&state.state==='late_source_review'?'late_as_current':state?.state==='legacy_order_review'?'legacy_order_confirmed':undefined;
 async function decide(){
  if(!state?.expected_etag||!pending&&!action)return;
  setBusy(true);setError('');
  const command:Pending=pending??{activation_id:activation.id,body:{client_id:clientId,command_id:crypto.randomUUID(),action:action!,expected_etag:state.expected_etag,reason,confirm:true}};
  try{
   try{sessionStorage.setItem(key,JSON.stringify(command));}catch{throw Error('Browser storage is unavailable. Keep the source held until a recovery decision can be saved safely.');}
   setPending(command);
   const result=await request<{recovery:Recovery}>(`/api/activations/${command.activation_id}/recordings/${recording.id}/recover-source`,undefined,'POST',command.body);
   try{sessionStorage.removeItem(key);}catch{}setPending(null);setConfirmed(false);onDecided(result.recovery);
  }catch(e){if(e instanceof ApiError&&e.status<500){try{sessionStorage.removeItem(key);}catch{}setPending(null);}setError(String(e));}finally{setBusy(false);}
 }
 if(!state||state.state==='not_applicable'||state.eligible&&!pending&&!state.events?.length)return null;
 return <section className="transcript-review" aria-label="Source order recovery">
  <h3>Source order and recovery</h3>
  {state.state==='missing_predecessor'&&<p>An earlier capture has not reached the PC: {state.missing_sequences?.join(', ')}. Recover its upload from Pending recording uploads first. No later words will be sent automatically while this gap is unresolved.</p>}
  {state.state==='earlier_capture_unresolved'&&<p>An earlier received capture is still unresolved. Use Pending recording to review it, recover it, or explicitly discard it before sending this source.</p>}
  {state.state==='late_source_review'&&<p>This audio arrived after its place in the conversation had passed. Review it as new input now, or keep it held. Earlier NPC replies and heard audio will remain intact.</p>}
  {state.state==='legacy_order_review'&&<p>This older capture has no predecessor chain. Check the original recording and pending uploads, then explicitly confirm when it belongs in this conversation.</p>}
  {state.state==='recovered_as_current'&&<p>The GM recovered this recording as current input. Check every contribution again before sending; its words will not be inserted into earlier heard dialogue.</p>}
  {error&&<p role="alert" className="error">{error}</p>}
  {pending&&<p role="status">A recovery decision is unconfirmed. Retry it unchanged to confirm the outcome.</p>}
  {(action||pending)&&<fieldset disabled={disabled||busy}><legend>Explicit GM ordering decision</legend><fieldset disabled={!!pending}>
   <label>Source recovery reason<textarea aria-label="Source recovery reason" maxLength={2000} rows={2} value={reason} onChange={e=>setReason(e.target.value)}/></label>
   <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>{action==='gap_acknowledged'?'I checked saved uploads and choose to proceed with a recorded gap; missing audio must still be reviewed if it arrives later.':action==='late_as_current'?'Treat this late recording as new input now; keep earlier dialogue and heard replies unchanged.':'I checked that this older recording is ready in the current conversation order.'}</label>
  </fieldset><button type="button" disabled={!pending&&(!reason.trim()||!confirmed)} onClick={()=>void decide()}>{pending?'Retry unconfirmed source decision':action==='gap_acknowledged'?'Acknowledge missing capture':action==='late_as_current'?'Recover recording as current input':'Confirm older capture order'}</button></fieldset>}
  {!!state.events?.length&&<details><summary>Source recovery audit</summary>{state.events.map(e=><p key={e.id}>{e.kind.replaceAll('_',' ')} · capture {e.sequence} · {e.reason}</p>)}</details>}
 </section>;
}
