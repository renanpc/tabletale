import { useEffect, useRef, useState } from "react";
import { request } from "../api";
import {applyOutput} from '../devices';
import type { CharacterRecord } from "../library";
import { defaultVoice, terminalJob, uploadReference, voiceApi, type VoiceAsset, type VoicePreset, type VoiceRevision, type VoiceSettings, type SpeechJob, type SpeechStatus } from "../voices";

interface Form { name: string; asset_id: string; settings: VoiceSettings; pronunciation: string }
const formFor = (name: string, preset?: VoicePreset): Form => ({
 name: preset?.name ?? name + " voice", asset_id: preset?.asset_id ?? "", settings: preset?.settings ?? { ...defaultVoice },
 pronunciation: preset?.settings.pronunciations.map(p => p.written + " = " + p.spoken).join("\n") ?? "",
});
function settingsFor(form: Form): VoiceSettings {
 const entries = form.pronunciation.split("\n").filter(s => s.trim()).map(line => {
  const split = line.indexOf("=");
  if (split < 1 || !line.slice(split+1).trim()) throw new Error("Pronunciation lines must use: Name = spoken spelling");
  return { written: line.slice(0, split).trim(), spoken: line.slice(split+1).trim() };
 });
 return { ...form.settings, pronunciations: entries };
}

