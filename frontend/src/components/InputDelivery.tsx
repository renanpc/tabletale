import {useState} from 'react';
import {request} from '../api';
import type {CharacterRecord} from '../library';
import type {Roster,TableSelection} from '../table';

export interface DeliveryOptions {audible:boolean;listening_npc_ids:string[];introduction_subject:TableSelection|null}
export const defaultDelivery:DeliveryOptions={audible:true,listening_npc_ids:[],introduction_subject:null};

export function InputDelivery({campaignId,npcId,sessionId,value,onChange,disabled}:{campaignId:string;npcId:string;sessionId:string|null;value:DeliveryOptions;onChange:(value:DeliveryOptions)=>void;disabled:boolean}){
 const [roster,setRoster]=useState<Roster|null>(null),[npcs,setNPCs]=useState<CharacterRecord[]>([]),[error,setError]=useState('');
 const load=async()=>{try{const [people,characters]=await Promise.all([request<Roster>(`/api/campaigns/${campaignId}/table-roster`),request<CharacterRecord[]>(`/api/campaigns/${campaignId}/characters?archived=all`)]);setRoster(people);setNPCs(characters);}catch(e){setError(String(e));}};
 return <details onToggle={e=>{if(e.currentTarget.open)void load();}}><summary>Who hears this input / introduced participant</summary>
  {error&&<p role="alert">{error}</p>}
  <fieldset disabled={disabled}><legend>In-world delivery</legend>
   <label className="checkbox"><input type="checkbox" checked={value.audible} onChange={e=>onChange({...value,audible:e.target.checked})}/>The selected NPC can hear this input</label>
   <p className="field-hint">Inaudible or OOC input is saved for the GM and produces no NPC reply or acquaintance. Additional listeners learn only introductions they hear; they do not automatically reply.</p>
   {npcs.filter(n=>n.id!==npcId&&!n.archived).map(n=><label key={n.id} className="checkbox"><input type="checkbox" checked={value.listening_npc_ids.includes(n.id)} onChange={e=>onChange({...value,listening_npc_ids:e.target.checked?[...value.listening_npc_ids,n.id]:value.listening_npc_ids.filter(id=>id!==n.id)})}/>{n.name} is also present and listening</label>)}
   <label>Participant being introduced by someone else<select aria-label="Participant being introduced" disabled={!sessionId} value={value.introduction_subject?.casting_id??''} onChange={e=>{const casting=roster?.castings.find(c=>c.id===e.target.value);onChange({...value,introduction_subject:casting&&sessionId?{table_session_id:sessionId,casting_id:casting.id,expected_casting_version:casting.version,role:'player_character'}:null});}}><option value="">Unresolved · ask the GM to review</option>{roster?.castings.filter(c=>c.session_id===sessionId).map(c=><option key={c.id} value={c.id}>{roster.players.find(p=>p.id===c.player_id)?.label} → {roster.player_characters.find(p=>p.id===c.player_character_id)?.name??'Anonymous portrayal'}</option>)}</select></label>
   <p className="field-hint">For “This is Mira”, select who was pointed to. This private selection binds the spoken name to a contact; it does not reveal the private roster name. Clear it after that introduction.</p>
   <button type="button" onClick={()=>onChange(defaultDelivery)}>Reset delivery to selected NPC only</button>
  </fieldset>
 </details>;
}
