import {useEffect,useState} from 'react';
import {request} from '../api';
import '../table.css';
import {SpeakerPanel} from './SpeakerPanel';
import {AcquaintancePanel} from './AcquaintancePanel';
import {roleName,npcSpeakerName,type Roster,type TableSelection,type InputRole,type Attribution,type Player,type PC} from '../table';

const empty:Roster={players:[],player_characters:[],sessions:[],castings:[]};
export function TablePanel({campaignId,npcId,readOnly,onSelection,onSession}:{campaignId:string;npcId?:string;readOnly:boolean;onSelection:(value:TableSelection|null)=>void;onSession?:(id:string|null)=>void}){
 const [open,setOpen]=useState(false),[roster,setRoster]=useState<Roster>(empty),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const [playerLabel,setPlayerLabel]=useState(''),[editingPlayer,setEditingPlayer]=useState<Player|null>(null),[pcName,setPCName]=useState(''),[notes,setNotes]=useState(''),[editingPC,setEditingPC]=useState<PC|null>(null);
 const [sessionId,setSessionId]=useState(''),[title,setTitle]=useState(''),[castPlayer,setCastPlayer]=useState(''),[castPC,setCastPC]=useState(''),[castRole,setCastRole]=useState<InputRole>('player_character');
 const [selected,setSelected]=useState(''),[role,setRole]=useState<InputRole>('player_character'),[preview,setPreview]=useState<Attribution|null>(null);
 const session=roster.sessions.find(s=>s.id===sessionId),casting=roster.castings.find(c=>c.id===selected&&c.session_id===sessionId);
 const refresh=async()=>{const result=await request<Roster>(`/api/campaigns/${campaignId}/table-roster`);setRoster(result);setSessionId(old=>result.sessions.some(s=>s.id===old)?old:result.sessions[0]?.id??'');return result;};
 useEffect(()=>{if(open)void refresh().catch(e=>setError(String(e)));},[open,campaignId]);
 useEffect(()=>{
  const selection=casting&&session?.enabled&&!readOnly?{table_session_id:session.id,casting_id:casting.id,expected_casting_version:casting.version,role}:null;
  onSelection(selection);setPreview(null);
  if(!selection||!npcId)return;
  const abort=new AbortController();let timer:ReturnType<typeof setTimeout>;
  const poll=async()=>{try{const value=await request<Attribution>('/api/table-attribution/preview',abort.signal,'POST',{npc_id:npcId,selection});if(!abort.signal.aborted)setPreview(value);}catch(e){if(!abort.signal.aborted)setError(String(e));}finally{if(!abort.signal.aborted)timer=setTimeout(()=>void poll(),2000);}};void poll();
  return()=>{abort.abort();clearTimeout(timer);};
 },[session?.id,session?.enabled,casting?.id,casting?.version,role,npcId,readOnly,onSelection]);
 useEffect(()=>()=>onSelection(null),[onSelection]);
 useEffect(()=>{onSession?.(session?.enabled&&!readOnly?session.id:null);return()=>onSession?.(null);},[session?.id,session?.enabled,readOnly,onSession]);
 const action=async(fn:()=>Promise<unknown>)=>{setBusy(true);setError('');try{await fn();await refresh();}catch(e){setError(String(e));await refresh().catch(()=>{});}finally{setBusy(false);}};
 const useCasting=(id:string)=>{setSelected(id);const c=roster.castings.find(c=>c.id===id);if(c)setRole(c.role);};
 return <details className="panel table-panel" onToggle={e=>setOpen(e.currentTarget.open)}><summary>Players &amp; characters · private GM roster</summary>
  <p>Map the human speaker to their current character. NPCs receive an anonymous contact until they hear an introduction or you establish prior acquaintance. Select speakers manually here or enable voice identification in the conversation tab after enrollment and calibration.</p>
  {error&&<p role="alert" className="error">{error}</p>}
  {open&&<><fieldset disabled={busy||readOnly}><legend>Private players</legend>
   <form onSubmit={e=>{e.preventDefault();void action(async()=>{await request(editingPlayer?`/api/players/${editingPlayer.id}`:`/api/campaigns/${campaignId}/players`,undefined,editingPlayer?'PUT':'POST',editingPlayer?{label:playerLabel,archived:!!editingPlayer.archived,expected_version:editingPlayer.version}:{label:playerLabel});setPlayerLabel('');setEditingPlayer(null);});}}>
    <label>Private player label<input required maxLength={120} value={playerLabel} onChange={e=>setPlayerLabel(e.target.value)}/></label><button disabled={!playerLabel.trim()}>{editingPlayer?'Save player label':'Add player'}</button>{editingPlayer&&<button type="button" onClick={()=>{setEditingPlayer(null);setPlayerLabel('');}}>Cancel player edit</button>}
   </form>
   <ul>{roster.players.map(p=><li key={p.id}>{p.label}{p.archived?' · archived':''} <button onClick={()=>{setEditingPlayer(p);setPlayerLabel(p.label);}}>Edit player</button> <button onClick={()=>void action(()=>request(`/api/players/${p.id}`,undefined,'PUT',{label:p.label,archived:!p.archived,expected_version:p.version}))}>{p.archived?'Restore player':'Archive player'}</button></li>)}</ul>
  </fieldset>
  <fieldset disabled={busy||readOnly}><legend>Player characters (private)</legend>
   <form onSubmit={e=>{e.preventDefault();void action(async()=>{await request(editingPC?`/api/player-characters/${editingPC.id}`:`/api/campaigns/${campaignId}/player-characters`,undefined,editingPC?'PUT':'POST',editingPC?{name:pcName,notes,archived:!!editingPC.archived,expected_version:editingPC.version}:{name:pcName,notes});setPCName('');setNotes('');setEditingPC(null);});}}>
    <label>Private character name<input required maxLength={120} value={pcName} onChange={e=>setPCName(e.target.value)}/></label><label>Private character notes<textarea maxLength={8000} rows={2} value={notes} onChange={e=>setNotes(e.target.value)}/></label><button disabled={!pcName.trim()}>{editingPC?'Save player character':'Add player character'}</button>{editingPC&&<button type="button" onClick={()=>{setEditingPC(null);setPCName('');setNotes('');}}>Cancel character edit</button>}
   </form>
   <ul>{roster.player_characters.map(p=><li key={p.id}>{p.name}{p.archived?' · archived':''} <button onClick={()=>{setEditingPC(p);setPCName(p.name);setNotes(p.notes);}}>Edit PC</button> <button onClick={()=>void action(()=>request(`/api/player-characters/${p.id}`,undefined,'PUT',{name:p.name,notes:p.notes,archived:!p.archived,expected_version:p.version}))}>{p.archived?'Restore PC':'Archive PC'}</button></li>)}</ul>
  </fieldset>
  <fieldset disabled={busy||readOnly}><legend>Table session and portrayals</legend>
   <form onSubmit={e=>{e.preventDefault();void action(async()=>{const value=await request<{id:string}>(`/api/campaigns/${campaignId}/table-sessions`,undefined,'POST',{title});await refresh();setSessionId(value.id);setSelected('');setTitle('');});}}><label>New table title<input required maxLength={120} value={title} onChange={e=>setTitle(e.target.value)}/></label><button disabled={!title.trim()}>Create table session</button></form>
   <label>Table session<select aria-label="Table session" value={sessionId} onChange={e=>{setSessionId(e.target.value);setSelected('');}}><option value="">Choose a table</option>{roster.sessions.map(s=><option key={s.id} value={s.id}>{s.title}</option>)}</select></label>
   {session&&<label className="checkbox"><input type="checkbox" checked={!!session.enabled} onChange={e=>{const enabled=e.target.checked;setRoster(old=>({...old,sessions:old.sessions.map(s=>s.id===session.id?{...s,enabled}:s)}));void action(()=>request(`/api/table-sessions/${session.id}`,undefined,'PUT',{title:session.title,enabled,expected_version:session.version}));}}/>Enable table speaker attribution</label>}
   <form onSubmit={e=>{e.preventDefault();void action(async()=>{const old=roster.castings.find(c=>c.session_id===sessionId&&c.player_id===castPlayer);await request(`/api/table-sessions/${sessionId}/castings${old?`/${old.id}`:''}`,undefined,old?'PUT':'POST',{...(old?{expected_version:old.version}:{player_id:castPlayer}),player_character_id:castPC||null,role:castRole});});}}>
    <div className="settings-grid"><label>Player to cast<select aria-label="Player to cast" required value={castPlayer} onChange={e=>{setCastPlayer(e.target.value);const c=roster.castings.find(c=>c.session_id===sessionId&&c.player_id===e.target.value);setCastPC(c?.player_character_id??'');setCastRole(c?.role??'player_character');}}><option value="">Choose a player</option>{roster.players.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
    <label>Current player character<select aria-label="Current player character" value={castPC} onChange={e=>setCastPC(e.target.value)}><option value="">Anonymous portrayal</option>{roster.player_characters.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    <label>Default input role<select aria-label="Default input role" value={castRole} onChange={e=>setCastRole(e.target.value as InputRole)}>{(['player_character','gm_narration','out_of_character'] as const).map(r=><option key={r} value={r}>{roleName(r)}</option>)}</select></label></div>
    <button disabled={!sessionId||!castPlayer}>Save portrayal</button>
   </form>
  </fieldset>
  <fieldset disabled={busy||readOnly||!session?.enabled}><legend>Current speaker · manual</legend>
   <label>Speak as<select aria-label="Speak as" value={selected} onChange={e=>useCasting(e.target.value)}><option value="">Legacy GM input · table attribution off</option>{roster.castings.filter(c=>c.session_id===sessionId&&roster.players.some(p=>p.id===c.player_id&&!p.archived)&&(!c.player_character_id||roster.player_characters.some(p=>p.id===c.player_character_id&&!p.archived))).map(c=><option key={c.id} value={c.id}>{roster.players.find(p=>p.id===c.player_id)?.label} → {roster.player_characters.find(p=>p.id===c.player_character_id)?.name??'Anonymous portrayal'}</option>)}</select></label>
   <label>This input is<select aria-label="This input is" value={role} onChange={e=>setRole(e.target.value as InputRole)}>{(['player_character','gm_narration','out_of_character'] as const).map(r=><option key={r} value={r}>{roleName(r)}</option>)}</select></label>
  </fieldset>
  {preview&&<p className="draft-notice" aria-label="NPC-visible speaker preview"><strong>NPC view:</strong> {npcSpeakerName(preview.public)}. Private player labels and character sheets are not shared.</p>}
  <p className="field-hint">Table audio is reviewed before submission. Select the speaker and input role before sending its transcript. Saved portrayals and per-turn snapshots keep earlier turns stable when the casting changes.</p>
  <SpeakerPanel campaignId={campaignId} sessionId={sessionId} roster={roster} readOnly={readOnly}/>
  {npcId&&<AcquaintancePanel key={npcId} npcId={npcId} selection={casting&&session?.enabled?{table_session_id:session.id,casting_id:casting.id,expected_casting_version:casting.version,role}:null} subjectKey={casting?.player_character_id??casting?.portrayal_id} readOnly={readOnly}/>}
  <button disabled={busy} onClick={()=>void action(refresh)}>Reload table roster</button></>}
 </details>;
}
