import {useEffect,useRef,useState} from 'react';
import {request} from '../api';
import type {Activation,RecordingAnalysis,Turn} from '../conversations';

type Source={recording_id:string|null;analysis:RecordingAnalysis|null;original_text:string;review_text:string;source_audio_url?:string;whole_source_superseded?:boolean};
export function AcceptedSources({turn,activation,clientId,ready,onPlaySource}:{turn:Turn;activation:Activation|null;clientId:string;ready:boolean;onPlaySource:()=>void}){
 const root=useRef<HTMLDetailsElement|null>(null);
 useEffect(()=>{const node=root.current;return()=>node?.querySelectorAll('audio').forEach(audio=>audio.pause());},[]);
 const [open,setOpen]=useState(false),[sources,setSources]=useState<Source[]|null>(null),[error,setError]=useState('');
 useEffect(()=>{
  root.current?.querySelectorAll('audio').forEach(audio=>audio.pause());
  setSources(null);setError('');if(!open||!ready||!activation)return;
  const abort=new AbortController();void request<Source[]>(`/api/activations/${activation.id}/turns/${turn.id}/source-analyses?client_id=${clientId}`,abort.signal).then(values=>{if(!abort.signal.aborted)setSources(values);}).catch(e=>{if(!abort.signal.aborted)setError(String(e));});return()=>abort.abort();
 },[open,activation?.id,turn.id,turn.attribution_version,ready,clientId]);
 return <details ref={root} onToggle={e=>{setOpen(e.currentTarget.open);if(!e.currentTarget.open)e.currentTarget.querySelectorAll('audio').forEach(audio=>audio.pause());}} aria-label="Accepted source recordings"><summary>Original recordings and source words</summary>
  <p>Original audio and ASR stay saved when text, speaker or boundaries change. Playback stops microphone listening and NPC output; any current table PCM prefix is retained for review.</p>
  {!ready&&<p>Resume this conversation and prepare its local engines to play the sources.</p>}{error&&<p role="alert">{error}</p>}
  {ready&&!sources&&!error&&<p role="status">Loading accepted source references…</p>}
  {sources?.map((source,index)=><section key={source.recording_id??'direct'}><h4>Original recording {index+1}</h4>{source.whole_source_superseded&&<p>This entire held source was resolved by a separately reviewed repetition. It remains saved as evidence; no original words or introduction were accepted from it.</p>}<p>{source.analysis?.transcript.text??source.original_text}</p>
   <audio data-rpg-source-audio controls preload="none" aria-label={`Accepted original recording ${index+1}`} src={source.source_audio_url??`/api/activations/${activation?.id}/recordings/${source.recording_id}/source-audio?client_id=${clientId}`} onPlay={onPlaySource} onError={()=>setError('Original audio could not be played. Its saved transcript is retained; restore missing audio from a backup if needed.')}/>
   {source.analysis&&<ol aria-label={`Accepted word spans for recording ${index+1}`}>{turn.input_group?.members.map(member=>{const contributions=member.source.contributions.filter(c=>c.source?.analysis_id===source.analysis!.id);return contributions.length?<li key={member.id}><p>{member.user_text}</p>{contributions.map(c=><p key={c.id}>Words {c.source!.word_ids[0]+1}–{c.source!.word_ids.at(-1)!+1} · {(source.analysis!.transcript.words[c.source!.word_ids[0]].start_sample/16000).toFixed(2)}–{(source.analysis!.transcript.words[c.source!.word_ids.at(-1)!].end_sample/16000).toFixed(2)} s{c.audible===false?' · inaudible, saved only':''}{(c.attribution?.role??c.role)==='out_of_character'?' · OOC, saved only':''}</p>)}</li>:null;})}</ol>}
  </section>)}
  {sources?.length===0&&<p>No bound original recording is available for this input.</p>}
 </details>;
}
