"""Compare a retained baseline and English fast path using the real local GPU."""
import argparse,asyncio,json,shutil,sqlite3,tempfile
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from uuid import uuid4
import httpx,numpy as np,soundfile as sf
from rpg_platform.config import ROOT,Settings
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.voice_models import SpeechSnapshot
from tools.verify_buffered_qwen import ENGLISH,PORTUGUESE


async def main(baseline,cancel_only=False):
    actual=Settings.load();folder=Path(tempfile.mkdtemp(prefix='english-qwen-verified-',dir=ROOT/'work'))
    (ROOT/('work/english-qwen-cancel-current.txt' if cancel_only else 'work/english-qwen-verified-current.txt')).write_text(str(folder),encoding='utf-8')
    baseline=baseline.resolve()
    if not baseline.is_relative_to(ROOT) or not baseline.is_file():raise ValueError('Use a retained baseline worker inside this workspace.')
    with sqlite3.connect('file:'+(actual.data_dir/'platform.sqlite3').as_posix()+'?mode=ro',uri=True) as db:
        row=db.execute("SELECT snapshot_json FROM speech_jobs WHERE state='completed' AND json_extract(metadata_json,'$.engine')='qwen3' AND json_extract(metadata_json,'$.stream_parent_id') IS NULL ORDER BY created_at DESC LIMIT 1").fetchone()
    original=SpeechSnapshot.model_validate_json(row[0]);reference=folder/'assets/voice-references'/(original.reference_sha256+'.wav');reference.parent.mkdir(parents=True);shutil.copy2(original.reference_path,reference)
    snapshot=original.model_copy(update={'context':None,'reference_path':str(reference)})
    report={'folder':str(folder),'samples':[],'production_choices_changed':False};waveforms={};engine=None
    async def progress(phase):pass
    async with httpx.AsyncClient(base_url='http://127.0.0.1:'+str(actual.port),trust_env=False,timeout=60) as client:
        async def idle():
            w=(await client.get('/api/coordinator/state',params={'client_id':str(uuid4())})).json()['worker'];s=(await client.get('/api/speech/status')).json()
            assert not any(w.get(k) for k in ('running_turn','queued','recording_running','recordings_queued')) and not s['running_job'] and not s['queued'],'Live platform became occupied.'
        await idle();released=False
        try:
            response=await client.post('/api/speech/release');response.raise_for_status();released=True
            profiles=[('optimized',ROOT/'backend/rpg_platform/qwen_runtime.py')] if cancel_only else [('baseline',baseline),('optimized',ROOT/'backend/rpg_platform/qwen_runtime.py')]
            for profile,path in profiles:
                code=path.read_text(encoding='utf-8').replace('import sys','import sys\nsys.path.insert(0,'+repr(str(ROOT/'backend/rpg_platform'))+')')
                code=code.replace("options=generation_options(text,snapshot['language'],args.device)","torch.manual_seed(20261206)\n            options=generation_options(text,snapshot['language'],args.device)")
                code=code.replace('                    del codes,tokens',"                    metadata['test_codec_hash']=hashlib.sha256(torch.cat(codes,dim=0).cpu().numpy().tobytes()).hexdigest()\n                    del codes,tokens")
                runtime=folder/(profile+'.py');runtime.write_text(code,encoding='utf-8')
                class Engine(ProcessSpeechEngine):
                    def runtime_for(self,command):
                        kind,python,path,args=super().runtime_for(command);return kind,python,runtime,args
                engine=Engine(replace(actual,data_dir=folder));await engine.prepare_voice(snapshot.model_copy(update={'language':'en'}))
                warm=snapshot.model_copy(update={'job_id':uuid4(),'language':'en','text':'There is work ahead.','spoken_text':'There is work ahead.'});await engine.synthesize(warm,progress)
                cases=[] if cancel_only else [('pt-BR',PORTUGUESE,False),('en',ENGLISH,False),('en',ENGLISH,False),('en',ENGLISH,True),('pt-BR',PORTUGUESE,False),('pt-BR','A carroça está pronta para partir. São dez moedas de ouro para cada um.',False),('en',ENGLISH,False)]
                for index,(language,text,streaming) in enumerate(cases):
                    await idle();snap=snapshot.model_copy(update={'job_id':uuid4(),'language':language,'text':text,'spoken_text':text});started=perf_counter();pieces=[]
                    async def piece(item):pieces.append({**item,'ready_seconds':perf_counter()-started})
                    result=await engine._execute({'op':'synthesize','stream':streaming,'snapshot':snap.model_dump(mode='json')},progress,on_piece=piece if streaming else None)
                    elapsed=perf_counter()-started;wave,rate=sf.read(folder/result['artifact'],dtype='int16');assert np.isfinite(wave).all() and len(wave)>0
                    if profile=='baseline':waveforms[index]=(wave,result['metadata']['test_codec_hash'])
                    expected,codec_hash=waveforms[index]
                    assert result['metadata']['test_codec_hash']==codec_hash,'Codec tokens changed.'
                    assert len(expected)==len(wave),'Audio samples were lost or duplicated.'
                    identical=np.array_equal(expected,wave)
                    correlation=float(np.corrcoef(expected,wave)[0,1])
                    if streaming and language=='en':assert correlation>.999
                    else:assert identical,(profile,index,'PCM changed')
                    if streaming:
                        assert pieces[-1]['final'] and not any(p['final'] for p in pieces[:-1])
                        pcm=np.concatenate([sf.read(folder/p['artifact'],dtype='int16')[0] for p in pieces]);np.testing.assert_array_equal(pcm,wave)
                    if profile=='optimized':
                        assert result['metadata']['decode_cache_tokens']==(2048 if language=='en' else 4096)
                        assert result['metadata']['english_optimized']==(language=='en')
                    entry={'profile':profile,'index':index,'language':language,'streaming':streaming,'seconds':elapsed,'duration':len(wave)/rate,'pcm_identical':identical,'codec_identical':True,'waveform_correlation':correlation,'metadata':result['metadata'],'first_piece_seconds':pieces[0]['ready_seconds'] if pieces else None}
                    report['samples'].append(entry);(folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
                    print(json.dumps({k:entry[k] for k in ('profile','index','language','streaming','seconds','duration','pcm_identical')}),flush=True)
                if profile=='optimized':
                    # Check cooperative cancellation with the larger English
                    # batch and prove the same worker can answer afterward.
                    snap=snapshot.model_copy(update={'job_id':uuid4(),'language':'en','text':ENGLISH+' '+ENGLISH,'spoken_text':ENGLISH+' '+ENGLISH});cancelled_pieces=[];cancelled_at=None
                    async def interrupt(item):
                        nonlocal cancelled_at
                        cancelled_pieces.append(item)
                        if cancelled_at is None:
                            cancelled_at=perf_counter();await engine.cancel_job(str(snap.job_id))
                    stopped=await engine._execute({'op':'synthesize','stream':True,'snapshot':snap.model_dump(mode='json')},progress,on_piece=interrupt)
                    latency=perf_counter()-cancelled_at
                    assert stopped.get('cancelled') and latency<2 and not any(p['final'] for p in cancelled_pieces)
                    following=snapshot.model_copy(update={'job_id':uuid4(),'language':'en','text':'There is work ahead.','spoken_text':'There is work ahead.'})
                    resumed=await engine.synthesize(following,progress);assert resumed['metadata']['english_optimized']
                    report.update(cancellation_seconds=latency,cancellation_did_not_publish_final=True,following_english_request_completed=True)
                await engine.stop();engine=None
            report['passed']=True
        finally:
            if engine:await engine.stop()
            if released:
                response=await client.post('/api/speech/prepare',params={'character_id':str(original.character_id)});response.raise_for_status()
                for _ in range(120):
                    state=(await client.get('/api/speech/status')).json()
                    if state['state'] in {'ready','failed'}:break
                    await asyncio.sleep(.5)
                assert state['state']=='ready','Live speech did not recover.';report['live_speech_restored']=True
            (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('ENGLISH_QWEN_VERIFIED',folder,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--baseline-runtime',type=Path,required=True);parser.add_argument('--cancel-only',action='store_true');args=parser.parse_args();asyncio.run(main(args.baseline_runtime,args.cancel_only))
