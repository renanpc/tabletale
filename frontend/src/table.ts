export type InputRole='player_character'|'gm_narration'|'out_of_character';
export const roleName=(role:InputRole)=>({player_character:'Player dialogue',gm_narration:'GM narration',out_of_character:'Out of character'})[role];
export interface TableSelection {table_session_id:string;casting_id?:string;expected_casting_version?:number;anonymous_id?:string;unidentified_id?:string;unidentified_span_id?:string;unidentified_source?:{analysis_id:string;word_ids:number[]};role:InputRole}
export interface Player {id:string;campaign_id:string;label:string;archived:boolean;version:number}
export interface PC {id:string;campaign_id:string;name:string;notes:string;archived:boolean;version:number}
export interface TableSession {id:string;campaign_id:string;title:string;enabled:boolean;version:number}
export interface Casting {id:string;session_id:string;player_id:string;player_character_id:string|null;portrayal_id:string;role:InputRole;version:number}
export interface Roster {players:Player[];player_characters:PC[];sessions:TableSession[];castings:Casting[]}
export interface PublicSpeaker {role:InputRole;contact_ref:string|null;familiarity:string;name_known_to_npc:{value:string;basis:string;certainty:string}|null;known_aliases?:string[]}
export interface Attribution {version:number;method:string;selection:TableSelection;private:{player_id:string|null;player_label:string;player_character_id:string|null;character_name:string|null;casting_id:string;casting_version:number;session_id:string};public:PublicSpeaker}
export const npcSpeakerName=(value:PublicSpeaker)=>value.role==='player_character'?(value.name_known_to_npc?.value??'Unnamed participant')+' · '+value.familiarity.replaceAll('_',' '):roleName(value.role);
