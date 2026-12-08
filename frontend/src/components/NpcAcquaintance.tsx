import {useState} from 'react';
import {playerSelection,type CampaignPlayers} from '../campaignPlayers';
import {AcquaintancePanel} from './AcquaintancePanel';
export function NpcAcquaintance({npcId,data,readOnly}:{npcId:string;data:CampaignPlayers;readOnly:boolean}){
 const people=data.players.filter(p=>!p.archived&&p.role==='player_character');const [selected,setSelected]=useState(people[0]?.id??'');const p=people.find(p=>p.id===selected);
 return <details><summary>What this NPC knows about players</summary><label>Player<select value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Choose a player</option>{people.map(p=><option key={p.id} value={p.id}>{p.name}{p.character_name?` as ${p.character_name}`:''}</option>)}</select></label><AcquaintancePanel npcId={npcId} selection={playerSelection(data,selected)} subjectKey={p?.character_id??p?.portrayal_id??undefined} readOnly={readOnly}/></details>;
}
