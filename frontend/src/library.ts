import { request } from "./api";
export type ConversationLanguage = 'en' | 'pt-BR';
export const languageName = (language?:ConversationLanguage)=>language==='pt-BR'?'Português (Brasil)':'English';
export interface Preferences { max_words: number; max_sentences: number; temperature: number; language?: ConversationLanguage }
export type Overrides = { max_words:number|null;max_sentences:number|null;temperature:number|null;language:ConversationLanguage|null };
export interface Defaults { version: number; preferences: Preferences }
export interface Campaign { id: string; name: string; description: string; language?:ConversationLanguage; archived: boolean | number; version: number; character_count?: number }
export interface Template { id: string; name: string; version: number; profile: string; sources: { title: string; url: string; note: string }[] }
export interface CharacterRecord {
 id: string; campaign_id: string; name: string; description: string; tags: string[]; favorite: boolean; archived: boolean; version: number;
 draft_profile: string; published_profile: string; profile_revision_id: string; revision: number; has_draft: boolean; portrait_url: string | null;
 template_id: string | null; template_version: number | null; response_overrides: Partial<Overrides>; effective_preferences: Preferences;
 voice_preset_id?: string | null; voice_revision_id?: string | null; voice_name?: string | null; automatic_expression?:boolean;
}
export interface Revision { id: string; revision: number; text: string; created_at: string; reason: string }
export interface CharacterForm { name: string; description: string; tags: string[]; favorite: boolean; draft_profile: string; response_overrides: Partial<Overrides> }
export const library = {
 campaigns: () => request<Campaign[]>("/api/campaigns"),
 templates: () => request<Template[]>("/api/templates"),
 defaults: () => request<Defaults>("/api/settings/response-defaults"),
 characters: (id: string, signal?: AbortSignal) => request<CharacterRecord[]>(`/api/campaigns/${id}/characters?archived=all`, signal),
 save: (c: CharacterRecord, f: CharacterForm, publish = false) => request<CharacterRecord>(`/api/characters/${c.id}${publish ? "/publish" : ""}`, undefined, publish ? "POST" : "PUT", { ...f, expected_version: c.version }),
};
export function initials(name: string) { return name.split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase(); }
