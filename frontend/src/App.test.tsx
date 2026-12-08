import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import {Roster} from "./components/Roster";
import {AudioLab} from "./components/AudioLab";
import type { Campaign, CharacterRecord, Defaults, Revision, Template } from "./library";

let campaigns: Campaign[], chars: CharacterRecord[], defaults: Defaults, templates: Template[], revisions: Record<string, Revision[]>;
let stale: boolean;
const clone = <T,>(data: T): T => JSON.parse(JSON.stringify(data));
const response = (data: unknown, status = 200) => ({ ok: status < 400, status, json: async () => clone(data) });
beforeEach(() => {
 campaigns = [{ id: "camp", name: "Phandelver", description: "", archived: false, version: 1 }];
 defaults = { version: 1, preferences: { max_words: 55, max_sentences: 3, temperature: .65 } };
 templates = [{ id: "blank", name: "Blank character", version: 1, profile: "A blank profile.", sources: [] }, { id: "gundren", name: "Gundren Rockseeker", version: 1, profile: "Hire cargo escorts for 10 gp.", sources: [] }];
 chars = ["Gundren Rockseeker", "Sildar Hallwinter"].map((name, i) => ({
  id: "char" + i, campaign_id: "camp", name, description: "", tags: i ? ["guard"] : ["ally"], favorite: !i, archived: false, version: 1,
  draft_profile: i ? "A courteous human warrior." : "Hire cargo escorts for 10 gp.", published_profile: i ? "A courteous human warrior." : "Hire cargo escorts for 10 gp.",
  profile_revision_id: "revision" + i, revision: 1, has_draft: false, portrait_url: null, template_id: i ? "blank" : "gundren", template_version: 1, response_overrides: {}, effective_preferences: defaults.preferences,
 }));
 revisions = Object.fromEntries(chars.map(c => [c.id, [{ id: c.profile_revision_id, revision: 1, text: c.published_profile, reason: "Initial profile", created_at: "2026-11-30T00:00:00Z" }]]));
 stale = false;
 vi.stubGlobal("fetch", vi.fn(async (path: string, options?: { method?: string; body?: string }) => {
  const method = options?.method ?? "GET", body = options?.body ? JSON.parse(options.body) : {};
  if (path === "/api/health") return response({ state: "ready", version: "0.2.0", database: { state: "ready", schema_version: 3, sqlite_version: "3.49.1" } });
  if (path.includes("/api/readiness")) return response({ state: "unavailable", conversation_enabled: false, engines: [] });
  if(path.endsWith('/voice-presets'))return response([]);
  if(path.endsWith('/player-workspace'))return response({campaign_id:path.split('/')[3],context_id:'context',players:[],voice_check_ready:false,runtime:{state:'unavailable',model_id:'test',detail:'Not prepared'}});
  if (path === "/api/templates") return response(templates);
  if(path==='/api/settings/runtime')return response({current:{},etag:'new',environment_overrides:[],detail:'Restart to apply.'});
  if(path.endsWith('/knowledge'))return response([]);
  if(path.endsWith('/scene'))return response({position:0,label:'Before journey',version:1});
  if (path === "/api/settings/response-defaults") return response(defaults);
  if (path === "/api/campaigns") {
   if (method === "POST") { const c = { id: "camp2", ...body, version: 1, archived: false }; campaigns.push(c); return response(c, 201); }
   return response(campaigns);
  }
  if (/\/api\/campaigns\/[^/]+\/characters/.test(path)) {
   const campaignId = path.split("/")[3];
   if (method === "POST") {
    const template = templates.find(t => t.id === body.template_id)!;
    const c = { ...chars[0], id: "new", campaign_id: campaignId, name: body.name, draft_profile: template.profile, published_profile: template.profile, version: 1, revision: 1, tags: [], favorite: false, template_id: template.id };
    chars.push(c); revisions[c.id] = []; return response(c, 201);
   }
   return response(chars.filter(c => c.campaign_id === campaignId));
  }
  const segments = path.split("/"), id = segments[3], c = chars.find(c => c.id === id);
  if (c) {
   if (segments[4] === "revisions" && method === "GET") return response(revisions[id]);
   if (stale && method !== "GET") return response({ detail: "This record changed in another tab.", current_version: 2 }, 409);
   if (segments[4] === "duplicate") {
    const copy = { ...clone(c), id: "copy", name: body.name, version: 1 }; chars.push(copy); revisions.copy = clone(revisions[id]); return response(copy, 201);
   }
   if (segments[4] === "archive") { c.archived = body.archived; c.version++; return response(c); }
   if (method === "PUT" || segments[4] === "publish") {
    Object.assign(c, body); c.version++;
    if (segments[4] === "publish") {
     c.published_profile = body.draft_profile; c.revision++;
     revisions[id].unshift({ id: "published" + c.revision, revision: c.revision, text: body.draft_profile, reason: "Published draft", created_at: "2026-11-30T00:00:00Z" });
    }
    c.has_draft = c.draft_profile !== c.published_profile;
    return response(c);
   }
  }
  return response({ detail: "Not found " + path }, 404);
 }));
 vi.stubGlobal("URL", { createObjectURL: vi.fn(() => "blob:test"), revokeObjectURL: vi.fn() });
 vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
 vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
 vi.spyOn(window, "confirm").mockReturnValue(false);
});
afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

