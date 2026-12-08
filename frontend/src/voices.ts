import { ApiError, request } from "./api";
export interface VoiceSettings {
 engine?:'chatterbox'|'kokoro'|'qwen3';builtin_voice?:string;reference_text?:string;reference_text_sha256?:string;
 portuguese_engine?: 'chatterbox' | 'kokoro'; portuguese_voice?: 'pm_santa' | 'pm_alex' | 'pf_dora';
 temperature: number; top_p: number; top_k: number; repetition_penalty: number; volume: number; playback_speed: number;
 preview_text: string; pronunciations: { written: string; spoken: string }[];
 multilingual_repetition_penalty?:number;multilingual_exaggeration?:number;multilingual_cfg_weight?:number;
}
export interface VoiceAsset {
 id: string; name: string; campaign_id: string; original_sha256: string; normalized_sha256: string; original_url: string; normalized_url: string;
 source: { duration_seconds: number; sample_rate: number; channels: number; format: string; bytes: number };
 normalized: { duration_seconds: number; trim_start: number; trim_end: number; warnings: string[]; sample_rate: number; channels: number };
}
export interface VoicePreset {
 id: string; name: string; campaign_id: string; version: number; revision: number; revision_id: string; asset_id: string|null; settings: VoiceSettings;
 linked_characters: { id: string; name: string; archived: boolean }[];
}
export interface VoiceRevision { id: string; revision: number; asset_id: string; settings: VoiceSettings; reason: string }
export interface SpeechStatus { state: string; detail: string; queued: number; queue_limit: number; running_job: string | null; device: string; metadata: Record<string, number | string> }
export interface SpeechJob {
 id: string; state: string; error: string | null; audio_url: string | null; metadata: Record<string, number | string>;
 snapshot: { character_id: string; voice_revision_id: string|null; asset_id: string|null; reference_sha256: string|null; text: string; spoken_text: string; settings: VoiceSettings };
}
export const defaultVoice: VoiceSettings = { temperature: .8, top_p: .95, top_k: 1000, repetition_penalty: 1.2, volume: 1, playback_speed: 1, preview_text: "Aye, there is good work ahead. Can you hear me clearly?", pronunciations: [] };
export const terminalJob = (state: string) => ["completed", "failed", "cancelled"].includes(state);
export async function uploadReference(campaign: string, file: File, start: string, end: string, signal?: AbortSignal): Promise<VoiceAsset> {
 const query = new URLSearchParams({ filename: file.name, start_seconds: start || "0" });
 if (end) query.set("end_seconds", end);
 const response = await fetch(`/api/campaigns/${campaign}/voice-assets?${query}`, { method: "POST", body: file, signal, headers: { "Content-Type": "application/octet-stream" } });
 if (!response.ok) { const data = await response.json(); throw new ApiError(response.status, typeof data.detail === "string" ? data.detail : "Reference upload failed. Check its format and trim window."); }
 return response.json();
}
export const voiceApi = {
 assets: (campaign: string, signal?: AbortSignal) => request<VoiceAsset[]>(`/api/campaigns/${campaign}/voice-assets`, signal),
 presets: (campaign: string, signal?: AbortSignal) => request<VoicePreset[]>(`/api/campaigns/${campaign}/voice-presets`, signal),
};

