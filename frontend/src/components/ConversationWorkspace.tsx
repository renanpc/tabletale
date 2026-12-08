import { forwardRef,useEffect,useImperativeHandle,useRef,useState,type ReactNode } from "react";
import { ApiError, request } from "../api";
import {modelApi,sameModel,modelLabel,type ModelChoice} from '../models';
import {ConversationModel,ModelExecutionDetails} from './ConversationModel';
import {languageName,type CharacterRecord} from "../library";
import { acceptsAudio, clientId, nextSelection, terminalTurn, type Activation, type AudioEnvelope, type Conversation, type CoordinatorState, type Turn, type Recording } from "../conversations";
import { AutomaticMicrophone,EnrollmentMicrophone,defaultEndpoint,type CaptureClock } from '../audioCapture';
import '../workspace.css';
import {applyOutput,microphoneConstraints,audioDevices} from '../devices';
import {BufferedSpeechPlayer,type BufferedStatus} from '../bufferedSpeech';
import {roleName,npcSpeakerName,type TableSelection} from '../table';
import {InputCorrectionEditor,InputCorrectionHistory} from './InputCorrectionEditor';
import {InputDelivery,defaultDelivery,type DeliveryOptions} from './InputDelivery';
import {GroupInput} from './GroupInput';
import {RecordingGroupReview} from './RecordingGroupReview';
import {PendingSourceGroups} from './PendingSourceGroups';
import {SourceRecovery} from './SourceRecovery';
import {ReplyTiming} from './ReplyTiming';
import {FrameReview} from './FrameReview';
import {AcceptedSources} from './AcceptedSources';
import {OverlapHistory} from './OverlapHistory';
import {RecorderRecovery,type HandoffResult} from './RecorderRecovery';
import {RecordHeldSource} from './RecordHeldSource';
import {SpeakerFeedback,type SpeakerConfirmation} from './SpeakerFeedback';
import {MultiSpeakerTranscript,GroupSpeakerSummary,detectedContributions} from './MultiSpeakerTranscript';
import type {GroupContribution} from '../conversations';
import {ToolSlot,VoiceDialog} from './VoiceFirstTools';
import type {CampaignPlayers} from '../campaignPlayers';
import {initials} from '../library';
import '../voiceFirst.css';
import {QuickStartControls} from './QuickStartControls';
import {capturedChoice,readRecognitionModes,type QuickSpeaker,type RecognitionModes} from '../quickStart';
import {PendingCaptureRecoveryCommits} from './SavedCaptureRecovery';
import type {CaptureRepair} from '../conversations';
interface DeletionImpact {name_claims:{event_id:string;name:string;npc_name:string}[];requires_policy:boolean;expected_etag:string}
import {pendingRecordings,savePendingRecording,removePendingRecording,OUTBOX_LIMIT,type OutboxRecording} from '../recordingOutbox';

function savedInput(){
 try{const value=JSON.parse(localStorage.getItem('rpg:voice-input')??'{}');return {mode:['manual','automatic','ptt'].includes(value.mode)?value.mode as 'manual'|'automatic'|'ptt':'automatic' as const,review:Boolean(value.review),barge:value.barge!==false,silence:Math.max(600,Math.min(3500,Number(value.silence)||1800)),threshold:Math.max(.005,Math.min(.08,Number(value.threshold)||.018))};}
 catch{return {mode:'automatic' as const,review:false,barge:true,silence:1800,threshold:.018};}
}

