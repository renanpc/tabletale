"""CPU-only VAD/embedding subprocess. No network, player names or NPC context."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from time import perf_counter

OUTPUT=sys.stdout


def emit(**values):
    print('RPG_SPEECH:'+json.dumps(values),file=OUTPUT,flush=True)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--model',type=Path,required=True);parser.add_argument('--model-hash',required=True);parser.add_argument('--vad',type=Path,required=True);parser.add_argument('--vad-hash',required=True);parser.add_argument('--identity',required=True);parser.add_argument('--threads',type=int,default=2)
    parser.add_argument('--segmentation',type=Path);parser.add_argument('--segmentation-hash')
    parser.add_argument('--backend',choices=['sherpa','speechbrain'],default='sherpa');parser.add_argument('--diarization-model',type=Path);parser.add_argument('--diarization-model-hash')
    args=parser.parse_args();root=args.root.resolve();sys.stdout=sys.stderr
    extractor=vad=diarizer=None
    for line in sys.stdin:
        try:
            command=json.loads(line);start=perf_counter()
            if extractor is None:
                if importlib.metadata.version('sherpa-onnx')!='2.0.3':raise ValueError('Run setup-speaker.ps1 for the tested speaker runtime.')
                for path,sha in ((args.model,args.model_hash),(args.vad,args.vad_hash)):
                    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise ValueError('Speaker weights are missing or changed. Run setup-speaker.ps1.')
                emit(phase='loading',detail='Preparing local CPU speaker identification…')
                import sherpa_onnx
                import numpy as np
                import soundfile as sf
                from scipy.signal import resample_poly
                if args.backend=='speechbrain':
                    if importlib.metadata.version('speechbrain')!='1.0.3':raise ValueError('Run setup-ecapa.ps1 for the pinned SpeechBrain runtime.')
                    from ecapa_embedding import EcapaExtractor
                    extractor=EcapaExtractor(args.model,args.threads)
                else:
                    config=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(args.model),num_threads=args.threads,provider='cpu')
                    extractor=sherpa_onnx.SpeakerEmbeddingExtractor(config)
                vc=sherpa_onnx.VadModelConfig();vc.silero_vad.model=str(args.vad);vc.sample_rate=16000;vc.num_threads=args.threads;vc.provider='cpu';vc.silero_vad.min_speech_duration=.2;vc.silero_vad.min_silence_duration=.2;vc.silero_vad.max_speech_duration=30
                vad=sherpa_onnx.VoiceActivityDetector(vc,buffer_size_in_seconds=90)
            metadata={'engine':'speechbrain' if args.backend=='speechbrain' else 'sherpa-onnx','runtime_version':'1.0.3' if args.backend=='speechbrain' else '2.0.3','model_id':args.identity,'dimension':extractor.dim,'provider':'cpu','threads':args.threads,'pid':os.getpid()}
            if command['op']=='prepare':emit(done=True,metadata=metadata,detail='CPU speaker model ready.');continue
            if command['op'] not in {'embed','diarize','short_references'}:raise ValueError('Unsupported speaker operation.')
            path=Path(command['path']).resolve()
            if not any(path.is_relative_to(root/'assets'/folder) for folder in ('speaker-enrollment','speaker-validation','input-audio')) or not path.is_file():raise ValueError('Speaker audio is outside its storage folders.')
            with sf.SoundFile(path) as source:
                duration=len(source)/source.samplerate
                if not .2<=duration<=60 or source.channels>2 or not 8000<=source.samplerate<=96000:raise ValueError('Use mono/stereo audio between 0.2 and 60 seconds, 8–96 kHz.')
                rate=source.samplerate;audio=source.read(dtype='float32',always_2d=True).mean(axis=1)
            if not len(audio) or not np.isfinite(audio).all():raise ValueError('Invalid audio samples.')
            quality={'duration_seconds':duration,'rms':float(np.sqrt(np.mean(audio**2))),'clipped_fraction':float(np.mean(np.abs(audio)>=.999))}
            if rate!=16000:
                from math import gcd
                d=gcd(rate,16000);audio=resample_poly(audio,16000//d,rate//d)
            audio=np.ascontiguousarray(audio,dtype=np.float32)
            if command['op']=='embed' and ('start_sample' in command or 'end_sample' in command):
                a,b=command.get('start_sample'),command.get('end_sample')
                if type(a) is not int or type(b) is not int or not 0<=a<b<=len(audio):raise ValueError('Embedding crop is outside the source clock.')
                audio=np.ascontiguousarray(audio[a:b]);duration=len(audio)/16000
                quality={'duration_seconds':duration,'rms':float(np.sqrt(np.mean(audio**2))),'clipped_fraction':float(np.mean(np.abs(audio)>=.999))}
            if command['op']=='diarize':
                if not args.segmentation or not args.segmentation_hash:raise ValueError('Segmentation is not configured. Run setup-speaker.ps1 -Segmentation and restart the app.')
                if diarizer is None:
                    emit(phase='loading',detail='Preparing local CPU speaker segmentation…')
                    from segmentation_runtime import LocalDiarizer
                    embedding=args.diarization_model or args.model
                    if args.diarization_model and (not embedding.is_file() or hashlib.sha256(embedding.read_bytes()).hexdigest()!=args.diarization_model_hash):raise ValueError('Diarization weights are missing or changed. Run setup-speaker.ps1 -Segmentation.')
                    diarizer=LocalDiarizer(args.segmentation,args.segmentation_hash,embedding,args.threads)
                result=diarizer.analyze(audio)
                emit(done=True,metadata=metadata,quality=quality,detail='CPU segmentation finished; review ambiguous overlap.',**result)
                continue
            vad.reset()
            for offset in range(0,len(audio),512):vad.accept_waveform(audio[offset:offset+512])
            vad.flush();parts=[];segments=[]
            while not vad.empty():
                segment=vad.front;parts.append(np.asarray(segment.samples).copy());segments.append({'start':int(segment.start),'end':int(segment.start)+len(segment.samples)});vad.pop()
            voiced=sum(len(p) for p in parts)/16000;quality.update(voiced_seconds=voiced,voiced_fraction=min(1.,voiced/duration),segments=segments)
            reason=''
            if quality['rms']<.002:reason='Audio is too quiet.'
            elif quality['clipped_fraction']>.005:reason='Audio is clipped; lower the microphone level.'
            elif voiced<float(command.get('min_voiced_seconds',1.5)):reason='Not enough clear speech; speak a longer complete sentence.'
            elif quality['voiced_fraction']<.2:reason='The recording contains too much silence or background noise.'
            if reason:emit(done=True,eligible=False,reason=reason,quality=quality,metadata=metadata,detail=reason);continue
            clean=np.ascontiguousarray(np.concatenate(parts),dtype=np.float32)
            def vector(samples):
                if args.backend=='speechbrain':embedding=np.asarray(extractor.compute_samples(samples),dtype=np.float32)
                else:
                    stream=extractor.create_stream();stream.accept_waveform(sample_rate=16000,waveform=samples);stream.input_finished()
                    if not extractor.is_ready(stream):raise ValueError('Insufficient model-ready speech.')
                    embedding=np.asarray(extractor.compute(stream),dtype=np.float32)
                norm=float(np.linalg.norm(embedding))
                if not np.isfinite(embedding).all() or norm<1e-8:raise ValueError('Invalid speaker embedding.')
                return (embedding/norm).tolist()
            if command['op']=='short_references':
                references={}
                for key,seconds in [('tiny',.55),('short',1.),('brief',1.8)]:
                    count=round(seconds*16000)
                    positions=sorted({round((len(clean)-count)*fraction) for fraction in (0.,.25,.5,.75,1.)}) if len(clean)>=count else []
                    references[key]=[vector(clean[offset:offset+count]) for offset in positions]
                emit(done=True,eligible=True,references=references,quality=quality,elapsed_seconds=perf_counter()-start,metadata=metadata,detail='Duration-matched enrollment references prepared locally.')
                continue
            embedding=vector(clean);windows=[]
            if len(clean)>=48000:
                for offset in range(0,len(clean)-32000+1,16000):
                    if len(windows)>=12:break
                    windows.append(vector(clean[offset:offset+32000]))
            emit(done=True,eligible=True,embedding=embedding,windows=windows,quality=quality,elapsed_seconds=perf_counter()-start,metadata=metadata,detail='CPU speaker analysis finished.')
        except Exception as exc:emit(error=f'{type(exc).__name__}: {exc}')


if __name__=='__main__':main()
