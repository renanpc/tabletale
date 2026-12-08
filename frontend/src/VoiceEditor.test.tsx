import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { VoiceEditor } from "./components/VoiceEditor";
import type { CharacterRecord } from "./library";
import { defaultVoice, type VoiceAsset, type VoicePreset } from "./voices";

let character: CharacterRecord, preset: VoicePreset, asset: VoiceAsset;
let shared: boolean, completed: boolean;
const assigned = vi.fn(), dirty = vi.fn();
const reply = (value: unknown, status=200) => ({ ok: status < 400, status, json: async () => structuredClone(value) });
beforeEach(() => {
 shared = false; completed = true; assigned.mockReset(); dirty.mockReset();
 character = { id: "char", campaign_id: "camp", name: "Gundren", archived: false, version: 2, voice_preset_id: "voice", voice_revision_id: "revision" } as CharacterRecord;
 asset = { id: "asset", name: "Dwarf.wav", campaign_id: "camp", original_sha256: "original", normalized_sha256: "normalized", original_url: "/original", normalized_url: "/normalized", source: {duration_seconds:12,sample_rate:44100,channels:2,format:"WAV",bytes:200}, normalized: {duration_seconds:12,trim_start:0,trim_end:12,warnings:[],sample_rate:24000,channels:1} };
 preset = { id:"voice", name:"Dwarf", campaign_id:"camp", version:1,revision:1,revision_id:"revision",asset_id:"asset", settings:{...defaultVoice,volume:.7,playback_speed:1.15},linked_characters:[{id:"char",name:"Gundren",archived:false}] };
 vi.stubGlobal("fetch", vi.fn(async (path:string, options?:{method?:string;body?:string}) => {
  const method=options?.method??"GET", body=options?.body?JSON.parse(options.body):{};
  if(path.includes("/voice-assets")) return reply([asset]);
  if(path === "/api/campaigns/camp/voice-presets") return reply([{...preset,linked_characters:shared?[...preset.linked_characters,{id:"other",name:"Sildar",archived:false}]:preset.linked_characters}]);
  if(path === "/api/voice-presets/voice/revisions") return reply([]);
  if(path === "/api/speech/status") return reply({state:"unavailable",detail:"Not loaded",queued:0,queue_limit:4,metadata:{}});
  if(path === "/api/voice-presets/voice" && method === "PUT") { preset={...preset,...body,version:2,revision:2,revision_id:"new-revision"}; return reply(preset); }
  if(path === "/api/voice-presets/voice/copy") return reply({...preset,id:"copy",revision_id:"copy-revision",name:body.name});
  if(path === "/api/characters/char/voice") return reply({...character,version:3,voice_preset_id:body.preset_id});
  if(path === "/api/characters/char") return reply(character);
  const job={id:"job",state:"queued",error:null,audio_url:null,snapshot:{character_id:"char",voice_revision_id:"revision",reference_sha256:"normalized",spoken_text:"Aye.",settings:preset.settings},metadata:{}};
  if(path.endsWith("/voice-preview")) return reply(job,202);
  if(path === "/api/speech/jobs/job/cancel") return reply({...job,state:"cancelled"});
  if(path === "/api/speech/jobs/job") return reply(completed?{...job,state:"completed",audio_url:"/audio"}:job);
  return reply({detail:"Missing " + path},404);
 }));
 vi.spyOn(HTMLMediaElement.prototype,"play").mockResolvedValue();
 vi.spyOn(HTMLMediaElement.prototype,"pause").mockImplementation(()=>{});
 vi.spyOn(window,"confirm").mockReturnValue(false);
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});
async function ready() { const view=render(<VoiceEditor character={character} readOnly={false} onAssigned={assigned} onDirty={dirty}/>); await screen.findByRole("heading",{name:"Gundren's voice"}); return view; }
const clicked=(name:string)=>fireEvent.click(screen.getByRole("button",{name}));
const writes=()=>vi.mocked(fetch).mock.calls.filter(([,o])=>o?.method && o.method!=="GET");

