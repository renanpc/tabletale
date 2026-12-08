"""Finite real-GPU expression comparison in a disposable local workspace."""
import argparse,asyncio,json,re,shutil,sqlite3,tempfile
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from uuid import uuid4
import httpx,numpy as np,soundfile as sf
from rpg_platform.config import Settings,ROOT
from rpg_platform.speech import ProcessSpeechEngine
from rpg_platform.voice_models import SpeechSnapshot,SpeechExpression
from rpg_platform.voice_expression import TONES

TEXTS={'en':['The wagon is ready. We can leave when you are ready.','Will you help me get these supplies to Phandalin?'],
       'pt-BR':['A carroça está pronta. Podemos sair quando vocês estiverem prontos.','Vocês podem me ajudar a levar estas provisões até Phandalin?']}

async def main(baseline,cancel_only=False,tones=None):
 actual=Settings.load();folder=Path(tempfile.mkdtemp(prefix='voice-expression-native-',dir=ROOT/'work'))
 (ROOT/'work/voice-expression-native-current.txt').write_text(str(folder),encoding='utf-8')
 with sqlite3.connect('file:'+(actual.data_dir/'platform.sqlite3').as_posix()+'?mode=ro',uri=True) as db:
  row=db.execute("SELECT snapshot_json FROM speech_jobs WHERE state='completed' AND json_extract(metadata_json,'$.engine')='qwen3' AND json_extract(metadata_json,'$.stream_parent_id') IS NULL ORDER BY created_at DESC LIMIT 1").fetchone()
 original=SpeechSnapshot.model_validate_json(row[0]);reference=folder/'assets/voice-references'/(original.reference_sha256+'.wav');reference.parent.mkdir(parents=True);shutil.copy2(original.reference_path,reference)
 snapshot=original.model_copy(update={'context':None,'reference_path':str(reference),'expression':None})
 report={'folder':str(folder),'samples':[],'scope':'Private native GPU samples; same installed model/reference; no live dialogue/settings/enrollment changes. Emotion perception and identity need listener assessment.'};baselines={};engine=None;released=False
 async def progress(phase):pass
 async with httpx.AsyncClient(base_url='http://127.0.0.1:'+str(actual.port),trust_env=False,timeout=120) as client:
  async def idle():
   w=(await client.get('/api/coordinator/state',params={'client_id':str(uuid4())})).json()['worker'];s=(await client.get('/api/speech/status')).json()
   assert not any(w.get(k) for k in ('running_turn','queued','recording_running','recordings_queued')) and not s['running_job'] and not s['queued'],'Live platform became occupied; native comparison stopped.'
  await idle()
  try:
   (await client.post('/api/speech/release')).raise_for_status();released=True
   profiles=[('expression',ROOT/'backend/rpg_platform/qwen_runtime.py')] if cancel_only else [('baseline',baseline),('expression',ROOT/'backend/rpg_platform/qwen_runtime.py')]
   for profile,path in profiles:
    code=path.read_text(encoding='utf-8').replace('import sys','import sys\nsys.path.insert(0,'+repr(str(ROOT/'backend/rpg_platform'))+')')
    code=re.sub(r'(?m)^( +)options=generation_options',r'\1torch.manual_seed(int(command.get("test_seed",20261206)))\n\1options=generation_options',code)
    runtime=folder/(profile+'.py');runtime.write_text(code,encoding='utf-8')
    class Engine(ProcessSpeechEngine):
     def runtime_for(self,command):
      kind,python,path,args=super().runtime_for(command);return kind,python,runtime,args
    engine=Engine(replace(actual,data_dir=folder));await engine.prepare_voice(snapshot.model_copy(update={'language':'en'}))
    warm=snapshot.model_copy(update={'job_id':uuid4(),'language':'en','text':'There is work ahead.','spoken_text':'There is work ahead.'});await engine.synthesize(warm,progress)
    for language,texts in ({} if cancel_only else TEXTS).items():
     for text_index,text in enumerate(texts):
      for seed in (20261206,20261207):
       for tone in ([None] if profile=='baseline' else tones or TONES):
        await idle();delivery=SpeechExpression(tone=tone,source='preview') if tone else None
        snap=snapshot.model_copy(update={'job_id':uuid4(),'language':language,'text':text,'spoken_text':text,'expression':delivery});start=perf_counter();pieces=[]
        async def piece(item):pieces.append({**item,'ready_seconds':perf_counter()-start})
        result=await engine._execute({'op':'synthesize','stream':True,'test_seed':seed,'snapshot':snap.model_dump(mode='json')},progress,on_piece=piece)
        elapsed=perf_counter()-start;wave,rate=sf.read(folder/result['artifact'],dtype='int16');assert len(wave)>0 and rate==24000
        assert pieces and pieces[-1]['final'] and not any(p['final'] for p in pieces[:-1])
        joined=np.concatenate([sf.read(folder/p['artifact'],dtype='int16')[0] for p in pieces]);np.testing.assert_array_equal(joined,wave)
        key=(language,text_index,seed)
        if profile=='baseline':baselines[key]=wave
        elif tone=='neutral':np.testing.assert_array_equal(baselines[key],wave)
        if profile=='expression':assert result['metadata']['voice_expression']['instruction_applied']==(tone!='neutral')
        sample={'profile':profile,'language':language,'text_index':text_index,'text':text,'seed':seed,'tone':tone,'seconds':elapsed,'duration':len(wave)/rate,'first_piece_seconds':pieces[0]['ready_seconds'],'artifact':result['artifact'],'metadata':result['metadata'],'pieces_equal_full_clip':True}
        report['samples'].append(sample);(folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps({k:sample[k] for k in ('profile','language','text_index','seed','tone','seconds','duration')}),flush=True)
    if profile=='expression':
     await idle();pieces=[];cancelled_at=None
     snap=snapshot.model_copy(update={'job_id':uuid4(),'language':'en','text':'There is work ahead. '*12,'spoken_text':'There is work ahead. '*12,'expression':SpeechExpression(tone='impatient')})
     async def interrupt(item):
      nonlocal cancelled_at
      pieces.append(item)
      if cancelled_at is None:cancelled_at=perf_counter();await engine.cancel_job(str(snap.job_id))
     stopped=await engine._execute({'op':'synthesize','stream':True,'snapshot':snap.model_dump(mode='json')},progress,on_piece=interrupt)
     latency=perf_counter()-cancelled_at
     assert stopped.get('cancelled') and latency<2 and not any(p['final'] for p in pieces)
     following=snapshot.model_copy(update={'job_id':uuid4(),'language':'en','text':'There is work ahead.','spoken_text':'There is work ahead.'})
     result=await engine.synthesize(following,progress);assert result['metadata']['english_optimized']
     report.update(cancellation_seconds=latency,cancellation_did_not_publish_final=True,following_neutral_completed=True)
    await engine.stop();engine=None
   report['passed']=True
  finally:
   if engine:await engine.stop()
   if released:
    (await client.post('/api/speech/prepare',params={'character_id':str(original.character_id)})).raise_for_status()
    for _ in range(120):
     state=(await client.get('/api/speech/status')).json()
     if state['state'] in {'ready','failed'}:break
     await asyncio.sleep(.5)
    report['production_voice_reprepared']=state['state']=='ready'
   (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
 print('VOICE_EXPRESSION_NATIVE_COMPLETE',folder,flush=True)

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--baseline-runtime',type=Path,required=True);parser.add_argument('--cancel-only',action='store_true');parser.add_argument('--tones',nargs='+',choices=TONES);args=parser.parse_args();asyncio.run(main(args.baseline_runtime.resolve(),args.cancel_only,args.tones))
