import {pendingRecordings,removePendingRecording} from './recordingOutbox';
import type {CampaignDeleted} from './components/DeleteCampaignDialog';

/** Remove this browser's pending uploads; the server has already deleted scope. */
export async function clearDeletedCampaignAudio(result:CampaignDeleted){
 const ids=result.storage_ids??[result.campaign_id,...result.character_ids,...result.conversation_ids];
 for(const storage of [sessionStorage,localStorage])for(const key of Object.keys(storage))if(key.startsWith('rpg:')&&ids.some(id=>key.includes(id)))storage.removeItem(key);
 if(!globalThis.indexedDB)return;
 const characters=new Set(result.character_ids);
 for(const item of await pendingRecordings())if(characters.has(item.character_id))await removePendingRecording(item.client_id,item.id);
}