export function VoiceEditor({ character, readOnly, onAssigned, onDirty }: {
 character: CharacterRecord; readOnly: boolean; onAssigned: (character: CharacterRecord) => void; onDirty: (dirty: boolean) => void;
}) {
 const [assets, setAssets] = useState<VoiceAsset[]>([]), [presets, setPresets] = useState<VoicePreset[]>([]);
 const [selected, setSelected] = useState(character.voice_preset_id ?? ""), [form, setForm] = useState<Form>(() => formFor(character.name));
 const [baseline, setBaseline] = useState(""), [busy, setBusy] = useState(false), [loading, setLoading] = useState(true), [error, setError] = useState(""), [notice, setNotice] = useState("");
 const [shared, setShared] = useState(false), [file, setFile] = useState<File>(), [localUrl, setLocalUrl] = useState("");
 const [start, setStart] = useState("0"), [end, setEnd] = useState("");
 const [worker, setWorker] = useState<SpeechStatus>(), [job, setJob] = useState<SpeechJob>(), [history, setHistory] = useState<VoiceRevision[]>([]), [historical, setHistorical] = useState("");
 const player = useRef<HTMLAudioElement | null>(null), media = useRef(new Set<HTMLAudioElement>()), mounted = useRef(true);
 const latestJob = useRef<SpeechJob | undefined>(undefined), played = useRef("");
 const selectedPreset = presets.find(p => p.id === selected), assignedPreset = presets.find(p => p.id === character.voice_preset_id);
 const asset = assets.find(a => a.id === form.asset_id);
 const dirty = !loading && baseline !== JSON.stringify(form);
 const fastPortuguese = character.effective_preferences?.language === 'pt-BR' && (form.settings.engine==='kokoro'||!form.settings.engine&&form.settings.portuguese_engine==='kokoro');
 const fixedGeneration=form.settings.engine==='qwen3'||form.settings.engine==='kokoro'||fastPortuguese;
 const locked = readOnly || character.archived;
 const sharedCount = selectedPreset?.linked_characters.length ?? 0;

 const populate = (preset?: VoicePreset) => {
  if (!mounted.current) return;
  player.current?.pause();
  const old = latestJob.current;
  if (old && !terminalJob(old.state)) void request(`/api/speech/jobs/${old.id}/cancel`, undefined, "POST").catch(() => {});
  latestJob.current = undefined; setJob(undefined);
  const value = formFor(character.name, preset); setForm(value); setBaseline(JSON.stringify(value)); setSelected(preset?.id ?? ""); setShared(false); setHistorical(""); onDirty(false);
 };
 const refresh = async () => {
  const [a, p] = await Promise.all([voiceApi.assets(character.campaign_id), voiceApi.presets(character.campaign_id)]);
  if (mounted.current) { setAssets(a); setPresets(p); } return p;
 };
 useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
 useEffect(() => {
  const controller = new AbortController();
  void Promise.all([voiceApi.assets(character.campaign_id, controller.signal), voiceApi.presets(character.campaign_id, controller.signal)]).then(([a, p]) => {
   if (controller.signal.aborted) return; setAssets(a); setPresets(p); populate(p.find(v => v.id === character.voice_preset_id)); setLoading(false);
  }).catch(e => { if (!controller.signal.aborted) { setError(String(e)); setBaseline(JSON.stringify(formFor(character.name))); setLoading(false); } });
  return () => controller.abort();
 }, [character.id]);
 useEffect(() => {
  if (!file) { setLocalUrl(""); return; }
  const url = URL.createObjectURL(file); setLocalUrl(url); return () => URL.revokeObjectURL(url);
 }, [file]);
 useEffect(() => {
  const controller = new AbortController(); let timer: ReturnType<typeof setTimeout>;
  const poll = async () => {
   try { const value = await request<SpeechStatus>("/api/speech/status", controller.signal); if (!controller.signal.aborted) setWorker(value); }
   catch (e) { if (!controller.signal.aborted) setError(String(e)); }
   if (!controller.signal.aborted) timer = setTimeout(() => void poll(), 1500);
  }; void poll(); return () => { controller.abort(); clearTimeout(timer); };
 }, []);
 useEffect(() => {
  if (!selected) { setHistory([]); return; }
  const controller = new AbortController();
  void request<VoiceRevision[]>(`/api/voice-presets/${selected}/revisions`, controller.signal).then(setHistory).catch(e => { if (!controller.signal.aborted) setError(String(e)); });
  return () => controller.abort();
 }, [selected, selectedPreset?.version]);
 useEffect(() => {
  latestJob.current = job;
  if (!job || terminalJob(job.state)) return;
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout>;
  const poll = () => {
   void request<SpeechJob>(`/api/speech/jobs/${job.id}`, controller.signal).then(value => {
    if (!controller.signal.aborted) setJob(value);
   }).catch(e => { if (!controller.signal.aborted) { setError(String(e)); timer = setTimeout(poll, 1500); } });
  };
  timer = setTimeout(poll, 600);
  return () => { controller.abort(); clearTimeout(timer); };
 }, [job]);
 useEffect(() => {
  if (job?.state !== "completed" || !job.audio_url || played.current === job.id || !player.current) return;
  played.current = job.id;
  player.current.volume = job.snapshot.settings.volume; player.current.playbackRate = job.snapshot.settings.playback_speed;
  player.current.preservesPitch = true;
  const element=player.current;let cancelled=false;
  void applyOutput(element).then(()=>{if(!cancelled)return element.play();}).catch(() => setNotice("Preview ready. Check the output device or press Play below to listen."));
  return()=>{cancelled=true;};
 }, [job]);
 useEffect(() => {
  mounted.current = true;
  return () => {
   mounted.current = false;
   media.current.forEach(audio => audio.pause()); media.current.clear();
   const current = latestJob.current;
   if (current && !terminalJob(current.state)) void request(`/api/speech/jobs/${current.id}/cancel`, undefined, "POST").catch(() => {});
  };
 }, []);
 const mutate = async (task: () => Promise<void>) => {
  setBusy(true); setError(""); setNotice("");
  try { await task(); } catch (e) { setError(String(e)); } finally { setBusy(false); }
 };
 const mayDiscard = () => !dirty || window.confirm("Discard these unsaved voice settings and load another preset?");
 const assign = async (preset: VoicePreset | null) => {
  const result = await request<CharacterRecord>(`/api/characters/${character.id}/voice`, undefined, "PUT", { expected_version: character.version, preset_id: preset?.id ?? null });
  if (mounted.current) onAssigned(result); return result;
 };
 const save = async () => {
  const settings = settingsFor(form);
  const result = await request<VoicePreset>(selected ? `/api/voice-presets/${selected}` : `/api/campaigns/${character.campaign_id}/voice-presets`, undefined, selected ? "PUT" : "POST",
   { name: form.name, asset_id: form.asset_id, settings, ...(selectedPreset ? { expected_version: selectedPreset.version, confirm_shared: shared } : {}) });
  populate(result); await refresh();
  if (!selected) {
   try { await assign(result); await refresh(); setNotice("Voice created and assigned to this character."); }
   catch (e) { throw new Error("Preset saved, but assignment failed. Choose Use this voice after reloading the character. " + String(e)); }
  } else {
   const updated = await request<CharacterRecord>(`/api/characters/${character.id}`); if (mounted.current) onAssigned(updated);
   setNotice("New immutable voice revision saved.");
  }
 };
 const runTest = async () => {
  if (!assignedPreset) throw new Error("Assign a saved voice before testing.");
  player.current?.pause();
  if (latestJob.current && !terminalJob(latestJob.current.state)) await request(`/api/speech/jobs/${latestJob.current.id}/cancel`, undefined, "POST");
  const created = await request<SpeechJob>(`/api/characters/${character.id}/voice-preview`, undefined, "POST",
   { expected_character_version: character.version, voice_revision_id: assignedPreset.revision_id });
  if (!mounted.current) { await request(`/api/speech/jobs/${created.id}/cancel`, undefined, "POST"); return; }
  latestJob.current = created; setJob(created); setNotice("Preview queued. No microphone or conversation is started.");
 };
 if (loading) return <section className="panel voice-editor" role="status">Loading saved voices…</section>;
 return <section className="panel voice-editor" aria-labelledby="voice-heading">
  <div className="small-label">CHARACTER VOICE</div><h2 id="voice-heading">{character.name}'s voice</h2>
  <p className="muted">Assigned: <strong>{assignedPreset?.name ?? "No voice assigned"}</strong>{assignedPreset ? ` · voice revision ${assignedPreset.revision}` : ""}. References and settings stay on this computer.</p>
  {error && <div className="error" role="alert">{error}<p>Your unsaved voice settings remain in this form. Refresh voices to reload server versions.</p></div>}
  {notice && <p className="voice-notice" role="status">{notice}</p>}
  <div className="button-row"><button disabled={busy} onClick={() => { if (mayDiscard()) void mutate(async () => { const p = await refresh(); populate(p.find(v => v.id === selected)); setNotice("Voices reloaded."); }); }}>Refresh voices</button>
   <button disabled={busy || locked} onClick={() => { if (mayDiscard()) populate(); }}>New voice preset</button></div>
  <label>Saved voice preset<select aria-label="Saved voice preset" disabled={busy} value={selected} onChange={e => {
   if (mayDiscard()) populate(presets.find(p => p.id === e.target.value));
  }}><option value="">New independent preset</option>{presets.map(p => <option key={p.id} value={p.id}>{p.name} · v{p.revision} · {p.linked_characters.length} linked</option>)}</select></label>
  <div className="button-row"><button disabled={busy || locked || dirty || !selectedPreset || selectedPreset.id === character.voice_preset_id} onClick={() => void mutate(async () => { await assign(selectedPreset!); await refresh(); setNotice("Voice assigned."); })}>Use this voice</button>
   <button disabled={busy || locked || dirty || !selectedPreset} onClick={() => void mutate(async () => {
    const p = await request<VoicePreset>(`/api/voice-presets/${selected}/copy`, undefined, "POST", { name: (character.name + " independent voice").slice(0, 120), expected_version: selectedPreset!.version });
    populate(p); await assign(p); await refresh(); setNotice("Independent copy assigned. Other characters are unchanged.");
   })}>Make independent copy and assign</button>
   <button disabled={busy || locked || !character.voice_preset_id} onClick={() => void mutate(async () => { await assign(null); await refresh(); setNotice("Voice assignment removed."); })}>Unassign voice</button></div>
  <fieldset disabled={busy || locked}>
   <h3>Reference recording</h3><p className="field-hint">Clear speech from one speaker. Upload up to 25 MiB / 120 seconds; choose a 5.1–30 second reference window. Originals are retained.</p>
   <label>Reference file<input type="file" accept=".wav,.flac,.ogg,.mp3,audio/wav,audio/flac,audio/ogg,audio/mpeg" onChange={e => {
    const value = e.target.files?.[0]; if (value && value.size > 25*1024*1024) { setError("Choose audio smaller than 25 MiB."); return; }
    setFile(value); setStart("0"); setEnd("");
   }} /></label>
   {localUrl && <audio ref={node => { if (node) media.current.add(node); }} src={localUrl} controls preload="none" aria-label="Local upload preview" />}
   <div className="settings-grid"><label>Trim start (seconds)<input type="number" min="0" step=".1" value={start} onChange={e => setStart(e.target.value)} /></label><label>Trim end (seconds)<input type="number" min="5.1" step=".1" placeholder="Auto: first 30 seconds" value={end} onChange={e => setEnd(e.target.value)} /></label></div>
   <div className="button-row"><button disabled={!file} onClick={() => void mutate(async () => {
    const result = await uploadReference(character.campaign_id, file!, start, end);
    setAssets(a => [result, ...a]); setForm(f => ({ ...f, asset_id: result.id })); setNotice("Reference normalized. Save the preset to use it.");
   })}>Upload and normalize</button>
    <button disabled={!asset || !end} onClick={() => void mutate(async () => {
     const result = await request<VoiceAsset>(`/api/voice-assets/${asset!.id}/trim`, undefined, "POST", { start_seconds: Number(start), end_seconds: Number(end) });
     setAssets(a => [result, ...a]); setForm(f => ({ ...f, asset_id: result.id })); setNotice("New trimmed reference created; the original is retained.");
    })}>Trim saved original into new reference</button></div>
   <label>Normalized reference<select aria-label="Normalized reference" value={form.asset_id} onChange={e => setForm({ ...form, asset_id: e.target.value })}><option value="">Choose a reference</option>{assets.map(a => <option key={a.id} value={a.id}>{a.name} · {a.normalized.duration_seconds.toFixed(1)}s · {a.id.slice(0, 6)}</option>)}</select></label>
  </fieldset>
  {asset && <div className="reference-previews"><p className="field-hint">Original {asset.source.duration_seconds.toFixed(1)}s · {asset.source.sample_rate} Hz · {asset.source.channels} channel(s). Reference: {asset.normalized.duration_seconds.toFixed(1)}s, 24 kHz mono PCM. SHA-256 {asset.normalized_sha256.slice(0, 16)}…</p>
   <label>Original recording<audio ref={node => { if (node) media.current.add(node); }} src={asset.original_url} controls preload="none" aria-label="Saved original recording" /></label>
   <label>Normalized / trimmed reference<audio ref={node => { if (node) media.current.add(node); }} src={asset.normalized_url} controls preload="none" aria-label="Normalized reference preview" /></label>
   {asset.normalized.warnings.map(w => <p className="draft-notice" key={w}>{w}</p>)}
  </div>}
  <fieldset disabled={busy || locked}>
   <h3>Voice settings</h3><label>Voice preset name<input maxLength={120} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
   {form.settings.engine&&<p className="field-hint">Voice model: {form.settings.engine==='qwen3'?'Qwen3-TTS 0.6B Base':form.settings.engine==='kokoro'?'Kokoro':'Chatterbox'}. Change the model and sample transcript in Simple voice setup.</p>}
   {!form.settings.engine&&character.effective_preferences?.language==='pt-BR'&&<>
    <label>Portuguese voice engine<select value={form.settings.portuguese_engine??'chatterbox'} onChange={e=>setForm({...form,settings:{...form.settings,portuguese_engine:e.target.value as 'kokoro'|'chatterbox'}})}><option value="kokoro">Fast local voice · Kokoro</option><option value="chatterbox">Cloned reference voice · Chatterbox (slower)</option></select></label>
    {fastPortuguese?<><label>Brazilian Portuguese voice<select value={form.settings.portuguese_voice??'pm_santa'} onChange={e=>setForm({...form,settings:{...form.settings,portuguese_voice:e.target.value as 'pm_santa'|'pm_alex'|'pf_dora'}})}><option value="pm_santa">Santa · masculine</option><option value="pm_alex">Alex · masculine</option><option value="pf_dora">Dora · feminine</option></select></label><p className="field-hint">Speaks locally using the selected Brazilian voice. Your reference recording is retained for switching back to voice cloning. Save, then test the voice.</p></>:<><p className="field-hint">Português (Brasil): Chatterbox Multilingual clones your reference. A Brazilian Portuguese reference helps the accent. Generation is slower than the fast preset voices.</p><div className="settings-grid">{(['multilingual_repetition_penalty','multilingual_exaggeration','multilingual_cfg_weight'] as const).map(key=><label key={key}>{({multilingual_repetition_penalty:'Portuguese repetition penalty',multilingual_exaggeration:'Portuguese expressiveness',multilingual_cfg_weight:'Portuguese voice guidance'})[key]}<input type="number" min={key==='multilingual_repetition_penalty'?.8:0} max={key==='multilingual_repetition_penalty'?3:1} step={.05} value={form.settings[key]??(key==='multilingual_repetition_penalty'?2:.5)} onChange={e=>setForm({...form,settings:{...form.settings,[key]:Number(e.target.value)}})}/></label>)}</div></>}
   </>}
   <label>Preview sentence<textarea maxLength={400} rows={3} value={form.settings.preview_text} onChange={e => setForm({ ...form, settings: { ...form.settings, preview_text: e.target.value } })} /></label>
   <div className="settings-grid">
    {(["volume", "playback_speed", "temperature", "top_p", "top_k", "repetition_penalty"] as const).filter(key=>!fixedGeneration || key==='volume' || key==='playback_speed').map(key => <label key={key}>{({volume:"Playback volume", playback_speed:"Playback speed", temperature:"Speech temperature", top_p:"Top-p", top_k:"Top-k", repetition_penalty:"Repetition penalty"})[key]}
     <input type="number" min={key === "volume" ? 0 : key === "top_k" ? 1 : key === "playback_speed" ? .5 : key === "repetition_penalty" ? .8 : key === "top_p" ? .1 : .05} max={key === "volume" || key === "top_p" ? 1 : key === "top_k" ? 5000 : key === "temperature" ? 1.5 : 2} step={key === "top_k" ? 1 : .05} value={form.settings[key]} onChange={e => setForm({ ...form, settings: { ...form.settings, [key]: Number(e.target.value) } })} />
    </label>)}
   </div>
   <p className="field-hint">{fixedGeneration?'Volume and speed affect playback. This model uses its tested generation settings.':'Volume and speed affect playback. The other four controls affect generation. Turbo does not support an emotion/CFG slider.'}</p>
   <label>Pronunciation replacements<textarea rows={3} value={form.pronunciation} placeholder={"Phandalin = Fan-duh-lin\nGundren = Gun-dren"} onChange={e => setForm({ ...form, pronunciation: e.target.value })} /></label>
   <p className="field-hint">One “Name = spoken spelling” per line, up to 20. These are text replacements, not a phoneme or IPA engine.</p>
   {sharedCount > 1 && <div className="draft-notice"><p>Shared by: {selectedPreset!.linked_characters.map(c => c.name).join(", ")}. Saving changes the voice for all linked characters.</p><label className="checkbox"><input type="checkbox" checked={shared} onChange={e => setShared(e.target.checked)} /> I intend to update this shared preset</label></div>}
   <div className="button-row"><button className="primary" disabled={!form.asset_id || !form.name.trim() || !dirty || (sharedCount > 1 && !shared)} onClick={() => void mutate(save)}>{selected ? "Save new voice revision" : "Create and assign voice"}</button><span className="field-hint">{dirty ? "Unsaved voice settings" : "Saved voice settings"}</span></div>
  </fieldset>
  {selectedPreset && <details><summary>Voice history · {history.length} revisions</summary>
   <label>Historical voice revision<select value={historical} onChange={e => setHistorical(e.target.value)}><option value="">Choose a voice revision</option>{history.map(r => <option key={r.id} value={r.id}>v{r.revision} · {r.reason}</option>)}</select></label>
   <button disabled={busy || locked || dirty || !historical || (sharedCount > 1 && !shared)} onClick={() => void mutate(async () => {
    const result = await request<VoicePreset>(`/api/voice-presets/${selected}/revisions/${historical}/restore`, undefined, "POST", { expected_version: selectedPreset.version, confirm_shared: shared });
    populate(result); await refresh(); const updated = await request<CharacterRecord>(`/api/characters/${character.id}`); if (mounted.current) onAssigned(updated); setNotice("Historical voice restored as a new revision.");
   })}>Restore voice as new revision</button>
  </details>}
  <div className="speech-preview"><h3>Test assigned voice</h3><p className="muted" role="status">{worker?.state ?? "checking"} · {worker?.detail ?? "Checking speech worker…"}</p>
   <p className="field-hint">Queue: {worker?.queued ?? 0} / {worker?.queue_limit ?? 4}. First preparation may take around a minute. Characters share one model.</p>
   <div className="button-row"><button disabled={busy || dirty || !assignedPreset || worker?.state === "loading"} onClick={() => void mutate(async () => setWorker(await request<SpeechStatus>(`/api/speech/prepare?character_id=${character.id}`, undefined, "POST")))}>Prepare voice model</button>
    <button className="primary" disabled={busy || locked || dirty || !assignedPreset} onClick={() => void mutate(runTest)}>Test voice</button>
    <button disabled={!job || terminalJob(job.state)} onClick={() => void mutate(async () => { player.current?.pause(); played.current = job!.id; setJob(await request<SpeechJob>(`/api/speech/jobs/${job!.id}/cancel`, undefined, "POST")); setNotice("Preview cancelled. Any active GPU operation will finish before the next job."); })}>Cancel preview</button>
    <button disabled={busy || worker?.state === "unavailable" || !!worker?.running_job || !!worker?.queued} onClick={() => void mutate(async () => setWorker(await request<SpeechStatus>("/api/speech/release", undefined, "POST")))}>Release voice model</button>
   </div>
   {job && <p className={job.state === "failed" ? "error" : "voice-notice"} role="status">Preview {job.state}{job.error ? ": " + job.error : ""}</p>}
   <audio ref={node => { player.current = node; if (node) media.current.add(node); }} src={job?.audio_url ?? undefined} hidden={!job?.audio_url} controls preload="none" aria-label="Generated character voice" onError={() => setError("Audio playback failed. Retry the preview or check your browser output device.")} />
   {job?.state === "completed" && <p className="field-hint">Replay with the player above. Generated using voice revision {(job.snapshot.voice_revision_id??'draft').slice(0, 8)} and reference {(job.snapshot.reference_sha256??'built-in voice').slice(0, 12)}…<br />Spoken text: {job.snapshot.spoken_text}</p>}
  </div>
 </section>;
}

