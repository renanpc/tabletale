import {useState} from 'react';
import {request} from '../api';
import type {PublicSpeaker} from '../table';

export interface ContactSummary {contact:{id:string;public_ref:string};public:PublicSpeaker}
export interface Relationship {id:string;contact_id:string;kind:string;position:number;active:boolean;evidence:{target_contact_id?:string;reason?:string}}
interface Selection {action:'link'|'unlink';source_contact_id:string;target_contact_id:string;position:number;link_event_id:string|null}
interface Impact {expected_etag:string;contacts:{contact_id:string;before:PublicSpeaker;after:PublicSpeaker}[];affected_turns:{id:string;text:string;state:string;scene_position:number}[]}

export function ContactRelationships({npcId,contacts,relationships,reason,disabled,onApply}:{npcId:string;contacts:ContactSummary[];relationships:Relationship[];reason:string;disabled:boolean;onApply:(path:string,fields:Record<string,unknown>)=>void}){
 const [source,setSource]=useState(''),[target,setTarget]=useState(''),[position,setPosition]=useState(0),[split,setSplit]=useState(''),[mode,setMode]=useState<'link'|'unlink'>('link');
 const [impact,setImpact]=useState<{selection:Selection;value:Impact}|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[confirmed,setConfirmed]=useState(false);
 const label=(id:string)=>{const index=contacts.findIndex(c=>c.contact.id===id);return `Contact ${index+1}: ${contacts[index]?.public.name_known_to_npc?.value??'Unnamed participant'}`;};
 const reset=()=>{setImpact(null);setConfirmed(false);setError('');};
 const preview=async()=>{setBusy(true);reset();try{const original=relationships.find(e=>e.id===split);const selection:Selection={action:mode,source_contact_id:mode==='unlink'?original!.contact_id:source,target_contact_id:mode==='unlink'?original!.evidence.target_contact_id!:target,position,link_event_id:mode==='unlink'?split:null};const value=await request<Impact>(`/api/characters/${npcId}/contact-relationships/preview`,undefined,'POST',selection);setImpact({selection,value});}catch(e){setError(String(e));}finally{setBusy(false);}};
 return <details><summary>Merge or split NPC contacts · preview changes</summary><p>A merge tells this NPC that two contacts represent the same person. A split withdraws a particular merge. Introductions stay attached to their original source, so splitting restores each side's own evidence. Voice profiles and original transcripts are preserved.</p>
  <fieldset disabled={disabled||busy}><legend>Contact change</legend>
   <label>Contact operation<select aria-label="Contact operation" value={mode} onChange={e=>{setMode(e.target.value as 'link'|'unlink');reset();}}><option value="link">Merge contacts</option><option value="unlink">Split a previous merge</option></select></label>
   {mode==='link'?<><label>Contact to merge<select aria-label="Contact to merge" value={source} onChange={e=>{setSource(e.target.value);reset();}}><option value="">Choose a contact</option>{contacts.map(c=><option key={c.contact.id} value={c.contact.id}>{label(c.contact.id)}</option>)}</select></label><label>Keep under contact<select aria-label="Keep under contact" value={target} onChange={e=>{setTarget(e.target.value);reset();}}><option value="">Choose a contact</option>{contacts.map(c=><option key={c.contact.id} value={c.contact.id}>{label(c.contact.id)}</option>)}</select></label></>:<label>Merge to split<select aria-label="Merge to split" value={split} onChange={e=>{setSplit(e.target.value);reset();}}><option value="">Choose a previous merge</option>{relationships.filter(e=>e.kind==='contact_link'&&e.active).map(e=><option key={e.id} value={e.id}>{label(e.contact_id)} → {label(e.evidence.target_contact_id!)} · position {e.position}</option>)}</select></label>}
   <label>Contact change effective from position<input aria-label="Contact change effective from position" type="number" min={0} max={1000000} value={position} onChange={e=>{setPosition(Number(e.target.value));reset();}}/></label>
   <p className="field-hint">Use the original merge position for a retroactive split, or a later position to change recognition from that scene onward. Later relationships are checked for conflicts.</p>
   <button type="button" disabled={mode==='link'?(!source||!target||source===target):!split} onClick={()=>void preview()}>Preview contact change</button>
   {error&&<p role="alert" className="error">{error}</p>}
   {impact&&<section aria-label="Contact change preview"><h4>Affected NPC acquaintance</h4>{impact.value.contacts.map(c=><p key={c.contact_id}>{label(c.contact_id)}: {c.before.known_aliases?.join(', ')||'unnamed'} → {c.after.known_aliases?.join(', ')||'unnamed'} · {c.before.contact_ref===c.after.contact_ref?'contact reference retained':'contact reference changes'}</p>)}
    <details><summary>{impact.value.affected_turns.length} affected stored inputs</summary>{impact.value.affected_turns.map(t=><p key={t.id}>Position {t.scene_position} · {t.state}: {t.text}</p>)}</details>
    <p>Original speaker snapshots, accepted words and heard audio remain in the audit history. Effective model context is rebuilt according to the chosen timeline position. Active or unplayed replies are stopped for explicit GM resolution.</p>
    <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I reviewed the affected contacts and inputs</label>
    <button type="button" disabled={!confirmed||!reason.trim()} onClick={()=>{onApply(`/api/characters/${npcId}/contact-relationships`,{...impact.selection,expected_etag:impact.value.expected_etag,confirm:true});reset();}}>Apply reviewed contact change</button>
   </section>}
  </fieldset>
 </details>;
}
