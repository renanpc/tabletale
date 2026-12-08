import { useState } from "react";
import { request } from "../api";
import type { Defaults, ConversationLanguage } from "../library";
export function DefaultsEditor({ defaults, onSaved, beforeAction }: { defaults: Defaults; onSaved: (d: Defaults) => void; beforeAction: () => boolean }) {
 const [form, setForm] = useState(defaults.preferences), [error, setError] = useState(""), [busy, setBusy] = useState(false);
 return <details className="panel defaults-panel"><summary>Global response defaults</summary><p className="muted">Characters inherit these unless overridden. They control responses when conversations are connected.</p>
  <form onSubmit={async e => { e.preventDefault(); if (!beforeAction()) return; setBusy(true); setError(""); try { onSaved(await request<Defaults>("/api/settings/response-defaults", undefined, "PUT", { expected_version: defaults.version, preferences: form })); } catch (e) { setError(String(e)); } finally { setBusy(false); } }}>
   <div className="settings-grid">
    <label>Language for new campaigns<select value={form.language??'en'} onChange={e=>setForm({...form,language:e.target.value as ConversationLanguage})}><option value="en">English</option><option value="pt-BR">Português (Brasil)</option></select></label>
    <label>Default maximum words<input type="number" min={10} max={500} required value={form.max_words} onChange={e => setForm({ ...form, max_words: Number(e.target.value) })} /></label>
    <label>Default maximum sentences<input type="number" min={1} max={12} required value={form.max_sentences} onChange={e => setForm({ ...form, max_sentences: Number(e.target.value) })} /></label>
    <label>Default temperature<input type="number" min={0} max={2} step={0.05} required value={form.temperature} onChange={e => setForm({ ...form, temperature: Number(e.target.value) })} /></label>
   </div><button disabled={busy}>Save global defaults</button>{error && <p className="error" role="alert">{error} Refresh the library before retrying.</p>}
  </form>
 </details>;
}
