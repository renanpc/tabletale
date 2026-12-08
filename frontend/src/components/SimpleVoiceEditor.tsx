import {useCallback,useEffect,useRef,useState} from 'react';
import {request} from '../api';
import {initials,languageName,type CharacterRecord,type ConversationLanguage} from '../library';
import {uploadReference,terminalJob,type SpeechJob,type VoiceAsset} from '../voices';
import {VoiceEditor} from './VoiceEditor';
import './simpleVoice.css';

interface Choice {id:string;name:string;gender:string}
type Model='kokoro'|'chatterbox'|'qwen3';
interface ModelSetup {state:string;ready:boolean;detail:string}
interface Form {engine:Model;reference_text:string;source:'builtin'|'recording';builtin_voice:string;asset_id:string|null;volume:number;playback_speed:number;automatic_expression:boolean}
interface Setup extends Form {expression_available?:boolean;qwen_setup?:ModelSetup;language:ConversationLanguage;voices:Choice[];asset:VoiceAsset|null;expected_character_version:number;expected_voice_revision_id:string|null}
export function SimpleVoiceEditor({character,readOnly,onAssigned,onDirty,onBusy,onClose}:{character:CharacterRecord;readOnly:boolean;onAssigned:(c:CharacterRecord)=>void;onDirty:(value:boolean)=>void;onBusy?:(value:boolean)=>void;onClose?:()=>void}){
 const [setup,setSetup]=useState<Setup>(),[form,setForm]=useState<Form>(),[baseline,setBaseline]=useState(''),[asset,setAsset]=useState<VoiceAsset|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[job,setJob]=useState<SpeechJob>(),[playing,setPlaying]=useState(false),[advanced,setAdvanced]=useState(false);
 const [modelSetup,setModelSetup]=useState<ModelSetup>(),[transcribing,setTranscribing]=useState(false);
 const transcriptAbort=useRef<AbortController|null>(null);
 const player=useRef<HTMLAudioElement|null>(null),alive=useRef(true),operation=useRef(false),jobId=useRef<string|null>(null),previewAbort=useRef<AbortController|null>(null);
 const surface=useRef<HTMLElement|null>(null);
 const [advancedDirty,setAdvancedDirty]=useState(false);
 const advancedChanged=useCallback((value:boolean)=>{setAdvancedDirty(value);onDirty(value);},[onDirty]);
 const dirty=!!form&&JSON.stringify(form)!==baseline;
 async function load(signal?:AbortSignal){const value=await request<Setup>(`/api/characters/${character.id}/voice-settings`,signal);if(!alive.current||signal?.aborted)return;const next:Form={automatic_expression:value.automatic_expression!==false,engine:value.engine||(value.source==='builtin'?'kokoro':'chatterbox'),reference_text:value.reference_text||'',source:value.source,builtin_voice:value.builtin_voice,asset_id:value.asset_id,volume:value.volume,playback_speed:value.playback_speed};setSetup(value);setModelSetup(value.qwen_setup);setAsset(value.asset);setForm(next);setBaseline(JSON.stringify(next));}
 useEffect(()=>{alive.current=true;const abort=new AbortController();void load(abort.signal).catch(e=>{if(!abort.signal.aborted)setError(String(e));});return()=>{alive.current=false;abort.abort();previewAbort.current?.abort();transcriptAbort.current?.abort();player.current?.pause();if(jobId.current)void request(`/api/speech/jobs/${jobId.current}/cancel`,undefined,'POST').catch(()=>{});};},[character.id]);
 useEffect(()=>{onDirty(dirty);return()=>onDirty(false);},[dirty,onDirty]);
 useEffect(()=>{onBusy?.(busy||transcribing);return()=>onBusy?.(false);},[busy,transcribing,onBusy]);
 function stop(){previewAbort.current?.abort();surface.current?.querySelectorAll('audio').forEach(audio=>audio.pause());player.current?.pause();setPlaying(false);setJob(undefined);if(jobId.current){void request(`/api/speech/jobs/${jobId.current}/cancel`,undefined,'POST').catch(()=>{});jobId.current=null;}}
 function change(values:Partial<Form>){stop();if('engine' in values||'reference_text' in values)transcriptAbort.current?.abort();setForm(f=>f?{...f,...values}:f);setError('');setNotice('');}
 async function run(fn:()=>Promise<void>){if(operation.current)return;operation.current=true;setBusy(true);setError('');try{await fn();}catch(e){if(alive.current&&!(e instanceof DOMException&&e.name==='AbortError'))setError(String(e));}finally{operation.current=false;if(alive.current)setBusy(false);}}
 function body(){if(!setup||!form)throw Error('Voice settings have not loaded.');return {...form,expected_character_version:setup.expected_character_version,expected_voice_revision_id:setup.expected_voice_revision_id};}
 async function transcribe(id:string,signal:AbortSignal){
  setTranscribing(true);setError('');setNotice('');
  try{const result=await request<{asset_id:string;text:string}>(`/api/characters/${character.id}/reference-transcript`,signal,'POST',{asset_id:id});if(!signal.aborted&&alive.current){setForm(f=>f?.asset_id===id?{...f,reference_text:result.text}:f);setNotice('Sample transcribed locally. Check the words before previewing.');}}
  catch(e){if(!signal.aborted&&alive.current)setError(String(e));}
  finally{if(alive.current&&!signal.aborted)setTranscribing(false);}
 }
 function startTranscript(id:string){transcriptAbort.current?.abort();const abort=new AbortController();transcriptAbort.current=abort;void transcribe(id,abort.signal);}
 useEffect(()=>{
  if(form?.engine==='qwen3'&&form.asset_id&&!form.reference_text)startTranscript(form.asset_id);
  return()=>{transcriptAbort.current?.abort();setTranscribing(false);};
 },[form?.engine,form?.asset_id]);
 useEffect(()=>{
  if(modelSetup?.state!=='installing')return;
  const abort=new AbortController();const timer=setInterval(()=>{void request<ModelSetup>('/api/voice-models/qwen3/setup',abort.signal).then(setModelSetup).catch(e=>{if(!abort.signal.aborted)setError(String(e));});},1200);
  return()=>{clearInterval(timer);abort.abort();};
 },[modelSetup?.state]);
 async function preview(){
  if(busy&&job){stop();setNotice('Preview stopped.');return;}
  if(playing){player.current?.pause();setPlaying(false);return;}
  stop();setNotice('');const abort=new AbortController();previewAbort.current=abort;
  await run(async()=>{
   let result=await request<SpeechJob>(`/api/characters/${character.id}/voice-draft-preview`,abort.signal,'POST',body());jobId.current=result.id;
   if(!alive.current||abort.signal.aborted){void request(`/api/speech/jobs/${result.id}/cancel`,undefined,'POST').catch(()=>{});return;}
   setJob(result);
   while(!terminalJob(result.state)){
    await new Promise<void>(resolve=>{const done=()=>{clearTimeout(timer);abort.signal.removeEventListener('abort',done);resolve();};const timer=setTimeout(done,200);abort.signal.addEventListener('abort',done,{once:true});});
    if(abort.signal.aborted||!alive.current)return;
    result=await request<SpeechJob>(`/api/speech/jobs/${result.id}`,abort.signal);if(alive.current)setJob(result);
   }
   if(result.state!=='completed')throw Error(result.error||'Voice preview stopped. Please retry.');
   setNotice('Preview ready. Save voice when you like the result.');
  });
 }
 useEffect(()=>{if(job?.state!=='completed'||!job.audio_url||!player.current)return;const audio=player.current;audio.volume=form?.volume??1;audio.playbackRate=form?.playback_speed??1;void audio.play().then(()=>{if(alive.current)setPlaying(true);}).catch(()=>{if(alive.current)setNotice('Preview ready. Press Play on the audio player to listen.');});},[job?.id,job?.state]);
 if(advanced)return <div><button onClick={()=>{if(advancedDirty&&!window.confirm('Discard unsaved advanced voice edits?'))return;setAdvanced(false);setAdvancedDirty(false);void load().catch(e=>setError(String(e)));}}>← Simple voice setup</button><VoiceEditor character={character} readOnly={readOnly} onAssigned={onAssigned} onDirty={advancedChanged}/></div>;
 if(!setup||!form)return <section className="simple-voice"><h2>{character.name}’s voice</h2>{error?<><p role="alert" className="error">{error}</p><button onClick={()=>void run(()=>load())}>Retry loading voice</button></>:<p role="status">Loading voice…</p>}</section>;
 const valid=form.engine==='kokoro'||!!form.asset_id&&(form.engine!=='qwen3'||!!form.reference_text.trim());
 const pending=busy||transcribing;
 const modelReady=form.engine!=='qwen3'||!!modelSetup?.ready;
 return <section ref={surface} className="simple-voice" aria-label={`${character.name} voice setup`}>
  <header className="simple-voice-header"><span className="simple-voice-avatar" aria-hidden="true">{initials(character.name)}</span><div><h2>{character.name.split(' ')[0]}’s voice</h2><p>{character.name}</p><p className="field-hint">Campaign language: {languageName(setup.language)}</p></div></header>
  <div className="simple-voice-body">
   {error&&<p className="error" role="alert">{error}</p>}
   <fieldset disabled={pending||readOnly}>
    <label>Voice model<select aria-label="Voice model" value={form.engine} onChange={e=>{const engine=e.target.value as Model;change({engine,source:engine==='kokoro'?'builtin':'recording'});}}><option value="qwen3">Qwen3-TTS 0.6B Base</option><option value="kokoro">Kokoro</option><option value="chatterbox">Chatterbox</option></select></label>
    <p className="field-hint">{form.engine==='kokoro'?'Ready-made voices for quick replies.':form.engine==='qwen3'?'Clone a voice from a sample. Uses your graphics card.':'Clone a voice from a sample. Replies take longer.'}</p>
    {form.source==='builtin'?<><div className="simple-voice-choices" role="radiogroup" aria-label="Voice">{setup.voices.map(v=><label key={v.id}><input type="radio" aria-label={`${v.name} ${v.gender}`} name={`simple-voice-${character.id}`} value={v.id} checked={form.builtin_voice===v.id} onChange={()=>change({builtin_voice:v.id})}/><strong>{v.name}</strong><span>{v.gender}</span></label>)}</div><p className="field-hint">Quick replies. No recording needed.</p></>:<div className="simple-voice-reference"><label>Voice sample<input type="file" accept="audio/*,.wav,.mp3,.ogg,.flac" onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;stop();void run(async()=>{if(file.size>25*1024*1024)throw Error('Choose a recording smaller than 25 MiB.');const result=await uploadReference(character.campaign_id,file,'0','');if(alive.current){setAsset(result);setForm(f=>f?{...f,asset_id:result.id,reference_text:''}:f);setNotice('Recording ready. Preview the voice before saving.');}});}}/></label><p className="field-hint">10–30 seconds of clear speech from one person. Longer files use their first 30 seconds.</p>{asset&&<><span className="simple-voice-file">{asset.name}</span><audio controls preload="none" src={asset.normalized_url} aria-label="Voice sample recording"/></>}<p className="field-hint">{character.name.split(' ')[0]} uses the voice in your recording.</p></div>}
   </fieldset>
   <label className="checkbox"><input type="checkbox" checked={form.automatic_expression} disabled={pending||readOnly} onChange={e=>change({automatic_expression:e.target.checked})}/>Automatic voice expression</label>
   <p className="field-hint">{form.engine==='qwen3'&&setup.expression_available!==false?'Let this NPC adapt its tone to the conversation. Experimental; preview uses a gentle test tone.':'Saved for this NPC. This voice engine uses its normal delivery.'}</p>
   {form.engine==='qwen3'&&<div className="simple-voice-transcript"><label>Words in the sample<textarea aria-label="Words in the sample" rows={4} maxLength={4000} value={form.reference_text} disabled={readOnly||busy} placeholder={transcribing?'Transcribing locally…':'Type the exact words spoken in the sample.'} onChange={e=>{transcriptAbort.current?.abort();setTranscribing(false);change({reference_text:e.target.value});}}/></label><p className="field-hint">Filled by local transcription. Correct any mistakes so the words match the recording.</p>{transcribing?<button onClick={()=>{transcriptAbort.current?.abort();setTranscribing(false);setNotice('Transcription stopped. You can type the words or retry.');}}>Cancel transcription</button>:<button disabled={!asset||busy||readOnly} onClick={()=>asset&&startTranscript(asset.id)}>Transcribe sample again</button>}</div>}
   {form.engine==='qwen3'&&!modelSetup?.ready&&<div className="simple-voice-model-setup"><p role="status">{modelSetup?.detail||'Set up Qwen once on this computer.'}</p><button disabled={readOnly||busy} onClick={()=>void run(async()=>setModelSetup(await request<ModelSetup>(modelSetup?.state==='installing'?'/api/voice-models/qwen3/setup/cancel':'/api/voice-models/qwen3/setup',undefined,'POST')))}>{modelSetup?.state==='installing'?'Cancel setup':modelSetup?.state==='failed'?'Retry model setup':'Set up model'}</button></div>}
   <div className="simple-voice-preview"><button disabled={busy&&!job||transcribing||readOnly||!valid||!modelReady} onClick={()=>void preview()}>{busy&&job?'Cancel preview':playing?'Stop preview':'Preview voice'}</button><span>{form.source==='builtin'?setup.voices.find(v=>v.id===form.builtin_voice)?.name:'Your recording'}</span></div>
   {job?.audio_url&&<audio ref={player} src={job.audio_url} controls preload="none" aria-label="Voice preview" onPlay={()=>setPlaying(true)} onPause={()=>setPlaying(false)} onEnded={()=>setPlaying(false)}/>}
   <details><summary>More options</summary><fieldset disabled={pending||readOnly}><label>Speaking speed · {form.playback_speed.toFixed(2)}×<input aria-label="Speaking speed" type="range" min=".5" max="2" step=".05" value={form.playback_speed} onChange={e=>change({playback_speed:Number(e.target.value)})}/></label><label>Volume · {Math.round(form.volume*100)}%<input aria-label="Volume" type="range" min="0" max="1" step=".05" value={form.volume} onChange={e=>change({volume:Number(e.target.value)})}/></label><button disabled={dirty} onClick={()=>{stop();setAdvanced(true);}}>Advanced voice tools</button></fieldset></details>
   <p role="status" className="field-hint">{notice|| (transcribing?'Transcribing the sample locally…':busy&&job?(job.state==='synthesizing'?'Generating voice preview…':form.engine==='qwen3'?'Loading Qwen voice. The first preview may take about a minute…':'Preparing voice preview…'):busy?'Saving…':dirty?'Unsaved voice choice.':setup.expected_voice_revision_id?'Voice saved for this NPC.':'Choose a voice, preview it, then save.')}</p>
  </div>
  <footer className="simple-voice-footer"><span>Only {character.name.split(' ')[0]} · Everything stays local</span><div><button disabled={busy} onClick={()=>{transcriptAbort.current?.abort();setTranscribing(false);stop();if(dirty){setForm(JSON.parse(baseline));setAsset(setup.asset);setNotice('Returned to saved voice choice.');setError('');}else onClose?.();}}>Cancel</button><button className="primary" disabled={pending||readOnly||!dirty&&!!setup.expected_voice_revision_id||!valid} onClick={()=>void run(async()=>{stop();const updated=await request<CharacterRecord>(`/api/characters/${character.id}/voice-settings`,undefined,'PUT',body());onAssigned(updated);await load();if(alive.current)setNotice('Voice saved for '+character.name+'.');})}>Save voice</button></div></footer>
 </section>;
}