export interface ConversationHandle {pause:()=>void;reset:()=>Promise<void>}
export interface ConversationStatus {characterId:string;paused:boolean;listening:boolean;playing:boolean;starting:boolean;ready:boolean;detail?:string}
interface WorkspaceProps {character:CharacterRecord;readOnly:boolean;onCharacterChanged?:(value:CharacterRecord)=>void;attribution?:TableSelection|null;tableSessionId?:string|null;simple?:boolean;playRequest?:number;onStatus?:(value:ConversationStatus)=>void;speakerControls?:ReactNode;recognizePlayers?:boolean;onEdit?:()=>void;onConfigureModel?:()=>void;players?:CampaignPlayers;speakerSetupPending?:boolean;speakerSetupError?:string;onPlayers?:()=>void;onTalk?:()=>void}
export const ConversationWorkspace=forwardRef<ConversationHandle,WorkspaceProps>(function ConversationWorkspace({character,readOnly,onCharacterChanged,attribution=null,tableSessionId=null,simple=false,playRequest=0,onStatus,speakerControls,recognizePlayers=false,onEdit,onConfigureModel,players,speakerSetupPending=false,speakerSetupError='',onPlayers,onTalk},controlRef) {
 const resumeToken=useRef(0);const [checkingModel,setCheckingModel]=useState(false);
 const [uiPaused,setUiPaused]=useState(simple),uiPausedRef=useRef(simple),desiredRun=useRef(false),heldAudio=useRef(false),startAttempt=useRef(0),micAttempt=useRef('');
 const [quickSpeaker,setQuickSpeaker]=useState<QuickSpeaker>('auto'),quickSpeakerRef=useRef<QuickSpeaker>('auto');
 const [recognitionModes,setRecognitionModes]=useState<RecognitionModes>(()=>readRecognitionModes(character.campaign_id)),recognitionRef=useRef(recognitionModes);recognitionRef.current=recognitionModes;
 const captureChoice=useRef<Record<string,unknown>>({});
 useEffect(()=>{try{localStorage.setItem(`rpg:recognition-modes:${character.campaign_id}`,JSON.stringify(recognitionModes));}catch{}},[character.campaign_id,recognitionModes]);
 const [conversationsLoaded,setConversationsLoaded]=useState(false),[historyOpen,setHistoryOpen]=useState(false),[advanced,setAdvanced]=useState(false);
 const [transcriptOpen,setTranscriptOpen]=useState(false),[typing,setTyping]=useState(false),[recoveryOpen,setRecoveryOpen]=useState(false);
 const [historyTarget,setHistoryTarget]=useState<HTMLDivElement|null>(null),[settingsTarget,setSettingsTarget]=useState<HTMLDivElement|null>(null),[recoveryTarget,setRecoveryTarget]=useState<HTMLDivElement|null>(null);
 const [conversations,setConversations]=useState<Conversation[]>([]),[selected,setSelected]=useState(''),[active,setActive]=useState<Activation|null>(null),[turns,setTurns]=useState<Turn[]>([]);
 const pendingSpeakerCorrection=turns.find(turn=>{try{return !!sessionStorage.getItem(`rpg:voice-first-correction:${turn.id}`);}catch{return false;}});
 const [deleteIdentityPolicy,setDeleteIdentityPolicy]=useState<''|'keep'|'retcon'>('');
 const [deletionImpact,setDeletionImpact]=useState<DeletionImpact|null>(null);
 useEffect(()=>{setDeleteIdentityPolicy('');setDeletionImpact(null);},[selected]);
 const [draft,setDraft]=useState(''),[title,setTitle]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState(''),[connected,setConnected]=useState(false),[busy,setBusy]=useState(false),[recording,setRecording]=useState(false),[worker,setWorker]=useState<CoordinatorState['worker']>();
 const [delivery,setDelivery]=useState<DeliveryOptions>(defaultDelivery),deliveryRef=useRef(delivery);deliveryRef.current=delivery;
 const [audio,setAudio]=useState<AudioEnvelope|null>(null),[pending,setPending]=useState<{id:string;text:string;attribution?:TableSelection|null;delivery?:DeliveryOptions}|null>(null);
 const [mode,setMode]=useState<'manual'|'automatic'|'ptt'>(()=>simple?'automatic':savedInput().mode),[reviewBeforeSend,setReviewBeforeSend]=useState(()=>{if(!simple)return savedInput().review;try{return JSON.parse(localStorage.getItem('rpg:voice-first')??'{}').review===true;}catch{return false;}}),[barge,setBarge]=useState(()=>simple?false:savedInput().barge),[silence,setSilence]=useState(()=>savedInput().silence),[threshold,setThreshold]=useState(()=>savedInput().threshold);
 const [referencePlaying,setReferencePlaying]=useState(false);
 const [handoffPending,setHandoffPending]=useState(false),controllerSuperseded=useRef(false);
 const referenceAudioActive=()=>[...document.querySelectorAll<HTMLAudioElement>('audio[data-rpg-source-audio]')].some(audio=>!audio.paused&&!audio.ended);
 useEffect(()=>{const update=()=>setReferencePlaying(referenceAudioActive());for(const name of ['play','pause','ended'])document.addEventListener(name,update,true);return()=>{for(const name of ['play','pause','ended'])document.removeEventListener(name,update,true);};},[]);
 const [listening,setListening]=useState(false),[micStarting,setMicStarting]=useState(false),[level,setLevel]=useState(0),[playing,setPlaying]=useState(false),[playbackError,setPlaybackError]=useState('');
 const [capture,setCapture]=useState<Recording|null>(null),[transcript,setTranscript]=useState(''),[summary,setSummary]=useState('');
 const [speakerAnalysis,setSpeakerAnalysis]=useState(false),[captureCount,setCaptureCount]=useState(0);
 const [multiSpeaker,setMultiSpeaker]=useState(false),captureMulti=useRef(false);
 const [availableCaptures,setAvailableCaptures]=useState<Recording[]>([]),chosenCapture=useRef<string|null>(null);
 const captureChain=useRef<{key:string;id:string;previous:number|null}>({key:'',id:'',previous:null});
 const [correcting,setCorrecting]=useState<string|null>(null);
 const [outbox,setOutbox]=useState<OutboxRecording[]>([]),[outboxError,setOutboxError]=useState('');
 const [autoSubmitMatches,setAutoSubmitMatches]=useState(simple),autoSubmitRef=useRef(simple);autoSubmitRef.current=autoSubmitMatches;
 const tableAnalysis=!!tableSessionId&&(speakerAnalysis||simple);
 const tableRef=useRef({id:tableSessionId,enabled:tableAnalysis,multi:(multiSpeaker||simple)&&tableAnalysis});tableRef.current={id:tableSessionId,enabled:tableAnalysis,multi:(multiSpeaker||simple)&&tableAnalysis};
 const captureSequence=useRef(0),capturePlayback=useRef<{playback_active:boolean;playback_chunk_id?:string;playback_seconds?:number}>({playback_active:false});
 const pcmManual=useRef<EnrollmentMicrophone|null>(null);
 const captureTable=useRef<string|null>(null),echoUntil=useRef(0);
 const captureRepair=useRef<CaptureRepair|null>(null);
 const auto=useRef<AutomaticMicrophone|null>(null),held=useRef(false),captureRef=useRef<Recording|null>(null),captureText=useRef(''),captureBusy=useRef(false),seenCaptures=useRef(new Set<string>()),interruptPromise=useRef<Promise<unknown>>(Promise.resolve());
 const buffered=useRef<BufferedSpeechPlayer|null>(null),stoppingOutput=useRef(false),bufferedStatus=useRef<BufferedStatus>({state:'idle',seconds:0,buffered:0,underruns:0});
 const [bufferedView,setBufferedView]=useState<BufferedStatus>(bufferedStatus.current);
 const audioQueue=useRef<AudioEnvelope[]>([]),playBusy=useRef(false),blockedTurns=useRef(new Set<string>()),options=useRef({reviewBeforeSend,barge,silence,threshold});options.current={reviewBeforeSend:reviewBeforeSend||!!attribution,barge:barge&&attribution?.role!=='out_of_character',silence,threshold};
 const client=useRef(clientId()), alive=useRef(true),current=useRef<Activation|null>(null),text=useRef(''),cursor=useRef(0),intent=useRef(0),seq=useRef(0),chosen=useRef(''),editing=useRef(false),played=useRef(new Set<string>()),autoplayAllowed=useRef(new Set<string>()),pendingAudio=useRef<OutboxRecording|null>(null);
 const uploadTail=useRef<Promise<void>>(Promise.resolve());
 const memoryUploads=useRef(new Map<string,{item:OutboxRecording;failed:boolean}>());
 const [,setOutboxRevision]=useState(0);
 const player=useRef<HTMLAudioElement|null>(null),envelope=useRef<AudioEnvelope|null>(null),recorder=useRef<MediaRecorder|null>(null),stream=useRef<MediaStream|null>(null),recordToken=useRef(0),recordTimer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
 const pollVersion=useRef(0);
 const confirmedSpeech=useRef(new Set<string>());
 const displayedTextReplies=useRef(new Set<string>());
 const attributionRef=useRef(attribution);attributionRef.current=attribution;
 function stopForCorrection(turn:Turn,after=false){
  if(!after&&turn.state==='queued'&&!turn.assistant_text&&!turn.audio)return;
  if(after&&turn.context?.input_correction?.mode==='queued_replace')return;
  stopOutput();for(const t of turns)blockedTurns.current.add(t.id);
 }
 function appliedCorrection(value:Turn,group=false){
  stopForCorrection(value,true);setTurns(rows=>rows.map(t=>t.id===value.id?value:t));setCorrecting(null);
  if(value.context?.input_correction?.mode==='queued_replace'){
   if(value.activation_id===current.current?.id){blockedTurns.current.delete(value.id);autoplayAllowed.current.add(value.id);}
   setNotice('Unstarted input corrected in place; queue order and reply timing are preserved.');
  }else setNotice(group?'Group corrected. Review retained reply evidence, then explicitly retry if needed.':'Input corrected. Original reply/audio is retained. Review the audit; use Retry reply only when you want a new response.');
 }
 const correctionTurn=turns.find(t=>t.id===correcting);
 const conv=conversations.find(c=>c.id===selected), locked=readOnly||character.archived||Boolean(conv?.archived);
 const acknowledged=connected && !!active && active.state==='ready' && active.character_id===character.id && active.conversation_id===selected && !locked;
 const preparation=active?(worker?.preparations?.[active.id]??active.preparation):undefined;
 const ready=acknowledged && preparation?.state==='ready' && !handoffPending;
 const localQueued=outbox.filter(item=>item.client_id===client.current).length+memoryUploads.current.size;
 const listeningBlocker=referencePlaying?'Finish or pause source playback before starting the microphone.':!acknowledged?'Start or resume this conversation first.':!ready?preparation?.state==='failed'?`Engine preparation failed: ${preparation.detail} Use Prepare / recover engines.`:preparation?.detail??'Waiting for local engines to prepare.':micStarting?'Starting the microphone. Check your browser for an access prompt, or use Stop microphone to cancel and retry.':listening?'The microphone is already listening. Use Stop microphone to turn it off.':recording?'Finish or stop the current recording first.':localQueued>=OUTBOX_LIMIT?'Browser audio queue is full. Recover or discard saved uploads first.':pendingAudio.current?'Save, download or discard the unsaved audio first.':capture&&!tableAnalysis?'Send or discard the previous recording before starting the microphone.':tableAnalysis&&captureCount+localQueued>=(worker?.queue_limit??4)?'Table capture queue is full. Send or discard reviewed captures first.':busy?'Waiting for the current request to finish.':'';
 const listeningLabel=micStarting?'Waiting for microphone…':listening?'Listening…':acknowledged&&!ready&&preparation?.state==='loading'?'Preparing voice engines…':'Start listening';
 const unfinished=turns.some(t=>t.activation_id===active?.id&&!terminalTurn(t.state));
 const unfinishedRef=useRef(false);unfinishedRef.current=unfinished;
 if(auto.current){
  auto.current.finishActiveWhilePaused=tableAnalysis&&ready&&!referencePlaying&&!playBusy.current&&performance.now()>echoUntil.current;
  auto.current.enabled=ready&&(!simple||!uiPaused&&!pendingSpeakerCorrection)&&!referencePlaying&&!captureBusy.current&&!pendingAudio.current&&(!simple||!captureRef.current&&localQueued===0)&&(!simple||barge||!unfinished&&!playBusy.current)&&(tableAnalysis?captureCount+localQueued<(worker?.queue_limit??4)&&!playBusy.current&&performance.now()>echoUntil.current:!captureRef.current&&!busy&&(barge||(!unfinished&&!playBusy.current)));
 }

 async function reloadOutbox(){try{const rows=await pendingRecordings();if(alive.current){setOutbox(rows);setOutboxError('');}}catch(e){if(alive.current)setOutboxError(String(e));}}
 useEffect(()=>{void reloadOutbox();const timer=setInterval(()=>void reloadOutbox(),2000);return()=>clearInterval(timer);},[]);

 const receipt=(complete=false)=>{
  const clip=envelope.current, element=player.current, activation=current.current;
  if(!clip||clip.stream_segment_id||!element||!activation) return;
  void request(`/api/activations/${activation.id}/turns/${clip.turn_id}/playback`,undefined,'POST',{client_id:client.current,chunk_id:clip.chunk_id,seconds:Number.isFinite(element.currentTime)?element.currentTime:0,complete}).catch(()=>{});
 };
 useEffect(()=>{try{localStorage.setItem('rpg:voice-input',JSON.stringify({mode,review:reviewBeforeSend,barge,silence,threshold}));}catch{}},[mode,reviewBeforeSend,barge,silence,threshold]);
 useEffect(()=>{if(simple)try{localStorage.setItem('rpg:voice-first',JSON.stringify({review:reviewBeforeSend}));}catch{}},[simple,reviewBeforeSend]);
 const stopOutput=()=>{
  heldAudio.current=false;
  stoppingOutput.current=true;buffered.current?.stop();receipt(); player.current?.pause(); if(player.current){player.current.removeAttribute('src');player.current.load();}
  envelope.current=null;audioQueue.current=[];playBusy.current=false;setPlaying(false);setAudio(null);stoppingOutput.current=false;
 };
 const stopInput=()=>{
  auto.current?.stop();auto.current=null;setListening(false);setMicStarting(false);setLevel(0);
  pcmManual.current?.cancel();pcmManual.current=null;
  recordToken.current++; clearTimeout(recordTimer.current);
  if(recorder.current&&recorder.current.state!=='inactive') recorder.current.stop();
  stream.current?.getTracks().forEach(t=>t.stop()); stream.current=null;recorder.current=null;
  setRecording(false);
 };
 const stopReferenceAudio=(except?:HTMLAudioElement)=>{document.querySelectorAll<HTMLAudioElement>('audio[data-rpg-source-audio]').forEach(element=>{if(element!==except)element.pause();});};
 const stopMedia=()=>{stopOutput();stopInput();stopReferenceAudio();};
 function pauseConversation(){
  resumeToken.current++;
  if(simple){setHistoryOpen(false);setAdvanced(false);setRecoveryOpen(false);}
  desiredRun.current=false;uiPausedRef.current=true;setUiPaused(true);
  auto.current?.send(true);pcmManual.current?.finish(true);stopInput();stopReferenceAudio();
  heldAudio.current=!!buffered.current?.hasAudio||!!envelope.current&&!envelope.current.stream_segment_id&&!!player.current&&!player.current.ended;
  if(buffered.current?.hasAudio)buffered.current.pause();
  receipt();player.current?.pause();setPlaying(false);
 }
 function resumePlayback(){
  if(uiPausedRef.current)return;
  if(buffered.current?.hasAudio){heldAudio.current=false;playBusy.current=true;void buffered.current.resume().catch(e=>setPlaybackError(String(e)));return;}
  if(heldAudio.current){
   const element=player.current,clip=envelope.current;
   // Streamed speech belongs to the Web Audio buffer, including after its last
   // piece finishes. Its hidden HTML player has no source and cannot resume it.
   if(element&&clip&&!clip.stream_segment_id&&acceptsAudio(clip,current.current,turns)&&!element.ended){playBusy.current=true;void applyOutput(element).then(()=>{if(!uiPausedRef.current&&envelope.current?.chunk_id===clip.chunk_id)return element.play();}).catch(()=>{playBusy.current=false;setPlaybackError('Playback needs your confirmation. Use Resume or the audio player.');});return;}
   heldAudio.current=false;
  }
  pumpAudio();
 }
 function toggleHistory(){setHistoryOpen(v=>!v);}
 function chooseQuickSpeaker(choice:QuickSpeaker){
  if(readOnly||character.archived)return;
  if(choice===quickSpeakerRef.current&&desiredRun.current&&!uiPausedRef.current){pauseConversation();return;}
  try{capturedChoice(choice,players,recognitionRef.current);}catch(e){setError(String(e));return;}
  // Finish the old recorder before changing the next recording's speaker.
  auto.current?.send();pcmManual.current?.finish();stopInput();
  quickSpeakerRef.current=choice;setQuickSpeaker(choice);desiredRun.current=true;uiPausedRef.current=false;setUiPaused(false);micAttempt.current='';setMode('automatic');
  if(current.current?.config.model_selection&&uiPaused){void resumeSelectedModel();return;}
  if(!current.current&&!busyRef.current)void startConversation();else if(current.current&&preparation?.state==='failed')void activate(current.current.conversation_id);
 }
 function toggleVoice(){if(!uiPaused){pauseConversation();return;}quickSpeakerRef.current='auto';setQuickSpeaker('auto');if(onTalk){onTalk();return;}chooseQuickSpeaker('auto');}
 function openTyping(){setTyping(v=>!v);if(!current.current&&!busy)void startConversation();}
 async function confirmSpeaker(source:Recording,value:SpeakerConfirmation){return !!await acceptCapture(source,value.text,value.useSuggestion,true,value.selection);}
 async function correctSpeaker(turn:Turn,selection:TableSelection|null){
  const activation=current.current;if(!activation||turn.conversation_id!==activation.conversation_id)throw Error('Resume this conversation before correcting its speaker.');
  const key=`rpg:voice-first-correction:${turn.id}`;
  let command;try{command=JSON.parse(sessionStorage.getItem(key)??'null');}catch{}
  command??={client_id:client.current,command_id:crypto.randomUUID(),expected_attempt:turn.attempt??1,expected_attribution_version:turn.attribution_version??1,attribution:selection,corrected_text:null,reason:'GM corrected the speaker in Voice first',later_turns:'keep_heard',confirm_retcon:true};
  sessionStorage.setItem(key,JSON.stringify(command));stopForCorrection(turn);
  try{const result=await request<{turn:Turn}>(`/api/activations/${activation.id}/turns/${turn.id}/correct-input`,undefined,'POST',command);sessionStorage.removeItem(key);appliedCorrection(result.turn);}
  catch(e){if(e instanceof ApiError&&e.status<500)sessionStorage.removeItem(key);throw e;}
 }
 useImperativeHandle(controlRef,()=>({pause:pauseConversation,reset:async()=>{pauseConversation();await deactivate();}}));
 useEffect(()=>{if(simple){setSpeakerAnalysis(recognizePlayers);setAutoSubmitMatches(true);}},[simple,recognizePlayers]);
 function recorderHandoffBlocker(){
  if(recording||listening||micStarting)return 'Stop the microphone before taking over another recorder session.';
  if(busy||readOnly)return 'Finish the current operation before taking over another recorder session.';
  if(outbox.length||memoryUploads.current.size||pendingAudio.current)return 'Recover, download or explicitly discard this device’s saved uploads first.';
  if(draft.trim()||pending)return 'Send or clear this device’s scene/dialogue draft and confirm pending messages first.';
  try{
   const group=JSON.parse(sessionStorage.getItem(`rpg:group-draft:${selected}`)??'null');
   if(group?.members?.some((m:{text:string})=>m.text.trim()))return 'Send or clear this device’s ordered-contribution draft first.';
   if(sessionStorage.getItem(`rpg:reply-command:${selected}`))return 'Confirm this device’s saved reply command first.';
   for(let i=0;i<sessionStorage.length;i++){const key=sessionStorage.key(i);if(key?.startsWith(`rpg:capture-recovery-commit:${selected}:`))return "Confirm this device’s saved recovery commit first.";}
   for(let i=0;i<sessionStorage.length;i++){
    const key=sessionStorage.key(i);if(!key||key.startsWith('rpg:recorder-handoff:'))continue;
    if(key.startsWith('rpg:group-correction:')||key.startsWith('rpg:recording-group:')||key.startsWith('rpg:source-recovery:')||key.startsWith('rpg:frame-review:')||key.startsWith('rpg:input-correction:')){
     const value=JSON.parse(sessionStorage.getItem(key)??'null');const command=value?.pending??value;
     if(((command?.body?.client_id??command?.client_id)===client.current&&command?.command_id)||(command?.body?.client_id===client.current&&command?.body?.command_id))return 'Confirm this device’s saved source/correction commands first.';
    }
   }
  }catch{return 'Browser storage is unavailable; recover it before changing recorder sessions.';}
  return '';
 }
 function recoveredRecorder(value:HandoffResult){
  if(chosen.current!==value.activation.conversation_id)throw Error('The selected conversation changed. Return to the original conversation and confirm its saved handoff.');
  stopMedia();
  const updates:{[key:string]:string}={'rpg:recover-character':value.activation.character_id,'rpg:recover-conversation':value.activation.conversation_id,[`rpg:last-activation:${value.activation.client_id}`]:value.activation.id,'rpg:client':value.activation.client_id};
  const latest=value.source_recording_ids.at(-1);if(latest)updates['rpg:recover-recording']=JSON.stringify({id:latest,conversation_id:value.activation.conversation_id,client_id:value.activation.client_id});
  const previous=Object.fromEntries(Object.keys(updates).map(key=>[key,sessionStorage.getItem(key)]));
  try{for(const [key,text] of Object.entries(updates))sessionStorage.setItem(key,text);location.reload();}
  catch(error){for(const [key,text] of Object.entries(previous))try{if(text===null)sessionStorage.removeItem(key);else sessionStorage.setItem(key,text);}catch{}throw error;}
 }
 useEffect(()=>{auto.current?.send(true);pcmManual.current?.finish(true);stopInput();micAttempt.current='';},[tableSessionId,speakerAnalysis,multiSpeaker]);
 const deactivate=async()=>{
  const wasBusy=busyRef.current;busyRef.current=true;
  pollVersion.current++;
  const previous=current.current; stopMedia();current.current=null;setActive(null);
   chosenCapture.current=null;setAvailableCaptures([]);
  try{if(previous) await request(`/api/activations/${previous.id}/deactivate`,undefined,'POST',{client_id:client.current,draft:text.current});}
  finally{busyRef.current=wasBusy;}
 };
 const refresh=async()=>{
  const rows=await request<Conversation[]>(`/api/characters/${character.id}/conversations`);
  if(alive.current){setConversations(rows);const recovered=sessionStorage.getItem('rpg:recover-conversation');if(rows.some(c=>c.id===recovered))sessionStorage.removeItem('rpg:recover-conversation');const remembered=localStorage.getItem(`rpg:last-conversation:${character.id}`);setSelected(old=>rows.some(c=>c.id===old)?old:rows.find(c=>c.id===recovered)?.id??rows.find(c=>c.id===remembered&&!c.archived)?.id??rows.find(c=>!c.archived)?.id??rows[0]?.id??'');setConversationsLoaded(true);}return rows;
 };
 useEffect(()=>{chosen.current=selected;try{const saved=JSON.parse(sessionStorage.getItem('rpg:recover-recording')??'null');if(saved?.conversation_id===selected&&saved.client_id===client.current){chosenCapture.current=saved.id;sessionStorage.setItem(`rpg:pending-capture:${selected}:${client.current}`,saved.id);sessionStorage.removeItem('rpg:recover-recording');}else chosenCapture.current=sessionStorage.getItem(`rpg:pending-capture:${selected}:${client.current}`);}catch{}},[selected]);
 useEffect(()=>{
  alive.current=true;let timer:ReturnType<typeof setTimeout>;const controller=new AbortController();
  void refresh().catch(e=>setError(String(e)));
  const poll=async()=>{
   let delay=700;
   const version=pollVersion.current;
   try {
    const state=await request<CoordinatorState>(`/api/coordinator/state?client_id=${client.current}&after=${cursor.current}${chosenCapture.current?`&recording_id=${chosenCapture.current}`:''}`,controller.signal);
    if(controller.signal.aborted)return;
    if(version!==pollVersion.current){timer=setTimeout(()=>void poll(),700);return;}
    delay=playBusy.current||['generating','synthesizing'].includes(state.worker.phase)?200:700;
    seq.current=Math.max(seq.current,state.selection_sequence);setWorker(state.worker);setConnected(true);
    const value=state.activation;
    if(!busyRef.current&&value&&current.current&&value.config.model_apply_from===current.current.id){
     let pending;try{pending=JSON.parse(sessionStorage.getItem(`rpg:apply-model:${current.current.id}`)??'null');}catch{}
     if(pending?.command_id===value.command_id&&sameModel(value.config.model_selection,pending.expected_selection)){
      stopMedia();current.current=value;setActive(value);controllerSuperseded.current=false;sessionStorage.setItem(`rpg:last-activation:${client.current}`,value.id);
      setNotice('Model application confirmed after reconnect. Conversation retained.');setError(old=>old.startsWith('Model application not confirmed.')?'':old);
     }
    }
    const remembered=sessionStorage.getItem(`rpg:last-activation:${client.current}`);
    if(!busyRef.current&&(current.current&&current.current.id!==value?.id||!current.current&&value&&remembered&&remembered!==value.id)){
     // Keep a captured table prefix in its original outbox before relinquishing
     // control. A different activation must never be silently adopted here.
     auto.current?.send(true);pcmManual.current?.finish(true);if(simple)pauseConversation();stopMedia();current.current=null;setActive(null);controllerSuperseded.current=true;
     setNotice('Activation ended or another controller took over. Resume this conversation explicitly to take control.');
     if(simple)setError('Another browser started a conversation. Press Resume to take control here.');
    }
    // Never adopt an acknowledgement while an explicit selection is in flight.
    if(!busyRef.current && !controllerSuperseded.current && value?.character_id===character.id && (!chosen.current||value.conversation_id===chosen.current)){
     if(current.current&&value.generation<current.current.generation)return;
     if(!current.current){sessionStorage.setItem(`rpg:last-activation:${client.current}`,value.id);current.current=value;setActive(value);chosen.current=value.conversation_id;setSelected(value.conversation_id);if(!editing.current){text.current=sessionStorage.getItem(`rpg:draft:${value.conversation_id}`)??state.conversation?.draft??'';setDraft(text.current);}}
     if(current.current.id===value.id){
      cursor.current=state.cursor;
      const scoped=state.turns.filter(t=>t.character_id===character.id&&t.conversation_id===value.conversation_id);setTurns(scoped);
      // The authoritative snapshot can confirm a send whose HTTP ACK was lost.
      // Match the exact retained source, command, client and activation first.
      if(simple)for(const turn of scoped){if(!turn.recording_id||turn.client_id!==client.current)continue;const key=`rpg:voice-first-submit:${turn.recording_id}`;let saved;try{saved=JSON.parse(sessionStorage.getItem(key)??'null');}catch{}if(saved?.command_id===turn.command_id&&saved?.client_id===client.current){confirmedSpeech.current.add(saved.command_id);if(turn.activation_id===value.id){blockedTurns.current.delete(turn.id);autoplayAllowed.current.add(turn.id);}sessionStorage.removeItem(key);setError(old=>old.startsWith('Speech submission not confirmed.')?'':old);}}
      if(simple)for(const turn of scoped){
       if(turn.client_id!==client.current||!turn.input_group)continue;
       for(const member of turn.input_group.members)for(const part of member.source.contributions){
        if(!part.source)continue;const source=part.source,key=`rpg:multi-speaker-submit:${source.recording_id}:${source.analysis_id}`;
        let saved;try{saved=JSON.parse(sessionStorage.getItem(key)??'null');}catch{}
        if(saved?.body.command_id===turn.command_id&&saved.activation_id===turn.activation_id){confirmedSpeech.current.add(turn.command_id!);sessionStorage.removeItem(key);sessionStorage.removeItem(`rpg:multi-speaker-draft:${source.recording_id}:${source.analysis_id}`);if(turn.activation_id===value.id){blockedTurns.current.delete(turn.id);autoplayAllowed.current.add(turn.id);}setError(old=>old.startsWith('Speech submission not confirmed.')?'':old);}
       }
      }
      const superseded=new Set(scoped.filter(t=>['interrupted','obsolete','failed'].includes(t.state)||t.context?.input_correction?.needs_resolution).map(t=>t.id));
      if(envelope.current&&superseded.has(envelope.current.turn_id))stopOutput();
      audioQueue.current=audioQueue.current.filter(c=>!superseded.has(c.turn_id));
      for(const turn of scoped){
       if(!autoplayAllowed.current.has(turn.id)||turn.activation_id!==value.id||superseded.has(turn.id)||blockedTurns.current.has(turn.id))continue;
       for(const clip of turn.audio_chunks??(turn.audio?[turn.audio]:[])){
        if(!played.current.has(clip.chunk_id)&&acceptsAudio(clip,value,scoped)){
         played.current.add(clip.chunk_id);audioQueue.current.push({...clip,audio_url:`/api/activations/${value.id}/turns/${turn.id}/audio?client_id=${client.current}&chunk_id=${clip.chunk_id}`});
        }
       }
      }
      pumpAudio();
      setCaptureCount(state.pending_capture_count??state.recordings?.filter(c=>c.state!=='failed'&&!c.repair_reservation_id).length??0);
      const candidates=state.recordings?.filter(c=>c.state!=='submitted'&&c.state!=='cancelled')??[];setAvailableCaptures(candidates);
      const recording=candidates.find(c=>c.id===chosenCapture.current)??candidates[0];
      if(recording){
       const old=captureRef.current;captureRef.current=recording;setCapture(recording);
       if(simple&&recording.state==='review'&&(recording.analysis?.draft.automatic_acceptance||recording.analysis?.draft.manual_acceptance)&&!recording.repair_for&&recording.source_frames?.eligible!==false&&recording.source_recovery?.eligible!==false&&tableRef.current.enabled&&autoSubmitRef.current&&!attributionRef.current&&desiredRun.current&&!uiPausedRef.current&&!options.current.reviewBeforeSend&&!seenCaptures.current.has(recording.id)){
        seenCaptures.current.add(recording.id);void acceptSpeakerGroup(recording,detectedContributions(recording,true));
       }
       if(recording.state==='review'&&(old?.id!==recording.id||old?.state!=='review')){captureText.current=sessionStorage.getItem(`rpg:transcript:${recording.id}`)??recording.review_text;setTranscript(captureText.current);}
       if(recording.state==='review'&&!recording.speaker&&!options.current.reviewBeforeSend&&(!simple||desiredRun.current&&!uiPausedRef.current)&&!seenCaptures.current.has(recording.id)){
        seenCaptures.current.add(recording.id);captureText.current=captureText.current||recording.review_text;void acceptCapture(recording,captureText.current,false,false);
       }
       if(recording.state==='review'&&recording.speaker?.decision.state==='matched'&&!recording.analysis&&recording.source_frames?.eligible!==false&&recording.source_recovery?.eligible!==false&&recording.source_frames?.state!=='unverifiable_manual_review'&&tableRef.current.enabled&&autoSubmitRef.current&&!attributionRef.current&&(!simple||desiredRun.current&&!uiPausedRef.current&&!options.current.reviewBeforeSend)&&!seenCaptures.current.has(recording.id)){
        seenCaptures.current.add(recording.id);void acceptCapture(recording,captureText.current,true,simple);
       }
      }else if(captureRef.current&&!captureBusy.current){captureRef.current=null;setCapture(null);}
     }
    } else if(!busyRef.current && current.current && (!value||value.id!==current.current.id)) {
     if(simple)pauseConversation();stopMedia();current.current=null;setActive(null);setNotice('Activation ended or another tab took control. Resume this conversation to continue.');
    }
   } catch(e) {if(!controller.signal.aborted&&version===pollVersion.current){setConnected(false);if(simple)pauseConversation();else{autoplayAllowed.current.clear();stopMedia();}setError('Connection lost. Reconnecting; press Resume when the PC is available. Saved speech can be retried. '+String(e));}}
   if(!controller.signal.aborted)timer=setTimeout(()=>void poll(),delay);
  };void poll();
  const exit=()=>{
   const previous=current.current;stopOutput();auto.current?.stop();pcmManual.current?.cancel();recordToken.current++;stream.current?.getTracks().forEach(t=>t.stop());
   if(previous)void fetch(`/api/activations/${previous.id}/deactivate`,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({client_id:client.current,draft:text.current})}).catch(()=>{});
  };
  window.addEventListener('pagehide',exit);
  return()=>{
   window.removeEventListener('pagehide',exit);
   alive.current=false;controller.abort();clearTimeout(timer);intent.current++;
   const previous=current.current;receipt();stopMedia();current.current=null;
   if(previous)void fetch(`/api/activations/${previous.id}/deactivate`,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({client_id:client.current,draft:text.current})}).catch(()=>{});
  };
 },[character.id]);
 const busyRef=useRef(false);
 useEffect(()=>{
  if(!active||!connected||!editing.current)return;
  const aid=active.id,timer=setTimeout(()=>{void request(`/api/activations/${aid}/draft`,undefined,'PUT',{client_id:client.current,text:draft}).catch(e=>{if(current.current?.id===aid)setError('Draft not saved. '+String(e));});},400);
  return()=>clearTimeout(timer);
 },[draft,active,connected]);
 useEffect(()=>{
  if(!selected||active)return;
  const savedPending=sessionStorage.getItem(`rpg:pending:${selected}`);
  if(savedPending){try{setPending(JSON.parse(savedPending));}catch{sessionStorage.removeItem(`rpg:pending:${selected}`);}}
  const controller=new AbortController();
  void request<Turn[]>(`/api/conversations/${selected}/turns`,controller.signal).then(rows=>{if(!controller.signal.aborted)setTurns(rows.filter(t=>t.character_id===character.id&&t.conversation_id===selected));}).catch(e=>{if(!controller.signal.aborted)setError(String(e));});
  const found=conversations.find(c=>c.id===selected);if(found&&!editing.current){text.current=sessionStorage.getItem(`rpg:draft:${selected}`)??found.draft;setDraft(text.current);}
  return()=>controller.abort();
 },[selected,active]);
 function bufferedPlayer(){
  if(!buffered.current)buffered.current=new BufferedSpeechPlayer({
   status:value=>{
    bufferedStatus.current=value;if(!alive.current)return;setBufferedView(value);
    if(value.state==='idle'){heldAudio.current=false;echoUntil.current=performance.now()+800;playBusy.current=false;setPlaying(false);if(!stoppingOutput.current)pumpAudio();}
    else{playBusy.current=value.state!=='error';setPlaying(value.state==='playing');}
   },
   current:clip=>{if(alive.current){envelope.current=clip;setAudio(clip);setPlaybackError('');}},
   receipt:(clip,seconds,complete)=>{
    const activation=current.current;
    if(!activation||activation.id!==clip.activation_id||!alive.current)return;
    void request(`/api/activations/${activation.id}/turns/${clip.turn_id}/playback`,undefined,'POST',{client_id:client.current,chunk_id:clip.chunk_id,seconds,complete}).catch(()=>{});
   },
   error:error=>{if(alive.current){setPlaybackError('Buffered audio could not play. '+String(error));playBusy.current=false;setPlaying(false);}},
  },()=>audioDevices().output??'');
  return buffered.current;
 }
 useEffect(()=>{
  const unlock=()=>{void bufferedPlayer().unlock().catch(()=>{});};
  window.addEventListener('pointerdown',unlock);window.addEventListener('keydown',unlock);
  return()=>{window.removeEventListener('pointerdown',unlock);window.removeEventListener('keydown',unlock);void buffered.current?.close();};
 },[]);
 function pumpAudio(){
  if(uiPausedRef.current||heldAudio.current||!current.current||!alive.current)return;
  if(playBusy.current&&!buffered.current?.hasAudio)return;
  if(!audioQueue.current.length)return;
  if(audioQueue.current[0].stream_segment_id){
   const clips:AudioEnvelope[]=[];
   while(audioQueue.current[0]?.stream_segment_id){
    const clip=audioQueue.current.shift()!;
    if(clip.activation_id===current.current.id&&clip.character_id===character.id&&clip.conversation_id===current.current.conversation_id)clips.push(clip);
   }
   if(clips.length){if(!buffered.current?.hasAudio){envelope.current=clips[0];setAudio(clips[0]);}playBusy.current=true;bufferedPlayer().add(clips);}return;
  }
  if(buffered.current?.hasAudio)return;
  const clip=audioQueue.current.shift()!;
  if(clip.activation_id!==current.current.id||clip.character_id!==character.id||clip.conversation_id!==current.current.conversation_id)return;
  playBusy.current=true;envelope.current=clip;setPlaybackError('');setAudio(clip);
 }
 useEffect(()=>{
  const element=player.current;if(!audio||audio.stream_segment_id||!element||!acceptsAudio(audio,current.current,turns))return;
  element.volume=audio.volume;element.playbackRate=audio.playback_speed;element.preservesPitch=true;
  void applyOutput(element).then(()=>{if(alive.current&&!uiPausedRef.current&&envelope.current?.chunk_id===audio.chunk_id)return element.play();}).catch(()=>{if(alive.current){setPlaybackError('Browser playback was blocked or the selected output is unavailable. Check audio devices, then press Play or Retry playback.');setNotice('Speech ready. Press Play in the audio player.');}});
 },[audio]);
 async function applyModel(choice:ModelChoice,alreadyPaused=false){
  const activation=current.current;if(!activation)return;
  if(!alreadyPaused)pauseConversation();stopOutput();pollVersion.current++;busyRef.current=true;setBusy(true);setError('');
  const token=++intent.current;
  try{
   await Promise.resolve();await uploadTail.current;
   const key=`rpg:apply-model:${activation.id}`;
   let body:{client_id:string;command_id:string;selection_sequence:number;expected_selection:ModelChoice}|null=null;
   try{body=JSON.parse(sessionStorage.getItem(key)??'null');}catch{}
   if(!body||JSON.stringify(body.expected_selection)!==JSON.stringify(choice)){body={client_id:client.current,command_id:crypto.randomUUID(),selection_sequence:nextSelection(seq.current),expected_selection:choice};sessionStorage.setItem(key,JSON.stringify(body));}
   const value=await request<Activation>(`/api/activations/${activation.id}/apply-model`,undefined,'POST',body);
   if(!alive.current||token!==intent.current)return;
   if(value.state!=='ready')throw Error(value.error??'Model application was superseded. Resume the conversation explicitly.');
   current.current=value;setActive(value);controllerSuperseded.current=false;cursor.current=0;seq.current=Math.max(seq.current,value.selection_sequence??0);sessionStorage.setItem(`rpg:last-activation:${client.current}`,value.id);setConnected(true);micAttempt.current='';
   setNotice('Model applied. Conversation and saved speech retained. Press Resume when ready.');
  }catch(e){if(alive.current){setError('Model application not confirmed. Your speech is retained. '+String(e));}throw e;}
  finally{if(alive.current&&token===intent.current){busyRef.current=false;setBusy(false);}}
 }
 async function resumeSelectedModel(){
  pauseConversation();const token=resumeToken.current;setCheckingModel(true);setError('');
  try{
   const choice=(await modelApi.choice('npc',character.id)).effective;
   if(!alive.current||token!==resumeToken.current)return;
   if(current.current&&!sameModel(current.current.config.model_selection,choice))await applyModel(choice,true);
   if(!alive.current||token!==resumeToken.current)return;
   desiredRun.current=true;uiPausedRef.current=false;setUiPaused(false);micAttempt.current='';setMode('automatic');
   if(current.current&&preparation?.state==='failed')await activate(current.current.conversation_id);
  }catch(e){if(alive.current&&token===resumeToken.current)setError('Could not resume the saved model. '+String(e));}
  finally{if(alive.current)setCheckingModel(false);}
 }
 async function activate(conversationId=chosen.current){
  const token=++intent.current;busyRef.current=true;setBusy(true);setError('');setNotice('');
  try{
   await deactivate();
   const value=await request<Activation>('/api/coordinator/activate',undefined,'POST',{client_id:client.current,command_id:crypto.randomUUID(),selection_sequence:nextSelection(seq.current),character_id:character.id,conversation_id:conversationId});
   if(!alive.current||token!==intent.current){if(value.id)void request(`/api/activations/${value.id}/deactivate`,undefined,'POST',{client_id:client.current});return;}
   if(value.state!=='ready')throw new Error(value.error??'Activation failed. Check the saved profile/voice and retry.');
   sessionStorage.setItem(`rpg:last-activation:${client.current}`,value.id);controllerSuperseded.current=false;pollVersion.current++;current.current=value;setActive(value);cursor.current=0;played.current=new Set(turns.filter(t=>t.audio).map(t=>t.audio!.chunk_id));setConnected(true);setNotice('Activation acknowledged. Waiting for your scene or dialogue.');
  }catch(e){if(alive.current&&token===intent.current){if(simple)pauseConversation();setError(String(e));current.current=null;setActive(null);}}
  finally{if(alive.current&&token===intent.current){busyRef.current=false;setBusy(false);}}
 }
 async function startConversation(){
  void bufferedPlayer().unlock().catch(()=>{});
  if(busy||readOnly||character.archived||!simple&&locked)return;
  const target=simple?(conversations.find(c=>c.id===chosen.current&&!c.archived)?.id??conversations.find(c=>!c.archived)?.id):selected;
  if(target){chosen.current=target;setSelected(target);await activate(target);return;}
  busyRef.current=true;setBusy(true);setError('');
  try{
   const created=await request<Conversation>(`/api/characters/${character.id}/conversations`,undefined,'POST',{title:title.trim()||`Conversation with ${character.name}`.slice(0,160)});
   if(!alive.current)return;
   await refresh();if(!alive.current)return;
   chosen.current=created.id;setSelected(created.id);setTitle('');
   await activate(created.id);
  }catch(e){if(alive.current){if(simple)pauseConversation();setError('Could not start the conversation. '+String(e));}}
  finally{busyRef.current=false;if(alive.current)setBusy(false);}
 }
 async function send(command=pending??{id:crypto.randomUUID(),text:draft,attribution,delivery}){
  const activation=current.current;if(!ready||!activation)return;
  if(simple)setTranscriptOpen(true);
  sessionStorage.setItem(`rpg:pending:${activation.conversation_id}`,JSON.stringify(command));setPending(command);setBusy(true);setError('');
  try{
   if(command.attribution?.role!=='out_of_character'&&(unfinished||playBusy.current))await beginInterrupt();
   const result=await request<Turn>(`/api/activations/${activation.id}/turns`,undefined,'POST',{client_id:client.current,command_id:command.id,text:command.text,attribution:command.attribution??null,...command.delivery});
   if(!alive.current||current.current?.id!==activation.id)return;
   sessionStorage.removeItem(`rpg:pending:${activation.conversation_id}`);
   if(result.activation_id!==activation.id){setPending(null);setNotice(`Previous submission is saved as ${result.state}; no duplicate turn was created.`);return;}
   blockedTurns.current.delete(result.id);autoplayAllowed.current.add(result.id);setPending(null);editing.current=false;text.current='';sessionStorage.removeItem(`rpg:draft:${activation.conversation_id}`);setDraft('');setTurns(rows=>rows.some(t=>t.id===result.id)?rows:[...rows,result]);
  }catch(e){if(alive.current){if(e instanceof ApiError&&e.status<500){sessionStorage.removeItem(`rpg:pending:${activation.conversation_id}`);setPending(null);setError('Submission rejected. Correct the message or resume the conversation and retry. '+String(e));}else setError('Submission not confirmed. Retry pending message to reuse its command ID. '+String(e));}}
  finally{if(alive.current)setBusy(false);}
 }
 async function sendAudio(item:{id:string;blob:Blob;metadata?:Record<string,unknown>}&Partial<OutboxRecording>,activation:Activation){
  const saved:OutboxRecording={...item,client_id:item.client_id??client.current,character_id:item.character_id??character.id,conversation_id:item.conversation_id??activation.conversation_id,origin_activation_id:item.origin_activation_id??activation.id,created_at:item.created_at??Date.now()};
  if(saved.client_id!==client.current||saved.character_id!==character.id||saved.conversation_id!==activation.conversation_id){setError('Resume this recording’s original NPC, conversation and browser session before retrying.');return;}
  const previous=uploadTail.current;let release!:()=>void;uploadTail.current=new Promise<void>(resolve=>{release=resolve;});
  const table=!!saved.metadata;let durable=false;
  if(!table){captureBusy.current=true;setBusy(true);}
  memoryUploads.current.set(saved.id,{item:saved,failed:false});
  if(!table){pendingAudio.current=saved;if(auto.current)auto.current.enabled=false;}setRecording(false);setOutboxRevision(n=>n+1);setError('');
  try{
   await savePendingRecording(saved);durable=true;memoryUploads.current.delete(saved.id);
   if(pendingAudio.current?.id===saved.id)pendingAudio.current=null;
   await reloadOutbox();await previous;await interruptPromise.current;
   const response=await fetch(`/api/activations/${activation.id}/recordings?client_id=${saved.client_id}&command_id=${saved.id}&origin_activation_id=${saved.origin_activation_id}${saved.metadata?`&capture=${encodeURIComponent(JSON.stringify(saved.metadata))}`:''}`,{method:'POST',body:saved.blob,signal:AbortSignal.timeout(20000)});
   if(!response.ok){const error=await response.json();throw new Error(typeof error.detail==='string'?error.detail:'Recording submission failed.');}
   const result=await response.json() as Recording;
   if(result.conversation_id!==saved.conversation_id||(result.character_id&&result.character_id!==saved.character_id)||(result.command_id&&result.command_id!==saved.id))throw new Error('Recording acknowledgement does not match the saved source. Local audio retained.');
   await removePendingRecording(saved.client_id,saved.id);await reloadOutbox();
   if(alive.current&&current.current?.id===activation.id){
    if(result.state!=='submitted'&&result.state!=='cancelled'){chosenCapture.current=result.id;try{sessionStorage.setItem(`rpg:pending-capture:${saved.conversation_id}:${saved.client_id}`,result.id);}catch{}captureRef.current=result;setCapture(result);captureText.current=result.state==='review'?result.review_text:'';setTranscript(captureText.current);}
    setNotice(result.state==='submitted'?'This recording was already submitted; no duplicate turn was created.':'Recording saved by the PC. Processing the complete utterance…');
   }
  }catch(e){if(!durable){pendingAudio.current=saved;memoryUploads.current.set(saved.id,{item:saved,failed:true});}if(alive.current&&current.current?.id===activation.id)setError((durable?'Audio saved locally. Retry from Pending recording uploads with the same command identity. ':'Audio could not be saved locally. Keep this tab open; download or retry the recording. ')+String(e));}
  finally{await previous;release();if(!table)captureBusy.current=false;if(alive.current){setOutboxRevision(n=>n+1);if(current.current?.id===activation.id&&!table)setBusy(false);}}
 }
 function downloadRecording(item:OutboxRecording){const url=URL.createObjectURL(item.blob),link=document.createElement('a');link.href=url;link.download=`rpg-recording-${item.id}${item.blob.type.includes('wav')?'.wav':'.audio'}`;link.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}
 async function resumeRecorderSession(item:OutboxRecording){
  setBusy(true);setError('');
  try{await deactivate();const source=await request<CharacterRecord>(`/api/characters/${item.character_id}`);localStorage.setItem('rpg:last-campaign',source.campaign_id);sessionStorage.setItem('rpg:client',item.client_id);sessionStorage.setItem('rpg:recover-character',item.character_id);sessionStorage.setItem('rpg:recover-conversation',item.conversation_id);location.reload();}
  catch(e){setError('Cannot reopen the original context. The saved audio is still available to download. '+String(e));setBusy(false);}
 }
 function captureMetadata(source:string,clock?:CaptureClock){
  if(!captureTable.current)return undefined;
  captureSequence.current=Math.max(captureSequence.current+1,Date.now(),captureMulti.current?(captureChain.current.previous??0)+1:0);
  let chain:Record<string,unknown>={};
  if(captureMulti.current){
   chain={chain_id:captureChain.current.id,previous_sequence:captureChain.current.previous};captureChain.current.previous=captureSequence.current;
   try{sessionStorage.setItem(captureChain.current.key,JSON.stringify({id:captureChain.current.id,previous:captureChain.current.previous,conversation_id:current.current?.conversation_id}));}catch{}
  }
  return {table_session_id:captureTable.current,sequence:captureSequence.current,source,...(simple&&!captureRepair.current?{detect_speakers:true,...captureChoice.current}:{}),...capturePlayback.current,...(clock?{frame_clock:clock}:{}),...(captureMulti.current?{multi_speaker:true,...chain}:{}),...(captureRepair.current?{repair:{...captureRepair.current}}:{})};
 }
 function snapshotPlayback(repair?:CaptureRepair,repairTable?:string){
  try{captureChoice.current=simple&&!repair?capturedChoice(quickSpeakerRef.current,players,recognitionRef.current):{};}
  catch(e){captureChoice.current={recognition_modes:{single:false,multiple:false}};setError('Player assignment changed. This recording will ask who spoke. '+String(e));}
  captureRepair.current=repair??null;captureTable.current=repair?repairTable??null:tableRef.current.enabled?tableRef.current.id:null;captureMulti.current=!!repair||tableRef.current.multi;
  if(captureMulti.current){const key=`rpg:capture-chain:${current.current?.id}:${captureTable.current}`;if(captureChain.current.key!==key){let saved;try{saved=JSON.parse(sessionStorage.getItem(key)??'null');}catch{}captureChain.current={key,id:typeof saved?.id==='string'?saved.id:crypto.randomUUID(),previous:typeof saved?.previous==='number'?saved.previous:null};}}
  const clip=envelope.current;capturePlayback.current={playback_active:playBusy.current||performance.now()<echoUntil.current,...(clip?{playback_chunk_id:clip.chunk_id,playback_seconds:envelope.current?.stream_segment_id?bufferedStatus.current.seconds:player.current?.currentTime??0}:{})};
 }
 function beginInterrupt(force=false){
  const activation=current.current;if(!activation||!force&&attributionRef.current?.role==='out_of_character')return Promise.resolve();
  for(const id of autoplayAllowed.current)blockedTurns.current.add(id);
  stopOutput();
  interruptPromise.current=request(`/api/activations/${activation.id}/interrupt`,undefined,'POST',{client_id:client.current,command_id:crypto.randomUUID()});
  void interruptPromise.current.catch(e=>{if(alive.current&&current.current?.id===activation.id)setError('Interruption not confirmed. '+String(e));});
  return interruptPromise.current;
 }
 function pauseForSourcePlayback(event?:{currentTarget:HTMLAudioElement}){
  // Preserve any in-flight table PCM prefix before reference playback takes
  // the microphone/output. This is a deliberate GM playback control, including
  // when the current Speak as selection is OOC.
  auto.current?.send(true);pcmManual.current?.finish(true);stopInput();stopReferenceAudio(event?.currentTarget);void beginInterrupt(true);
 }
 async function acceptSpeakerGroup(source:Recording,members:GroupContribution[]){
  const activation=current.current;if(!activation||captureBusy.current)return false;
  captureBusy.current=true;setBusy(true);setError('');stopReferenceAudio();
  const key=`rpg:multi-speaker-submit:${source.id}:${source.analysis!.id}`;
  let command='';
  try{
   let saved=JSON.parse(sessionStorage.getItem(key)??'null');
   if(!saved){saved={activation_id:activation.id,body:{client_id:client.current,command_id:crypto.randomUUID(),members}};sessionStorage.setItem(key,JSON.stringify(saved));}
   command=saved.body.command_id;
   const result=await request<Turn>(`/api/activations/${saved.activation_id}/input-groups`,undefined,'POST',saved.body);
   if(!alive.current||current.current?.id!==activation.id)return false;
   if(result.activation_id===activation.id){blockedTurns.current.delete(result.id);autoplayAllowed.current.add(result.id);}
   setTurns(rows=>rows.some(t=>t.id===result.id)?rows.map(t=>t.id===result.id?result:t):[...rows,result]);
   sessionStorage.removeItem(key);captureRef.current=null;setCapture(null);setTranscript('');setNotice('All speaker contributions submitted together.');return true;
  }catch(e){if(confirmedSpeech.current.has(command))return true;if(e instanceof ApiError&&e.status<500)sessionStorage.removeItem(key);if(alive.current)setError('Speech submission not confirmed. Complete multi-speaker speech is saved. '+String(e));return false;}
  finally{captureBusy.current=false;if(alive.current)setBusy(false);}
 }
 async function acceptCapture(recording=captureRef.current,corrected=captureText.current,useSuggestion=false,closeNow=true,override?:TableSelection|null){
  const activation=current.current;if(!recording||!activation||!corrected.trim())return;
  captureBusy.current=true;setBusy(true);setError('');
  const key=`rpg:record-submit:${recording.id}`;let command=sessionStorage.getItem(key);if(!command){command=crypto.randomUUID();sessionStorage.setItem(key,command);}
  const speakerKey=`rpg:record-attribution:${recording.id}`;const savedSpeaker=sessionStorage.getItem(speakerKey);const selectedSpeaker=savedSpeaker?JSON.parse(savedSpeaker):override!==undefined?override:attributionRef.current;sessionStorage.setItem(speakerKey,JSON.stringify(selectedSpeaker));
  const frozenKey=`rpg:voice-first-submit:${recording.id}`;
  try{
   if(recording.speaker&&!useSuggestion&&!selectedSpeaker&&override===undefined&&!sessionStorage.getItem(frozenKey))throw new Error('Choose who spoke, or use the detected speaker.');
   if((useSuggestion?recording.speaker?.decision.suggested_selection?.role:selectedSpeaker?.role)!=='out_of_character'&&(unfinishedRef.current||playBusy.current))await beginInterrupt();
   const deliveryKey=`rpg:record-delivery:${recording.id}`;let deliverySnapshot=sessionStorage.getItem(deliveryKey);if(!deliverySnapshot){deliverySnapshot=JSON.stringify({...deliveryRef.current,...(!closeNow?{close_now:false}:{})});sessionStorage.setItem(deliveryKey,deliverySnapshot);}
   let body={client_id:client.current,command_id:command,text:corrected,attribution:useSuggestion?null:selectedSpeaker,use_speaker_suggestion:useSuggestion,expected_speaker_version:useSuggestion?recording.speaker?.version:null,...JSON.parse(deliverySnapshot)};
   if(simple){const saved=sessionStorage.getItem(frozenKey);if(saved)body=JSON.parse(saved);else sessionStorage.setItem(frozenKey,JSON.stringify(body));}
   const result=await request<Turn>(`/api/activations/${activation.id}/recordings/${recording.id}/submit`,undefined,'POST',body);
   if(!alive.current||current.current?.id!==activation.id)return;
   blockedTurns.current.delete(result.id);autoplayAllowed.current.add(result.id);setTurns(rows=>rows.some(t=>t.id===result.id)?rows.map(t=>t.id===result.id?result:t):[...rows,result]);captureRef.current=null;setCapture(null);setTranscript('');sessionStorage.removeItem(`rpg:transcript:${recording.id}`);sessionStorage.removeItem(frozenKey);setNotice('Complete transcript submitted.');return true;
  }catch(e){if(simple&&confirmedSpeech.current.has(command))return true;if(e instanceof ApiError&&e.status<500){sessionStorage.removeItem(speakerKey);sessionStorage.removeItem(key);sessionStorage.removeItem(`rpg:record-delivery:${recording.id}`);sessionStorage.removeItem(frozenKey);}if(alive.current)setError('Speech submission not confirmed. Check the speaker and retry confirmation. '+String(e));return false;}
  finally{captureBusy.current=false;if(alive.current)setBusy(false);}
 }
 async function startAutomatic(){
  if(referenceAudioActive()){setError('Pause source playback before starting the microphone.');return;}
  const activation=current.current;if(!ready||!activation)return;
  if(pendingAudio.current||localQueued>=OUTBOX_LIMIT){setError('Recover or download the pending audio before starting another recording.');return;}
  stopInput();setError('');setMicStarting(true);const token=++recordToken.current;
  const microphone=new AutomaticMicrophone({...defaultEndpoint,silenceMs:options.current.silence,threshold:options.current.threshold},()=>{
   if(!alive.current||current.current?.id!==activation.id)return;
   snapshotPlayback();setRecording(true);void beginInterrupt();
  },(blob,clock)=>{
   if(!alive.current||current.current?.id!==activation.id)return;
   if(!tableRef.current.enabled)microphone.enabled=false;void sendAudio({id:crypto.randomUUID(),blob,metadata:captureMetadata('automatic',clock)},activation);
  },setLevel,error=>{if(alive.current){if(simple)pauseConversation();setListening(false);setRecording(false);setLevel(0);setError(error.message+' Press Resume to try again.');}});
  auto.current=microphone;
  try{await microphone.start();if(alive.current&&token===recordToken.current){setListening(true);setMicStarting(false);setNotice('Listening. Speak all sentences, then pause or press Send speech.');}}
  catch(e){if(alive.current&&token===recordToken.current&&current.current?.id===activation.id){if(simple){desiredRun.current=false;uiPausedRef.current=true;setUiPaused(true);}setMicStarting(false);setError('Automatic microphone could not start. Check browser microphone permission and try Start listening again, or use Record speech or typed input. '+String(e));}}
 }
 async function record(requireHeld=false,repair?:CaptureRepair,repairTable?:string){
  if(referenceAudioActive()){setError('Pause source playback before recording.');return;}
  const activation=current.current;if(!ready||!activation)return;
  if(pendingAudio.current||localQueued>=OUTBOX_LIMIT){setError('Recover or download the pending audio before starting another recording.');return;}
  snapshotPlayback(repair,repairTable);if(attributionRef.current?.role==='out_of_character')stopInput();else stopMedia();void beginInterrupt();const token=++recordToken.current;setError('');setMicStarting(true);
  if(tableRef.current.enabled||repair){
   const microphone=new EnrollmentMicrophone((blob,clock)=>{if(alive.current&&token===recordToken.current&&current.current?.id===activation.id){pcmManual.current=null;setRecording(false);void sendAudio({id:crypto.randomUUID(),blob,metadata:captureMetadata(requireHeld?'ptt':'manual',clock)},activation);}},error=>{setRecording(false);setMicStarting(false);setError(error.message);},59000);pcmManual.current=microphone;
   try{await microphone.start();if(!alive.current||token!==recordToken.current||current.current?.id!==activation.id||(requireHeld&&!held.current)){microphone.cancel();return;}setMicStarting(false);setRecording(true);}catch(e){setMicStarting(false);setRecording(false);setError('Microphone could not start. '+String(e));}
   return;
  }
  try{
   const media=await navigator.mediaDevices.getUserMedia(microphoneConstraints());
   if(!alive.current||token!==recordToken.current||current.current?.id!==activation.id||(requireHeld&&!held.current)){media.getTracks().forEach(t=>t.stop());setMicStarting(false);return;}
   stream.current=media;const capture=new MediaRecorder(media),chunks:Blob[]=[];let size=0;recorder.current=capture;
   capture.ondataavailable=event=>{if(event.data.size){size+=event.data.size;chunks.push(event.data);if(size>8*1024*1024&&capture.state!=='inactive')capture.stop();}};
   capture.onstop=()=>{
    media.getTracks().forEach(t=>t.stop());clearTimeout(recordTimer.current);
    if(!alive.current||token!==recordToken.current||current.current?.id!==activation.id)return;
    setRecording(false);stream.current=null;recorder.current=null;
    if(size>8*1024*1024){setError('Recording exceeds 8 MiB. Record a shorter utterance.');return;}
    void sendAudio({id:crypto.randomUUID(),blob:new Blob(chunks,{type:capture.mimeType})},activation);
   };
   capture.onerror=()=>{recordToken.current++;media.getTracks().forEach(t=>t.stop());setRecording(false);setMicStarting(false);setError('Recording failed. Reconnect the microphone and record again, or use typed input.');};
   capture.start(250);setMicStarting(false);setRecording(true);recordTimer.current=setTimeout(()=>{if(capture.state!=='inactive')capture.stop();},59000);
  }catch(e){stream.current?.getTracks().forEach(t=>t.stop());setRecording(false);setMicStarting(false);setError('Microphone could not start. Check browser permission or use typed input. '+String(e));}
 }
 const finishSpeech=()=>{if(auto.current)auto.current.send();else if(pcmManual.current)pcmManual.current.finish();else if(recorder.current?.state==='recording')recorder.current.stop();};
 const releaseHold=()=>{held.current=false;if(pcmManual.current)pcmManual.current.finish();else if(recorder.current?.state==='recording')recorder.current.stop();};
 async function retryReply(turn:Turn,useCurrent=false){
  const activation=current.current;if(!activation)return;if(useCurrent)pauseConversation();pollVersion.current++;busyRef.current=true;setBusy(true);stopOutput();setError('');
  try{
   const choice=useCurrent?(await modelApi.choice('npc',character.id)).effective:undefined;
   if(useCurrent&&!window.confirm(`Retry this saved input using ${modelLabel(choice!)}? ${choice!.mode==='cloud'?'NPC-permitted text will be sent to this cloud provider. ':''}The original attempt remains in history.`))return;
   const key=`rpg:retry:${turn.id}:${turn.attempt??1}${useCurrent?':current:'+JSON.stringify(choice):''}`;let command=sessionStorage.getItem(key);if(!command){command=crypto.randomUUID();sessionStorage.setItem(key,command);}
   const result=await request<Turn>(`/api/activations/${activation.id}/turns/${turn.id}/${useCurrent?'retry-current-model':'retry'}`,undefined,'POST',{client_id:client.current,command_id:command,expected_attempt:turn.attempt??1,...(choice?{expected_selection:choice}:{})});
   if(alive.current&&current.current?.id===activation.id){pollVersion.current++;blockedTurns.current.delete(turn.id);autoplayAllowed.current.add(turn.id);setTurns(rows=>rows.map(t=>t.id===turn.id?result:t));}
  }catch(e){if(alive.current)setError(String(e));}finally{busyRef.current=false;if(alive.current)setBusy(false);}
 }
 async function replayTurn(turn:Turn){
  const activation=current.current;if(!activation)return;stopOutput();
  try{
   const clips=await Promise.all((turn.audio_chunks??(turn.audio?[turn.audio]:[])).map(c=>request<AudioEnvelope>(`/api/activations/${activation.id}/turns/${turn.id}/replay?chunk_id=${c.chunk_id}`,undefined,'POST',{client_id:client.current})));
   if(!alive.current||current.current?.id!==activation.id)return;
   audioQueue.current=clips.filter(c=>acceptsAudio(c,current.current,turns));pumpAudio();
  }catch(e){if(alive.current)setPlaybackError('Replay unavailable. Retry the reply. '+String(e));}
 }
 const change=async(id:string)=>{if(simple)pauseConversation();intent.current++;busyRef.current=false;setBusy(false);await deactivate();editing.current=false;chosen.current=id;setSelected(id);setTurns([]);setPending(null);pendingAudio.current=null;await refresh();};
 async function deleteConversation(){
  if(!conv||readOnly||busyRef.current)return;
  const target=conv;
  let impact:DeletionImpact;
  try{impact=await request<DeletionImpact>(`/api/conversations/${target.id}/identity-impact`);setDeletionImpact(impact);}catch(e){setError('Could not inspect acquaintance dependencies. '+String(e));return;}
  if(impact.requires_policy&&!deleteIdentityPolicy){setError('Review the NPC name evidence below and choose whether to keep its archived receipts or withdraw those claims before deleting.');return;}
  const identityNotice=impact.requires_policy?`\n\nName evidence: ${impact.name_claims.map(c=>`${c.npc_name}: ${c.name}`).join('; ')}.\nChosen policy: ${deleteIdentityPolicy==='keep'?'Keep acquaintance with archived receipts.':'Withdraw claims from this source.'}`:'';
  if(!window.confirm(`Permanently delete "${target.title}"?\n\nThis removes its transcript, drafts, recordings and generated speech. This cannot be undone. Your character profile and voice preset are kept.${identityNotice}`))return;
  if(simple)pauseConversation();intent.current++;pollVersion.current++;busyRef.current=true;setBusy(true);setError('');setNotice('');
  try{
   await deactivate();
   await uploadTail.current;
   const result=await request<{deleted:boolean;cleanup_pending:number}>(`/api/conversations/${target.id}`,undefined,'DELETE',{expected_version:target.version,...(deleteIdentityPolicy?{identity_policy:deleteIdentityPolicy}:{}),expected_identity_etag:impact.expected_etag});
   let browserCleanup='';try{for(const item of await pendingRecordings())if(item.conversation_id===target.id)await removePendingRecording(item.client_id,item.id);await reloadOutbox();}catch{browserCleanup=' Browser audio storage could not be checked; inspect saved uploads separately.';}
   for(const [id,value] of memoryUploads.current)if(value.item.conversation_id===target.id)memoryUploads.current.delete(id);
   sessionStorage.removeItem(`rpg:draft:${target.id}`);sessionStorage.removeItem(`rpg:pending:${target.id}`);
   sessionStorage.removeItem(`rpg:group-draft:${target.id}`);sessionStorage.removeItem(`rpg:reply-command:${target.id}`);
   for(let i=sessionStorage.length-1;i>=0;i--){const key=sessionStorage.key(i);if(key?.startsWith(`rpg:pending-capture:${target.id}:`)||key?.startsWith(`rpg:capture-recovery-commit:${target.id}:`)||key?.startsWith(`rpg:recorder-handoff:${target.id}:`)||key?.startsWith(`rpg:recording-group:${target.id}:`)||key?.startsWith(`rpg:source-recovery:${target.id}:`)||key?.startsWith(`rpg:frame-review:${target.id}:`))sessionStorage.removeItem(key);else if(key?.startsWith('rpg:capture-chain:')){try{if(JSON.parse(sessionStorage.getItem(key)??'null')?.conversation_id===target.id)sessionStorage.removeItem(key);}catch{}}}
   for(const turn of turns){
    sessionStorage.removeItem(`rpg:group-correction:${turn.id}`);sessionStorage.removeItem(`rpg:input-correction:${turn.id}`);
    for(let i=sessionStorage.length-1;i>=0;i--){const key=sessionStorage.key(i);if(key?.startsWith(`rpg:retry:${turn.id}:`))sessionStorage.removeItem(key);}
   }
   if(captureRef.current)sessionStorage.removeItem(`rpg:transcript:${captureRef.current.id}`);
   if(!alive.current)return;
   editing.current=false;text.current='';chosen.current='';setSelected('');setDraft('');setTurns([]);setSummary('');setPending(null);pendingAudio.current=null;
   captureRef.current=null;captureText.current='';setCapture(null);setTranscript('');autoplayAllowed.current.clear();played.current.clear();setPlaybackError('');
   await refresh();
   if(alive.current)setNotice((result.cleanup_pending?`Deleted "${target.title}". ${result.cleanup_pending} audio file(s) could not be removed from disk because they are unavailable or locked.`:`Deleted "${target.title}".`)+browserCleanup);
  }catch(e){if(alive.current){setError(String(e));if(e instanceof ApiError&&e.status===409)await refresh().catch(()=>{});}}
  finally{pollVersion.current++;busyRef.current=false;if(alive.current)setBusy(false);}
 }
 useEffect(()=>{
  if(!simple||!playRequest)return;
  quickSpeakerRef.current='auto';setQuickSpeaker('auto');
  if(current.current?.config.model_selection){void resumeSelectedModel();return;}
  desiredRun.current=true;uiPausedRef.current=false;setUiPaused(false);micAttempt.current='';setMode('automatic');
 },[simple,playRequest]);
 useEffect(()=>{
  if(!simple||!playRequest||!conversationsLoaded||!desiredRun.current||startAttempt.current===playRequest)return;
  startAttempt.current=playRequest;
  if(!current.current)void startConversation();
  else if(preparation?.state==='failed')void activate(current.current.conversation_id);
 },[simple,playRequest,conversationsLoaded,selected,uiPaused]);
 useEffect(()=>{
  if(!simple||!desiredRun.current||uiPaused||!ready)return;
  resumePlayback();
  const attempt=`${active?.id}:${playRequest}`;
  if(!listeningBlocker&&!pendingSpeakerCorrection&&!speakerSetupPending&&!speakerSetupError&&!listening&&!micStarting&&!recording&&micAttempt.current!==attempt){micAttempt.current=attempt;void startAutomatic();}
 },[simple,ready,uiPaused,playRequest,listeningBlocker,listening,micStarting,recording,recognizePlayers,tableSessionId,speakerAnalysis,multiSpeaker,speakerSetupPending,speakerSetupError,pendingSpeakerCorrection]);
 useEffect(()=>{if(simple&&preparation?.state==='failed'&&desiredRun.current){desiredRun.current=false;uiPausedRef.current=true;setUiPaused(true);setError('Local engines could not prepare. '+preparation.detail+' Use Play to retry.');}},[simple,preparation?.state,preparation?.detail]);
 useEffect(()=>{if(selected)try{localStorage.setItem(`rpg:last-conversation:${character.id}`,selected);}catch{}},[selected,character.id]);
 const complexCapture=!!capture&&(!!capture.analysis||!!capture.repair_for||capture.source_frames?.eligible===false||capture.source_frames?.state==='unverifiable_manual_review'||capture.source_recovery?.eligible===false);
 const waitingForSpeaker=!!capture&&capture.state==='review';
 const lastVoiceTurn=[...turns].reverse().find(t=>t.input_kind?.includes('audio'));
 const lastFailed=turns.at(-1)?.state==='failed'?turns.at(-1):undefined;
 useEffect(()=>{if(!simple||character.voice_revision_id)return;const reply=turns.at(-1);if(reply?.assistant_text&&!displayedTextReplies.current.has(`${reply.id}:${reply.attempt??1}`)){displayedTextReplies.current.add(`${reply.id}:${reply.attempt??1}`);setTranscriptOpen(true);}},[simple,character.voice_revision_id,turns]);
 const voiceDetail=uiPaused?'Paused · microphone off':speakerSetupError?'Players could not load. Open Players and retry.':!connected?'Reconnecting to the PC…':!ready?'Preparing local engines…':speakerSetupPending?'Loading campaign players…':micStarting?'Allow microphone access in your browser…':pendingSpeakerCorrection?'Confirm the saved speaker correction':recording?'Listening · receiving speech…':playing?`${character.name} is speaking…`:capture?.state==='failed'?'Saved speech needs recovery':waitingForSpeaker?'Waiting for speaker confirmation':capture||localQueued?'Transcribing & identifying speaker…':busy||unfinished?'Thinking…':listening?'Listening · microphone on':'Microphone off · press Pause, then Resume to retry';
 useEffect(()=>{onStatus?.({characterId:character.id,paused:uiPaused,listening,playing,starting:!uiPaused&&(!ready||micStarting),ready,detail:simple?voiceDetail:undefined});},[character.id,uiPaused,listening,playing,ready,micStarting,onStatus,simple,voiceDetail]);
 return <section className={`panel conversation-workspace${simple?' simple-conversation voice-first'+(capture?.analysis?' reviewing-speech':''):''}${advanced?' show-advanced':''}`} aria-labelledby="conversation-heading">
  {simple?<><div className="voice-first-toolbar"><span>Conversation</span><div><button className="text-button" onClick={toggleHistory}>History</button><button className="text-button" onClick={()=>{pauseConversation();setAdvanced(true);}}>Options</button></div></div>
   <div className="voice-first-focus"><div className="voice-first-portrait" aria-hidden="true">{character.portrait_url?<img src={character.portrait_url} alt=""/>:initials(character.name)}</div><h1 id="conversation-heading">{character.name}</h1><p>You set the scene. {character.name.split(' ')[0]} waits for you.</p>
    <QuickStartControls players={players} choice={quickSpeaker} paused={uiPaused} disabled={readOnly||character.archived||!conversationsLoaded||checkingModel} starting={!ready||micStarting} modes={recognitionModes} onToggle={toggleVoice} onChoice={chooseQuickSpeaker} onModes={setRecognitionModes} review={capture?.analysis&&active&&!capture.repair_for&&capture.source_frames?.eligible!==false&&capture.source_recovery?.eligible!==false?<MultiSpeakerTranscript key={capture.analysis.id} recording={capture} players={players} activationId={active.id} clientId={client.current} npcName={character.name} disabled={!ready||busy||readOnly} onSend={members=>acceptSpeakerGroup(capture,members)} onPlay={audio=>pauseForSourcePlayback({currentTarget:audio})} onRepeat={()=>{if(capture.speaker?.capture.table_session_id&&window.confirm('Repeat this complete recording, one person at a time? The original stays saved.'))void record(false,{recording_id:capture.id,reason:'Repeat unclear speech from the simplified review',confirm:true},capture.speaker.capture.table_session_id);}}/>:undefined} feedback={lastVoiceTurn?.input_group&&!capture?<GroupSpeakerSummary turn={lastVoiceTurn} onShow={()=>setTranscriptOpen(true)}/>:<SpeakerFeedback players={players} capture={capture} last={lastVoiceTurn} pendingCorrection={pendingSpeakerCorrection} receiving={recording} uploading={localQueued>0} paused={uiPaused} review={reviewBeforeSend} disabled={!ready||busy||readOnly} complex={complexCapture} autoMatches={autoSubmitMatches} confirmationFailed={error.startsWith('Speech submission not confirmed.')} onConfirm={confirmSpeaker} onCorrect={correctSpeaker} onPause={pauseConversation} onReview={()=>{pauseConversation();setRecoveryOpen(true);}} onPlayers={onPlayers}/>}/>
    <div className={`voice-first-status${recording?' receiving':''}`} role="status" aria-live="polite"><span aria-hidden="true">●</span>{voiceDetail}</div><meter className="voice-level" aria-label="Microphone level" min={0} max={0.12} value={Math.min(.12,level)} hidden={!listening||uiPaused}/>
    {recording&&<button onClick={finishSpeech}>Send speech</button>}<p className="voice-first-help">{waitingForSpeaker?'Your speech is saved. Check the speaker lines to continue.':'Speak naturally. Pause to hear the reply.'}</p>
   </div>
   {!character.voice_revision_id&&<p className="field-hint voice-text-only">This NPC has no speaking voice assigned. Replies appear in the conversation below.</p>}
   {speakerSetupError&&<p role="alert" className="error">{speakerSetupError}</p>}
   {lastFailed&&<div className="voice-first-recovery" role="alert">The NPC could not finish its reply. {lastFailed.error}<button disabled={!ready||busy||unfinished} onClick={()=>void retryReply(lastFailed)}>Retry reply</button><button disabled={!active||busy||unfinished} onClick={()=>void retryReply(lastFailed,true)}>Retry with current model</button>{onConfigureModel&&<button onClick={onConfigureModel}>Configure model</button>}</div>}
   {(outbox.length>0||memoryUploads.current.size>0||capture?.state==='failed')&&<button className="voice-first-recovery" onClick={()=>{pauseConversation();setRecoveryOpen(true);}}>Saved speech needs attention · review recording</button>}
   <div className="voice-first-bottom"><button className="text-button" onClick={openTyping}>{typing?'Hide typing':'Type instead'}</button><button className="text-button" onClick={()=>setTranscriptOpen(v=>!v)}>{transcriptOpen?'Hide conversation':'Show conversation'}</button></div>
   <VoiceDialog title="Conversation history" open={historyOpen} onClose={()=>setHistoryOpen(false)}><div ref={setHistoryTarget}/>{turns.length>0&&<details><summary>Models used in this conversation</summary>{turns.map((turn,index)=><div key={turn.id}><p>Reply {index+1}</p><ModelExecutionDetails turnId={turn.id} attempt={turn.attempt??1} state={turn.state}/></div>)}</details>}</VoiceDialog>
   <VoiceDialog title="Conversation options" open={advanced} onClose={()=>setAdvanced(false)}><ConversationModel npcId={character.id} active={active} disabled={busy||readOnly} refreshKey={advanced} onApply={applyModel} onConfigure={onConfigureModel}/><button onClick={onEdit}>Edit NPC</button>{speakerControls}<button onClick={()=>{pauseConversation();setAdvanced(false);setRecoveryOpen(true);}}>Saved speech & recovery</button><div ref={setSettingsTarget}/></VoiceDialog>
   <VoiceDialog title="Saved speech & recovery" open={recoveryOpen} onClose={()=>setRecoveryOpen(false)}><div ref={setRecoveryTarget}/></VoiceDialog>
  </>:<><div className="small-label">CONVERSATION</div><h2 id="conversation-heading">Speak with {character.name}</h2></>}
  {!simple&&attribution&&<p className="draft-notice">Manual table speaker selected · {roleName(attribution.role)}. Audio transcripts require review; private roster names are not supplied to the NPC.</p>}
  {!simple&&tableSessionId&&<section aria-label="Table speaker recognition"><label className="checkbox"><input type="checkbox" checked={speakerAnalysis} disabled={recording||listening||micStarting} onChange={e=>{setSpeakerAnalysis(e.target.checked);setAutoSubmitMatches(false);}}/>Identify speakers for this table · review before sending</label><p className="field-hint">{tableAnalysis?`Private local voice analysis runs alongside transcription. ${captureCount} capture(s) awaiting review. Unknown/ambiguous speech needs a GM choice; room-speaker capture pauses during NPC playback. ${multiSpeaker?'Multi-speaker recordings require complete source-word review before sending.':'Use one speaker per recording, or enable multi-speaker recording review below.'}`:'Enable to use enrolled/calibrated voices. Manual speaker selection and typed dialogue remain available.'} Real-table recognition accuracy is not yet validated.</p>{tableAnalysis&&<label className="checkbox"><input type="checkbox" checked={multiSpeaker} disabled={recording||listening||micStarting} onChange={e=>{setMultiSpeaker(e.target.checked);setAutoSubmitMatches(false);}}/>Multi-speaker recording review · keep every word and assign each voice</label>}{tableAnalysis&&multiSpeaker&&<p className="field-hint">Review boundaries, overlap and each speaker before sending. Segmentation is experimental and can miss voice changes; split/merge the original words manually when needed. Automatic sending is disabled in this mode.</p>}{tableAnalysis&&!multiSpeaker&&<label className="checkbox"><input type="checkbox" checked={autoSubmitMatches} onChange={e=>setAutoSubmitMatches(e.target.checked)}/>Automatically send clear enrolled-speaker matches · experimental. Unknowns always require review; clear the manual Speak as selection to use this option.</label>}</section>}
  <p className="field-hint">Conversation language: {languageName(active?.config.preferences?.language??character.effective_preferences?.language)}</p>
  
  <ToolSlot simple={simple} target={settingsTarget}><details className="delivery-options"><summary>Scene &amp; who can hear</summary><InputDelivery campaignId={character.campaign_id} npcId={character.id} sessionId={tableSessionId} value={delivery} onChange={setDelivery} disabled={busy||recording||listening||readOnly}/></details></ToolSlot>
  <p className={`activation-banner${simple?' compact-status':''}`} role="status">{ready?`Active: ${character.name} · ${conv?.title??'Conversation'} · profile v${active.config.profile_revision}`:acknowledged?`${preparation?.state==='failed'?'Recovery needed':'Preparing engines'} · ${preparation?.detail??'Waiting for local engines…'}`:busy?'Switching — input paused':`Inactive: ${character.name}. Resume a conversation before speaking.`}</p>
  {error&&<p className="error" role="alert">{error}</p>}<ToolSlot simple={simple} target={settingsTarget}>{notice&&<p role="status">{notice}</p>}</ToolSlot>
  <ToolSlot simple={simple} target={recoveryTarget}>{(outbox.length>0||memoryUploads.current.size>0)&&<section className="transcript-review" aria-label="Pending recording uploads"><h3>Pending recording uploads</h3><p>Audio below is saved in this browser until the PC acknowledges it. Resume its original NPC, conversation and browser session before retrying. A full queue pauses capture.</p>
   {outbox.map(item=><div key={`${item.client_id}:${item.id}`} data-upload-id={item.id}><p>{item.character_id===character.id?character.name:'Other NPC'} · {conversations.find(c=>c.id===item.conversation_id)?.title??item.conversation_id.slice(0,8)} · {(item.blob.size/1024).toFixed(0)} KiB · {new Date(item.created_at).toLocaleTimeString()}</p>
    <button disabled={!ready||busy||item.client_id!==client.current||item.character_id!==character.id||item.conversation_id!==active?.conversation_id} onClick={()=>void sendAudio(item,current.current!)}>Retry saved upload</button><button disabled={busy} onClick={()=>void resumeRecorderSession(item)}>Reopen original recorder session</button><button onClick={()=>downloadRecording(item)}>Download saved recording</button><button disabled={busy} onClick={()=>{if(window.confirm('Discard this browser’s saved audio? The PC has not confirmed this upload. This cannot be undone.'))void removePendingRecording(item.client_id,item.id).then(reloadOutbox).catch(e=>setError(String(e)));}}>Discard saved upload</button>
   </div>)}
   {[...memoryUploads.current.values()].filter(row=>!outbox.some(item=>item.id===row.item.id)).map(({item,failed})=><p key={item.id} role={failed?'alert':'status'}>{failed?'This recording is only in memory. Keep the tab open.':'Saving audio in this browser… Keep the tab open until saved.'} {failed&&outboxError}<button onClick={()=>downloadRecording(item)}>Download unsaved recording</button>{failed&&<><button disabled={!ready||item.client_id!==client.current||item.conversation_id!==active?.conversation_id} onClick={()=>void sendAudio(item,current.current!)}>Retry saving recording</button><button onClick={()=>{if(window.confirm('Discard this unsaved recording? It has not been acknowledged.')){memoryUploads.current.delete(item.id);if(pendingAudio.current?.id===item.id)pendingAudio.current=null;setOutboxRevision(n=>n+1);}}}>Discard unsaved recording</button></>}</p>)}
  </section>}</ToolSlot>
  <ToolSlot simple={simple} target={historyTarget}><details className="conversation-history" open={true}><summary onClick={e=>{if(simple){e.preventDefault();toggleHistory();}}}>Conversation history</summary>
  <label>Saved conversation<select aria-label="Saved conversation" value={selected} disabled={busy} onChange={e=>void change(e.target.value).then(()=>{if(simple)setHistoryOpen(false);}).catch(e=>setError(String(e)))}><option value="">Choose a conversation</option>{conversations.map(c=><option key={c.id} value={c.id}>{c.title}{c.archived?' · archived':''}</option>)}</select></label>
  <div className="new-conversation"><label>New conversation title<input maxLength={160} value={title} onChange={e=>setTitle(e.target.value)}/></label><button disabled={busy||readOnly||character.archived||(!simple&&!title.trim())} onClick={()=>void (async()=>{if(simple)pauseConversation();const created=await request<Conversation>(`/api/characters/${character.id}/conversations`,undefined,'POST',{title:title.trim()||`Conversation with ${character.name}`.slice(0,160)});await change(created.id);setTitle('');if(simple)setHistoryOpen(false);})().catch(e=>setError(String(e)))}>New conversation</button></div>
  <details className="history-more" open={!simple}><summary hidden={!simple}>More history options</summary>
  <div className="button-row"><button className="primary" disabled={!selected||locked||busy} onClick={()=>{if(simple){desiredRun.current=true;uiPausedRef.current=false;setUiPaused(false);micAttempt.current='';setMode('automatic');}void activate();}}>{active?'Reapply saved configuration':'Resume conversation'}</button><button disabled={!active||busy} onClick={()=>{if(simple)pauseConversation();void deactivate().catch(e=>setError(String(e)));}}>Suspend conversation</button>
   <button disabled={!active||busy||recording||listening||preparation?.state==='loading'} onClick={()=>void request<{state:string;detail:string}>(`/api/activations/${active!.id}/prepare`,undefined,'POST',{client_id:client.current}).then(value=>{setWorker(old=>old?{...old,preparations:{...old.preparations,[active!.id]:value}}:old);setNotice('Preparing local engines…');}).catch(e=>setError(String(e)))}>Prepare / recover engines</button>
   {character.has_draft&&<button disabled={!active||busy||locked} onClick={()=>void (async()=>{
    busyRef.current=true;setBusy(true);pollVersion.current++;stopMedia();
    try{const result=await request<{activation:Activation;character:CharacterRecord}>(`/api/activations/${active!.id}/apply-profile-draft`,undefined,'POST',{client_id:client.current,expected_character_version:character.version});
     if(!alive.current)return;current.current=result.activation;setActive(result.activation);seq.current=Math.max(seq.current,result.activation.selection_sequence??seq.current+1);sessionStorage.setItem('rpg:selection',String(seq.current));onCharacterChanged?.(result.character);setNotice('Profile draft published and applied at a new safe activation. Earlier turns retain their revisions.');
    }finally{busyRef.current=false;if(alive.current)setBusy(false);}
   })().catch(e=>setError(String(e)))}>Publish and apply profile draft</button>}
   <button disabled={!conv||readOnly||busy} onClick={()=>void (async()=>{await deactivate();await request(`/api/conversations/${conv!.id}`,undefined,'PUT',{title:conv!.title,archived:!conv!.archived,expected_version:conv!.version});await refresh();})().catch(e=>setError(String(e)))}>{conv?.archived?'Restore conversation':'Archive conversation'}</button>
   <button className="delete-conversation" disabled={!conv||readOnly||busy} onClick={()=>void deleteConversation()}>Delete conversation</button>{conv&&<a href={`/api/conversations/${conv.id}/export`} download>Export conversation</a>}</div>
  {conv&&<label>When deleting a conversation that taught names<select aria-label="Acquaintance source deletion" disabled={busy||readOnly} value={deleteIdentityPolicy} onChange={e=>setDeleteIdentityPolicy(e.target.value as ''|'keep'|'retcon')}><option value="">Require an explicit choice if name evidence exists</option><option value="keep">Keep NPC acquaintance with archived source receipts</option><option value="retcon">Withdraw acquaintance learned from this source</option></select></label>}
  {deletionImpact?.requires_policy&&<section aria-label="Acquaintance deletion impact"><h3>NPC name evidence in this conversation</h3><ul>{deletionImpact.name_claims.map(c=><li key={c.event_id}>{c.npc_name}: {c.name}</li>)}</ul><p>Includes the audit of corrected or withdrawn claims. Choose a policy above, then use Delete conversation to review the final confirmation. If the evidence changes, deletion requires a fresh review.</p></section>}
  
  <p className="field-hint">Activation stays silent. Profile and voice revisions are frozen until you resume/reapply. {(active?active.config.voice_revision_id:character.voice_revision_id)?'Voice configured.':'Text-only until a voice is assigned.'}</p>
  {selected&&<ReplyTiming key={selected} conversationId={selected} activation={active} clientId={client.current} disabled={!ready||busy||recording||locked} onBeforeChange={stopOutput} onAnswered={value=>{if(value.activation_id===current.current?.id){blockedTurns.current.delete(value.id);autoplayAllowed.current.add(value.id);setTurns(rows=>rows.some(t=>t.id===value.id)?rows:[...rows,value]);}setNotice('Answering all pending directed contributions.');}}/>}
  {selected&&<RecorderRecovery key={`recorder-recovery:${selected}:${client.current}`} conversationId={selected} activation={acknowledged?active:null} clientId={client.current} disabledReason={recorderHandoffBlocker()} onBeforeTakeover={stopOutput} onRecovered={recoveredRecorder} onLockChange={setHandoffPending}/>}
  {selected&&<OverlapHistory conversationId={selected} turns={turns}/>}
  </details>
  </details></ToolSlot>
  <div className="turn-list" aria-label="Conversation transcript" hidden={simple&&!transcriptOpen}>{turns.map(turn=><article key={turn.id} data-turn-id={turn.id} className={`turn ${turn.state}`}><>{turn.input_kind==='reply_only'?<p className="field-hint">Reply to pending input · no new utterance</p>:turn.input_group?<ol aria-label="Ordered input contributions">{turn.input_group.members.map(m=><li key={m.id}><strong>{m.attribution?`${m.attribution.private.player_label} → ${m.attribution.private.character_name??'Anonymous portrayal'}`:'GM'} · {roleName(m.public.role)}</strong><p>{m.user_text}</p><small>{m.delivery.audible===false?'Inaudible · saved for GM':m.public.role==='out_of_character'?'OOC · saved for GM':`NPC view: ${npcSpeakerName(m.public)}`}</small></li>)}</ol>:<p className="turn-user"><strong>{turn.attribution?`${turn.attribution.private.player_label} → ${turn.attribution.private.character_name??'Anonymous portrayal'} (${roleName(turn.attribution.public.role)})`:'GM'}</strong> {turn.user_text||'Recorded utterance'}</p>}</>{turn.assistant_text&&<p className="turn-assistant"><strong>{character.name}</strong> {turn.assistant_text}</p>}{turn.attribution&&<p className="field-hint">NPC view: {npcSpeakerName(turn.attribution.public)}{turn.reply_to?' · reply addressed to this participant':''}</p>}<small className={turn.error?'turn-error':undefined}>{turn.state} · attempt {turn.attempt??1}{turn.error?` · ${turn.error}`:''}{turn.audio?` · ${turn.playback_complete?'Playback completed':`${turn.played_seconds.toFixed(1)}s played; remainder not confirmed heard`}`:''}</small>{['reviewed_audio','reviewed_audio_group','audio'].includes(turn.input_kind??'')&&<AcceptedSources turn={turn} activation={active} clientId={client.current} ready={ready} onPlaySource={pauseForSourcePlayback}/>} {turn.original_transcript&&<details><summary>Original speech transcript</summary><p>{turn.original_transcript}</p></details>}{turn.audio&&<button disabled={!ready||busy} onClick={()=>void replayTurn(turn)}>Replay reply</button>}{['failed','interrupted'].includes(turn.state)&&<button disabled={!ready||busy||unfinished} onClick={()=>void retryReply(turn)}>Retry reply</button>}{['failed','interrupted'].includes(turn.state)&&<button disabled={!active||busy||unfinished} onClick={()=>void retryReply(turn,true)}>Retry with current model</button>}<ModelExecutionDetails turnId={turn.id} attempt={turn.attempt??1} state={turn.state}/>{turn.input_kind!=='reply_only'&&<button className="turn-correct" disabled={!ready||busy||recording} onClick={()=>{if(simple){pauseConversation();setRecoveryOpen(true);}setCorrecting(old=>old===turn.id?null:turn.id);}}>Correct speaker / transcript</button>}{(turn.attribution_version??1)>1&&<InputCorrectionHistory turnId={turn.id}/>}<p className="field-hint">{turn.context?.input_correction?.mode==='queued_replace'?'Unstarted input corrected in place; original queue position and reply timing retained.':turn.context?.input_correction?'Input corrected. The earlier reply is evidence for GM resolution; Retry reply generates a fresh attempt.':turn.context?.input_correction_dependency?'Earlier input was corrected; resolve this reply under the chosen correction policy.':''}</p>{(turn.attempt??1)>1&&<button onClick={()=>void request<Turn[]>(`/api/turns/${turn.id}/attempts`).then(values=>setSummary(values.map(v=>`Attempt ${v.attempt}: ${v.assistant_text}\n${v.error??''}`).join('\n\n'))).catch(e=>setError(String(e)))}>View earlier attempts</button>}</article>)}{!turns.length&&<p className="muted">No dialogue yet. You establish the scene.</p>}</div>
  <ToolSlot simple={simple} target={recoveryTarget}>{correctionTurn&&active&&(correctionTurn.input_group?<GroupInput key={`${correctionTurn.id}:${correctionTurn.input_group.revision}`} campaignId={character.campaign_id} npcId={character.id} conversationId={selected} sessionId={tableSessionId} activation={active} clientId={client.current} manual={attribution} turn={correctionTurn} disabled={!ready||busy||recording} onPlaySource={pauseForSourcePlayback} onBeforeSubmit={()=>stopForCorrection(correctionTurn)} onSubmitted={value=>appliedCorrection(value,true)} onCancel={()=>setCorrecting(null)}/>:<InputCorrectionEditor key={`${correctionTurn.id}:${correctionTurn.attempt}:${correctionTurn.attribution_version}`} turn={correctionTurn} manual={attribution} activationId={active.id} clientId={client.current} onBeforeApply={()=>stopForCorrection(correctionTurn)} onApplied={value=>appliedCorrection(value)} onCancel={()=>setCorrecting(null)}/>)}</ToolSlot>
  <ToolSlot simple={simple} target={settingsTarget}><details><summary>Earlier context and original transcripts</summary><p>Original transcripts remain in this history. Recaps contain excerpts and source IDs, never approved campaign facts or resolved actions.</p><button disabled={!selected} onClick={()=>void request<{text:string;source_ids:string[]}[]>(`/api/conversations/${selected}/summaries`).then(rows=>setSummary(rows.map(r=>r.text+'\nSources: '+r.source_ids.join(', ')).join('\n\n')||'No summary needed yet.')).catch(e=>setError(String(e)))}>Show context recaps</button>{summary&&<pre className="revision-preview">{summary}</pre>}</details></ToolSlot>
  <ToolSlot simple={simple} target={settingsTarget}><details className="conversation-options" open={true}><summary onClick={e=>{if(simple){e.preventDefault();setAdvanced(v=>!v);}}}>Conversation options</summary>
  {simple&&tableAnalysis&&<section aria-label="Player voice options"><label className="checkbox"><input type="checkbox" checked={multiSpeaker} disabled={recording||listening||micStarting} onChange={e=>{setMultiSpeaker(e.target.checked);setAutoSubmitMatches(false);}}/>Always review detected voices before sending</label>{multiSpeaker?<p className="field-hint">Review every speaker and word before sending. Overlapping voices can need manual correction.</p>:<label className="checkbox"><input type="checkbox" checked={autoSubmitMatches} onChange={e=>setAutoSubmitMatches(e.target.checked)}/>Send clear recognized voices automatically · unknown voices still need your choice</label>}</section>}
  <fieldset className="voice-input-settings"><legend>Voice input</legend>
   {!simple&&!acknowledged&&<div className="voice-start"><button className="primary" disabled={locked||busy} onClick={()=>void startConversation()}>{busy?'Starting conversation…':'Start conversation'}</button><p className="field-hint">{locked?'Restore the archived campaign, character or scene to start.':selected?'Start the selected scene to prepare the microphone and local engines.':'Start creates a new scene for this NPC. No opening dialogue is generated.'}</p></div>}
   {!character.voice_revision_id&&<p className="draft-notice">No NPC voice is assigned. You can speak through the microphone, but replies will be text only. Assign a preset in Character voice for spoken replies.</p>}
   {acknowledged&&!ready&&<p className="field-hint">Voice controls unlock when engine preparation finishes. If preparation fails, use Prepare / recover engines above.</p>}
   {!simple&&<label>Input mode<select value={mode} disabled={recording||listening||micStarting} onChange={e=>setMode(e.target.value as typeof mode)}><option value="automatic">Automatic voice detection</option><option value="ptt">Push to talk</option><option value="manual">Manual recording</option></select></label>}
   <div className="settings-grid"><label>Sentence pause (seconds)<input type="number" min="0.6" max="3.5" step="0.1" value={silence/1000} disabled={listening} onChange={e=>setSilence(Math.max(600,Math.min(3500,Number(e.target.value)*1000)))}/></label><label>Speech threshold<input type="range" min="0.005" max="0.08" step="0.001" value={threshold} disabled={listening} onChange={e=>setThreshold(Number(e.target.value))}/></label><span className="field-hint">Microphone level: {level.toFixed(3)}</span></div>
   {(!simple||!tableAnalysis)&&<label className="checkbox"><input type="checkbox" checked={barge} onChange={e=>setBarge(e.target.checked)}/> Allow speaking to interrupt the NPC</label>}
   <label className="checkbox"><input type="checkbox" checked={reviewBeforeSend||!!attribution} disabled={!!attribution} onChange={e=>setReviewBeforeSend(e.target.checked)}/> Review and correct transcripts before sending</label>
   <p className="field-hint">Use headphones for interruption. Automatic listening keeps 400 ms of pre-roll and waits through your configured sentence pause. Send speech ends the complete utterance immediately.</p>
   {!simple&&mode==='automatic'&&<><button disabled={!!listeningBlocker} aria-describedby="listening-help" onClick={()=>void startAutomatic()}>{listeningLabel}</button><p id="listening-help" className="field-hint" role="status">{listeningBlocker||'Engines ready. Start listening enables your microphone.'}</p></>}
   {!simple&&mode==='ptt'&&<button disabled={referencePlaying||!ready||busy||localQueued>=OUTBOX_LIMIT||!!pendingAudio.current||!!capture&&!tableAnalysis||tableAnalysis&&captureCount+localQueued>=(worker?.queue_limit??4)||(!barge&&unfinished)} onPointerDown={e=>{e.currentTarget.setPointerCapture?.(e.pointerId);held.current=true;void record(true);}} onPointerUp={releaseHold} onPointerCancel={releaseHold} onKeyDown={e=>{if((e.key===' '||e.key==='Enter')&&!e.repeat){e.preventDefault();held.current=true;void record(true);}}} onKeyUp={e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();releaseHold();}}}>Hold to speak</button>}
   {!simple&&(listening||micStarting||recording)&&<button onClick={stopInput}>Stop microphone</button>}
  </fieldset>
  </details></ToolSlot>
  <ToolSlot simple={simple} target={recoveryTarget}>{!!availableCaptures.length&&<label>Pending recording<select aria-label="Pending recording" value={capture?.id??availableCaptures[0].id} onChange={e=>{const value=availableCaptures.find(c=>c.id===e.target.value);if(value){chosenCapture.current=value.id;try{sessionStorage.setItem(`rpg:pending-capture:${value.conversation_id}:${client.current}`,value.id);}catch{}captureRef.current=value;setCapture(value);captureText.current=sessionStorage.getItem(`rpg:transcript:${value.id}`)??value.review_text;setTranscript(captureText.current);}}}>{availableCaptures.map(c=><option key={c.id} value={c.id}>Capture {c.speaker?.capture.sequence??c.id.slice(0,8)} · {c.state}{c.source_recovery&&!c.source_recovery.eligible?` · ${c.source_recovery.state.replaceAll('_',' ')}`:''}</option>)}</select></label>}
  {capture&&<RecordHeldSource key={`repeat:${capture.id}`} source={capture} disabled={!ready||busy||recording||micStarting||localQueued>=OUTBOX_LIMIT||!!pendingAudio.current||availableCaptures.some(c=>!!c.repair_for&&!c.repair_reservation_id&&!['submitted','cancelled'].includes(c.state))} onRecord={(intent,tableId)=>void record(false,intent,tableId)}/>}
  {capture&&active&&capture.source_recovery&&<SourceRecovery key={`source-order:${capture.id}`} recording={capture} activation={active} clientId={client.current} disabled={!ready||busy||recording||listening} onDecided={value=>{const updated={...capture,source_recovery:value};if(captureRef.current?.id===capture.id){captureRef.current=updated;setCapture(updated);}setAvailableCaptures(rows=>rows.map(c=>c.id===updated.id?updated:c));}}/>}
  {capture&&active&&<FrameReview key={`source-frames:${capture.id}`} onPlaySource={pauseForSourcePlayback} recording={capture} activation={active} clientId={client.current} disabled={!ready||busy||recording||listening} onChanged={frames=>{if(captureRef.current?.id===capture.id){const updated={...captureRef.current,source_frames:frames};captureRef.current=updated;setCapture(updated);}}}/>}
  {capture&&<section className="transcript-review" aria-label="Speech transcript review"><h3>{capture.state==='review'?'Complete speech transcript':capture.state==='failed'?'Recording recovery':'Transcribing your utterance…'}</h3>{capture.error&&<p className="error">{capture.error}</p>}{capture.state==='failed'&&<><p>{capture.original_text}</p><button disabled={!ready||busy} onClick={()=>void request(`/api/activations/${active!.id}/recordings/${capture.id}/retry`,undefined,'POST',{client_id:client.current}).then(()=>setNotice('Retrying the saved original recording.')).catch(e=>setError(String(e)))}>Retry saved recording</button></>}{capture.state==='review'&&(capture.analysis&&active?<RecordingGroupReview key={capture.id} recording={capture} activation={active} clientId={client.current} campaignId={character.campaign_id} npcId={character.id} sessionId={tableSessionId} manual={attribution} replacementCandidates={turns} disabled={!ready||busy||recording||listening} onPlaySource={pauseForSourcePlayback} onSubmitted={value=>{if(value.activation_id===current.current?.id){blockedTurns.current.delete(value.id);autoplayAllowed.current.add(value.id);setTurns(rows=>rows.some(t=>t.id===value.id)?rows:[...rows,value]);}if(captureRef.current?.id===capture.id){captureRef.current=null;setCapture(null);setTranscript('');}setNotice('Complete source-word group submitted.');}}/>:<><details><summary>Original recognized text</summary><p>{capture.original_text}</p></details><label>Corrected transcript<textarea aria-label="Corrected transcript" rows={3} maxLength={8000} value={transcript} onChange={e=>{captureText.current=e.target.value;sessionStorage.setItem(`rpg:transcript:${capture.id}`,e.target.value);setTranscript(e.target.value);}}/></label>{capture.speaker&&<section className="draft-notice" aria-label="Detected speaker review"><strong>Private speaker: </strong>{capture.speaker.decision.preview?.private.player_label??capture.speaker.decision.state}{capture.speaker.decision.preview?.private.character_name?` → ${capture.speaker.decision.preview.private.character_name}`:''}<p>{capture.speaker.decision.reason}</p><p>NPC view: {capture.speaker.decision.preview?npcSpeakerName(capture.speaker.decision.preview.public):'Unnamed participant; private roster names are not shared.'}</p>{capture.speaker.decision.suggested_selection&&<button disabled={!ready||busy||!transcript.trim()} onClick={()=>void acceptCapture(capture,transcript,true)}>Use detected speaker &amp; send</button>}</section>}<button className="primary" disabled={!ready||busy||!transcript.trim()||!!capture.speaker&&!attribution} onClick={()=>void acceptCapture(capture,transcript)}>{capture.speaker?'Send with selected manual speaker':'Send transcript'}</button></>)}<button disabled={!active||busy} onClick={()=>void request(`/api/activations/${active!.id}/recordings/${capture.id}/discard`,undefined,'POST',{client_id:client.current}).then(()=>{for(let i=sessionStorage.length-1;i>=0;i--){const key=sessionStorage.key(i);if(key?.startsWith(`rpg:recording-group:${capture.conversation_id}:${capture.id}:`)||key===`rpg:source-recovery:${capture.conversation_id}:${capture.id}`||key===`rpg:frame-review:${capture.conversation_id}:${capture.id}`)sessionStorage.removeItem(key);}captureRef.current=null;setCapture(null);}).catch(e=>setError(String(e)))}>Discard recording</button></section>}
  {selected&&<PendingCaptureRecoveryCommits conversationId={selected} activation={active} clientId={client.current} disabled={!ready||busy||recording||listening||readOnly} activeReservationId={capture?.repair_reservation_id} onSubmitted={value=>{if(value.activation_id===current.current?.id){blockedTurns.current.delete(value.id);autoplayAllowed.current.add(value.id);setTurns(rows=>rows.some(t=>t.id===value.id)?rows:[...rows,value]);}setNotice("Saved whole-recording recovery confirmed; no duplicate source was accepted.");}}/>}
  {selected&&<PendingSourceGroups conversationId={selected} campaignId={character.campaign_id} npcId={character.id} sessionId={tableSessionId} clientId={client.current} activation={active} manual={attribution} activeKey={capture?.analysis&&!capture.repair_reservation_id?`rpg:recording-group:${selected}:${capture.id}:${capture.analysis.id}`:undefined} disabled={!ready||busy||recording||listening||readOnly} onSubmitted={value=>{if(value.activation_id===current.current?.id){blockedTurns.current.delete(value.id);autoplayAllowed.current.add(value.id);setTurns(rows=>rows.some(t=>t.id===value.id)?rows:[...rows,value]);}setNotice('Saved recording group confirmed; no duplicate words were submitted.');}}/>}</ToolSlot>
  <ToolSlot simple={simple} target={settingsTarget}>{selected&&<GroupInput key={`compose:${character.id}:${selected}`} campaignId={character.campaign_id} npcId={character.id} conversationId={selected} sessionId={tableSessionId} activation={active} clientId={client.current} manual={attribution} disabled={!ready||busy||recording||listening||readOnly} onSubmitted={value=>{if(value.activation_id===current.current?.id){blockedTurns.current.delete(value.id);autoplayAllowed.current.add(value.id);setTurns(rows=>rows.some(t=>t.id===value.id)?rows.map(t=>t.id===value.id?value:t):[...rows,value]);}setNotice('Ordered contributions saved together.');}}/>}</ToolSlot>
  <div className="voice-first-composer" hidden={simple&&!typing}><label>Scene or dialogue<textarea aria-label="Scene or dialogue" rows={4} maxLength={8000} disabled={!acknowledged||recording||handoffPending} value={draft} onChange={e=>{editing.current=true;text.current=e.target.value;sessionStorage.setItem(`rpg:draft:${selected}`,e.target.value);setDraft(e.target.value);}}/></label>
  <div className="button-row"><button className="primary" disabled={!ready||busy||recording||!draft.trim()||!!pending} onClick={()=>void send()}>{simple?'Send':'Send message'}</button>
   <ToolSlot simple={simple} target={settingsTarget}><>{!simple&&<button disabled={referencePlaying||!ready||busy||localQueued>=OUTBOX_LIMIT||!!pendingAudio.current||(!barge&&unfinished)||recording||!!capture&&!tableAnalysis||tableAnalysis&&captureCount+localQueued>=(worker?.queue_limit??4)} onClick={()=>void record()}>Record speech</button>}{(!simple||recording)&&<button disabled={!recording} onClick={finishSpeech}>Send speech</button>}</>
   {!simple&&<button disabled={!audio&&!unfinished} onClick={()=>{void beginInterrupt();setNotice('Playback stopped. Unplayed text is not marked heard.');}}>Stop playback</button>}</ToolSlot>
   {pending&&<button disabled={!ready||busy} onClick={()=>void send(pending)}>Retry pending message</button>}
   {pendingAudio.current&&<button disabled={!ready||busy} onClick={()=>void sendAudio(pendingAudio.current!,current.current!)}>Retry recording submission</button>}</div></div>
  <ToolSlot simple={simple} target={settingsTarget}><p className="field-hint" role="status">{micStarting?'Preparing microphone / waiting for permission…':recording?'Recording — finish every sentence, then pause or Send speech. Maximum 59 seconds.':!connected?'Recovery: reconnecting to local coordinator…':preparation?.state==='loading'?preparation.detail:preparation?.state==='failed'?'Recovery needed: '+preparation.detail:playing?'Playing NPC speech':capture?capture.state==='review'?'Review the complete transcript':capture.state==='failed'?'Recording failed. Re-record or use typed input.':'Transcribing the complete utterance…':busy?'Submitting directed input…':unfinished?`Turn ${worker?.phase??'processing'}…`:listening?auto.current?.enabled?'Listening for speech…':'Microphone paused while processing the conversation.':ready?'Ready for directed input. The microphone is off.':'Input paused. Resume the selected NPC to prepare its engines.'}</p></ToolSlot>
  {bufferedView.state==='buffering'&&buffered.current?.hasAudio&&<p role="status" className="field-hint">Preparing NPC speech…</p>}
  {playbackError&&<p className="error" role="alert">{playbackError}<button disabled={!audio} onClick={()=>{if(uiPausedRef.current)return;if(buffered.current?.hasAudio)void buffered.current.resume().catch(e=>setPlaybackError(String(e)));else void player.current?.play().catch(e=>setPlaybackError('Playback failed: '+String(e)));}}>Retry playback</button></p>}
  {audio?.stream_segment_id&&<div role="group" aria-label="Buffered NPC speech" data-playback-state={bufferedView.state} data-played-seconds={bufferedView.seconds} data-underruns={bufferedView.underruns} className="buffered-speech" hidden={simple}>
   <span>{bufferedView.state==='playing'?'Playing NPC speech':bufferedView.state==='paused'?'Speech paused':bufferedView.state==='buffering'?'Buffering speech…':'NPC speech'}</span>
   <button disabled={uiPaused||!buffered.current?.hasAudio} onClick={()=>{if(buffered.current?.isPaused){heldAudio.current=false;void buffered.current.resume().catch(e=>setPlaybackError(String(e)));}else{heldAudio.current=true;buffered.current?.pause();}}}>{bufferedView.state==='paused'?'Resume audio':'Pause audio'}</button>
  </div>}
  <audio ref={player} controls={!simple} hidden={!audio||simple||!!audio.stream_segment_id} src={audio?.stream_segment_id?undefined:audio?.audio_url} aria-label="NPC conversation audio" onPlay={()=>{if(envelope.current?.stream_segment_id)return;if(uiPausedRef.current){player.current?.pause();return;}heldAudio.current=false;playBusy.current=true;setPlaying(true);setPlaybackError('');}} onEnded={()=>{if(envelope.current?.stream_segment_id)return;heldAudio.current=false;receipt(true);echoUntil.current=performance.now()+800;playBusy.current=false;setPlaying(false);pumpAudio();}} onPause={()=>{if(envelope.current?.stream_segment_id)return;receipt();echoUntil.current=performance.now()+800;playBusy.current=false;setPlaying(false);}} onError={()=>setPlaybackError('Audio playback failed. Use Retry playback, Replay reply, or Retry reply if the asset is missing.')}/>
  <ToolSlot simple={simple} target={settingsTarget}><p className="field-hint">Worker: {worker?.phase??'checking'} · queued {worker?.queued??0}/{worker?.queue_limit??4}. Transcription: {worker?.transcription.detail??'not loaded'}. Running obsolete local work keeps its slot until it actually finishes.</p></ToolSlot>
 </section>;
});
