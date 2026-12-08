import {useEffect,useState} from 'react';
import {ApiError,request} from '../api';
import type {PublicSpeaker,TableSelection} from '../table';
import {ContactRelationships,type Relationship} from './ContactRelationships';

interface Evidence {id:string;kind:string;position:number;active:boolean;source_live:boolean;source_turn_id:string|null;evidence:{name?:string;quote?:string;reason?:string};receipt:{accepted_text?:string;source_kind?:string}}
interface Contact {contact:{id:string;public_ref:string};public:PublicSpeaker;events:Evidence[]}
interface Acquaintance {scene_position:number;contacts:Contact[];perception_rules:{subject_key:string;version:number}[];unresolved?:Evidence[];relationships?:Relationship[]}
interface Pending {path:string;body:Record<string,unknown>}

export function AcquaintancePanel({npcId,selection,subjectKey,readOnly}:{npcId:string;selection:TableSelection|null;subjectKey?:string;readOnly:boolean}){
 const key=`rpg:identity-command:${npcId}`;
 const [open,setOpen]=useState(false),[data,setData]=useState<Acquaintance|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const [reason,setReason]=useState(''),[name,setName]=useState(''),[position,setPosition]=useState(0),[replacement,setReplacement]=useState('');
 const [pending,setPending]=useState<Pending|null>(()=>{try{return JSON.parse(sessionStorage.getItem(key)??'null');}catch{return null;}});
 const refresh=async()=>{const value=await request<Acquaintance>(`/api/characters/${npcId}/personal-acquaintance`);setData(value);return value;};
 useEffect(()=>{if(!open)return;let alive=true;const poll=()=>void refresh().catch(e=>{if(alive)setError(String(e));});poll();const timer=setInterval(poll,4000);return()=>{alive=false;clearInterval(timer);};},[open,npcId]);
 const execute=async(command:Pending)=>{setBusy(true);setError('');try{await request(command.path,undefined,'POST',command.body);sessionStorage.removeItem(key);setPending(null);await refresh();}catch(e){if(e instanceof ApiError&&e.status>=400&&e.status<500){sessionStorage.removeItem(key);setPending(null);setError('Change rejected. Reload the evidence and preview it again. '+String(e));await refresh().catch(()=>{});}else setError('Change not confirmed. Retry the saved command to avoid applying it twice. '+String(e));}finally{setBusy(false);}};
 const change=(path:string,fields:Record<string,unknown>)=>{if(!reason.trim()||pending)return;const command={path,body:{...fields,command_id:crypto.randomUUID(),reason}};sessionStorage.setItem(key,JSON.stringify(command));setPending(command);void execute(command);};
 return <details onToggle={e=>setOpen(e.currentTarget.open)}><summary>What this NPC knows about participants</summary>{open&&<>
  <p>Voice recognition identifies a private player. Names below are only what this NPC heard or what you explicitly established it already knew. An alias is a reported name, never a verified identity or campaign fact.</p>
  {error&&<p role="alert" className="error">{error}</p>}
  {pending&&<p role="status">A saved identity change awaits confirmation. <button disabled={busy||readOnly} onClick={()=>void execute(pending)}>Retry saved identity change</button></p>}
  <fieldset disabled={readOnly||busy||!!pending}><legend>Explicit GM changes</legend>
   <label>Reason for identity change<textarea value={reason} maxLength={2000} onChange={e=>setReason(e.target.value)}/></label>
   <p className="field-hint">Participant actions use the current private Speak as selection. Select the intended character before establishing a name or approving someone else's introduction.</p>
   <label>Name this NPC already knows<input value={name} maxLength={120} onChange={e=>setName(e.target.value)}/></label>
   <label>Acquainted from timeline position<input type="number" min={0} max={1000000} value={position} onChange={e=>setPosition(Number(e.target.value))}/></label>
   <button disabled={!selection||!name.trim()||!reason.trim()} onClick={()=>change(`/api/characters/${npcId}/prior-acquaintance`,{selection,name,position})}>Establish prior acquaintance</button>
   <p>Recognition of the selected portrayal: explicitly separate a disguise from a familiar contact, or establish that the NPC recognizes the original contact. Voice profiles are unchanged.</p>
   {(['separate','recognize'] as const).map(mode=><button key={mode} disabled={!selection||!reason.trim()} onClick={()=>change(`/api/characters/${npcId}/perception`,{selection,mode,expected_version:data?.perception_rules.find(r=>r.subject_key===subjectKey)?.version??0,description:''})}>{mode==='separate'?'Treat selected portrayal as unrecognized':'Recognize selected portrayal as original contact'}</button>)}
   <label>Corrected reported name<input value={replacement} maxLength={120} onChange={e=>setReplacement(e.target.value)}/></label>
   <p className="field-hint">Use a name correction or withdraw a specific claim below. Original transcripts and heard audio remain available for GM inspection; withdrawn evidence is filtered from future NPC context.</p>
   {data?.unresolved?.filter(event=>event.active&&event.kind==='suggestion').map(event=><section key={event.id} className="draft-notice"><h4>Unresolved introduction: {event.evidence.name}</h4><blockquote>{event.evidence.quote}</blockquote><p>This narration has no resolved participant. No NPC name was learned automatically.</p><button disabled={!selection||!reason.trim()} onClick={()=>change(`/api/identity-events/${event.id}/approve`,{selection})}>Approve introduction for selected participant</button><button disabled={!reason.trim()} onClick={()=>change(`/api/identity-events/${event.id}/retcon`,{replacement:null})}>Dismiss introduction suggestion</button></section>)}
   {data?.contacts.map((contact,index)=><section key={contact.contact.id} className="draft-notice"><h4>Contact {index+1}: {contact.public.name_known_to_npc?.value??'Unnamed participant'}</h4>
    <p>{contact.public.familiarity.replaceAll('_',' ')}{contact.public.known_aliases?.length?` · Reported aliases: ${contact.public.known_aliases.join(', ')}`:''}</p>
    <details><summary>Introduction evidence and revisions</summary>{contact.events.map(event=><article key={event.id}><p><strong>{event.kind.replaceAll('_',' ')}</strong> · position {event.position} · {event.active?'active':'withdrawn / outside current timeline'}</p>
     {event.evidence.name&&<p>Reported name: {event.evidence.name}</p>}{event.evidence.quote&&<blockquote>{event.evidence.quote}</blockquote>}
     {event.receipt.accepted_text&&<details><summary>{event.source_live?'Accepted source transcript':'Archived source receipt'}</summary><p>{event.receipt.accepted_text}</p></details>}
     {event.evidence.reason&&<p>GM audit: {event.evidence.reason}</p>}
     {event.active&&event.kind==='suggestion'&&<button disabled={!selection||!reason.trim()} onClick={()=>change(`/api/identity-events/${event.id}/approve`,{selection})}>Approve introduction for selected participant</button>}
     {event.active&&['self_introduction','alias','third_party','gm_prior','amend_name'].includes(event.kind)&&<><button disabled={!reason.trim()||!replacement.trim()} onClick={()=>change(`/api/identity-events/${event.id}/retcon`,{replacement})}>Correct reported name</button><button disabled={!reason.trim()} onClick={()=>change(`/api/identity-events/${event.id}/retcon`,{replacement:null})}>Withdraw name claim</button></>}
    </article>)}</details>
   </section>)}
  </fieldset>
  {data&&<ContactRelationships npcId={npcId} contacts={data.contacts} relationships={data.relationships??[]} reason={reason} disabled={readOnly||busy||!!pending} onApply={change}/>}
  <p className="field-hint">Current campaign timeline position: {data?.scene_position??'Loading…'}. A different NPC receives its own acquaintance history.</p>
  <button disabled={busy} onClick={()=>void refresh().catch(e=>setError(String(e)))}>Reload NPC acquaintance</button>
 </>}</details>;
}