describe("independent voice editor",()=>{
 it("saves a named fast Brazilian voice and retains the clone reference",async()=>{
  character={...character,effective_preferences:{language:'pt-BR',max_words:55,max_sentences:3,temperature:.65}};
  await ready();
  fireEvent.change(screen.getByLabelText('Portuguese voice engine'),{target:{value:'kokoro'}});
  fireEvent.change(screen.getByLabelText('Brazilian Portuguese voice'),{target:{value:'pm_alex'}});
  expect(screen.queryByLabelText('Speech temperature')).toBeNull();
  expect(screen.getByLabelText('Playback speed')).toBeTruthy();
  clicked('Save new voice revision');await screen.findByText('New immutable voice revision saved.');
  const body=JSON.parse(writes().find(([p])=>p==='/api/voice-presets/voice')![1]!.body as string);
  expect(body.settings.portuguese_engine).toBe('kokoro');expect(body.settings.portuguese_voice).toBe('pm_alex');
  expect(body.asset_id).toBe('asset');
  fireEvent.change(screen.getByLabelText('Portuguese voice engine'),{target:{value:'chatterbox'}});
  expect(screen.queryByLabelText('Brazilian Portuguese voice')).toBeNull();
  expect(screen.getByLabelText('Portuguese voice guidance')).toBeTruthy();
 });
 it("loads silently without starting a model, microphone, or conversation",async()=>{
  await ready(); expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled(); expect(writes()).toHaveLength(0);
  expect((screen.getByLabelText("Playback speed") as HTMLInputElement).value).toBe("1.15");
  expect(screen.queryByLabelText(/emotion|CFG/i)).toBeNull();
 });
 it("makes shared edits explicit and preserves edited settings until save",async()=>{
  shared=true; await ready();
  fireEvent.change(screen.getByLabelText("Speech temperature"),{target:{value:"0.5"}});
  expect((screen.getByRole("button",{name:"Save new voice revision"}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("I intend to update this shared preset"));
  clicked("Save new voice revision"); await screen.findByText("New immutable voice revision saved.");
  const call=writes().find(([p])=>p==="/api/voice-presets/voice")!;
  const body=JSON.parse(call[1]!.body as string);
  expect(body.confirm_shared).toBe(true); expect(body.settings.temperature).toBe(.5);
 });
 it("copies a preset and assigns the independent identity",async()=>{
  await ready(); clicked("Make independent copy and assign");
  await waitFor(()=>expect(assigned).toHaveBeenCalled());
  expect(assigned.mock.calls[0][0].voice_preset_id).toBe("copy");
 });
 it("generates and plays a saved preview with snapshot volume and speed, and offers replay",async()=>{
  await ready(); clicked("Test voice"); await screen.findByText("Preview completed",{}, {timeout:3000});
  await waitFor(()=>expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce());
  const player=screen.getByLabelText("Generated character voice") as HTMLAudioElement;
  expect(player.volume).toBe(.7); expect(player.playbackRate).toBe(1.15); expect(player.controls).toBe(true); expect(player.hidden).toBe(false);
  expect(writes().map(([p])=>p)).toEqual(["/api/characters/char/voice-preview"]);
 });
 it("pauses media and cancels an unfinished preview when changing characters",async()=>{
  completed=false; const view=await ready(); clicked("Test voice"); await screen.findByText("Preview queued");
  view.unmount(); await waitFor(()=>expect(writes().some(([p])=>p==="/api/speech/jobs/job/cancel")).toBe(true));
  expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled(); expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
 });
 it("keeps unsaved voice edits when discarding is declined",async()=>{
  await ready(); fireEvent.change(screen.getByLabelText("Preview sentence"),{target:{value:"Keep this sentence."}});
  clicked("New voice preset"); expect(window.confirm).toHaveBeenCalled();
  expect((screen.getByLabelText("Preview sentence") as HTMLTextAreaElement).value).toBe("Keep this sentence.");
 });
 it("cancels a preview accepted after the editor was already unmounted",async()=>{
  const original=fetch;
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  vi.stubGlobal("fetch",vi.fn(async (path:RequestInfo|URL, options?:RequestInit)=>{
   if(String(path).endsWith("/voice-preview")) await gate;
   return original(path,options);
  }));
  const view=await ready(); clicked("Test voice");
  await waitFor(()=>expect(writes().some(([p])=>String(p).endsWith("/voice-preview"))).toBe(true));
  view.unmount(); release();
  await waitFor(()=>expect(writes().some(([p])=>p==="/api/speech/jobs/job/cancel")).toBe(true));
  expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
 });
});

it('keeps Qwen generation controls out of the legacy Chatterbox advanced editor',async()=>{
 preset.settings={...preset.settings,engine:'qwen3',reference_text:'Sample words.',reference_text_sha256:'a'.repeat(64)};
 character={...character,effective_preferences:{language:'pt-BR',max_words:55,max_sentences:3,temperature:.65}};
 await ready();await screen.findByText(/Voice model: Qwen3-TTS/);
 expect(screen.queryByLabelText('Speech temperature')).toBeNull();expect(screen.queryByLabelText('Portuguese voice engine')).toBeNull();expect(screen.getByLabelText('Playback speed')).toBeTruthy();
});
