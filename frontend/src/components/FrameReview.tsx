import {useEffect,useRef,useState} from 'react';
import {ApiError,request} from '../api';
import type {Activation,Recording,SourceFrames} from '../conversations';
type Pending={activation_id:string;body:{client_id:string;command_id:string;expected_etag:string;reason:string;confirm:true}};

export function FrameReview({recording,activation,clientId,disabled,onChanged,onPlaySource}:{recording:Recording;activation:Activation;clientId:string;disabled:boolean;onChanged:(frames:SourceFrames)=>void;onPlaySource:()=>void}){
 const root=useRef<HTMLElement|null>(null);
 useEffect(()=>{const node=root.current;return()=>node?.querySelectorAll('audio').forEach(audio=>audio.pause());},[]);
 const key=`rpg:frame-review:${recording.conversation_id}:${recording.id}`;
 const [pending,setPending]=useState<Pending|null>(()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}}),[reason,setReason]=useState(()=>{try{return (JSON.parse(sessionStorage.getItem(key)??'null') as Pending|null)?.body.reason??'';}catch{return '';}}),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const state=recording.source_frames;
 useEffect(()=>{setConfirmed(false);},[state?.expected_etag]);
 async function decide(){
  if(!pending&&!state?.expected_etag)return;setBusy(true);setError('');
  const command:Pending=pending??{activation_id:activation.id,body:{client_id:clientId,command_id:crypto.randomUUID(),expected_etag:state!.expected_etag!,reason,confirm:true}};
  try{
   try{sessionStorage.setItem(key,JSON.stringify(command));}catch{throw Error('Browser storage is unavailable. Frame review has not been sent.');}setPending(command);
   const result=await request<{frames:SourceFrames}>(`/api/activations/${command.activation_id}/recordings/${recording.id}/review-frames`,undefined,'POST',command.body);
   sessionStorage.removeItem(key);setPending(null);setConfirmed(false);onChanged(result.frames);
  }catch(e){if(e instanceof ApiError&&e.status<500){sessionStorage.removeItem(key);setPending(null);}setError(String(e));}finally{setBusy(false);}
 }
 if(!state||!pending&&['distinct_frames','unverifiable_manual_review','legacy_runtime','accepted_distinct_frames'].includes(state.state))return null;
 const required=state.state==='frame_review_required';
 return <section ref={root} className="transcript-review" aria-label="Original audio frame review"><h3>Review reused or interrupted audio</h3>
  {state.reason&&<p role="status">{state.reason}</p>}
  {!!state.overlap_intervals?.length&&<p>Some original microphone frames were already accepted in earlier dialogue. Equal text alone is never used to remove words. Check the original audio and the source-word boundaries.</p>}
  {state.interrupted&&<p>The microphone frame stream was interrupted. The captured prefix is retained. Check for an incomplete sentence and repeat missing words separately.</p>}
  {!!state.excluded_word_ids.length&&<p>Proven reused source words: {state.excluded_word_ids.map(i=>i+1).join(', ')}. After confirming, these remain saved as separate inaudible contributions and do not become new NPC speech or introductions.</p>}
  {!!state.ambiguous_word_ids?.length&&<p>Words crossing a reused/new boundary need manual text review: {state.ambiguous_word_ids.map(i=>i+1).join(', ')}. Their words are retained. Split/merge first, then correct the complete text against the recording.</p>}
  {!!state.owner_sources?.length&&<details onToggle={e=>{if(!e.currentTarget.open)e.currentTarget.querySelectorAll('audio').forEach(audio=>audio.pause());}}><summary>Compare earlier accepted sources</summary><p>Check that earlier dialogue includes what was said in these frames. If its transcript missed words, correct that earlier source before confirming this reuse decision.</p>{state.owner_sources.map(owner=><section key={owner.recording_id}><p>Original recognized text: {owner.original_text}</p><p>Current accepted input: {owner.accepted_turn_text}</p><audio data-rpg-source-audio controls preload="none" aria-label="Earlier accepted source recording" src={`/api/activations/${activation.id}/recordings/${owner.recording_id}/source-audio?client_id=${clientId}`} onPlay={onPlaySource}/></section>)}</details>}
  {error&&<p role="alert" className="error">{error}</p>}
  {state.requires_word_analysis&&<button disabled={disabled||busy||recording.state!=='review'} onClick={()=>{setBusy(true);setError('');void request(`/api/activations/${activation.id}/recordings/${recording.id}/analyze-words`,undefined,'POST',{client_id:clientId}).catch(e=>setError(String(e))).finally(()=>setBusy(false));}}>Analyze original source words</button>}
  {pending&&<p role="status">Frame review is unconfirmed. Retry the original decision unchanged.</p>}
  {(required&&!state.requires_word_analysis||pending)&&<fieldset disabled={disabled||busy}><legend>Explicit GM frame review</legend><fieldset disabled={!!pending}><label>Frame review reason<textarea aria-label="Frame review reason" rows={2} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label><label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I checked the original audio and boundary words; keep proven reused words inaudible and retain all new words.</label></fieldset><button disabled={!pending&&(!reason.trim()||!confirmed)} onClick={()=>void decide()}>{pending?'Retry unconfirmed frame review':'Confirm original frame review'}</button></fieldset>}
  {state.eligible&&!pending&&<p role="status">Original frame review is recorded. Recheck each source contribution before sending. Splitting at reused-word boundaries restores the original words, so apply text corrections afterward.</p>}
 </section>;
}
