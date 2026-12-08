import {request} from './api';
export type Provider='lm_studio'|'llama_cpp'|'basalt'|'ollama'|'openai'|'anthropic';
export type ModelMode='local'|'cloud';
export const providers:Provider[]=['lm_studio','llama_cpp','basalt','ollama','openai','anthropic'];
export const providerName=(p:Provider)=>({lm_studio:'LM Studio',llama_cpp:'llama.cpp',basalt:'Basalt',ollama:'Ollama',openai:'OpenAI',anthropic:'Claude'})[p];
export interface ModelOptions {temperature?:number;max_output_tokens?:number}
export interface ModelChoice {connection_id:string;connection_revision_id:string;provider:Provider;mode:ModelMode;endpoint:string;model:string;options:ModelOptions;selection_id:string;selection_version:number;source:'application'|'campaign'|'npc'}
export interface ModelSelection {scope:string;version:number;connection_id:string|null;model:string|null;options:ModelOptions;effective:ModelChoice}
export interface ModelConnection {id:string;provider:Provider;mode:ModelMode;name:string;active_revision_id:string;version:number;enabled:boolean|number;endpoint:string;revision:number;credential:{required:boolean;present:boolean;source:'environment'|'windows'|null;storage_available:boolean}}
export interface Connections {connections:ModelConnection[];can_manage_credentials:boolean;adapter_modes:Partial<Record<Provider,ModelMode[]>>}
export interface ModelCatalogue {state:string;models:{id:string;loaded:boolean|null;usable:boolean;detail?:string}[];detail:string;cached?:boolean;code?:string}
export interface ModelCapabilities {temperature:boolean;api_mode:string;context_tokens:number|null;text_generation?:boolean}
export interface ModelExecution {attempt:number;state:string|null;selection:Partial<ModelChoice>;result:{provider?:Provider;model?:string;finish_reason?:string;error_code?:string;api_mode?:string;first_text_seconds?:number;total_seconds?:number;usage?:{input_tokens?:number|null;output_tokens?:number|null};request_id?:string}}
export interface ModelCheck {state:string;detail:string;generation_verified?:boolean;authentication_verified?:boolean;text?:string;code?:string;result?:ModelExecution['result']}
export interface CloudAccess {state:string;can_select:boolean;detail:string;source:string;valid_for_seconds?:number;balance_usd?:number;session_remaining_percent?:number;weekly_remaining_percent?:number}
export const selectionPath=(scope:'campaign'|'npc',id:string)=>`/api/${scope==='campaign'?'campaigns':'characters'}/${id}/model-selection`;
export const modelApi={
 connections:(signal?:AbortSignal)=>request<Connections>('/api/model-connections',signal),
 choice:(scope:'campaign'|'npc',id:string,signal?:AbortSignal)=>request<ModelSelection>(selectionPath(scope,id),signal),
 save:(scope:'campaign'|'npc',id:string,value:unknown)=>request<ModelSelection>(selectionPath(scope,id),undefined,'PUT',value),
 catalogue:(id:string,refresh=false,signal?:AbortSignal)=>request<ModelCatalogue>(`/api/model-connections/${id}/catalogue?refresh=${refresh}`,signal,'GET',undefined,45000),
 capabilities:(id:string,model:string,signal?:AbortSignal)=>request<ModelCapabilities>(`/api/model-connections/${id}/capabilities?model=${encodeURIComponent(model)}`,signal),
 executions:(turn:string)=>request<ModelExecution[]>(`/api/turns/${turn}/model-executions`),
 availability:(connection:ModelConnection,model:string,signal?:AbortSignal)=>request<CloudAccess>(`/api/model-connections/${connection.id}/availability?model=${encodeURIComponent(model)}&expected_version=${connection.version}`,signal,'GET',undefined,45000),
};
export function modelsChanged(){window.dispatchEvent(new Event('rpg:model-settings'));}
export const modelLabel=(choice:Partial<ModelChoice>)=>`${choice.provider?providerName(choice.provider):'LM Studio'}${choice.provider==='ollama'?` · ${choice.mode??'local'}`:''} · ${choice.model??'No model selected'}`;
export const sameModel=(a?:ModelChoice,b?:ModelChoice)=>!!a&&!!b&&a.connection_id===b.connection_id&&a.connection_revision_id===b.connection_revision_id&&a.model===b.model&&a.options.temperature===b.options.temperature&&a.options.max_output_tokens===b.options.max_output_tokens;
