import { useEffect, useState } from "react";
import { ApiError, request } from "../api";
import { initials, library, type CharacterRecord, type CharacterForm, type Template, type Revision } from "../library";
import {languageName} from '../library';
function formOf(c: CharacterRecord): CharacterForm { return { name: c.name, description: c.description, tags: c.tags, favorite: c.favorite, draft_profile: c.draft_profile, response_overrides: c.response_overrides }; }
export function CharacterEditor({ character: c, templates, readOnly, onSaved, onDuplicated, onDirty, onReload }: {
 character: CharacterRecord; templates: Template[]; readOnly: boolean; onSaved: (c: CharacterRecord) => void; onDuplicated: (c: CharacterRecord) => void; onDirty: (dirty: boolean) => void; onReload: () => void;
}) {
 const [form, setForm] = useState(() => formOf(c)), [busy, setBusy] = useState(false), [error, setError] = useState(""), [conflict, setConflict] = useState(false);
 const [revisions, setRevisions] = useState<Revision[]>([]), [preview, setPreview] = useState(""), [templateId, setTemplateId] = useState(c.template_id ?? "blank");
 const dirty = JSON.stringify(form) !== JSON.stringify(formOf(c)), locked = readOnly || c.archived;
 useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
 useEffect(() => {
  const controller = new AbortController();
  void request<Revision[]>(`/api/characters/${c.id}/revisions`, controller.signal).then(setRevisions).catch(e => { if (!controller.signal.aborted) setError(String(e)); });
  return () => controller.abort();
 }, [c.id, c.version]);
 const apply = (values: Partial<CharacterForm>) => setForm(f => ({ ...f, ...values }));
 const operation = async (task: () => Promise<CharacterRecord>, duplicate = false) => {
  setBusy(true); setError("");
  try { const result = await task(); onDirty(false); (duplicate ? onDuplicated : onSaved)(result); }
  catch (e) { setError(String(e)); setConflict(e instanceof ApiError && e.status === 409); } finally { setBusy(false); }
 };
 const selectedRevision = revisions.find(r => r.id === preview), template = templates.find(t => t.id === c.template_id);
 return <section className="editor panel" aria-labelledby="character-heading">
  <div className="editor-header"><div><div className="small-label">CHARACTER PROFILE</div><h2 id="character-heading">{c.name}</h2><p className="muted">Published v{c.revision} · Record v{c.version}{c.archived ? " · Archived" : ""}</p></div><span className="avatar large ochre">{c.portrait_url ? <img src={c.portrait_url} alt={c.name} /> : initials(c.name)}</span></div>
  {error && <div className="error" role="alert">{error}{conflict && <><p>Your edits remain here. Copy them before reloading if you want to keep them.</p><label>Your unsaved profile<textarea readOnly value={form.draft_profile} /></label><button onClick={onReload}>Reload latest character</button></>}</div>}
  <fieldset disabled={busy || locked || conflict}>
   <div className="identity-grid"><label>Character name<input maxLength={120} value={form.name} onChange={e => apply({ name: e.target.value })} /></label><label className="checkbox"><input type="checkbox" checked={form.favorite} onChange={e => apply({ favorite: e.target.checked })} /> Favorite</label></div>
   <label>Description<input maxLength={2000} value={form.description} onChange={e => apply({ description: e.target.value })} /></label>
   <label>Tags (comma separated)<input maxLength={820} value={form.tags.join(", ")} onChange={e => apply({ tags: e.target.value.split(",").map(t => t.trim()) })} /></label>
   <label htmlFor="profile">Personality, history & intentions</label><p className="field-hint" id="profile-help">One freeform profile. Save a draft or publish an immutable revision.</p>
   <textarea id="profile" value={form.draft_profile} maxLength={16000} rows={16} onChange={e => apply({ draft_profile: e.target.value })} aria-describedby="profile-help draft-status" spellCheck />
   <div className="editor-footer"><span id="draft-status">{dirty ? "Unsaved changes" : c.has_draft ? "Draft saved locally · not published" : "Published profile saved locally"} · {form.draft_profile.length.toLocaleString()} / 16,000</span></div>
   <div className="button-row"><button disabled={!dirty} onClick={() => void operation(() => library.save(c, form))}>Save draft</button><button className="primary" disabled={!form.name.trim() || !form.draft_profile.trim() || (!dirty && !c.has_draft)} onClick={() => void operation(() => library.save(c, form, true))}>Publish revision</button></div>
   <div className="template-row"><label>Starter template<select value={templateId} onChange={e => setTemplateId(e.target.value)}>{templates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label><button onClick={() => { const t = templates.find(t => t.id === templateId); if (t) apply({ draft_profile: t.profile }); }}>Load template into draft</button></div>
   <p className="field-hint">Loading a template changes this draft only. Published versions are preserved.</p>
   <p className="field-hint">Campaign language: {languageName(c.effective_preferences.language)}. Change it in Campaigns; it applies to every NPC.</p>
   <details><summary>Response preferences</summary><p className="muted">Leave a field empty to inherit the global default.</p><div className="settings-grid">{(["max_words", "max_sentences", "temperature"] as const).map(key => <label key={key}>{key === "max_words" ? "Maximum words" : key === "max_sentences" ? "Maximum sentences" : "Temperature"}<input type="number" step={key === "temperature" ? .05 : 1} min={key === "temperature" ? 0 : key === "max_words" ? 10 : 1} max={key === "temperature" ? 2 : key === "max_words" ? 500 : 12} placeholder={String(c.effective_preferences[key])} value={form.response_overrides[key] ?? ""} onChange={e => apply({ response_overrides: { ...form.response_overrides, [key]: e.target.value === "" ? null : Number(e.target.value) } })} /></label>)}</div>
    <p className="field-hint">Saved effective preferences: {c.effective_preferences.max_words} words · {c.effective_preferences.max_sentences} sentences · temperature {c.effective_preferences.temperature}</p></details>
  </fieldset>
  <div className="portrait-controls"><label className="file-button">Set portrait<input type="file" accept="image/png,image/jpeg,image/webp" aria-label="Set character portrait" disabled={busy || locked || dirty || conflict} onChange={e => {
   const file = e.target.files?.[0]; if (!file) return;
   if (file.size > 2 * 1024 * 1024) { setError("Choose a portrait smaller than 2 MB."); return; }
   void operation(async () => {
    const encoded = await new Promise<string>((resolve, reject) => {
     const reader = new FileReader(); reader.onerror = () => reject(new Error("Could not read the portrait."));
     reader.onload = () => resolve(String(reader.result).split(",")[1]); reader.readAsDataURL(file);
    });
    return request<CharacterRecord>(`/api/characters/${c.id}/portrait`, undefined, "PUT", { expected_version: c.version, data_base64: encoded });
   });
  }} /></label>{c.portrait_url && <button disabled={busy || locked || dirty || conflict} onClick={() => void operation(() => request<CharacterRecord>(`/api/characters/${c.id}/portrait`, undefined, "DELETE", { expected_version: c.version }))}>Remove portrait</button>}<span className="field-hint">PNG/JPEG/WebP · up to 2 MB. Save other edits first.</span></div>
  <details className="revision-history"><summary>Profile history · {revisions.length} revisions</summary><label>View a revision<select value={preview} onChange={e => setPreview(e.target.value)}><option value="">Choose revision</option>{revisions.map(r => <option key={r.id} value={r.id}>v{r.revision} · {r.reason}</option>)}</select></label>
   {selectedRevision && <><pre className="revision-preview">{selectedRevision.text}</pre><p className="field-hint">{new Date(selectedRevision.created_at).toLocaleString()} · Restoring creates a new revision.</p><button disabled={busy || locked || dirty || conflict} onClick={() => void operation(() => request<CharacterRecord>(`/api/characters/${c.id}/revisions/${selectedRevision.id}/restore`, undefined, "POST", { expected_version: c.version }))}>Restore as new revision</button></>}
  </details>
  {template && <details className="source-notes"><summary>Original template & source notes</summary><p className="muted">{template.name}, created from template v{c.template_version}. Bundled updates never replace your edits.</p>{template.sources.map(s => <p className="field-hint" key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title}</a><br />{s.note}</p>)}</details>}
  <div className="button-row character-actions"><button disabled={busy || readOnly || dirty || conflict} onClick={() => void operation(() => request<CharacterRecord>(`/api/characters/${c.id}/duplicate`, undefined, "POST", { name: c.name.slice(0, 110) + " (copy)", expected_version: c.version }), true)}>Duplicate character</button>
   <button disabled={busy || readOnly || dirty || conflict} onClick={() => void operation(() => request<CharacterRecord>(`/api/characters/${c.id}/archive`, undefined, "PUT", { archived: !c.archived, expected_version: c.version }))}>{c.archived ? "Restore character" : "Archive character"}</button></div>
  <p className="draft-notice">Save draft keeps working edits across refreshes and restarts. Publish revision preserves a version in history. Configure and test speech in the Character voice tab.</p>
 </section>;
}

