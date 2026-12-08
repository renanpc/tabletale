import type {CampaignPlayers} from './campaignPlayers';
import {playerSelection} from './campaignPlayers';
export type QuickSpeaker='auto'|'gm'|string;
export interface RecognitionModes {single:boolean;multiple:boolean}
export function readRecognitionModes(campaignId:string):RecognitionModes{
 try{const saved=JSON.parse(localStorage.getItem(`rpg:recognition-modes:${campaignId}`)??'{}');return {single:saved.single!==false,multiple:saved.multiple!==false};}catch{return {single:true,multiple:true};}
}
export function capturedChoice(choice:QuickSpeaker,players:CampaignPlayers|undefined,modes:RecognitionModes){
 if(choice==='gm')return {manual_role:'gm_narration' as const};
 if(choice!=='auto'){
  const selection=playerSelection(players,choice);
  if(!selection)throw Error('This player assignment changed. Reload Players before recording.');
  return {manual_speaker:selection};
 }
 return {recognition_modes:{...modes}};
}
export function recognitionHint(modes:RecognitionModes){
 if(modes.single&&modes.multiple)return 'Enabled for one or several speakers.';
 if(modes.single)return 'Single-speaker recordings are identified. Other recordings ask who spoke.';
 if(modes.multiple)return 'Multiple-speaker recordings are identified. Single-speaker recordings ask who spoke.';
 return 'Recognition off. Choose who spoke after recording, or click a name.';
}
