import {useState} from 'react';
import type {CaptureRepair,Recording} from '../conversations';

export function RecordHeldSource({source,disabled,onRecord}:{source:Recording;disabled:boolean;onRecord:(intent:CaptureRepair,tableId:string)=>void}){
 const [reason,setReason]=useState(''),[confirmed,setConfirmed]=useState(false);
 const table=source.speaker?.capture.table_session_id;
 if(!table||source.turn_id||source.repair_for&&!source.repair_reservation_id||!['failed','review'].includes(source.state))return null;
 return <details className="transcript-review" aria-label="Repeat held recording"><summary>Recover this whole recording by repeating it</summary>
  <p>The original recording and any failed transcript stay saved. Ask each participant to repeat clearly, one after another in a single recording. End with Send speech, then review every speaker and word. This does not resolve or send the original until the new review is saved.</p>
  {source.repair_for&&<p>This records another attempt for the same original held source. Saving its complete review explicitly supersedes the earlier saved draft and retains both recordings; it does not create a nested repair.</p>}
  <fieldset disabled={disabled}><legend>Explicit full-recording repetition</legend><label>Reason for recording a replacement<textarea aria-label="Reason for recording a replacement" maxLength={300} rows={2} value={reason} onChange={e=>{setReason(e.target.value);setConfirmed(false);}}/></label><label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>Keep the complete original and record a separate repetition for review.</label><button type="button" disabled={!confirmed||!reason.trim()} onClick={()=>onRecord({recording_id:source.repair_for??source.id,reason,confirm:true},table)}>Record replacement for this held source</button></fieldset>
 </details>;
}
