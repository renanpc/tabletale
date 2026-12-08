import {useEffect,useRef,useState} from 'react';
import type {Recording,GroupContribution,Turn} from '../conversations';
import type {CampaignPlayers} from '../campaignPlayers';
import {playerSelection} from '../campaignPlayers';
import type {TableSelection} from '../table';
import {joinPhrases,manualPhrase,recordedText,reviewPhrases,unknownPhrase} from '../speakerReview';

export function GroupSpeakerSummary({turn,onShow}:{turn:Turn;onShow:()=>void}){
 const people=[...new Set(turn.input_group?.members.map(m=>m.attribution?m.attribution.private.player_label+(m.attribution.private.character_name?` → ${m.attribution.private.character_name}`:''):'Game master'))];
 return <section className="speaker-feedback" aria-label="Current speakers"><div role="status" aria-live="polite"><span>{people.length>1?'Speakers identified':'Speaker identified'}</span><strong>{people.join(' · ')}</strong></div><button className="text-button" onClick={onShow}>Show what each person said</button></section>;
}

export function detectedContributions(recording:Recording,automatic=false,review=false):GroupContribution[]{
 const analysis=recording.analysis!,spans=review?(analysis.draft.review_turns??analysis.draft.utterances):analysis.draft.utterances;
 return spans.map(span=>({id:span.id,text:span.text,attribution:['matched','manual'].includes(span.decision.state)?span.decision.suggested_selection??null:null,...(span.decision.role?{role:span.decision.role}:{}),audible:true,source:{recording_id:recording.id,analysis_id:analysis.id,word_ids:span.word_ids,review_confirmed:!automatic,automatic:automatic&&!analysis.draft.manual_acceptance,...(automatic&&analysis.draft.manual_acceptance?{capture_confirmed:true}:{}),...(recording.source_recovery?.recovery_event_id?{recovery_event_id:recording.source_recovery.recovery_event_id}:{})}}));
}

