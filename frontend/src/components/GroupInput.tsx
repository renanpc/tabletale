import {useEffect,useRef,useState} from 'react';
import {ApiError,request} from '../api';
import type {Activation,GroupContribution,Turn,RecordingAnalysis,RepairPreview,RecoveryResult} from '../conversations';
import {roleName,type InputRole,type Roster,type TableSelection} from '../table';
import {InputDelivery,defaultDelivery} from './InputDelivery';

type Pending={activation_id:string;operation?:'boundaries'|'replacement'|'capture_replacement';body:{client_id:string;command_id:string;members:GroupContribution[];expected_attempt?:number;expected_group_revision?:number;reason?:string;later_turns?:string;confirm_retcon?:true;original_turn_id?:string;superseded_contribution_ids?:string[];original_recording_id?:string;expected_etag?:string;supersedes_reservation_id?:string;confirm?:true}};
const empty=():GroupContribution=>({id:crypto.randomUUID(),text:'',attribution:null,role:'gm_narration',...defaultDelivery});
const selectionKey=(value:TableSelection|null|undefined)=>value?JSON.stringify([value.table_session_id,value.casting_id??null,value.expected_casting_version??null,value.anonymous_id??null,value.role]):'';
const deliveryKey=(member:GroupContribution)=>JSON.stringify([member.audible??true,[...(member.listening_npc_ids??[])].sort(),selectionKey(member.introduction_subject)]);

