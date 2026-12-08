import type {ReactNode} from 'react';
import type {CampaignPlayers} from '../campaignPlayers';
import {playerSelection} from '../campaignPlayers';
import {recognitionHint,type RecognitionModes,type QuickSpeaker} from '../quickStart';

export function QuickStartControls({players,choice,paused,disabled,starting,modes,feedback,review,onToggle,onChoice,onModes}:{players?:CampaignPlayers;choice:QuickSpeaker;paused:boolean;disabled:boolean;starting:boolean;modes:RecognitionModes;feedback:ReactNode;review?:ReactNode;onToggle:()=>void;onChoice:(choice:QuickSpeaker)=>void;onModes:(modes:RecognitionModes)=>void}){
 const name=choice==='gm'?'GM':players?.players.find(p=>p.id===choice)?.name??'Selected player';
 return <section className="quick-start-controls" aria-label="Conversation speaker controls">
  {review??(choice!=='auto'?<div className="quick-speaker-feedback" role="status" aria-live="polite"><div><span>{paused?'Microphone off':starting?'Preparing microphone…':'Listening'}</span><strong>{paused?'Ready to talk':`Speaking as ${name}`}</strong><small>Recognition skipped</small></div>{!paused&&<button className="text-button" onClick={()=>onChoice('auto')} disabled={disabled}>Use automatic</button>}</div>:modes.single||modes.multiple?feedback:<div className="quick-speaker-feedback" role="status"><div><span>{paused?'Microphone off':'Listening'}</span><strong>{paused?'Ready to talk':'Speaker confirmation'}</strong><small>Choose who spoke after recording.</small></div></div>)}
  <button className="primary voice-first-talk" disabled={disabled} onClick={onToggle}>{paused?'Start conversation':'Pause conversation'}</button>
  <div className="quick-speaker-direct"><p>Or talk directly as · skips recognition</p><div className="quick-speaker-buttons"><button aria-label="Talk as GM" aria-pressed={!paused&&choice==='gm'} disabled={disabled||!players?.context_id} onClick={()=>onChoice('gm')}>{!paused&&choice==='gm'?'Ⅱ ':''}GM</button>{players?.players.filter(p=>!p.archived).map(p=><button key={p.id} aria-label={`Talk as ${p.name}`} aria-pressed={!paused&&choice===p.id} disabled={disabled||!playerSelection(players,p.id)} onClick={()=>onChoice(p.id)}>{!paused&&choice===p.id?'Ⅱ ':''}{p.name}</button>)}</div></div>
  <fieldset className="quick-recognition-settings"><legend>Automatic recognition</legend><div><label><input type="checkbox" checked={modes.single} disabled={disabled||!paused} onChange={e=>onModes({...modes,single:e.target.checked})}/>Single speaker</label><label><input type="checkbox" checked={modes.multiple} disabled={disabled||!paused} onChange={e=>onModes({...modes,multiple:e.target.checked})}/>Multiple speakers</label></div><p>{paused?recognitionHint(modes):'Pause to change these options. Named buttons always skip recognition.'}</p></fieldset>
  {choice!=='auto'&&!paused&&<p className="quick-manual-note">All speech is assigned to {name} until you switch or pause.</p>}
 </section>;
}
