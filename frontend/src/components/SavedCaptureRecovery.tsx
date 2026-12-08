import {useEffect,useRef,useState} from 'react';
import {ApiError,request} from '../api';
import type {Activation,RecoveryResult,SavedRecovery,Turn} from '../conversations';

type Pending={activation_id:string;client_id:string;reservation_id:string};
export function SavedCaptureRecovery({reservationId,conversationId,activation,clientId,disabled,onSubmitted,onRevise,onConfirmed}:{reservationId:string;conversationId:string;activation:Activation|null;clientId:string;disabled:boolean;onSubmitted:(value:Turn)=>void;onRevise?:(value:SavedRecovery)=>void;onConfirmed?:()=>void}){
 const key=`rpg:capture-recovery-commit:${conversationId}:${reservationId}`;
 const [pending,setPending]=useState<Pending|null>(()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}}),[saved,setSaved]=useState<SavedRecovery|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const alive=useRef(true);useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useEffect(()=>{
  if(!activation)return;const abort=new AbortController();void request<SavedRecovery>(`/api/activations/${activation.id}/capture-recoveries/${reservationId}?client_id=${clientId}`,abort.signal).then(value=>{if(!abort.signal.aborted)setSaved(value);}).catch(e=>{if(!abort.signal.aborted)setError(String(e));});return()=>abort.abort();
 },[activation?.id,reservationId,clientId]);
 async function commit(){
  if(busy||!pending&&!activation)return;setBusy(true);setError('');setNotice('');
  const command:Pending=pending??{activation_id:activation!.id,client_id:clientId,reservation_id:reservationId};
  try{
   sessionStorage.setItem(key,JSON.stringify(command));setPending(command);
   const result=await request<RecoveryResult>(`/api/activations/${command.activation_id}/capture-recoveries/${command.reservation_id}/commit`,undefined,'POST',{client_id:command.client_id});
   sessionStorage.removeItem(key);if(!alive.current)return;setPending(null);onConfirmed?.();
   if(result.turn)onSubmitted(result.turn);else setNotice(result.held_reason??'Review is still held. Resolve earlier recordings, then commit again.');
  }catch(e){if(!alive.current)return;if(e instanceof ApiError&&e.status<500){sessionStorage.removeItem(key);setPending(null);}setError(String(e));}finally{if(alive.current)setBusy(false);}
 }
 return <section className="transcript-review" aria-label="Saved whole-recording recovery"><h3>Whole-recording review saved on the PC</h3>
  <p>The original dependency is resolved and its audio stays saved. These replacement words are held until their actual source position; saving a review alone teaches the NPC no name. Review earlier pending recordings first, then commit this recovery.</p>
  {saved&&<><p>Reason: {saved.reason}</p><ol aria-label="Saved recovery words">{saved.proposed.members.map(m=><li key={m.id}>{m.text}</li>)}</ol></>}
  {pending&&<p role="status">Commit is unconfirmed. Retry its exact saved operation to confirm whether the PC already accepted it.</p>}{error&&<p role="alert" className="error">{error}</p>}{notice&&<p role="status">{notice}</p>}
  <button type="button" disabled={disabled||busy||!pending&&(!activation||!!saved?.superseded_by||saved?.held===false)} onClick={()=>void commit()}>{pending?'Retry unconfirmed recovery commit':'Commit saved recovery'}</button>
  {onRevise&&<button type="button" disabled={disabled||busy||!!pending||!saved||!!saved.superseded_by||saved.held===false} onClick={()=>saved&&onRevise(saved)}>Revise saved recovery</button>}
  {saved?.superseded_by&&<p>A newer saved review superseded this draft. Select the current pending recording review.</p>}
 </section>;
}

export function PendingCaptureRecoveryCommits({conversationId,activation,clientId,disabled,activeReservationId,onSubmitted}:{conversationId:string;activation:Activation|null;clientId:string;disabled:boolean;activeReservationId?:string;onSubmitted:(value:Turn)=>void}){
 const [ids,setIds]=useState<string[]>([]);
 useEffect(()=>{const load=()=>{const found:string[]=[];try{for(let i=0;i<sessionStorage.length;i++){const key=sessionStorage.key(i);if(!key?.startsWith(`rpg:capture-recovery-commit:${conversationId}:`))continue;const value=JSON.parse(sessionStorage.getItem(key)??'null') as Pending|null;if(value?.client_id===clientId&&value.reservation_id!==activeReservationId)found.push(value.reservation_id);}}catch{}setIds(found);};load();const timer=setInterval(load,1000);return()=>clearInterval(timer);},[conversationId,clientId,activeReservationId]);
 if(!ids.length)return null;
 return <section aria-label="Unconfirmed recovery commits">{ids.map(id=><SavedCaptureRecovery key={id} reservationId={id} conversationId={conversationId} activation={activation} clientId={clientId} disabled={disabled} onSubmitted={onSubmitted} onConfirmed={()=>setIds(values=>values.filter(v=>v!==id))}/>)}</section>;
}