async function ready() {
 render(<App />);
 await screen.findByRole("heading", { name: "Gundren Rockseeker" });
 fireEvent.click(screen.getByRole('button',{name:'Edit Gundren Rockseeker'}));
 fireEvent.click(await screen.findByRole('button',{name:'Portrait, revisions & advanced options'}));
 await screen.findByLabelText('Personality, history & intentions');
}
const editor = () => screen.getByLabelText("Personality, history & intentions") as HTMLTextAreaElement;
describe("persistent character library", () => {
 it('shows campaign language in the NPC editor without an NPC language override',async()=>{
  await ready();expect(screen.queryByLabelText('Conversation language')).toBeNull();
  expect(screen.getByText(/Campaign language: English/)).toBeTruthy();
  expect(chars[0].published_profile).toContain('10 gp');
 });
 it("loads silently, saves a draft, and reloads it from the repository", async () => {
  await ready();
  expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
  fireEvent.change(editor(), { target: { value: "My working intentions" } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  await waitFor(() => expect(screen.getByText(/Draft saved locally/)).toBeTruthy());
  expect(chars[0].published_profile).toContain("10 gp");
  cleanup(); await ready();
  await waitFor(() => expect(editor().value).toBe("My working intentions"));
 });
 it("publishes a new revision and retains history", async () => {
  await ready();
  fireEvent.change(editor(), { target: { value: "A newly published history" } });
  fireEvent.click(screen.getByRole("button", { name: "Publish revision" }));
  await waitFor(() => expect(screen.getByText(/Published v2/)).toBeTruthy());
  expect(chars[0].published_profile).toBe("A newly published history");
  expect(revisions.char0).toHaveLength(2);
 });
 it("protects unsaved edits when selecting another NPC", async () => {
  await ready();
  fireEvent.change(editor(), { target: { value: "Keep this unsaved" } });
  fireEvent.click(screen.getByRole("button", { name: /Sildar Hallwinter/ }));
  expect(window.confirm).toHaveBeenCalled();
  expect(editor().value).toBe("Keep this unsaved");
 });
 it("keeps edits copyable after a stale-write conflict", async () => {
  await ready(); stale = true;
  fireEvent.change(editor(), { target: { value: "Tab two unsaved text" } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  await screen.findByRole("alert");
  expect((screen.getByLabelText("Your unsaved profile") as HTMLTextAreaElement).value).toBe("Tab two unsaved text");
  expect(chars[0].draft_profile).toContain("10 gp");
 });
 it("duplicates and archives/restores an NPC through its management screen", async () => {
  await ready();fireEvent.click(screen.getByRole('button',{name:'Duplicate character'}));
  fireEvent.click(await screen.findByRole('button',{name:'Edit Gundren Rockseeker (copy)'}));
  fireEvent.click(await screen.findByRole('button',{name:'Archive NPC'}));
  await waitFor(()=>expect(chars.find(c=>c.id==='copy')?.archived).toBe(true));
  fireEvent.click(await screen.findByRole('checkbox',{name:'Show archived NPCs'}));
  fireEvent.click(screen.getByRole('button',{name:'Edit Gundren Rockseeker (copy)'}));
  fireEvent.click(await screen.findByRole('button',{name:'Restore NPC'}));
  await waitFor(()=>expect(chars.find(c=>c.id==='copy')?.archived).toBe(false));
 });
 it("filters by tags and plays a test tone only on request", async () => {
  render(<><Roster characters={chars} selected="char0" onSelect={vi.fn()} onCreate={vi.fn()} disabled={false}/><AudioLab/></>);
  fireEvent.change(screen.getByLabelText("Filter by tag"), { target: { value: "guard" } });
  expect(screen.queryByRole("button", { name: /Gundren Rockseeker/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Play test tone" }));
  await waitFor(() => expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce());
 });
 it("creates a campaign and a character from a starter template", async () => {
  await ready();
  fireEvent.click(screen.getByRole('button',{name:'Campaigns'}));
  fireEvent.click(screen.getByRole("button", { name: "New campaign" }));
  fireEvent.change(screen.getByLabelText("Campaign name"), { target: { value: "New world" } });
  fireEvent.click(screen.getByRole("button", { name: "Save campaign" }));
  await waitFor(() => expect((screen.getByLabelText("Choose campaign") as HTMLSelectElement).value).toBe("camp2"));
  fireEvent.click(screen.getByRole("button", { name: "Add NPC" }));
  fireEvent.change(screen.getByLabelText("Name",{exact:true}), { target: { value: "My own Gundren" } });
  fireEvent.change(screen.getByLabelText("Starting template"), { target: { value: "gundren" } });
  fireEvent.click(screen.getByRole("button", { name: "Save NPC" }));
  await screen.findByRole("heading", { name: "My own Gundren" });
  fireEvent.click(screen.getByRole('button',{name:'Edit My own Gundren'}));
  expect(editor().value).toContain("10 gp");
 });
 it("shows an actionable offline failure", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<App />);
  await waitFor(() => expect(screen.getAllByRole("alert").some(e => e.textContent?.includes("Start run.ps1"))).toBe(true));
 });
});
