import { useState, type FormEvent } from "react";
import { request } from "../api";
import type { Campaign } from "../library";
export function CampaignManager({ campaigns, current, onSelect, onSaved, onRefresh, beforeAction }: {
 campaigns: Campaign[]; current?: Campaign; onSelect: (id: string) => void; onSaved: (c: Campaign) => void; onRefresh: () => void; beforeAction: () => boolean;
}) {
 const [form, setForm] = useState<{ id?: string; name: string; description: string; version?: number; archived?: boolean }>();
 const [busy, setBusy] = useState(false), [error, setError] = useState("");
 const submit = async (e: FormEvent) => {
  e.preventDefault(); if (!form || !beforeAction()) return; setBusy(true); setError("");
  try {
   const payload = form.id ? { name: form.name, description: form.description, expected_version: form.version, archived: form.archived } : { name: form.name, description: form.description };
   const result = await request<Campaign>(`/api/campaigns${form.id ? "/" + form.id : ""}`, undefined, form.id ? "PUT" : "POST", payload);
   setForm(undefined); onSaved(result);
  } catch (e) { setError(String(e)); } finally { setBusy(false); }
 };
 return <section className="campaign-bar panel" aria-label="Campaign library">
  <div className="campaign-controls"><label>Campaign<select aria-label="Choose campaign" value={current?.id ?? ""} onChange={e => onSelect(e.target.value)} disabled={busy}><option value="" disabled>Choose a campaign</option>{campaigns.map(c => <option key={c.id} value={c.id}>{c.name}{c.archived ? " (archived)" : ""}</option>)}</select></label>
   <button onClick={() => { if (!beforeAction()) return; setError(""); setForm({ name: "", description: "" }); }}>New campaign</button>
   {current && <button onClick={() => { if (!beforeAction()) return; setError(""); setForm({ id: current.id, name: current.name, description: current.description, version: current.version, archived: Boolean(current.archived) }); }}>Edit campaign</button>}
   <button className="text-button" onClick={onRefresh}>Refresh library</button></div>
  {current?.description && <p className="muted">{current.description}</p>}
  {Boolean(current?.archived) && <p className="draft-notice">Campaign archived. Restore it in Edit campaign to make changes. All character data is retained.</p>}
  {form && <form className="inline-form" onSubmit={e => void submit(e)}><h3>{form.id ? "Edit campaign" : "Create campaign"}</h3>
   <label>Campaign name<input required maxLength={120} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
   <label>Campaign description<textarea rows={2} maxLength={2000} value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></label>
   {form.id && <label className="checkbox"><input type="checkbox" checked={form.archived} onChange={e => setForm({ ...form, archived: e.target.checked })} /> Archived campaign</label>}
   <div className="button-row"><button className="primary" disabled={busy}>Save campaign</button><button type="button" disabled={busy} onClick={() => setForm(undefined)}>Cancel</button></div>
   {error && <p className="error" role="alert">{error} Close this form and refresh the library to reload its current version.</p>}
  </form>}
 </section>;
}
