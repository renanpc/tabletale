import {useEffect,useRef,useState} from 'react';

import {request} from '../api';

import {EnrollmentMicrophone} from '../audioCapture';

import type {Roster} from '../table';



type Quality={voiced_seconds:number;duration_seconds:number};

type Sample={id:string;player_id:string;model_id:string;sample_tag:string;state:string;quality:Quality};

type Probe={id:string;session_id:string;expected_player_id:string|null;split:string;model_id:string;quality:Quality};

type Enrollment={profiles:{player_id:string;version:number;active_revision_id:string|null}[];samples:Sample[];probes:Probe[];runtime:{state:string;detail:string;model_id:string}};



export function SpeakerPanel({campaignId,sessionId,roster,readOnly}:{campaignId:string;sessionId:string;roster:Roster;readOnly:boolean}){

 const [open,setOpen]=useState(false),[data,setData]=useState<Enrollment>(),[player,setPlayer]=useState(''),[tag,setTag]=useState('natural'),[selected,setSelected]=useState<string[]>([]),[confirmed,setConfirmed]=useState(false);

 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[recording,setRecording]=useState(false),[purpose,setPurpose]=useState('enrollment'),[expected,setExpected]=useState(''),[chosenProbe,setChosenProbe]=useState(''),[result,setResult]=useState<unknown>();

 const mic=useRef<EnrollmentMicrophone|null>(null);

 const reload=async()=>setData(await request<Enrollment>(`/api/campaigns/${campaignId}/speaker-enrollment`));

 useEffect(()=>{if(open)void reload().catch(e=>setError(String(e)));},[open,campaignId]);

 useEffect(()=>()=>{mic.current?.cancel();},[]);

 useEffect(()=>{setSelected([]);setConfirmed(false);},[player]);

 async function action(fn:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await fn();await reload();}catch(e){setError(String(e));}finally{setBusy(false);}}

 async function upload(blob:Blob){

  const path=purpose==='enrollment'?`/api/players/${player}/speaker-enrollments?sample_tag=${tag}`:`/api/table-sessions/${sessionId}/speaker-probes?split=${purpose}${expected?`&expected_player_id=${expected}`:''}`;

  await action(async()=>{const response=await fetch(path,{method:'POST',body:blob,signal:AbortSignal.timeout(120000)}),value=await response.json();if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:'Audio could not be analyzed.');if(purpose==='enrollment')setSelected(old=>[...old,value.id]);else setChosenProbe(value.id);setNotice(`Saved ${(value.quality.voiced_seconds as number).toFixed(1)} seconds of detected speech. ${purpose==='enrollment'?'Confirm this player after adding enough independent samples.':'The expected identity is a test label, never an input to matching.'}`);});

 }

 async function record(){

  setError('');setRecording(true);

  const recorder=new EnrollmentMicrophone(blob=>{setRecording(false);void upload(blob);},e=>{setRecording(false);setError(e.message);});mic.current=recorder;

  try{await recorder.start();}catch(e){setRecording(false);setError(String(e));}

 }

 const samples=data?.samples.filter(s=>s.player_id===player&&s.model_id===data.runtime.model_id)??[],profile=data?.profiles.find(p=>p.player_id===player);

 const probes=data?.probes.filter(p=>p.session_id===sessionId&&p.model_id===data.runtime.model_id)??[];

 const total=samples.filter(s=>selected.includes(s.id)).reduce((n,s)=>n+s.quality.voiced_seconds,0);

 const ready=purpose==='enrollment'?!!player:!!sessionId;

 return <details className="speaker-panel" onToggle={e=>{const value=e.currentTarget.open;setOpen(value);if(!value){mic.current?.cancel();setRecording(false);}}}><summary>Private voice enrollment &amp; calibration</summary>{open&&<>

  <p>Use your shared room microphone and normal seating positions. Stop conversation listening and NPC playback first. Voiceprints stay private; they never teach an NPC a player's name. Enrollment is local and optional; manual speaker selection stays available.</p>

  {error&&<p role="alert" className="error">{error}</p>}{notice&&<p role="status">{notice}</p>}

  <p>{data?.runtime.state??'Loading'} · {data?.runtime.detail}</p>

  <fieldset disabled={busy||recording||readOnly}><legend>Recordings</legend>

   <button onClick={()=>void action(async()=>{await request('/api/speaker-engine/prepare',undefined,'POST',undefined,120000);setNotice('CPU speaker worker prepared.');})}>Prepare CPU speaker model</button>

   <label>Recording purpose<select aria-label="Recording purpose" value={purpose} onChange={e=>setPurpose(e.target.value)}><option value="enrollment">Player enrollment</option><option value="calibration">Calibration · tunes thresholds</option><option value="held_out">Held-out test · never tunes thresholds</option></select></label>

   {purpose==='enrollment'?<><label>Physical player<select aria-label="Physical player" value={player} onChange={e=>setPlayer(e.target.value)}><option value="">Choose player</option>{roster.players.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></label><label>Voice style<select aria-label="Voice style" value={tag} onChange={e=>setTag(e.target.value)}><option value="natural">Natural voice</option><option value="acting">In-character acting voice</option></select></label></>:<><p>Table: {roster.sessions.find(s=>s.id===sessionId)?.title??'Choose a table above'}</p><label>Expected speaker · evaluation label<select aria-label="Expected speaker · evaluation label" value={expected} onChange={e=>setExpected(e.target.value)}><option value="">Unenrolled guest</option>{roster.players.filter(p=>!p.archived&&roster.castings.some(c=>c.session_id===sessionId&&c.player_id===p.id)).map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></label></>}

   <p>Record 8–12 seconds per enrollment clip, at least three different clips with 20 seconds of detected speech in total. Include a natural and an acting voice if you use both. Use separate sentences for calibration and held-out testing. Speak English or Brazilian Portuguese; do not use NPC recordings.</p>

   <button disabled={!ready} onClick={()=>void record()}>Record sample</button><label>Or upload a player recording<input type="file" accept="audio/wav,audio/flac,audio/ogg,audio/mpeg,.wav,.flac,.ogg,.mp3" disabled={!ready} onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)void upload(file);}}/></label>

  </fieldset>

  {recording&&<p role="status">Recording · stops after 29 seconds. <button onClick={()=>mic.current?.finish()}>Finish sample</button> <button onClick={()=>{mic.current?.cancel();setRecording(false);}}>Discard recording</button></p>}

  {player&&<fieldset disabled={busy||recording||readOnly}><legend>Confirm physical player profile</legend><p>{profile?.active_revision_id?'Enrolled':'Not enrolled'} · {total.toFixed(1)} seconds selected. Publishing replaces the active profile with the selected samples; older revisions remain until deletion.</p>

   {samples.map(s=><label className="checkbox" key={s.id}><input type="checkbox" checked={selected.includes(s.id)} onChange={e=>setSelected(old=>e.target.checked?[...old,s.id]:old.filter(id=>id!==s.id))}/>{s.sample_tag} · {s.quality.voiced_seconds.toFixed(1)}s speech · {s.state} · {s.id.slice(0,8)}</label>)}

   <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I confirm every selected clip contains only this consenting player, without NPC playback or other speakers.</label>

   <button disabled={!confirmed||selected.length<3||total<20} onClick={()=>void action(async()=>{await request(`/api/players/${player}/speaker-profile`,undefined,'POST',{sample_ids:selected,expected_profile_version:profile?.version??0,confirm_speaker:true});setConfirmed(false);setNotice('Profile published. Calibrate again after changing profiles or the table roster.');})}>Publish speaker profile</button>

   <button disabled={!samples.length&&!profile} onClick={()=>{if(window.confirm('Delete this player’s local voiceprints and enrollment/known test audio? This also clears derived calibration and anonymous clusters. NPC acquaintance and conversation history remain. Existing exports/backups are separate copies.'))void action(async()=>{await request(`/api/players/${player}/speaker-profile`,undefined,'DELETE',{expected_version:profile?.version??0,confirm_delete:true});setSelected([]);setNotice('Local speaker biometric data deleted.');});}}>Delete player voice data</button>

  </fieldset>}

  <fieldset disabled={busy||recording||readOnly||!sessionId}><legend>Calibrate and test current table</legend><p>Enroll and cast at least two players. Add two independent calibration clips per enrolled player and two from an unenrolled guest. A conservative match can still be wrong; these scores are similarities, not probabilities.</p>

   <ul>{probes.map(p=><li key={p.id}>{p.split} · {roster.players.find(v=>v.id===p.expected_player_id)?.label??'Unenrolled guest'} · {p.quality.voiced_seconds.toFixed(1)}s · {p.id.slice(0,8)}</li>)}</ul>

   <button disabled={probes.filter(p=>p.split==='calibration').length<6} onClick={()=>void action(async()=>setResult(await request(`/api/table-sessions/${sessionId}/speaker-calibration`,undefined,'POST',{probe_ids:probes.filter(p=>p.split==='calibration').map(p=>p.id)})))}>Calibrate current table</button>

   <label>Recording to identify<select aria-label="Recording to identify" value={chosenProbe} onChange={e=>setChosenProbe(e.target.value)}><option value="">Choose independent test clip</option>{probes.filter(p=>p.split==='held_out').map(p=><option key={p.id} value={p.id}>{p.id.slice(0,8)} · {roster.players.find(v=>v.id===p.expected_player_id)?.label??'Guest'}</option>)}</select></label>

   <button disabled={!probes.some(p=>p.id===chosenProbe&&p.split==='held_out')} onClick={()=>void action(async()=>setResult(await request(`/api/table-sessions/${sessionId}/speaker-identification`,undefined,'POST',{probe_id:chosenProbe,allow_anonymous:true})))}>Identify held-out recording</button>

   {result!==undefined&&<pre className="diagnostics-json" aria-label="Private speaker test result">{JSON.stringify(result,null,2)}</pre>}

   <p>Real-table recognition accuracy has not yet been measured. Enable speaker identification in the conversation tab to use these profiles; review is the default. Neither a test label nor a private player/character name is sent to the NPC.</p>

  </fieldset>

 </>}</details>;

}

