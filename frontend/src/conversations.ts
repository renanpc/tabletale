export interface Conversation { id:string; character_id:string; title:string; archived:boolean; version:number; draft:string }
export interface Activation { command_id?:string; id:string; client_id:string; character_id:string; conversation_id:string; generation:number; selection_sequence?:number; state:string; error:string|null; preparation?:{state:string;detail:string}; config:{profile_revision_id:string;profile_revision:number;voice_revision_id:string|null;model:string;preferences?:{language?:'en'|'pt-BR'};model_selection?:import('./models').ModelChoice;model_apply_from?:string} }
export interface AudioEnvelope {stream_segment_id?:string;stream_piece?:number;stream_final?:boolean;chunk_id:string;character_id:string;conversation_id:string;activation_id:string;turn_id:string;sequence:number;text:string;speech_job_id:string;duration_seconds:number;volume:number;playback_speed:number;audio_url?:string;attempt?:number;played_seconds?:number;playback_complete?:boolean}
export interface Turn {id:string;activation_id:string;character_id:string;conversation_id:string;state:string;user_text:string;assistant_text:string;error:string|null;audio:AudioEnvelope|null;audio_chunks?:AudioEnvelope[];attempt?:number;original_transcript?:string;context?:{summary_id?:string;input_correction?:{id:string;needs_resolution:boolean;mode?:'queued_replace'|'retained_reply'};input_correction_dependency?:{source_turn_id:string;needs_resolution:boolean}};played_seconds:number;playback_complete:boolean;attribution?:import('./table').Attribution|null;attribution_version?:number;reply_to?:string|null}
export interface Recording {id:string;character_id?:string;client_id?:string;command_id?:string;activation_id:string;conversation_id:string;state:string;original_text:string;review_text:string;error:string|null;turn_id:string|null;speaker?:{version:number;capture:{table_session_id:string;sequence:number;source:string;playback_active:boolean};decision:{state:string;reason?:string;role?:'gm_narration';suggested_selection?:import('./table').TableSelection;preview?:import('./table').Attribution}}}
export interface ScopedEvent {sequence:number;activation_id:string;character_id:string;conversation_id:string;turn_id:string|null;kind:string;payload:{audio?:AudioEnvelope}}
export interface WordSource {recording_id:string;analysis_id:string;word_ids:number[];review_confirmed:boolean}
export interface GroupContribution {id:string;text:string;attribution:import('./table').TableSelection|null;role?:'gm_narration'|'out_of_character'|null;audible?:boolean;listening_npc_ids?:string[];introduction_subject?:import('./table').TableSelection|null;source?:WordSource|null}
export interface RecordingAnalysis {id:string;revision:number;transcript:{text:string;sample_rate:number;sample_count:number;words:SpeechWord[]};diarization:{unavailable_reason?:string};draft:{review_turns?:RecordingAnalysis["draft"]["utterances"];manual_acceptance?:boolean;recognition_case?:string;overlap_recovery?:{state:string;reason?:string}[];automatic_acceptance?:boolean;utterances:{id:string;speaker?:number|null;overlap_group_id?:string;review_span_ids?:string[];track_id?:string;text:string;word_ids:number[];start_sample:number;end_sample:number;state:string;transcript_review_required:boolean;decision:{state:string;reason?:string;role?:'gm_narration';suggested_selection?:import('./table').TableSelection;preview?:import('./table').Attribution}}[]}}
export interface Recording {analysis?:RecordingAnalysis}
export interface InputGroup {id:string;revision:number;members:{id:string;member_key:string;position:number;user_text:string;original_text:string;attribution:import('./table').Attribution|null;public:import('./table').PublicSpeaker;delivery:{audible?:boolean};source:{contributions:GroupContribution[]}}[]}
export interface Turn {input_group?:InputGroup}
export interface Turn {input_kind?:string}
export interface Turn {client_id?:string}
export interface Turn {recording_id?:string|null}
export interface Turn {command_id?:string}
export interface WordSource {recovery_event_id?:string|null}
export interface WordSource {frame_review_event_id?:string|null}
export interface WordSource {automatic?:boolean}
export interface SpeechWord {word_id:number;text:string;start_sample:number;end_sample:number;timing:string;transcript_segment?:number;source_track_id?:string}
export interface SourceFrames {eligible:boolean;state:string;reason?:string;review_event_id?:string|null;expected_etag?:string;requires_word_analysis?:boolean;excluded_word_ids:number[];ambiguous_word_ids?:number[];interrupted?:boolean;overlap_intervals?:number[][];clock?:import('./audioCapture').CaptureClock}
export interface Recording {source_frames?:SourceFrames}
export interface SourceFrames {owner_sources?:{recording_id:string;turn_id:string;original_text:string;accepted_turn_text:string}[]}
export interface SourceRecovery {eligible:boolean;state:string;legacy:boolean;chain_id?:string|null;sequence?:number;missing_sequences?:number[];blocked_recording_ids?:string[];late?:boolean;recovery_event_id?:string|null;expected_etag?:string;events?:{id:string;kind:string;sequence:number;reason:string;created_at:string}[]}
export interface Recording {source_recovery?:SourceRecovery}
export interface Recording {repair_for?:string;repair_reservation_id?:string}
export interface CoordinatorState {pending_capture_count?:number}
export interface CaptureRepair {recording_id:string;reason:string;confirm:true}
export interface RepairPreview {original_recording_id:string;expected_etag:string;reservation_id:string|null;reason:string;original:{state:string;original_text:string;review_text:string;error:string|null;has_word_analysis:boolean}}
export interface RecoveryResult {created:boolean;held:boolean;reservation_id:string;held_reason?:string|null;turn?:Turn}
export interface SavedRecovery extends RecoveryResult {recording_id:string;original_recording_id:string;reason:string;created_at:string;superseded_by:string|null;proposed:{members:GroupContribution[];reason:string}}
export interface CoordinatorState {activation:Activation|null;generation:number;selection_sequence:number;conversation:Conversation|null;turns:Turn[];events:ScopedEvent[];cursor:number;recordings?:Recording[];worker:{running_turn:string|null;phase:string;queued:number;queue_limit:number;preparations?:Record<string,{state:string;detail:string}>;transcription:{state:string;detail:string}}}
export function clientId() { let id=sessionStorage.getItem('rpg:client'); if(!id){id=crypto.randomUUID();sessionStorage.setItem('rpg:client',id);}return id; }
export function nextSelection(minimum=0) {const seq=Math.max(Number(sessionStorage.getItem('rpg:selection')??0),minimum)+1;sessionStorage.setItem('rpg:selection',String(seq));return seq;}
export const terminalTurn=(s:string)=>['completed','failed','obsolete','interrupted'].includes(s);
export function acceptsAudio(audio:AudioEnvelope,active:Activation|null,turns:Turn[]) {
 return !!active && active.state==='ready' && audio.activation_id===active.id && audio.character_id===active.character_id && audio.conversation_id===active.conversation_id && turns.some(t=>t.id===audio.turn_id && t.character_id===audio.character_id && t.conversation_id===audio.conversation_id && (audio.attempt??1)===(t.attempt??1));
}

export interface WordSource {capture_confirmed?:boolean}
