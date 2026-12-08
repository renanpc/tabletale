/** Browser-owned audio awaiting an HTTP acknowledgement. Never re-scope silently. */
export interface OutboxRecording {
 id:string;client_id:string;character_id:string;conversation_id:string;origin_activation_id:string;
 blob:Blob;metadata?:Record<string,unknown>;created_at:number;
}
const NAME='rpg-platform-audio-outbox',STORE='recordings';
export const OUTBOX_LIMIT=4;
let opening:Promise<IDBDatabase>|undefined;

function database():Promise<IDBDatabase>{
 if(!opening)opening=new Promise<IDBDatabase>((resolve,reject)=>{
  if(!globalThis.indexedDB){reject(new Error('This browser cannot save pending audio. Keep this tab open and download the recording before closing it.'));return;}
  const request=indexedDB.open(NAME,1);
  request.onupgradeneeded=()=>request.result.createObjectStore(STORE,{keyPath:'key'});
  request.onerror=()=>reject(request.error??new Error('Cannot open local audio storage.'));
  request.onblocked=()=>reject(new Error('Close other TableTale tabs to unlock local audio storage.'));
  request.onsuccess=()=>{request.result.onversionchange=()=>{request.result.close();opening=undefined;};resolve(request.result);};
 }).catch(error=>{opening=undefined;throw error;});
 return opening!;
}

export async function pendingRecordings():Promise<OutboxRecording[]>{
 const db=await database();return new Promise((resolve,reject)=>{
  const tx=db.transaction(STORE,'readonly'),request=tx.objectStore(STORE).getAll();
  tx.oncomplete=()=>resolve((request.result as OutboxRecording[]).sort((a,b)=>a.created_at-b.created_at||a.id.localeCompare(b.id)));
  tx.onabort=()=>reject(tx.error??new Error('Reading saved audio failed.'));
 });
}

export async function savePendingRecording(item:OutboxRecording):Promise<void>{
 if(!item.blob.size||item.blob.size>8*1024*1024)throw new Error('Pending audio must be between 1 byte and 8 MiB.');
 const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await item.blob.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('');
 const signature=JSON.stringify([hash,item.character_id,item.conversation_id,item.origin_activation_id,item.metadata??null]);
 const db=await database();return new Promise((resolve,reject)=>{
  const tx=db.transaction(STORE,'readwrite'),store=tx.objectStore(STORE),read=store.getAll();let failure:Error|undefined;
  read.onsuccess=()=>{
   const rows=read.result as (OutboxRecording&{key:string;signature:string})[],key=item.client_id+':'+item.id,known=rows.find(r=>r.key===key);
   if(known){if(known.signature!==signature){failure=new Error('Recording command already belongs to different saved audio.');tx.abort();}return;}
   const owned=rows.filter(r=>r.client_id===item.client_id);
   if(owned.length>=OUTBOX_LIMIT||rows.length>=8||rows.reduce((n,r)=>n+r.blob.size,0)+item.blob.size>64*1024*1024){failure=new Error('Local audio queue is full. Recover or discard saved recordings first. Keep this tab open to retain this unsaved recording.');tx.abort();return;}
   store.add({...item,key,signature});
  };
  tx.oncomplete=()=>resolve();
  tx.onabort=()=>reject(failure??tx.error??new Error('Saving audio failed. Keep the tab open and download this recording.'));
 });
}

export async function removePendingRecording(client:string,id:string):Promise<void>{
 const db=await database();return new Promise((resolve,reject)=>{
  const tx=db.transaction(STORE,'readwrite');tx.objectStore(STORE).delete(client+':'+id);
  tx.oncomplete=()=>resolve();tx.onabort=()=>reject(tx.error??new Error('Removing acknowledged audio failed. Retry with the same command identity.'));
 });
}
