"""One offline local Whisper model; CPU by default to share VRAM with LM/TTS."""
import argparse
import json
import os
import math
import re
from pathlib import Path
import sys

OUTPUT=sys.stdout


def timestamped_transcript(segments,duration):
    """Keep every recognized word, including explicit unaligned fallback spans."""
    segments=list(segments);text=' '.join(s.text.strip() for s in segments).strip()
    result=[];records=[];limit=round(duration*16000)
    def samples(value):
        value=float(value)
        if not math.isfinite(value):raise ValueError('Whisper returned a non-finite timestamp.')
        return min(limit,max(0,round(value*16000)))
    tokens=lambda value:re.findall(r'\w+',value.casefold())
    for index,segment in enumerate(segments):
        start,end=samples(segment.start),samples(segment.end)
        if end<start:raise ValueError('Whisper returned reversed segment timestamps.')
        raw=[]
        for word in segment.words or []:
            a,b=samples(word.start),samples(word.end);probability=float(word.probability)
            if b<a or not math.isfinite(probability) or not 0<=probability<=1:raise ValueError('Whisper returned invalid word alignment.')
            raw.append({'text':word.word,'start_sample':a,'end_sample':b,'probability':probability,'timing':'word' if b>a else 'uncertain'})
        reliable=bool(raw) and tokens(''.join(w['text'] for w in raw))==tokens(segment.text)
        words=raw if reliable else [{'text':segment.text,'start_sample':start,'end_sample':end,'probability':None,'timing':'segment_only'}] if segment.text.strip() else []
        for word in words:result.append({**word,'word_id':len(result),'transcript_segment':index})
        records.append({'index':index,'text':segment.text,'start_sample':start,'end_sample':end,'word_alignment_complete':reliable,'original_word_alignment':raw})
    if len(result)>2000:raise ValueError('Too many timestamped words; review the original recording.')
    return {'text':text,'words':result,'segments':records,'sample_rate':16000,'sample_count':limit,'alignment_complete':all(s['word_alignment_complete'] for s in records)}

def model_for_language(configured,language):
    if language not in {'en','pt-BR'}:raise ValueError('Unsupported conversation language.')
    if language=='pt-BR' and ('distil' in configured.casefold() or configured.endswith('.en')):
        return 'large-v3-turbo'
    return configured
def emit(**values):
    values.setdefault("pid",os.getpid())
    print("RPG_SPEECH:"+json.dumps(values),file=OUTPUT,flush=True)

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--root",type=Path,required=True); parser.add_argument("--model",required=True); parser.add_argument("--device",choices=["cpu","cuda"],default="cpu")
    args=parser.parse_args(); root=args.root.resolve(); model=None;loaded_model=None
    compute_type='int8' if args.device=='cpu' else 'int8_float16'
    os.environ["HF_HUB_OFFLINE"]="1"; sys.stdout=sys.stderr
    for line in sys.stdin:
        try:
            command=json.loads(line)
            language=command.get('language','en');reference=command.get('op')=='transcribe_reference'
            selected_model=model_for_language(args.model,'pt-BR' if reference else language)
            if loaded_model!=selected_model:
                model=None
                import gc
                gc.collect()
            if model is None:
                emit(phase="loading",detail="Loading cached local Whisper model…")
                from faster_whisper import WhisperModel
                model=WhisperModel(selected_model,device=args.device,compute_type=compute_type,local_files_only=True,cpu_threads=4)
                loaded_model=selected_model
            metadata={"engine":"faster-whisper","model":selected_model,"device":args.device,"compute_type":compute_type,"language":language}
            if command["op"]=="prepare": emit(done=True,metadata=metadata); continue
            if command['op'] not in {'transcribe','transcribe_reference'}:raise ValueError('Unknown transcription command.')
            path=Path(command["path"]).resolve()
            reference=command['op']=='transcribe_reference'
            folder='voice-references' if reference else 'input-audio'
            if not path.is_relative_to(root/'assets'/folder) or not path.is_file():raise ValueError('Recording is unavailable.')
            if reference:
                import hashlib
                if hashlib.sha256(path.read_bytes()).hexdigest()!=command.get('sha256'):raise ValueError('Voice sample integrity check failed.')
            emit(phase="transcribing",detail="Transcribing the complete recording…")
            from faster_whisper.audio import decode_audio
            import numpy as np
            audio=decode_audio(str(path),sampling_rate=16000)
            if not .2<=len(audio)/16000<=60 or not np.isfinite(audio).all() or np.sqrt(np.mean(audio**2))<.0001: raise ValueError("Use a non-silent recording between 0.2 and 60 seconds.")
            detailed=bool(command.get('word_timestamps',False))
            segments,_=model.transcribe(audio,language=None if reference else 'pt' if language=='pt-BR' else 'en',beam_size=1,condition_on_previous_text=False,vad_filter=True,word_timestamps=detailed)
            if detailed:result=timestamped_transcript(segments,len(audio)/16000);text=result['text']
            else:text=" ".join(segment.text.strip() for segment in segments).strip();result={'text':text}
            if not text: raise ValueError("No speech was recognized. Record again or use typed input.")
            emit(done=True,metadata={**metadata,'word_timestamps':detailed},**result)
        except Exception as exc: emit(error=f"{type(exc).__name__}: {exc}. Check cached Whisper weights/runtime or use typed input.")

if __name__=="__main__": main()
