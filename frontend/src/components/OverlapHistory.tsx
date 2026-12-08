import {useEffect,useState} from 'react';
import {request} from '../api';
import type {Turn,WordSource} from '../conversations';

type Link={id:string;original_revision:number;superseded_revision:number;reason:string;mapping:{original:{id:string;source:WordSource}[];replacement:{id:string;source:WordSource}[]}};
export function OverlapHistory({conversationId,turns}:{conversationId:string;turns:Turn[]}){
 const [open,setOpen]=useState(false),[items,setItems]=useState<Link[]>([]),[error,setError]=useState('');
 const revision=turns.map(t=>`${t.id}:${t.input_group?.revision??0}`).join(',');
 useEffect(()=>{if(!open)return;const abort=new AbortController();void request<Link[]>(`/api/conversations/${conversationId}/overlap-replacements`,abort.signal).then(value=>{if(!abort.signal.aborted){setItems(value);setError('');}}).catch(e=>{if(!abort.signal.aborted)setError(String(e));});return()=>abort.abort();},[conversationId,revision,open]);
 return <details className="transcript-review" onToggle={e=>setOpen(e.currentTarget.open)} aria-label="Linked repetition history"><summary>Linked repetition history</summary><p>Private GM audit. Original superseded words remain inaudible, with their audio and earlier replies retained. Names from repetitions take effect at the replacement recording.</p>{error&&<p role="alert">{error}</p>}{items.map(link=><section key={link.id}><strong>Original revision {link.original_revision} → {link.superseded_revision}</strong><p>{link.reason}</p><p>Superseded spans: {link.mapping.original.map(s=>`${s.source.word_ids[0]+1}–${s.source.word_ids.at(-1)!+1}`).join(', ')}. Replacement spans: {link.mapping.replacement.map(s=>`${s.source.word_ids[0]+1}–${s.source.word_ids.at(-1)!+1}`).join(', ')}.</p></section>)}{!items.length&&!error&&<p>No linked repetitions in this conversation.</p>}</details>;
}
