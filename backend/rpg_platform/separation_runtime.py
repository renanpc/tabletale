"""Offline two-voice SepFormer worker, isolated from ASR/LLM/TTS runtimes."""
import argparse,hashlib,json,os,sys,time
from pathlib import Path
from uuid import UUID,uuid5

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--model',type=Path,required=True);args=parser.parse_args()
    root=args.root.resolve();folder=args.model.resolve();out=sys.stdout;sys.stdout=sys.stderr
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    import numpy as np,soundfile as sf,torch,torchaudio
    from scipy.signal import resample_poly
    # SpeechBrain 1.0.3 queries this removed discovery API on import. File IO
    # here uses soundfile directly; no torchaudio backend or decoder is invoked.
    if not hasattr(torchaudio,'list_audio_backends'):torchaudio.list_audio_backends=lambda:['soundfile']
    from hyperpyyaml import load_hyperpyyaml
    torch.set_num_threads(2);modules=None
    def emit(**value):print('RPG_SPEECH:'+json.dumps(value),file=out,flush=True)
    for line in sys.stdin:
        try:
            command=json.loads(line);started=time.perf_counter()
            if command.get('op')!='separate':raise ValueError('Unsupported separation operation.')
            source=Path(command['path']).resolve()
            if not source.is_relative_to(root/'assets/input-audio') or not source.is_file():raise ValueError('Separation source is outside recording storage.')
            audio,rate=sf.read(source,dtype='float32');a,b=command['start_sample'],command['end_sample']
            if rate!=16000 or audio.ndim!=1 or type(a)is not int or type(b)is not int or not 0<=a<b<=len(audio) or not .3<=(b-a)/16000<=12:raise ValueError('Use a bounded 16 kHz overlap region.')
            if modules is None:
                emit(phase='loading',detail='Loading local overlap recovery…')
                manifest=json.loads((folder/'verified.json').read_text('utf-8'))
                if manifest['revision'] not in {'b8e127bf2b3585c95eebbe7b786e9d3f16675156','21a5b500c6f52fddc387c5d9e5fb13ffd6f039c5'}:raise ValueError('Unexpected separation model revision.')
                for name,sha in manifest['hashes'].items():
                    if Path(name).name!=name or hashlib.sha256((folder/name).read_bytes()).hexdigest()!=sha:raise ValueError('Separation model integrity check failed.')
                with (folder/'hyperparams.yaml').open('r',encoding='utf-8') as stream:config=load_hyperpyyaml(stream)
                model_rate=int(config['sample_rate'])
                if model_rate not in (8000,16000):raise ValueError('Unexpected separation sample rate.')
                modules=torch.nn.ModuleDict(config['modules']).eval()
                for name in ('encoder','decoder','masknet'):modules[name].load_state_dict(torch.load(folder/(name+'.ckpt'),map_location='cpu',weights_only=True))
            clipped=audio[a:b];mix=torch.from_numpy(np.ascontiguousarray(resample_poly(clipped,1,2) if model_rate==8000 else clipped)).unsqueeze(0)
            with torch.inference_mode():
                encoded=modules.encoder(mix);masks=modules.masknet(encoded)
                separated=torch.stack([modules.decoder(encoded*masks[i])[0] for i in range(2)],dim=1).cpu().numpy()
            tracks=resample_poly(separated,2,1,axis=0) if model_rate==8000 else separated;tracks=np.pad(tracks,((0,max(0,len(clipped)-len(tracks))),(0,0)))[:len(clipped)]
            if not np.isfinite(tracks).all():raise ValueError('Invalid separation output.')
            rms=np.sqrt(np.mean(tracks**2,axis=0));mix_rms=float(np.sqrt(np.mean(clipped**2)))
            if min(rms)<max(.0001,mix_rms*.02) or abs(float(np.corrcoef(tracks.T)[0,1]))>.98:raise ValueError('Two distinct usable voices could not be separated. Review or repeat the overlap.')
            gain=max(1.,float(np.max(np.abs(tracks))))
            rid=UUID(command['group_id']);outputs=[]
            try:owner=str(UUID(source.name.split('.')[0]))
            except ValueError:owner=str(rid)
            for i in range(2):
                tid=uuid5(rid,'separated:'+str(i));relative=f'assets/input-audio/{owner}.{tid}.separated.wav';path=root/relative;sf.write(path,tracks[:,i]/gain,16000,subtype='PCM_16')
                outputs.append({'id':str(tid),'normalized_path':relative,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'start_sample':a,'end_sample':b,'channel':i})
            emit(done=True,tracks=outputs,metadata={'engine':manifest['repo'],'model_version':manifest['revision'],'device':'cpu','sample_rate':16000,'model_sample_rate':model_rate,'seconds':round(time.perf_counter()-started,3),'requires_review':True})
        except Exception as exc:emit(error=f'{type(exc).__name__}: {exc}')

if __name__=='__main__':main()
