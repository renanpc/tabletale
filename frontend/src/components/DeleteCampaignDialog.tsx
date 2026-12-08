import {useEffect,useState} from 'react';
import {request} from '../api';
import type {Campaign} from '../library';
import {VoiceDialog} from './VoiceFirstTools';

interface Impact {name:string;expected_version:number;expected_etag:string;counts:Record<string,number>;files:number}
export interface CampaignDeleted {deleted:boolean;campaign_id:string;character_ids:string[];conversation_ids:string[];storage_ids?:string[];cleanup_pending:number}

export function DeleteCampaignDialog({campaign,onClose,onDeleted}:{campaign:Campaign;onClose:()=>void;onDeleted:(result:CampaignDeleted)=>void}){
 const [impact,setImpact]=useState<Impact>(),[name,setName]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[revision,setRevision]=useState(0);
 useEffect(()=>{const abort=new AbortController();setImpact(undefined);setError('');setName('');void request<Impact>(`/api/campaigns/${campaign.id}/deletion-preview`,abort.signal).then(setImpact).catch(e=>{if(!abort.signal.aborted)setError(String(e));});return()=>abort.abort();},[campaign.id,revision]);
 async function remove(){if(!impact||name!==impact.name||busy)return;setBusy(true);setError('');try{const result=await request<CampaignDeleted>(`/api/campaigns/${campaign.id}`,undefined,'DELETE',{expected_version:impact.expected_version,expected_etag:impact.expected_etag,confirm_name:name});onDeleted(result);}catch(e){setError(String(e));}finally{setBusy(false);}}
 return <VoiceDialog open title="Delete campaign permanently" onClose={()=>{if(!busy)onClose();}}>
  <p>This permanently deletes <strong>{campaign.name}</strong> and its contents, including archived items. This cannot be undone.</p>
  {!impact&&!error&&<p role="status">Checking campaign contents…</p>}
  {impact&&<><ul className="deletion-counts"><li>{impact.counts.characters??0} NPCs, their profiles and voices</li><li>{impact.counts.conversations??0} conversations and {impact.counts.conversation_turns??0} turns</li><li>{impact.counts.campaign_players??0} players, including saved voice recordings and voiceprints</li><li>Campaign notes, NPC memories and {impact.files} unshared audio files</li></ul><p className="field-hint">Assets used by another campaign are kept. Existing backups and exports are separate copies and are kept.</p><label>Type the campaign name to confirm<input autoComplete="off" value={name} disabled={busy} onChange={e=>setName(e.target.value)}/></label></>}
  {error&&<p role="alert" className="error">{error}</p>}
  <div className="button-row"><button className="danger-button" disabled={busy||!impact||name!==impact.name} onClick={()=>void remove()}>{busy?'Deleting…':'Delete permanently'}</button><button disabled={busy} onClick={onClose}>Cancel</button>{error&&<button disabled={busy} onClick={()=>setRevision(v=>v+1)}>Reload deletion preview</button>}</div>
 </VoiceDialog>;
}
