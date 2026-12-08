import type {Activation,GroupContribution,Recording,Turn,RepairPreview,SavedRecovery} from '../conversations';
import type {TableSelection} from '../table';
import {GroupInput} from './GroupInput';
import {useEffect,useRef,useState} from 'react';
import {request} from '../api';
import {SavedCaptureRecovery} from './SavedCaptureRecovery';

export function RecordingGroupReview({recording,activation,clientId,campaignId,npcId,sessionId,manual,disabled,replacementCandidates,onPlaySource,onSubmitted}:{recording:Recording;activation:Activation;clientId:string;campaignId:string;npcId:string;sessionId:string|null;manual:TableSelection|null;disabled:boolean;replacementCandidates?:Turn[];onPlaySource:()=>void;onSubmitted:(turn:Turn)=>void}){
 const root=useRef<HTMLElement|null>(null);
 useEffect(()=>{const node=root.current;return()=>node?.querySelectorAll('audio').forEach(audio=>audio.pause());},[]);
 const [preview,setPreview]=useState<RepairPreview|null>(null),[error,setError]=useState(''),[savedId,setSavedId]=useState(recording.repair_reservation_id??''),[revising,setRevising]=useState(false),[saved,setSaved]=useState<SavedRecovery|null>(null);
 useEffect(()=>{if(recording.repair_reservation_id){setSavedId(recording.repair_reservation_id);setRevising(false);}},[recording.repair_reservation_id]);
 useEffect(()=>{
  if(!recording.repair_for)return;setPreview(null);const abort=new AbortController();void request<RepairPreview>(`/api/activations/${activation.id}/recordings/${recording.id}/repair-source?client_id=${clientId}`,abort.signal).then(value=>{if(!abort.signal.aborted){setPreview(value);setError('');}}).catch(e=>{if(!abort.signal.aborted)setError(String(e));});return()=>abort.abort();
 },[activation.id,recording.id,recording.repair_for,savedId,revising,clientId]);
 const analysis=recording.analysis!;
 let unconfirmedDecision=false;try{unconfirmedDecision=!!sessionStorage.getItem(`rpg:source-recovery:${recording.conversation_id}:${recording.id}`)||!!sessionStorage.getItem(`rpg:frame-review:${recording.conversation_id}:${recording.id}`);}catch{}
 let spans=analysis.draft.utterances;
 const collapsed=spans.length>32;
 if(collapsed)spans=[{...spans[0],text:analysis.transcript.text,word_ids:analysis.transcript.words.map(w=>w.word_id),state:'unassigned',decision:{state:'uncertain',reason:'Too many proposed boundaries. Split the complete source manually; no identity has been assigned.'}}];
 const initial:GroupContribution[]=revising&&saved?saved.proposed.members.map(m=>({...m,source:m.source?{...m.source,review_confirmed:false}:m.source})):spans.map(span=>({id:span.id,text:span.text,attribution:null,role:'gm_narration',audible:true,listening_npc_ids:[],introduction_subject:null,
  source:{recording_id:recording.id,analysis_id:analysis.id,word_ids:span.word_ids,review_confirmed:false,...(recording.source_recovery?.recovery_event_id?{recovery_event_id:recording.source_recovery.recovery_event_id}:{})}}));
 return <section ref={root} className="transcript-review" aria-label="Multi-speaker recording review" data-recording-id={recording.id}>
  <h3>Review all voices in this recording</h3>
  <p>Every original word is retained below. Stop the microphone to edit, check uncertain boundaries and overlaps against the recording, choose each intended speaker and role, then send all contributions together. Automatic hints can be wrong; no speaker is assigned until you review it.</p>
  {analysis.diarization.unavailable_reason&&<p role="status">{analysis.diarization.unavailable_reason}</p>}
  {collapsed&&<p role="status">Many proposed boundaries need manual review. All words are shown together without an assigned participant; split them where speakers change.</p>}
  <audio data-rpg-source-audio controls preload="none" aria-label="Original source recording" src={`/api/activations/${activation.id}/recordings/${recording.id}/source-audio?client_id=${clientId}`} onPlay={onPlaySource}/><p className="field-hint">Listening stops while replaying source audio. Restart the microphone when you finish reviewing.</p>
  {recording.repair_for&&<section aria-label="Retained original for whole recovery"><h4>Retained original recording</h4>{error&&<p role="alert">{error}</p>}{preview&&<><p>{preview.original.review_text||preview.original.original_text||'No usable original words were recognized. No original word alignment is invented.'}</p>{preview.original.error&&<p>{preview.original.error}</p>}<audio data-rpg-source-audio controls preload="none" aria-label="Retained whole original recording" src={`/api/activations/${activation.id}/recordings/${preview.original_recording_id}/source-audio?client_id=${clientId}`} onPlay={onPlaySource}/></>}<p>A complete recovery review can be saved while source order is held. Commitment still waits for earlier sources and explicit missing/late decisions.</p></section>}
  {savedId&&!revising?<SavedCaptureRecovery key={savedId} reservationId={savedId} conversationId={recording.conversation_id} activation={activation} clientId={clientId} disabled={disabled} onSubmitted={onSubmitted} onRevise={value=>{setSaved(value);setRevising(true);}}/>:(!recording.repair_for||preview)&&<GroupInput key={`${analysis.id}:${revising?'revise':'review'}`} campaignId={campaignId} npcId={npcId} conversationId={recording.conversation_id} sessionId={recording.speaker?.capture.table_session_id??sessionId} activation={activation} clientId={clientId} manual={manual} disabled={disabled} submitDisabled={!recording.repair_for&&recording.source_recovery?.eligible===false||recording.source_frames?.eligible===false||unconfirmedDecision} replacementCandidates={replacementCandidates} wholeRecovery={recording.repair_for?preview??undefined:undefined} initialMembers={initial} sourceAnalysis={analysis} sourceRecoveryId={recording.source_recovery?.recovery_event_id} sourceFrameReview={recording.source_frames} storageKey={`rpg:recording-group:${recording.conversation_id}:${recording.id}:${analysis.id}`} onHeld={id=>{setSavedId(id);setRevising(false);}} onSubmitted={onSubmitted}/>}
 </section>;
}
