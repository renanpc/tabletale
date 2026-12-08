import {request} from './api';
import type {TableSelection,InputRole} from './table';
export interface CampaignPlayer {id:string;name:string;character_name:string;character_id:string|null;version:number;character_version:number|null;casting_id:string|null;casting_version:number|null;portrayal_id:string|null;role:InputRole;archived:boolean;voice_saved:boolean;voice_version:number;voice_needs_update:boolean;voice_pending_clips?:number;voice_pending_seconds?:number;voice_pending_sample_ids?:string[]}
export interface CampaignPlayers {language?:'en'|'pt-BR';campaign_id:string;context_id:string|null;players:CampaignPlayer[];voice_check_ready:boolean;recognition_ready?:boolean;runtime:{state:string;detail:string;model_id:string;model_key?:string;switching?:boolean;models?:{key:string;label:string;installed:boolean}[]}}
export const recognitionReady=(data?:CampaignPlayers)=>data?.recognition_ready??!!(data?.voice_check_ready||data?.players.some(p=>p.voice_saved&&!p.archived));
export const loadPlayers=(id:string,readOnly=false,signal?:AbortSignal)=>request<CampaignPlayers>(`/api/campaigns/${id}/player-workspace`,signal,readOnly?'GET':'POST');
export function playerSelection(data:CampaignPlayers|undefined,id:string):TableSelection|null {
 const p=data?.players.find(p=>p.id===id&&!p.archived);return data?.context_id&&p?.casting_id&&p.casting_version?{table_session_id:data.context_id,casting_id:p.casting_id,expected_casting_version:p.casting_version,role:p.role}:null;
}
export function friendlyVoiceError(error:unknown){return String(error).replaceAll('calibration','voice check').replaceAll('Calibrate','Check voices').replaceAll('table','campaign').replaceAll('casting','player character');}
