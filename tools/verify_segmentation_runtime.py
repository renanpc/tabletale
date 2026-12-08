"""Synthetic CPU segmentation comparison; never a player-recognition evaluation."""
import asyncio
from dataclasses import replace
import hashlib
import json
from time import perf_counter
from uuid import uuid4

import numpy as np
import soundfile as sf

from rpg_platform.config import ROOT,Settings
from rpg_platform.speaker_engine import ProcessSpeakerEngine
from rpg_platform.turn_engines import LocalTranscriber
from verify_speaker_runtime import working_set


async def main():
    source=ROOT/'work/segmentation-candidate/synthetic';a,rate=sf.read(source/'voice-0.wav',dtype='float32');b,other_rate=sf.read(source/'voice-1.wav',dtype='float32')
    assert rate==other_rate==16000 and a.ndim==b.ndim==1
    root=ROOT/'work'/('segmentation-runtime-'+uuid4().hex);folder=root/'assets/input-audio';folder.mkdir(parents=True)
    sequential=np.concatenate([a,np.zeros(4000,dtype=np.float32),b]);offset=len(a)//2
    overlap=np.zeros(max(len(a),offset+len(b)),dtype=np.float32);overlap[:len(a)]+=a*.5;overlap[offset:offset+len(b)]+=b*.5
    cases={'single':a,'sequential':sequential,'overlap':overlap,'long':np.tile(sequential,3)[:16000*15]};paths={}
    for name,samples in cases.items():paths[name]=folder/(name+'.wav');sf.write(paths[name],samples,16000,subtype='PCM_16')
    report={'scope':'synthetic local Windows Hazel/Zira speech; runtime/boundary smoke only','source_is_player_corpus':False,'recognition_accuracy_measured':False,'conditions':'CPU model variants sequential; LM Studio loaded; no live ASR/TTS contention in segmentation timings','source_sha256':{name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in ('voice-0.wav','voice-1.wav')},'variants':{}}
    settings=replace(Settings.load(),data_dir=root)
    for variant in ('int8','fp32'):
        engine=ProcessSpeakerEngine(settings,segmentation_variant=variant)
        try:
            await engine.prepare();baseline=await engine.embed(paths['single']);assert baseline['eligible'];rows=[];outputs={}
            for name,path in paths.items():
                for repetition in range(3):
                    start=perf_counter();result=await engine.diarize(path);elapsed=perf_counter()-start
                    assert result['sample_count']==len(cases[name]) and result['metadata']['provider']=='cpu'
                    spans=result['segments'];assert spans[0]['start_sample']==0 and spans[-1]['end_sample']==result['sample_count']
                    assert all(x['end_sample']==y['start_sample'] for x,y in zip(spans,spans[1:]))
                    rows.append({'case':name,'duration':len(cases[name])/16000,'repetition':repetition,'wall_seconds':elapsed,'compute_seconds':result['elapsed_seconds']})
                    outputs[name]={'segments':spans,'overlap_spans':result['overlap_spans'],'uncertain_spans':result['uncertain_spans']}
            metadata=engine.metadata;memory=working_set(metadata['pid']);embedding=await engine.embed(paths['single']);assert embedding['eligible'] and len(embedding['embedding'])==256
            embedding_cosine=float(np.dot(baseline['embedding'],embedding['embedding']));assert embedding_cosine>=.999999,'Adding segmentation changed the embedding path.'
            measured=[r['wall_seconds'] for r in rows if not(r['case']=='single' and r['repetition']==0)]
            report['variants'][variant]={'measurements':rows,'outputs':outputs,'warm_p95_seconds':float(np.percentile(measured,95)),'memory':memory,'embedding_after_segmentation_passed':True,'metadata':metadata}
            report['variants'][variant]['embedding_before_after_cosine']=embedding_cosine
            observed={name:sorted({s['speaker'] for s in value['segments'] if s['state']=='clean'}) for name,value in outputs.items()}
            report['variants'][variant]['quality_observations']={'observed_clean_labels':observed,'sequential_sources_configured':2,'sequential_two_sources_separated':len(observed['sequential'])==2,'overlap_fixture_flagged':bool(outputs['overlap']['overlap_spans']),'one_second_target_met_in_this_smoke':report['variants'][variant]['warm_p95_seconds']<=1.,'real_room_quality_measured':False}
            (root/'report.json').write_text(json.dumps(report,indent=2));print(json.dumps({variant:{'p95':report['variants'][variant]['warm_p95_seconds'],'memory':memory,'cases':{name:{'segments':len(value['segments']),'overlap_spans':len(value['overlap_spans'])} for name,value in outputs.items()}}}),flush=True)
        finally:await engine.stop()
    transcriber=LocalTranscriber(settings)
    try:
        start=perf_counter();result=await transcriber.transcribe_detailed(paths['sequential'],'en');elapsed=perf_counter()-start
        assert all(word in result['text'].lower() for word in ('pay','wagon','going','leave')),result['text']
        assert result['words'] and result['sample_count']==len(sequential)
        report['actual_whisper']={'text':result['text'],'words':result['words'],'alignment_complete':result['alignment_complete'],'wall_seconds_including_cold_load':elapsed,'metadata':result['metadata']}
        from rpg_platform.utterance_alignment import align_utterances
        report['word_assignment']=align_utterances(result,{'sample_rate':16000,'sample_count':len(sequential),'segments':report['variants']['int8']['outputs']['sequential']['segments']})
        print(json.dumps({'actual_whisper':{'text':result['text'],'words':len(result['words']),'alignment_complete':result['alignment_complete'],'cold_seconds':elapsed}}),flush=True)
    finally:await transcriber.stop()
    report['passed']=True;(root/'report.json').write_text(json.dumps(report,indent=2));print(root,flush=True)


if __name__=='__main__':asyncio.run(main())
