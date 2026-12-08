"""Explicit upstream fallback, using the retained original Qwen environment."""
import argparse,importlib.metadata,json,os,sys
from collections import OrderedDict
from pathlib import Path
from uuid import UUID
if __package__:
    from .qwen_runtime import validate_snapshot,verify_weights
    from .qwen_files import MODEL_DIR,REVISION
    from .speech_runtime import emit,clone_conditions
else:
    from qwen_runtime import validate_snapshot,verify_weights
    from qwen_files import MODEL_DIR,REVISION
    from speech_runtime import emit,clone_conditions

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--device',choices=['cpu','cuda'],default='cuda');parser.add_argument('--cache-entries',type=int,default=4)
    args=parser.parse_args();root=args.root.resolve();model=None;cache=OrderedDict();sys.stdout=sys.stderr
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    for line in sys.stdin:
        try:
            command=json.loads(line)
            if command.get('op') not in {'prepare','synthesize'}:raise ValueError('Unknown speech command.')
            snapshot=command['snapshot'];reference,text=validate_snapshot(snapshot,root)
            if model is None:
                emit(phase='loading',detail='Loading upstream Qwen fallback…')
                if importlib.metadata.version('qwen-tts')!='0.1.1':raise RuntimeError('The retained upstream Qwen environment is unavailable.')
                verify_weights()
                import torch
                from qwen_tts import Qwen3TTSModel
                torch.set_num_threads(2)
                model=Qwen3TTSModel.from_pretrained(str(MODEL_DIR),device_map='cuda:0' if args.device=='cuda' else 'cpu',dtype=torch.bfloat16 if args.device=='cuda' else torch.float32,attn_implementation='sdpa',local_files_only=True)
            key=(snapshot['reference_sha256'],text);hit=key in cache
            if not hit:
                prompt=model.create_voice_clone_prompt(ref_audio=str(reference),ref_text=text,x_vector_only_mode=False);cache[key]=clone_conditions(prompt,'cpu',torch);del prompt
                while len(cache)>max(1,min(8,args.cache_entries)):cache.popitem(last=False)
            cache.move_to_end(key)
            metadata={'engine':'qwen3','backend':'upstream','engine_version':'0.1.1','model_version':REVISION,'language':snapshot['language'],'device':args.device,'pid':os.getpid(),'reference_used':True,'reference_sha256':snapshot['reference_sha256'],'voice_revision_id':snapshot['voice_revision_id'],'conditioning_cache_hit':hit}
            if command['op']=='prepare':emit(done=True,metadata=metadata);continue
            spoken=snapshot['spoken_text']
            if not spoken.strip() or len(spoken)>4000:raise ValueError('Enter bounded speech text.')
            emit(phase='synthesizing',detail='Generating with upstream Qwen fallback…')
            with torch.inference_mode():waves,rate=model.generate_voice_clone(text=spoken,language='Portuguese' if snapshot['language']=='pt-BR' else 'English',voice_clone_prompt=clone_conditions(cache[key],model.device,torch),non_streaming_mode=True,max_new_tokens=1080)
            import numpy as np,soundfile as sf
            samples=np.asarray(waves[0]).squeeze();duration=len(samples)/rate;rms=float(np.sqrt(np.mean(samples**2)))
            if samples.ndim!=1 or not np.isfinite(samples).all() or not .1<duration<85 or rms<.00001:raise RuntimeError('Upstream Qwen returned invalid or incomplete audio.')
            path=root/'assets/generated-audio'/(str(UUID(snapshot['job_id']))+'.wav');path.parent.mkdir(parents=True,exist_ok=True);sf.write(path,np.clip(samples,-1,1),rate,subtype='PCM_16')
            emit(done=True,artifact=path.relative_to(root).as_posix(),metadata={**metadata,'duration_seconds':duration,'sample_rate':rate,'rms':rms})
        except Exception as exc:emit(error=f'{type(exc).__name__}: {exc}')

if __name__=='__main__':main()
