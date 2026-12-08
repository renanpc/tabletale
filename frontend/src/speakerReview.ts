import type {Recording,GroupContribution,SpeechWord} from './conversations';

export function phraseBoundary(previous:SpeechWord,word:SpeechWord){
 const segmentChanged=previous.transcript_segment!==undefined&&word.transcript_segment!==undefined&&previous.transcript_segment!==word.transcript_segment;
 return (segmentChanged||word.start_sample-previous.end_sample>=3200)&&/[.!?…]["'”’\)\]]*\s*$/.test(previous.text);
}
export function recordedText(recording:Recording,ids:number[]){return ids.map(id=>recording.analysis!.transcript.words[id]?.text??'').join('').trim();}
export function manualPhrase(recording:Recording,member:GroupContribution,ids:number[],id:string=crypto.randomUUID()):GroupContribution{
 return {...member,id,text:recordedText(recording,ids),attribution:null,role:undefined,source:{...member.source!,word_ids:ids,review_confirmed:true,automatic:false,capture_confirmed:false}};
}
export function reviewPhrases(recording:Recording,members:GroupContribution[]):GroupContribution[]{
 // Old saved analyses can be shown as complete turns too. Grouping here is
 // manual-review presentation, never automatic identity evidence.
 const spans=recording.analysis!.draft.utterances,words=recording.analysis!.transcript.words,result:GroupContribution[]=[];
 const identity=(m:GroupContribution)=>m.attribution?JSON.stringify(m.attribution):m.role??null;
 const hints=(m:GroupContribution)=>new Set(spans.filter(s=>m.source?.word_ids.some(id=>s.word_ids.includes(id))).map(s=>s.speaker).filter((n):n is number=>n!==undefined&&n!==null));
 for(let i=0;i<members.length;i++){
  const member=members[i],previous=result.at(-1),a=previous&&hints(previous),b=hints(member),same=!!previous&&!!identity(previous)&&identity(previous)===identity(member);
  const next=members.slice(i+1).map(hints).find(s=>s.size)?.values().next().value;
  const ids=member.source?.word_ids??[],start=words[ids[0]]?.start_sample??Infinity,end=words[ids.at(-1)!]?.end_sample??0,priorEnd=(previous?.source&&words[previous.source.word_ids.at(-1)!]?.end_sample)??-Infinity;
  const priorStart=(previous?.source&&words[previous.source.word_ids[0]]?.start_sample)??Infinity;
  const support=!!a&&(same||a.size===1&&b.size===1&&[...a][0]===[...b][0]||a.size===1&&!b.size&&(end-start<=12800||a.has(next!))||!a.size&&b.size===1&&priorEnd-priorStart<=12800);
  const joined=previous&&support&&start-priorEnd<=28800&&joinPhrases(previous,member);
  if(joined)result[result.length-1]={...joined,...(same?{attribution:previous.attribution,role:previous.role}:{})};else result.push(member);
 }
 return result;
}
export function unknownPhrase(recording:Recording,member:GroupContribution){
 return {table_session_id:recording.speaker!.capture.table_session_id,unidentified_id:recording.id,unidentified_span_id:member.id,unidentified_source:{analysis_id:recording.analysis!.id,word_ids:member.source!.word_ids},role:'player_character' as const};
}
export function joinPhrases(a:GroupContribution,b:GroupContribution):GroupContribution|null{
 if(!a.source||!b.source||a.source.recording_id!==b.source.recording_id||a.source.analysis_id!==b.source.analysis_id||a.source.word_ids.at(-1)!+1!==b.source.word_ids[0]||a.audible!==b.audible||JSON.stringify(a.listening_npc_ids??[])!==JSON.stringify(b.listening_npc_ids??[]))return null;
 return {...a,text:a.text.trim()+' '+b.text.trim(),attribution:null,role:undefined,source:{...a.source,word_ids:[...a.source.word_ids,...b.source.word_ids],review_confirmed:true,automatic:false,capture_confirmed:false}};
}
