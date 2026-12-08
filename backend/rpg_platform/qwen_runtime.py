"""Offline Qwen3-TTS Base worker using the existing owned speech job protocol."""
import argparse
from collections import OrderedDict
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from uuid import UUID

if __package__:
    from .speech_runtime import emit,clone_conditions
    from .qwen_files import MODEL_DIR,REVISION,FILES
    from .voice_expression import instruction,POLICY,TEMPLATE
else:
    from speech_runtime import emit,clone_conditions
    from qwen_files import MODEL_DIR,REVISION,FILES
    from voice_expression import instruction,POLICY,TEMPLATE

QUESTION_INSTRUCTION = (
    'Speak in Brazilian Portuguese. Ask a genuine question with clear, natural '
    'inquisitive intonation. Keep the same speaker voice.'
)


def generation_options(text, language, device, expression=None):
    """Use the listener-preferred cue only for Portuguese questions on fast CUDA.

    non_streaming_mode controls text conditioning, not waveform delivery. Even
    with stepwise text conditioning, normal replies are decoded/played once.
    The CPU and explicit upstream runtimes do not offer this tested cue path.
    """
    options={'non_streaming_mode': True}
    if device == 'cuda' and language == 'pt-BR' and any(mark in text for mark in ('?', '？')):
        options={'non_streaming_mode': False, 'instruct': QUESTION_INSTRUCTION}
    if __package__:
        from .voice_expression import instruction
    else:
        from voice_expression import instruction
    cue=instruction(expression,language,device)
    if cue:options['instruct']=' '.join(v for v in (options.get('instruct'),cue) if v)
    return options


def validate_snapshot(snapshot,root):
    settings=snapshot['settings']
    if settings.get('engine')!='qwen3' or snapshot.get('language') not in {'en','pt-BR'}:
        raise ValueError('Select Qwen3-TTS in the campaign language.')
    reference=Path(snapshot.get('reference_path') or '').resolve()
    if not reference.is_relative_to(root/'assets/voice-references') or not reference.is_file():
        raise ValueError('Choose an available voice sample.')
    sha=hashlib.sha256(reference.read_bytes()).hexdigest()
    text=settings.get('reference_text')
    if sha!=snapshot.get('reference_sha256') or sha!=settings.get('reference_text_sha256'):
        raise ValueError('The sample changed. Check its transcript and save the voice again.')
    if not isinstance(text,str) or not text.strip() or len(text)>4000:
        raise ValueError('Check the words in the sample before using Qwen3-TTS.')
    return reference,text.strip()

