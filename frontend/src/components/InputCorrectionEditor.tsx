import {useEffect,useState} from 'react';
import {ApiError,request} from '../api';
import {roleName,type InputRole,type TableSelection,type Attribution} from '../table';
import type {Turn} from '../conversations';

type Pending={client_id:string;command_id:string;expected_attempt:number;expected_attribution_version:number;attribution:TableSelection|null;corrected_text:string|null;reason:string;later_turns:string;confirm_retcon:true};

export function InputCorrectionEditor({turn,manual,activationId,clientId,onBeforeApply,onApplied,onCancel}:{turn:Turn;manual:TableSelection|null;activationId:string;clientId:string;onBeforeApply:()=>void;onApplied:(turn:Turn)=>void;onCancel:()=>void}){
 const key=`rpg:input-correction:${turn.id}`;
 const [pending,setPending]=useState<Pending|null>(()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}});
 const [useManual,setUseManual]=useState(pending?!!pending.attribution:!!manual),[role,setRole]=useState<InputRole>(pending?(pending.attribution?.role??turn.attribution?.public.role??'gm_narration'):(manual?.role??turn.attribution?.public.role??'gm_narration'));
 const [preview,setPreview]=useState<Attribution|null>(null),[previewError,setPreviewError]=useState('');
 const [text,setText]=useState(pending?.corrected_text??turn.user_text),[reason,setReason]=useState(pending?.reason??''),[policy,setPolicy]=useState(pending?.later_turns??'keep_heard'),[confirmed,setConfirmed]=useState(!!pending),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const proposed=pending?pending.attribution:(useManual&&manual?{...manual,role}:turn.attribution?.selection&&role!==turn.attribution.public.role?{...turn.attribution.selection,role}:null);
 const proposal=JSON.stringify(proposed);
 useEffect(()=>{setPreview(null);setPreviewError('');if(!proposed)return;const abort=new AbortController();void request<Attribution>('/api/table-attribution/preview',abort.signal,'POST',{npc_id:turn.character_id,selection:JSON.parse(proposal)}).then(value=>{if(!abort.signal.aborted)setPreview(value);}).catch(e=>{if(!abort.signal.aborted)setPreviewError(String(e));});return()=>abort.abort();},[proposal,turn.character_id]);
 async function apply(){
  setBusy(true);setError('');
  const original=turn.attribution?.selection;
  const selection=useManual&&manual?{...manual,role}:original&&role!==turn.attribution?.public.role?{...original,role}:null;
  try{
   onBeforeApply();
   const command=pending??{client_id:clientId,command_id:crypto.randomUUID(),expected_attempt:turn.attempt??1,expected_attribution_version:turn.attribution_version??1,attribution:selection,corrected_text:text.trim()===turn.user_text?null:text,reason,later_turns:policy,confirm_retcon:true as const};
   sessionStorage.setItem(key,JSON.stringify(command));setPending(command);
   const result=await request<{turn:Turn}>(`/api/activations/${activationId}/turns/${turn.id}/correct-input`,undefined,'POST',command);
   sessionStorage.removeItem(key);setPending(null);
   onApplied(result.turn);
  }catch(e){if(e instanceof ApiError&&e.status<500){sessionStorage.removeItem(key);setPending(null);}setError(String(e));}finally{setBusy(false);}
 }
 return <form className="transcript-review" aria-label="Correct accepted input" onSubmit={e=>{e.preventDefault();void apply();}}>
  <h3>Correct accepted input</h3><p>This records a new revision. Original attribution, generated text, audio and playback receipts remain in the audit. Unstarted input keeps its queue position. If output already began, affected output stops and regeneration requires explicit retry/resolution.</p>
  {error&&<p role="alert" className="error">{error}</p>}
  {pending&&<p role="status">A correction request is unconfirmed. Retry it unchanged to confirm the outcome; its command identity is saved in this tab.</p>}
  {preview&&<p aria-label="Correction speaker preview">Private assignment: {preview.private.player_label} → {preview.private.character_name??'Anonymous portrayal'} · {roleName(preview.public.role)}. NPC view: {preview.public.name_known_to_npc?.value??'Unnamed participant'}.</p>}{previewError&&<p className="field-hint">Assignment preview unavailable. The server will reject stale casting rather than silently choose another speaker. {previewError}</p>}
  <fieldset disabled={busy}><legend>Correct speaker, portrayal or transcript</legend>
   <fieldset disabled={!!pending}><legend>Proposed revision</legend>
   <label className="checkbox"><input type="checkbox" checked={useManual} onChange={e=>{setUseManual(e.target.checked);setRole(e.target.checked?manual?.role??role:turn.attribution?.public.role??'gm_narration');}}/>Use the current manual Speak as selection</label>
   <p>{useManual?manual?'The selected player/portrayal in the private roster will replace this assignment.':'Choose a player/portrayal in the private roster first.':'Keep the original speaker snapshot. Transcript corrections do not require re-enrollment.'}</p>
   <label>Corrected input role<select aria-label="Corrected input role" disabled={!manual&&!turn.attribution} value={role} onChange={e=>setRole(e.target.value as InputRole)}>{(['player_character','gm_narration','out_of_character'] as const).map(value=><option key={value} value={value}>{roleName(value)}</option>)}</select></label>
   <label>Corrected accepted transcript<textarea aria-label="Corrected accepted transcript" rows={3} maxLength={8000} value={text} onChange={e=>setText(e.target.value)}/></label>
   <label>Correction reason<textarea required aria-label="Correction reason" rows={2} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label>
   <label>Later replies<select aria-label="Later replies" value={policy} onChange={e=>setPolicy(e.target.value)}><option value="keep_heard">Keep already-heard later replies for GM resolution</option><option value="invalidate_replies">Invalidate later replies too; retain their evidence</option></select></label>
   <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I confirm the correction. Unstarted input stays queued; generated/heard replies require explicit GM resolution and Retry reply.</label>
   </fieldset>
   <button className="primary" disabled={!pending&&(!confirmed||!reason.trim()||!text.trim()||useManual&&!manual||!useManual&&text.trim()===turn.user_text&&role===(turn.attribution?.public.role??'gm_narration'))}>{pending?'Retry unconfirmed correction':'Apply input correction'}</button><button type="button" onClick={onCancel}>{pending?'Close unconfirmed correction':'Cancel correction'}</button>
  </fieldset>
 </form>;
}

