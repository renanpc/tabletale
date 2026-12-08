import {useEffect,useState} from 'react';
import type {CampaignPlayers} from '../campaignPlayers';
import {playerSelection,recognitionReady} from '../campaignPlayers';
import type {Recording,Turn} from '../conversations';
import type {Attribution,TableSelection} from '../table';

export type SpeakerConfirmation={selection:TableSelection|null;useSuggestion:boolean;text:string};
const label=(value:Attribution|null|undefined)=>value?.public.role==='gm_narration'||!value?'Game master · narration':value.private.player_label+(value.private.character_name?` → ${value.private.character_name}`:'');
export function SpeakerFeedback({players,capture,last,pendingCorrection,receiving,uploading,paused,review,disabled,complex,autoMatches=false,confirmationFailed=false,onConfirm,onCorrect,onPause,onReview,onPlayers}:{players?:CampaignPlayers;capture:Recording|null;last?:Turn;pendingCorrection?:Turn;receiving:boolean;uploading:boolean;paused:boolean;review:boolean;disabled:boolean;complex:boolean;autoMatches?:boolean;confirmationFailed?:boolean;onConfirm:(capture:Recording,value:SpeakerConfirmation)=>Promise<boolean>;onCorrect:(turn:Turn,selection:TableSelection|null)=>Promise<void>;onPause:()=>void;onReview:()=>void;onPlayers?:()=>void}){
 const [edit,setEdit]=useState<Turn|null>(null);
 useEffect(()=>{if(!edit&&pendingCorrection){onPause();setEdit(pendingCorrection);}},[edit,pendingCorrection,onPause]);
 const decision=capture?.speaker?.decision;
 const needsChoice=!edit&&!!capture&&capture.state==='review'&&!complex&&(decision?.state!=='matched'||review||!autoMatches||confirmationFailed);
 const preview=decision?.preview;
 const setupIncomplete=!!players&&!recognitionReady(players);
 const shortSpeech=decision?.state==='uncertain'&&decision.reason?.startsWith('Not enough clear speech');
 const shown=edit?edit.attribution:(capture?.state==='review'?preview:last?.attribution);
 const title=edit?'Correct speaker':receiving?'Receiving speech':uploading||capture&&['queued','transcribing'].includes(capture.state)?'Identifying speaker…':complex?'Recording needs review':needsChoice?decision?.state==='matched'?'Speaker identified · check transcript':setupIncomplete||decision?.state==='needs_calibration'?'Player voices need setup':shortSpeech?'Not enough clear speech':'Voice not recognized':shown?paused?'Last speaker':decision?.state==='matched'||shown.method==='voice_match'?'Voice recognized':'Confirmed by you':last?paused?'Last speaker':'Speaker identified':setupIncomplete?'Player voices need setup':'Automatic recognition';
 const name=receiving?'Listening to a voice…':uploading||capture&&['queued','transcribing'].includes(capture.state)?'Please finish every sentence':complex?'Review all voices and words':needsChoice&&decision?.state!=='matched'?'Who spoke?':shown?label(shown):last?'Game master · narration':'Waiting for a voice';
 return <section className="speaker-feedback" aria-label="Current speaker">
  <div className={`speaker-feedback-row${shown&&!receiving?' recognized':''}`}><span className="speaker-avatar" aria-hidden="true">{receiving?'◉':shown?(shown.private.player_label?.slice(0,2).toUpperCase()||'?'):'?'}</span><div role="status" aria-live="polite"><span>{title}</span><strong>{name}</strong></div>{receiving&&<span className="voice-activity" aria-label="Receiving speech">▂▅▇▅▂</span>}{!receiving&&!capture&&last&&!edit&&<button className="text-button" onClick={()=>{onPause();setEdit(last);}}>Correct</button>}</div>
  {setupIncomplete&&!edit&&!receiving&&<p className="voice-setup-hint">{players?.players.some(p=>!p.archived)?`${players.players.filter(p=>p.voice_saved&&!p.archived).length} of ${players.players.filter(p=>!p.archived).length} player voices saved. Save a voice in Players to enable recognition.`:'Add players and their voices in Players for automatic recognition.'}{onPlayers&&<button className="text-button" onClick={onPlayers}>Set up voices</button>}</p>}
  {shortSpeech&&!setupIncomplete&&<p className="voice-setup-hint">Speak a longer complete sentence for recognition. Confirm who spoke for this saved recording.</p>}
  {complex&&capture&&<button onClick={onReview}>Review saved speech</button>}
  {capture?.state==='failed'&&<button onClick={onReview}>Recover saved speech</button>}
  {needsChoice&&capture&&<SpeakerChoice key={capture.id} players={players} source={capture} disabled={disabled} review={review} onConfirm={value=>onConfirm(capture,value)}/>}
  {edit&&<SpeakerChoice key={`correct:${edit.id}`} players={players} turn={edit} disabled={disabled} onCancel={()=>setEdit(null)} onConfirm={async value=>{await onCorrect(edit,value.selection);setEdit(null);return true;}}/>}
 </section>;
}

