import {useEffect,useState} from 'react';
import type {Activation,GroupContribution,Turn} from '../conversations';
import type {TableSelection} from '../table';
import {GroupInput} from './GroupInput';

export function PendingSourceGroups({conversationId,campaignId,npcId,sessionId,clientId,activation,manual,activeKey,disabled,onSubmitted}:{conversationId:string;campaignId:string;npcId:string;sessionId:string|null;clientId:string;activation:Activation|null;manual:TableSelection|null;activeKey?:string;disabled:boolean;onSubmitted:(value:Turn)=>void}){
 const [items,setItems]=useState<{key:string;members:GroupContribution[]}[]>([]);
 useEffect(()=>{
  const load=()=>{const found:typeof items=[];try{for(let i=0;i<sessionStorage.length;i++){const key=sessionStorage.key(i);if(!key?.startsWith(`rpg:recording-group:${conversationId}:`)||key===activeKey)continue;const value=JSON.parse(sessionStorage.getItem(key)??'null');if(value?.pending?.body.client_id===clientId)found.push({key,members:value.pending.body.members});}}catch{}setItems(found);};
  load();const timer=setInterval(load,1000);return()=>clearInterval(timer);
 },[conversationId,clientId,activeKey]);
 if(!items.length)return null;
 return <section className="transcript-review" aria-label="Unconfirmed source group recovery"><h3>Unconfirmed recording groups</h3><p>These exact requests are saved in this tab. The PC may already have accepted or durably held them. Resume this conversation and retry to confirm the outcome without duplicating words or introductions.</p>{items.map(item=><GroupInput key={item.key} campaignId={campaignId} npcId={npcId} conversationId={conversationId} sessionId={sessionId} activation={activation} clientId={clientId} manual={manual} initialMembers={item.members} storageKey={item.key} disabled={disabled} onHeld={()=>setItems(rows=>rows.filter(r=>r.key!==item.key))} onSubmitted={value=>{setItems(rows=>rows.filter(r=>r.key!==item.key));onSubmitted(value);}}/>)}</section>;
}