def verify_weights():
    manifest=json.loads((MODEL_DIR/'verified.json').read_text('utf-8'))
    if manifest['revision']!=REVISION:raise RuntimeError('Run Qwen voice setup again.')
    for name in FILES:
        digest=hashlib.sha256()
        with (MODEL_DIR/name).open('rb') as stream:
            for block in iter(lambda:stream.read(8*1024*1024),b''):digest.update(block)
        if digest.hexdigest()!=manifest['hashes'][name]:raise RuntimeError('Qwen weights changed. Run voice setup again.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--device',choices=['cpu','cuda'],default='cuda');parser.add_argument('--cache-entries',type=int,default=4)
    args=parser.parse_args();root=args.root.resolve();model=None;base=None;cache=OrderedDict()
    if __package__:
        from .qwen_english import EnglishDecodeCache,codec_chunk_size
    else:
        from qwen_english import EnglishDecodeCache,codec_chunk_size
    english_decode=EnglishDecodeCache()
    if os.environ.get('RPG_QWEN_DEBUG')=='1':
        import faulthandler
        faulthandler.dump_traceback_later(30,repeat=True)
    sys.stdout=sys.stderr
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    if __package__:
        from .speech_commands import SpeechCommands,SpeechCancelled,checkpoint
    else:
        from speech_commands import SpeechCommands,SpeechCancelled,checkpoint
    from uuid import uuid5
    import numpy as np
    import soundfile as sf
    for command,cancel in SpeechCommands(sys.stdin):
        metadata={}
        try:
            if command.get('op') not in {'prepare','synthesize'}:raise ValueError('Unknown speech command.')
            snapshot=command['snapshot'];reference,reference_text=validate_snapshot(snapshot,root);checkpoint(cancel)
            if model is None:
                emit(phase='loading',detail='Loading local Qwen3-TTS…')
                if importlib.metadata.version('faster-qwen3-tts')!='0.5.4' or importlib.metadata.version('transformers')!='5.15.1':raise RuntimeError('Run Qwen voice setup again.')
                verify_weights()
                import torch
                torch.set_num_threads(2)
                if args.device=='cuda':
                    if not torch.cuda.is_available():raise RuntimeError('CUDA is unavailable. Check the GPU runtime or select Kokoro.')
                    from faster_qwen3_tts import FasterQwen3TTS
                    model=FasterQwen3TTS.from_pretrained(str(MODEL_DIR),device='cuda:0',dtype=torch.bfloat16,attn_implementation='sdpa',max_seq_len=4096,local_files_only=True)
                    base=model.model
                else:
                    from qwen_tts import Qwen3TTSModel
                    model=base=Qwen3TTSModel.from_pretrained(str(MODEL_DIR),device_map='cpu',dtype=torch.float32,attn_implementation='sdpa',local_files_only=True)
            checkpoint(cancel)
            key=(snapshot['reference_sha256'],reference_text)
            hit=key in cache
            if not hit:
                emit(phase='loading',detail='Preparing the sample voice…')
                prompt=base.create_voice_clone_prompt(ref_audio=str(reference),ref_text=reference_text,x_vector_only_mode=False)
                cache[key]=clone_conditions(prompt,'cpu',torch);del prompt
                while len(cache)>max(1,min(8,args.cache_entries)):cache.popitem(last=False)
            cache.move_to_end(key);checkpoint(cancel)
            if args.device=='cuda':model.warmup()
            checkpoint(cancel)
            metadata={'engine':'qwen3','backend':'faster-qwen3-tts' if args.device=='cuda' else 'qwen-tts-hf-cpu','engine_version':'0.5.4','model_version':REVISION,'language':snapshot['language'],
                      'device':args.device,'pid':os.getpid(),'reference_used':True,'reference_sha256':snapshot['reference_sha256'],
                      'voice_revision_id':snapshot['voice_revision_id'],'conditioning_cache_hit':hit,'conditioning_cache_entries':len(cache)}
            if command['op']=='prepare':
                if args.device=='cuda' and snapshot['language']=='en':metadata.update(prepared_decode_cache_tokens=english_decode.prepare(model).max_seq_len,codec_chunk_frames=codec_chunk_size('en'))
                checkpoint(cancel)
                emit(done=True,metadata=metadata,detail='Qwen voice prepared.');continue
            text=snapshot['spoken_text']
            if not isinstance(text,str) or not text.strip() or len(text)>4000:raise ValueError('Enter a nonempty, bounded speech request.')
            expression=snapshot.get('expression')
            options=generation_options(text,snapshot['language'],args.device,expression)
            applied=bool(instruction(expression,snapshot['language'],args.device))
            metadata.update(delivery_style=POLICY if applied else 'pt-BR-question-v1' if 'instruct' in options else 'default',
                            text_conditioning='full-text' if options['non_streaming_mode'] else 'stepwise')
            if expression:metadata['voice_expression']={'requested_tone':expression['tone'],'instruction_applied':applied,'template_version':TEMPLATE,'experimental':True}
            emit(phase='synthesizing',detail='Generating local Qwen speech…')
            job_id=UUID(snapshot['job_id']);folder=root/'assets/generated-audio';folder.mkdir(parents=True,exist_ok=True)
            prompt=clone_conditions(cache[key],base.device,torch)
            def publish(samples,rate,index,final):
                checkpoint(cancel)
                child=uuid5(job_id,'piece:'+str(index));path=folder/(str(child)+'.wav')
                sf.write(path,np.clip(samples,-1,1),rate,subtype='PCM_16',format='WAV')
                emit(piece={'job_id':str(job_id),'piece_id':str(child),'index':index,'final':final,'artifact':path.relative_to(root).as_posix(),'duration_seconds':len(samples)/rate,'sample_rate':rate,'metadata':metadata})
            if args.device=='cuda':torch.cuda.reset_peak_memory_stats()
            with torch.inference_mode():
                if args.device=='cuda':
                    # Reject an over-capacity prompt before any partial speech can be heard.
                    prepared=model._prepare_generation(text=text,language='Portuguese' if snapshot['language']=='pt-BR' else 'English',voice_clone_prompt=prompt,ref_text=reference_text,**options)
                    prefill=prepared[3].shape[1]
                    if prefill+1080>=model.max_seq_len:raise ValueError('Voice prompt is too long. Shorten the sample transcript or reply.')
                    talker_graph=english_decode.select(model,snapshot['language'],prefill)
                    checkpoint(cancel)
                    chunk_size=codec_chunk_size(snapshot['language'])
                    metadata.update(decode_cache_tokens=talker_graph.max_seq_len,english_optimized=talker_graph is not model.talker_graph,codec_chunk_frames=chunk_size)
                    from faster_qwen3_tts.streaming import fast_generate_streaming
                    if __package__:
                        from .continuous_audio import StableAudioPrefix
                    else:
                        from continuous_audio import StableAudioPrefix
                    m,talker,talker_config,tie,tam,tth,tpe,ref_codes=prepared
                    tokens=fast_generate_streaming(talker=talker,talker_input_embeds=tie,attention_mask=tam,trailing_text_hiddens=tth,tts_pad_embed=tpe,config=talker_config,predictor_graph=model.predictor_graph,talker_graph=talker_graph,max_new_tokens=1080,min_new_tokens=2,temperature=.9,top_k=50,top_p=1.,do_sample=True,repetition_penalty=1.05,chunk_size=chunk_size)
                    codes=[];steps=0;index=0;pieces=[];pending=None
                    stable=StableAudioPrefix();prefix=None;rate=24000
                    def decode_prefix():
                        generated=torch.cat(codes,dim=0)
                        complete=torch.cat([ref_codes.to(generated.device),generated],dim=0) if ref_codes is not None else generated
                        waves,sample_rate=m.speech_tokenizer.decode({'audio_codes':complete.unsqueeze(0)})
                        wave=waves[0]
                        wave=wave.flatten().cpu().numpy() if hasattr(wave,'cpu') else np.asarray(wave).flatten()
                        # The pinned 24kHz codec has exactly 1920 samples/frame.
                        # A fixed frame offset avoids per-prefix rounding drift.
                        if sample_rate!=24000:raise RuntimeError('Unexpected Qwen audio sample rate.')
                        if ref_codes is not None:wave=wave[int(ref_codes.shape[0])*1920:]
                        return wave,sample_rate
                    try:
                        for codec,timing in tokens:
                            checkpoint(cancel);codes.append(codec);steps=timing['total_steps_so_far']
                            if command.get('stream'):
                                prefix,rate=decode_prefix()
                                chunk=stable.take(prefix)
                                if len(chunk):
                                    publish(chunk,rate,index,False);index+=1
                                    pieces.append(chunk)
                        checkpoint(cancel)
                    finally:tokens.close()
                    if not codes or steps>=1080:raise RuntimeError('Qwen did not finish the reply. Try a shorter reply.')
                    if not command.get('stream'):
                        samples,rate=decode_prefix()
                    else:
                        prefix,rate=decode_prefix()
                        tail=stable.take(prefix,final=True)
                        if len(tail):
                            pending=tail;pieces.append(tail)
                        if pending is None:raise RuntimeError('Qwen returned no continuous audio.')
                        samples=np.concatenate(pieces)
                    del codes,tokens
                    del prepared
                else:
                    waves,rate=base.generate_voice_clone(text=text,language='Portuguese' if snapshot['language']=='pt-BR' else 'English',voice_clone_prompt=prompt,non_streaming_mode=True,max_new_tokens=1080)
                    samples=np.asarray(waves[0]).squeeze();pending=samples;index=0
            del prompt
            checkpoint(cancel)
            if samples.ndim!=1 or not len(samples) or not np.isfinite(samples).all():raise RuntimeError('Qwen returned invalid audio. Try the preview again.')
            duration=len(samples)/rate;rms=float(np.sqrt(np.mean(samples**2)))
            if not .1<duration<85 or rms<.00001:raise RuntimeError('Qwen returned silent or incomplete audio. Try a shorter sentence.')
            if command.get('stream'):publish(pending,rate,index,True)
            path=folder/(str(job_id)+'.wav');sf.write(path,np.clip(samples,-1,1),rate,subtype='PCM_16',format='WAV')
            checkpoint(cancel)
            emit(done=True,artifact=path.relative_to(root).as_posix(),metadata={**metadata,'streamed':bool(command.get('stream')),'decode_strategy':'continuous-prefix-v1' if command.get('stream') else 'full-utterance','duration_seconds':duration,'sample_rate':rate,'rms':rms,
                'peak_gpu_mib':round(torch.cuda.max_memory_allocated()/1024**2,1) if args.device=='cuda' else 0},detail='Qwen speech ready.')
        except SpeechCancelled:
            emit(done=True,cancelled=True,metadata=metadata,detail='Speech stopped. Qwen stays prepared.')
        except Exception as exc:
            if type(exc).__name__=='OutOfMemoryError':
                model=base=None;cache.clear();english_decode.reset()
                import gc
                gc.collect()
                if 'torch' in locals():torch.cuda.empty_cache()
                emit(error='Qwen needs more free GPU memory. Free some VRAM or choose Kokoro for this NPC, then retry.')
            else:emit(error=f'{type(exc).__name__}: {exc}')

if __name__=='__main__':main()