type Audit={id:string;revision:number;reason:string;later_turns:string;affected_turn_ids:string[];before:Turn;after:{user_text:string;attribution:Turn['attribution'];correction_mode?:string;context?:Turn['context']};boundary_revision?:{revision:number;before_revision:number;mapping:{after_id:string;parts:{before_id:string;word_ids:number[]}[]}[]};playback_receipts?:{id:string;played_seconds:number;playback_complete:boolean}[]};
export function InputCorrectionHistory({turnId}:{turnId:string}){
 const [history,setHistory]=useState<Audit[]>(),[error,setError]=useState('');
 return <details onToggle={e=>{if(e.currentTarget.open)void request<Audit[]>(`/api/turns/${turnId}/input-corrections`).then(setHistory).catch(e=>setError(String(e)));}}><summary>Input correction history</summary>{error&&<p role="alert">{error}</p>}{history?.map(item=><section key={item.id}><h4>Revision {item.revision} · {item.reason}</h4><p>Before: {item.before.attribution?.private.player_label??'GM'} → {item.before.attribution?.private.character_name??'Unnamed / narration'}</p><p>{item.before.user_text}</p><p>After: {item.after.attribution?.private.player_label??'GM'} → {item.after.attribution?.private.character_name??'Unnamed / narration'}</p><p>{item.after.user_text}</p><p>{(item.after.correction_mode??item.after.context?.input_correction?.mode)==='queued_replace'?'Unstarted input replaced in place; queue order and timing preserved.':'Generated/heard output retained for explicit GM resolution.'}</p>{item.boundary_revision&&<details><summary>Accepted boundary word mapping · revision {item.boundary_revision.before_revision} → {item.boundary_revision.revision}</summary><ul>{item.boundary_revision.mapping.map((m,i)=><li key={m.after_id}>Revised contribution {i+1}: {m.parts.map(p=>p.word_ids.length?`original words ${p.word_ids[0]+1}–${p.word_ids.at(-1)!+1}`:'original typed anchor').join('; ')}</li>)}</ul></details>}<p>Original generated reply: {item.before.assistant_text||'(none)'}</p><p>Confirmed complete heard chunks: {(item.before.audio_chunks??[]).filter(c=>item.playback_receipts?.find(r=>r.id===c.chunk_id)?.playback_complete??c.playback_complete).map(c=>c.text).join('')||'(none)'} · {(item.playback_receipts?.reduce((n,r)=>n+r.played_seconds,0)??item.before.played_seconds).toFixed(1)} seconds played. The original correction-time snapshot remains unchanged.</p><p>{item.affected_turn_ids.length} later input(s) reviewed · {item.later_turns==='keep_heard'?'Heard later replies kept for GM resolution':'Later replies invalidated'}</p></section>)}</details>;
}