export function MultiSpeakerTranscript({recording,players,activationId,clientId,npcName='NPC',disabled,onSend,onPlay,onRepeat}:{recording:Recording;players?:CampaignPlayers;activationId:string;clientId:string;npcName?:string;disabled:boolean;onSend:(members:GroupContribution[])=>Promise<boolean>;onPlay:(audio:HTMLAudioElement)=>void;onRepeat?:()=>void}){
 const key=`rpg:multi-speaker-draft:${recording.id}:${recording.analysis!.id}`,submitKey=`rpg:multi-speaker-submit:${recording.id}:${recording.analysis!.id}`;
 const read=(name:string)=>{try{return JSON.parse(sessionStorage.getItem(name)??'null');}catch{return null;}};
 const [members,setMembers]=useState<GroupContribution[]>(()=>{
  const pending=read(submitKey),saved=read(key),original=detectedContributions(recording),savedMembers=Array.isArray(saved)?saved:saved?.members;
  const untouched=Array.isArray(savedMembers)&&savedMembers.length===original.length&&savedMembers.every((m:GroupContribution,i:number)=>!m.role&&m.text===original[i].text&&JSON.stringify(m.source?.word_ids)===JSON.stringify(original[i].source?.word_ids)&&[null,recording.analysis!.draft.utterances[i].decision.suggested_selection].some(s=>JSON.stringify(s??null)===JSON.stringify(m.attribution)));
  return pending?.body?.members??(savedMembers&&(saved?.version===3||!untouched)?savedMembers:recording.analysis!.draft.review_turns?detectedContributions(recording,false,true):reviewPhrases(recording,original));
 });
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[editing,setEditing]=useState<string|null>(null),[splitting,setSplitting]=useState<string|null>(null),[minimized,setMinimized]=useState(false),[undo,setUndo]=useState<GroupContribution[]|null>(null),[showAudio,setShowAudio]=useState(false),[playing,setPlaying]=useState(false);
 const audio=useRef<HTMLAudioElement>(null),root=useRef<HTMLElement>(null),changed=useRef(new Set<string>());
 useEffect(()=>{const node=root.current;return()=>node?.querySelectorAll('audio').forEach(a=>a.pause());},[minimized]);
 useEffect(()=>{try{sessionStorage.setItem(key,JSON.stringify({version:3,members}));}catch{setError('Keep this page open; draft storage is unavailable.');}},[key,members]);
 const frozen=!!read(submitKey),locked=disabled||busy||frozen,words=recording.analysis!.transcript.words;
 function selected(m:GroupContribution){if(m.role==='gm_narration')return 'gm';if(m.role==='out_of_character')return 'ooc';if(m.attribution?.anonymous_id||m.attribution?.unidentified_id)return 'unknown';return players?.players.find(p=>!p.archived&&p.casting_id===m.attribution?.casting_id&&p.casting_version===m.attribution.expected_casting_version)?.id??'';}
 const valid=(m:GroupContribution)=>!!m.text.trim()&&!!selected(m);
 const ready=members.length>0&&members.every(valid)&&members.map(v=>v.text).join('\n').length<=8000;
 function choose(m:GroupContribution,value:string){
  let attribution:TableSelection|null=null;let role:'gm_narration'|'out_of_character'|undefined;
  if(value==='gm')role='gm_narration';else if(value==='ooc')role='out_of_character';else if(value==='unknown')attribution=unknownPhrase(recording,m);else attribution=playerSelection(players,value);
  changed.current.add(m.id);setMembers(rows=>rows.map(v=>v.id===m.id?{...v,attribution,role,source:{...v.source!,review_confirmed:true,automatic:false,capture_confirmed:false}}:v));
 }
 function name(m:GroupContribution){const p=players?.players.find(p=>p.id===selected(m));return p?p.name+(p.character_name?` · ${p.character_name}`:''):m.role==='gm_narration'?'Game master · narration':m.role==='out_of_character'?'Out of character':selected(m)==='unknown'?'Unidentified guest':'One voice needs a name';}
 function restructure(rows:GroupContribution[]){setUndo(members);setMembers(rows);setSplitting(null);setEditing(null);setError('');}
 function splitAt(index:number,offset:number){
  const m=members[index],ids=m.source?.word_ids??[];if(locked||members.length>=32||offset<1||offset>=ids.length)return;
  const left=manualPhrase(recording,m,ids.slice(0,offset),m.id),right=manualPhrase(recording,m,ids.slice(offset));restructure([...members.slice(0,index),left,right,...members.slice(index+1)]);
 }
 async function send(){
  if(disabled||busy||!frozen&&(!ready||!!editing||!!splitting))return;
  root.current?.querySelectorAll('audio').forEach(a=>a.pause());setBusy(true);setError('');
  try{if(await onSend(members))sessionStorage.removeItem(key);else setError('Sending is not confirmed. Your recording is saved. Retry the same message.');}
  catch(e){setError('Could not confirm sending. Your recording is saved. '+String(e));}finally{setBusy(false);}
 }
 function listen(){if(!audio.current)return;if(!audio.current.paused){audio.current.pause();return;}setShowAudio(true);void audio.current.play().catch(()=>setError('Recording playback was blocked. Use the audio controls or check your output device.'));}
 const audioURL=`/api/activations/${activationId}/recordings/${recording.id}/source-audio?client_id=${clientId}`;
 const unresolved=recording.analysis!.draft.overlap_recovery?.some(r=>r.state==='unresolved');
 if(minimized)return <section className="speaker-review-minimized" aria-label="Saved speech"><p>Your recording is saved. Nothing has been sent.</p><button onClick={()=>setMinimized(false)}>Continue review</button></section>;
 return <section ref={root} className="multi-speaker-transcript turn-review" aria-label="Review speech">
  <header><div><h3>Review speech</h3><p>Check who spoke, then send everything once.</p></div><button type="button" onClick={listen}>{playing?'Pause recording':'Listen'}</button></header>
  <audio ref={audio} data-rpg-source-audio controls hidden={!showAudio} preload="none" aria-label="Replay recording" src={audioURL} onPlay={e=>{setPlaying(true);onPlay(e.currentTarget);}} onPause={()=>setPlaying(false)} onEnded={()=>setPlaying(false)}/>
  <div className="review-turns">
   {members.map((m,index)=>{const choice=selected(m),isEditing=editing===m.id,ids=m.source?.word_ids??[],spans=recording.analysis!.draft.utterances.filter(s=>s.word_ids.some(id=>ids.includes(id))),tracks=[...new Set(spans.map(s=>s.track_id).filter((t):t is string=>!!t))];const merged=index>0?joinPhrases(members[index-1],m):null;return <article className="review-turn" aria-label={`Speaker turn ${index+1}`} key={m.id}>
    <div className="review-turn-header"><div><strong>{name(m)}</strong><small>{!choice?'Choose the speaker for this complete turn.':m.role?'Selected before recording':changed.current.has(m.id)||!spans.every(s=>s.decision.state==='matched'&&s.decision.suggested_selection?.casting_id===m.attribution?.casting_id)?'Selected for this recording':'Recognized'}</small></div><button className="text-button" disabled={locked} onClick={()=>{setEditing(isEditing?null:m.id);setSplitting(null);}}>{isEditing?'Done':'Edit'}</button></div>
    {(!choice||isEditing)&&<label>{isEditing?'Speaker':'Who said this?'}<select aria-label={`Speaker for turn ${index+1}`} disabled={locked} value={choice} onChange={e=>choose(m,e.target.value)}><option value="">Choose player…</option>{players?.players.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id}>{p.name}{p.character_name?` · ${p.character_name}`:''}</option>)}<option value="gm">Game master · narration</option><option value="unknown">Unidentified guest</option>{m.role==='out_of_character'&&<option value="ooc">Out of character</option>}</select></label>}
    {isEditing?<><label>What was said<textarea aria-label={`Words in turn ${index+1}`} rows={3} maxLength={8000} disabled={locked||splitting===m.id} value={m.text} onChange={e=>{changed.current.add(m.id);setMembers(rows=>rows.map(v=>v.id===m.id?{...v,text:e.target.value}:v));}}/></label><div className="review-edit-actions">{merged&&<button className="text-button" disabled={locked} onClick={()=>restructure([...members.slice(0,index-1),merged,...members.slice(index+1)])}>Join with previous</button>}{ids.length>1&&members.length<32&&<button className="text-button" disabled={locked} onClick={()=>setSplitting(s=>s===m.id?null:m.id)}>{splitting===m.id?'Cancel split':'Another speaker in this turn?'}</button>}</div></>:<p className="review-turn-text">{m.text}</p>}
    {splitting===m.id&&<div className="review-split"><p>Choose the first word said by the other person.</p>{m.text.trim()!==recordedText(recording,ids)&&<p className="field-hint">Splitting restores recorded words. Undo restores your edits.</p>}<div className="phrase-words">{ids.map((id,i)=><button key={id} disabled={locked||i===0} onClick={()=>splitAt(index,i)} aria-label={`New speaker starts at ${words[id]?.text.trim()}`}>{words[id]?.text.trim()}</button>)}</div></div>}
    {tracks.map(track=><audio key={track} data-rpg-source-audio aria-label="Recovered voice" controls preload="none" onPlay={e=>onPlay(e.currentTarget)} src={`${audioURL}&track_id=${track}`}/>)}
   </article>;})}
  </div>
  {undo&&<button className="text-button" disabled={locked} onClick={()=>{setMembers(undo);setUndo(null);setEditing(null);setSplitting(null);}}>Undo split or join</button>}
  {unresolved&&<div className="review-overlap"><strong>Two voices overlapped</strong><p>Some words may be missing. Listen and edit the text, or repeat the complete recording one person at a time.</p>{onRepeat&&<button disabled={locked} onClick={()=>{audio.current?.pause();onRepeat();}}>Repeat recording</button>}</div>}
  {error&&<p className="error" role="alert">{error}</p>}
  <footer><p role="status">{frozen?'Sending is unconfirmed. Retry the saved message unchanged.':editing?'Finish editing to send.':ready?'Ready · one send for the whole recording.':'Choose the remaining speakers to send.'}</p><div><button disabled={busy||frozen} onClick={()=>{root.current?.querySelectorAll('audio').forEach(a=>a.pause());setMinimized(true);}}>Keep for later</button><button className="primary" disabled={disabled||busy||!frozen&&(!ready||!!editing||!!splitting)} onClick={()=>void send()}>{busy?'Sending…':frozen?'Retry sending':`Send to ${npcName.split(' ')[0]}`}</button></div></footer>
 </section>;
}