function SpeakerChoice({players,source,turn,disabled,review=false,onConfirm,onCancel}:{players?:CampaignPlayers;source?:Recording;turn?:Turn;disabled:boolean;review?:boolean;onConfirm:(value:SpeakerConfirmation)=>Promise<boolean>;onCancel?:()=>void}){
 const storageKey=source?`rpg:voice-first-submit:${source.id}`:`rpg:voice-first-correction:${turn!.id}`;
 function saved(){try{return JSON.parse(sessionStorage.getItem(storageKey)??'null');}catch{return null;}}
 const selected=saved()?.attribution;
 const suggested=source?.speaker?.decision.suggested_selection;
 const suggestedPlayer=players?.players.find(p=>p.casting_id===(selected??turn?.attribution?.selection??suggested)?.casting_id);
 const initial=saved()?selected?.unidentified_id||selected?.anonymous_id?'unknown':selected===null?'gm':suggestedPlayer?.id??'':turn?turn.attribution?suggestedPlayer?.id??'unknown':'gm':source?.speaker?.decision.state==='matched'?suggestedPlayer?.id??'':'';
 const [choice,setChoice]=useState(initial),[text,setText]=useState(saved()?.text??source?.review_text??turn?.user_text??''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[locked,setLocked]=useState(!!saved());
 const context=source?.speaker?.capture.table_session_id??players?.context_id;
 const sourceId=source?.id??turn?.recording_id;
 const anonymous=suggested?.anonymous_id?suggested:sourceId&&context?{table_session_id:context,unidentified_id:sourceId,role:'player_character' as const}:turn?.attribution?.selection?.anonymous_id||turn?.attribution?.selection?.unidentified_id?turn.attribution.selection:undefined;
 const selection=choice==='gm'?turn?.attribution?.selection?{...turn.attribution.selection,role:'gm_narration' as const}:null:choice==='unknown'?anonymous??null:playerSelection(players,choice);
 const valid=choice==='gm'||choice==='unknown'&&!!anonymous||!!selection;
 useEffect(()=>{if(!locked&&source&&!source.speaker&&!choice)setChoice('gm');},[source,choice,locked]);
 async function confirm(){setBusy(true);setError('');try{const ok=await onConfirm({selection,useSuggestion:!!source&&source.speaker?.decision.state==='matched'&&choice===suggestedPlayer?.id&&JSON.stringify(selection)===JSON.stringify(suggested),text});if(!ok)throw Error('Speech has not been confirmed. Check the message above and retry.');}catch(e){setLocked(!!saved());setError(String(e));}finally{setBusy(false);}}
 return <div className="speaker-choice"><label>{turn?'Correct speaker':review?'Speaker for this utterance':'Who spoke?'}<select aria-label={turn?'Correct speaker':'Who spoke?'} value={choice} disabled={busy||locked} onChange={e=>setChoice(e.target.value)}><option value="">Choose a player…</option>{players?.players.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id}>{p.name}{p.character_name?` → ${p.character_name}`:''}</option>)}<option value="gm">Game master · narration</option><option value="unknown" disabled={!anonymous}>Someone new / unknown</option></select></label>
  {source&&<details open={review}><summary>Recorded words</summary><label>Transcript<textarea aria-label="Recorded words" rows={3} value={text} maxLength={8000} disabled={busy||locked} onChange={e=>setText(e.target.value)}/></label></details>}
  <p>{turn?'Updates who said these words. Any reply already given stays in history.':'Speech saved. Confirm who spoke so the NPC can answer.'}</p>{locked&&<p role="status">A send is unconfirmed. Retry to finish sending the same speech.</p>}{error&&<p className="error" role="alert">{error}</p>}
  <div className="button-row"><button className="primary" disabled={disabled||busy||!valid||!text.trim()} onClick={()=>void confirm()}>{busy?'Confirming…':locked?'Retry confirmation':turn?'Confirm correction':'Confirm & continue'}</button>{onCancel&&<button disabled={busy||locked} onClick={onCancel}>Cancel</button>}</div>
 </div>;
}