export function GroupInput({campaignId,npcId,conversationId,sessionId,activation,clientId,manual,disabled,submitDisabled=false,turn,replacementCandidates,wholeRecovery,onHeld,initialMembers,sourceAnalysis,sourceRecoveryId,sourceFrameReview,storageKey,onBeforeSubmit,onPlaySource,onSubmitted,onCancel}:{campaignId:string;npcId:string;conversationId:string;sessionId:string|null;activation:Activation|null;clientId:string;manual:TableSelection|null;disabled:boolean;submitDisabled?:boolean;turn?:Turn;replacementCandidates?:Turn[];wholeRecovery?:RepairPreview;onHeld?:(reservationId:string)=>void;initialMembers?:GroupContribution[];sourceAnalysis?:RecordingAnalysis;sourceRecoveryId?:string|null;sourceFrameReview?:import('../conversations').SourceFrames;storageKey?:string;onBeforeSubmit?:()=>void;onPlaySource?:()=>void;onSubmitted:(value:Turn)=>void;onCancel?:()=>void}){
 const root=useRef<HTMLDetailsElement|null>(null);
 useEffect(()=>{const node=root.current;return()=>node?.querySelectorAll('audio').forEach(audio=>audio.pause());},[]);
 const key=storageKey??(turn?`rpg:group-correction:${turn.id}`:`rpg:group-draft:${conversationId}`);
 const read=()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}};
 const [pending,setPending]=useState<Pending|null>(()=>read()?.pending??null);
 const [members,setMembers]=useState<GroupContribution[]>(()=>read()?.pending?.body.members??read()?.members??turn?.input_group?.members.flatMap(m=>m.source.contributions)??initialMembers??[empty()]);
 const [reason,setReason]=useState(()=>read()?.pending?.body.reason??read()?.reason??wholeRecovery?.reason??''),[policy,setPolicy]=useState('keep_heard'),[confirmed,setConfirmed]=useState(false);
 const wholeMode=!!wholeRecovery||pending?.operation==='capture_replacement';
 const [boundaryMode,setBoundaryMode]=useState(!!read()?.boundaryMode||read()?.pending?.operation==='boundaries');
 const [replacementMode,setReplacementMode]=useState(!!read()?.replacementMode||read()?.pending?.operation==='replacement');
 const [originalId,setOriginalId]=useState<string>(read()?.originalId??read()?.pending?.body.original_turn_id??'');
 const [superseded,setSuperseded]=useState<string[]>(read()?.superseded??read()?.pending?.body.superseded_contribution_ids??[]);
 const candidates=(replacementCandidates??[]).filter(t=>t.client_id===clientId&&t.input_group?.members.some(m=>m.source.contributions.some(c=>c.source&&c.source.recording_id!==initialMembers?.[0]?.source?.recording_id)));
 const original=candidates.find(t=>t.id===originalId);
 useEffect(()=>setConfirmed(false),[original?.input_group?.revision,original?.attempt]);
 const [acceptedSources,setAcceptedSources]=useState<{recording_id:string;analysis:RecordingAnalysis;frames:import('../conversations').SourceFrames}[]>([]),[sourceError,setSourceError]=useState('');
 const [roster,setRoster]=useState<Roster|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[storageError,setStorageError]=useState('');
 const [open,setOpen]=useState(!!turn||!!pending||members.some(m=>m.text.trim())),[splitPoints,setSplitPoints]=useState<Record<string,number>>({});
 useEffect(()=>{
  if(pending||!sourceRecoveryId||!sourceAnalysis)return;
  setMembers(rows=>rows.some(m=>m.source?.analysis_id===sourceAnalysis.id&&m.source.recovery_event_id!==sourceRecoveryId)?rows.map(m=>m.source?.analysis_id===sourceAnalysis.id?{...m,source:{...m.source,recovery_event_id:sourceRecoveryId,review_confirmed:false}}:m):rows);
 },[sourceRecoveryId,sourceAnalysis?.id,pending]);
 useEffect(()=>{
  const event=sourceFrameReview?.review_event_id;if(pending||!event||!sourceAnalysis)return;
  const excluded=new Set(sourceFrameReview.excluded_word_ids);
  setMembers(rows=>rows.flatMap(m=>{
   if(!m.source||m.source.analysis_id!==sourceAnalysis.id||m.source.frame_review_event_id===event)return [m];
   const partitions:number[][]=[];for(const id of m.source.word_ids){const last=partitions.at(-1);if(last&&excluded.has(last[0])===excluded.has(id))last.push(id);else partitions.push([id]);}
   return partitions.map((ids,i)=>({...m,id:i?crypto.randomUUID():m.id,text:partitions.length===1?m.text:ids.map(id=>sourceAnalysis.transcript.words[id].text).join('').trim(),...(excluded.has(ids[0])?{audible:false}:{}),source:{...m.source!,word_ids:ids,frame_review_event_id:event,review_confirmed:false}}));
  }));
 },[sourceFrameReview?.review_event_id,sourceAnalysis?.id,pending]);
 useEffect(()=>{
  try{sessionStorage.setItem(key,JSON.stringify({members,pending,reason,boundaryMode,replacementMode,originalId,superseded}));setStorageError('');}
  catch{setStorageError('Browser storage is unavailable. Keep this panel open until submission is confirmed.');}
 },[key,members,pending,reason,boundaryMode,replacementMode,originalId,superseded]);
 useEffect(()=>{if(!open)return;const controller=new AbortController();void request<Roster>(`/api/campaigns/${campaignId}/table-roster`,controller.signal).then(setRoster).catch(e=>{if(!controller.signal.aborted)setError(String(e));});return()=>controller.abort();},[campaignId,open]);
 useEffect(()=>{
  if(!turn||!activation||!open||!turn.input_group?.members.some(m=>m.source.contributions.some(c=>c.source)))return;
  const abort=new AbortController();void request<typeof acceptedSources>(`/api/activations/${activation.id}/turns/${turn.id}/source-analyses?client_id=${clientId}`,abort.signal).then(values=>{if(!abort.signal.aborted){if(!Array.isArray(values))throw Error('Invalid accepted source response.');setAcceptedSources(values.filter(value=>value.analysis));setSourceError('');}}).catch(e=>{if(!abort.signal.aborted)setSourceError(String(e));});return()=>abort.abort();
 },[turn?.id,activation?.id,open,clientId]);
 const analysisFor=(id?:string)=>sourceAnalysis?.id===id?sourceAnalysis:acceptedSources.find(s=>s.analysis.id===id)?.analysis;
 const edit=(id:string,changes:Partial<GroupContribution>)=>setMembers(rows=>rows.map(m=>m.id===id?{...m,...changes,...(m.source&&changes.source===undefined?{source:{...m.source,review_confirmed:false}}:{})}:m));
 const sourceText=(ids:number[],analysisId?:string)=>{const analysis=analysisFor(analysisId??sourceAnalysis?.id);return analysis?ids.map(id=>analysis.transcript.words[id].text).join('').trim():'';};
 function split(index:number){
  const member=members[index],source=member.source;if(!source||!analysisFor(source.analysis_id))return;
  const point=splitPoints[member.id]??source.word_ids[1],offset=source.word_ids.indexOf(point);if(offset<1)return;
  const left=source.word_ids.slice(0,offset),right=source.word_ids.slice(offset);
  setSplitPoints(values=>Object.fromEntries(Object.entries(values).filter(([id])=>id!==member.id)));
  setMembers(rows=>rows.flatMap((m,i)=>i===index?[{...m,text:sourceText(left,source.analysis_id),source:{...source,word_ids:left,review_confirmed:false}},{...m,id:crypto.randomUUID(),text:sourceText(right,source.analysis_id),source:{...source,word_ids:right,review_confirmed:false}}]:[m]));
 }
 function merge(index:number){
  const a=members[index],b=members[index+1];if(!a.source||!b?.source)return;
  setSplitPoints(values=>Object.fromEntries(Object.entries(values).filter(([id])=>id!==a.id&&id!==b.id)));
  setMembers(rows=>rows.flatMap((m,i)=>i===index?[{...a,text:a.text.trim()+' '+b.text.trim(),source:{...a.source!,word_ids:[...a.source!.word_ids,...b.source!.word_ids],review_confirmed:false}}]:i===index+1?[]:[m]));
 }
 async function submit(){
  if(!activation||busy)return;
  setBusy(true);setError('');
  const command:Pending=pending??{activation_id:activation.id,...(wholeMode?{operation:'capture_replacement' as const}:replacementMode?{operation:'replacement' as const}:boundaryMode?{operation:'boundaries' as const}:{}),body:{client_id:clientId,command_id:crypto.randomUUID(),members,...(wholeRecovery?{original_recording_id:wholeRecovery.original_recording_id,expected_etag:wholeRecovery.expected_etag,...(wholeRecovery.reservation_id?{supersedes_reservation_id:wholeRecovery.reservation_id}:{}),reason,confirm:true as const}:turn?{expected_attempt:turn.attempt??1,expected_group_revision:turn.input_group!.revision,reason,later_turns:policy,confirm_retcon:true as const}:replacementMode&&original?{original_turn_id:original.id,superseded_contribution_ids:superseded,expected_attempt:original.attempt??1,expected_group_revision:original.input_group!.revision,reason,later_turns:policy,confirm_retcon:true as const}:{})}};
  setPending(command);
  try{
   // Persist the exact body before HTTP. A lost acknowledgement must be retried
   // against the same source activation, even after the scene has been resumed.
   try{sessionStorage.setItem(key,JSON.stringify({members,pending:command,reason}));}catch{}
   onBeforeSubmit?.();
   const path=command.operation==='capture_replacement'?`/api/activations/${command.activation_id}/capture-replacements`:command.operation==='replacement'?`/api/activations/${command.activation_id}/overlap-replacements`:`/api/activations/${command.activation_id}/input-groups${turn?`/${turn.id}/${command.operation==='boundaries'?'revise-boundaries':'correct'}`:''}`;
   const result=await request<Turn|{turn:Turn}|RecoveryResult>(path,undefined,'POST',command.body);
   if('held' in result&&result.held){setPending(null);try{sessionStorage.removeItem(key);}catch{}onHeld?.(result.reservation_id);return;}
   const accepted='turn' in result?result.turn:result;
   if(!accepted||!('id' in accepted))throw Error('The saved group acknowledgement has no accepted turn. Keep the original request for exact retry.');
   setPending(null);setMembers([empty()]);setReason('');setConfirmed(false);try{sessionStorage.removeItem(key);}catch{}onSubmitted(accepted);
  }catch(e){if(e instanceof ApiError&&e.status<500)setPending(null);setError(String(e));}finally{setBusy(false);}
 }
 const count=members.reduce((n,m)=>n+m.text.length+1,0);
 const controlsDisabled=disabled||busy||!!pending;
 return <details ref={root} className="transcript-review" open={open} onToggle={e=>{setOpen(e.currentTarget.open);if(!e.currentTarget.open)e.currentTarget.querySelectorAll('audio').forEach(audio=>audio.pause());}} aria-label={turn?'Correct ordered contributions':'Collect ordered contributions'}>
  <summary>{turn?'Correct ordered contributions':'Collect ordered contributions'}</summary>
  <p>{turn?'Each correction is audited. Unstarted input keeps its queue position. Generated/heard replies remain evidence and require explicit resolution/retry.':'Collect table contributions and send them together for one reply. Select the speaker and role for each; OOC and inaudible remarks are saved only for the GM.'}</p>
  {error&&<p role="alert" className="error">{error}</p>}{storageError&&<p role="alert">{storageError}</p>}
  {pending&&<p role="status">Submission is unconfirmed. Retry the saved request unchanged to confirm its outcome.</p>}
  {sourceError&&<p role="alert">Source review: {sourceError}</p>}
  {!!acceptedSources.length&&<details onToggle={e=>{if(!e.currentTarget.open)e.currentTarget.querySelectorAll('audio').forEach(audio=>audio.pause());}}><summary>Accepted source recordings</summary>{acceptedSources.map(source=><section key={source.analysis.id}><p>{source.analysis.transcript.text}</p><audio data-rpg-source-audio controls preload="none" aria-label="Accepted source recording" src={`/api/activations/${activation?.id}/recordings/${source.recording_id}/source-audio?client_id=${clientId}`} onPlay={onPlaySource??onBeforeSubmit}/></section>)}</details>}
  {turn&&acceptedSources.length>0&&!boundaryMode&&<button type="button" disabled={controlsDisabled} onClick={()=>setBoundaryMode(true)}>Enable accepted boundary editing</button>}
  {turn&&boundaryMode&&<p className="draft-notice">Accepted boundary editing: keep every original word and its order. Split/merge first, then correct text and assignments. Original members and their word mapping remain in the audit.</p>}
  <fieldset disabled={controlsDisabled}><legend>Contributions in spoken order</legend>
   {wholeMode&&<p className="draft-notice">Full-recording recovery: keep the complete original and save every replacement word. This resolves the original received dependency. If source order is ready it can answer now; otherwise the review stays saved on the PC until explicit commitment. No original word alignment or earlier NPC knowledge is invented.</p>}
   {!turn&&!wholeMode&&sourceAnalysis&&candidates.length>0&&<label className="checkbox"><input type="checkbox" checked={replacementMode} onChange={e=>{setReplacementMode(e.target.checked);setConfirmed(false);}}/>Link this recording as a replacement for unclear speech</label>}
   {replacementMode&&<section aria-label="Linked repetition target"><p>Select original recorded contributions to supersede. Split accepted boundaries first to replace only part of one. Original audio and heard replies stay in the audit. Review the new speakers independently; names take effect at this new recording, not earlier.</p><label>Original speech to replace<select aria-label="Original speech to replace" value={originalId} onChange={e=>{setOriginalId(e.target.value);setSuperseded([]);setConfirmed(false);}}><option value="">Choose original source</option>{candidates.map(t=><option key={t.id} value={t.id}>{t.user_text.slice(0,120)} · revision {t.input_group!.revision}</option>)}</select></label>{original?.input_group?.members.flatMap(m=>m.source.contributions).filter(c=>c.source).map(c=><label key={c.id} className="checkbox"><input type="checkbox" checked={superseded.includes(c.id)} onChange={e=>{setSuperseded(ids=>e.target.checked?[...ids,c.id]:ids.filter(id=>id!==c.id));setConfirmed(false);}}/>Replace original words {c.source!.word_ids[0]+1}–{c.source!.word_ids.at(-1)!+1}: {c.text}</label>)}</section>}
   {members.map((m,i)=>{const analysis=analysisFor(m.source?.analysis_id);const frameReview=sourceFrameReview??acceptedSources.find(s=>s.analysis.id===m.source?.analysis_id)?.frames;return <section key={m.id} aria-label={`Contribution ${i+1}`}>
    <label>Speaker for contribution {i+1}<select aria-label={`Speaker for contribution ${i+1}`} value={m.attribution?.casting_id??(m.attribution?.anonymous_id?'anonymous':'gm')} onChange={e=>{
     const cast=roster?.castings.find(c=>c.id===e.target.value);
     edit(m.id,{attribution:cast?{table_session_id:cast.session_id,casting_id:cast.id,expected_casting_version:cast.version,role:m.attribution?.role??'player_character'}:null,role:cast?null:'gm_narration'});
    }}><option value="gm">Unassigned GM narration</option>{m.attribution?.anonymous_id&&<option value="anonymous">Reviewed anonymous participant</option>}{roster?.castings.filter(c=>c.session_id===(m.attribution?.table_session_id??sessionId)).map(c=><option key={c.id} value={c.id}>{roster.players.find(p=>p.id===c.player_id)?.label} → {roster.player_characters.find(p=>p.id===c.player_character_id)?.name??'Anonymous portrayal'}</option>)}</select></label>
    {manual&&<button type="button" onClick={()=>edit(m.id,{attribution:{...manual},role:null})}>Use current Speak as for contribution {i+1}</button>}
    <label>Role for contribution {i+1}<select aria-label={`Role for contribution ${i+1}`} value={m.attribution?.role??m.role??'gm_narration'} onChange={e=>m.attribution?edit(m.id,{attribution:{...m.attribution,role:e.target.value as InputRole},role:null}):edit(m.id,{role:e.target.value as 'gm_narration'|'out_of_character'})}>{(m.attribution?['player_character','gm_narration','out_of_character'] as const:['gm_narration','out_of_character'] as const).map(role=><option key={role} value={role}>{roleName(role)}</option>)}</select></label>
    <label>Text for contribution {i+1}<textarea aria-label={`Text for contribution ${i+1}`} rows={2} maxLength={8000} value={m.text} onChange={e=>edit(m.id,{text:e.target.value})}/></label>
    {m.source&&<section aria-label={`Source words for contribution ${i+1}`}>
     {frameReview&&m.source.word_ids.some(id=>frameReview.excluded_word_ids.includes(id))&&<p className="draft-notice">Previously accepted audio · keep this contribution inaudible. Its original words stay in the audit and are excluded from new NPC speech.</p>}
     <p className="field-hint">Original source words {m.source.word_ids[0]+1}–{m.source.word_ids.at(-1)!+1}{analysis?` · ${(analysis.transcript.words[m.source.word_ids[0]].start_sample/16000).toFixed(2)}–${(analysis.transcript.words[m.source.word_ids.at(-1)!].end_sample/16000).toFixed(2)} seconds`:''}. Excluded speech must be marked OOC or inaudible, so no original words disappear.</p>
     {analysis&&<p className="draft-notice">Analysis: {[...new Set(analysis.draft.utterances.filter(span=>span.word_ids.some(id=>m.source!.word_ids.includes(id))).map(span=>span.state.replaceAll('_',' ')))].join(' · ')}. {analysis.draft.utterances.some(span=>span.state==='possible_overlap'&&span.word_ids.some(id=>m.source!.word_ids.includes(id)))?'Overlapping voices have not been separated. Check or repeat the words before accepting.':'Check the original audio and choose the intended speaker.'}</p>}
     {analysis&&<details><summary>Original words and analysis hints</summary><p>{sourceText(m.source.word_ids,m.source.analysis_id)}</p>{analysis.draft.utterances.filter(span=>span.word_ids.some(id=>m.source!.word_ids.includes(id))).map(span=><section key={span.id}><p>{span.state.replaceAll('_',' ')} · {span.decision.state.replaceAll('_',' ')}: {span.decision.reason??'Choose the intended speaker manually.'}</p>{span.decision.preview&&<p>Private analysis hint: {span.decision.preview.private.player_label} → {span.decision.preview.private.character_name??'Anonymous portrayal'}. NPC view at analysis: {span.decision.preview.public.name_known_to_npc?.value??'Unnamed participant'}.</p>}{span.state==='clean'&&span.decision.suggested_selection&&m.source!.word_ids.every(id=>span.word_ids.includes(id))&&<button type="button" onClick={()=>edit(m.id,{attribution:{...span.decision.suggested_selection!},role:null})}>Use analyzed speaker for contribution {i+1}</button>}</section>)}</details>}
     {analysis&&(!turn||boundaryMode)&&m.source.word_ids.length>1&&<><label>Split before word in contribution {i+1}<select aria-label={`Split before word in contribution ${i+1}`} value={splitPoints[m.id]??m.source.word_ids[1]} onChange={e=>setSplitPoints(values=>({...values,[m.id]:Number(e.target.value)}))}>{m.source.word_ids.slice(1).map(id=><option key={id} value={id}>{id+1}: {analysis.transcript.words[id].text.trim()}</option>)}</select></label><p className="field-hint">Splitting restores each side from its original source words. Apply transcript corrections after adjusting boundaries.</p><button type="button" disabled={members.length>=32} onClick={()=>split(i)}>Split contribution {i+1}</button></>}
     {analysis&&(!turn||boundaryMode)&&members[i+1]?.source?.analysis_id===m.source.analysis_id&&members[i+1].source!.word_ids[0]===m.source.word_ids.at(-1)!+1&&selectionKey(members[i+1].attribution)===selectionKey(m.attribution)&&(members[i+1].role??null)===(m.role??null)&&deliveryKey(members[i+1])===deliveryKey(m)&&<button type="button" onClick={()=>merge(i)}>Merge contribution {i+1} with next</button>}
     <label className="checkbox"><input type="checkbox" checked={m.source.review_confirmed} onChange={e=>edit(m.id,{source:{...m.source!,review_confirmed:e.target.checked}})}/>I checked the transcript, boundaries, speaker and role for contribution {i+1}</label>
    </section>}
    <InputDelivery campaignId={campaignId} npcId={npcId} sessionId={m.attribution?.table_session_id??sessionId} value={{audible:m.audible??true,listening_npc_ids:m.listening_npc_ids??[],introduction_subject:m.introduction_subject??null}} onChange={value=>edit(m.id,value)} disabled={controlsDisabled}/>
    {!turn&&!m.source&&<button type="button" disabled={members.length===1} onClick={()=>setMembers(rows=>rows.filter(v=>v.id!==m.id))}>Remove contribution {i+1}</button>}
   </section>;})}
   {!turn&&!wholeMode&&<button type="button" disabled={members.length>=32} onClick={()=>setMembers(rows=>[...rows,empty()])}>Add contribution</button>}
   {(turn||replacementMode||wholeMode)&&<><label>{wholeMode?"Whole recording recovery reason":"Group correction reason"}<textarea aria-label={wholeMode?"Whole recording recovery reason":"Group correction reason"} rows={2} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label>{!wholeMode&&<label>Later replies<select value={policy} onChange={e=>setPolicy(e.target.value)}><option value="keep_heard">Keep heard replies for GM resolution</option><option value="invalidate_replies">Invalidate later replies, retain evidence</option></select></label>}<label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>{wholeMode?"I checked the full repetition. Resolve the original source and save this review; hold it until its source order is ready.":"I will resolve the retained reply and affected dialogue as GM."}</label></>}
  </fieldset>
  <p className="field-hint">{members.length} contribution(s) · {count} / 8000 characters. Consecutive contributions from the same participant and role are joined into a complete utterance before learning introductions.</p>
  <button className="primary" disabled={disabled||busy||!activation||!pending&&(submitDisabled||count>8000||members.some(m=>!m.text.trim()||m.source&&!m.source.review_confirmed)||(!!turn||replacementMode||wholeMode)&&(!reason.trim()||!confirmed)||replacementMode&&(!original||!superseded.length))} onClick={()=>void submit()}>{pending?'Retry unconfirmed group':wholeMode?'Save complete recovery':replacementMode?'Replace unclear speech with this recording':turn?boundaryMode?'Apply boundary revision':'Apply group correction':'Send contributions together'}</button>
  {onCancel&&<button type="button" disabled={busy} onClick={onCancel}>Close group correction</button>}
 </details>;
}
