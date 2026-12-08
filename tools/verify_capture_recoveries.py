"""Finite actual-local-engine smoke; synthetic sources, explicit GM attribution."""
import asyncio
import io
import json
import re
from dataclasses import replace
from time import perf_counter
from uuid import uuid4

import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT, Settings
from verify_input_corrections import checked, AuditedLanguage


def uid():return str(uuid4())


def main():
    settings=replace(Settings.load(),data_dir=ROOT/'work'/('capture-recovery-runtime-'+uuid4().hex));language=AuditedLanguage(settings)
    en=ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav'
    # This cached synthetic local TTS source was previously timestamp-verified.
    import hashlib
    pt=next(p for p in (ROOT/'work/portuguese-check-0d91a286e94b4a71a6ba484f80867abd/assets').rglob('*.wav') if hashlib.sha256(p.read_bytes()).hexdigest()=='ed7ac9bec6af05fe7781e3469d9bb104c16d0b64e0c5652ed2c5614c6657431a')
    report={'passed':False,'scope':'Deliberately injected first ASR failure with retained usable synthetic original, followed by actual local CUDA Whisper, CPU segmentation and Qwen on separately uploaded replacement; synthetic Windows Hazel/Zira English and previously verified cached local Chatterbox Portuguese audio. Manual source attribution; no real-player accuracy, physical echo, new TTS generation or latency percentile claim.','languages':{}}
    try:
        with TestClient(create_app(settings,language_engine=language)) as client:
            app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated whole-capture recovery verification'}));cid=campaign['id']
            table=checked(client.post(f'/api/campaigns/{cid}/table-sessions',json={'title':'Fixture'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            selections=[]
            for suffix in ('A','B'):
                player=checked(client.post(f'/api/campaigns/{cid}/players',json={'label':'FORBIDDEN_HUMAN_'+suffix}));pc=checked(client.post(f'/api/campaigns/{cid}/player-characters',json={'name':'FORBIDDEN_PC_'+suffix}));cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}));selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
            for code,fixture in [('en',en),('pt-BR',pt)]:
                npc=checked(client.post(f'/api/campaigns/{cid}/characters',json={'name':'Gundren '+code,'template_id':'gundren'}));values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':code,'max_words':90,'max_sentences':5,'temperature':.4});npc=checked(client.put(f"/api/characters/{npc['id']}",json=values));conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':code+' whole-capture recovery'}));active=checked(client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}));checked(client.put(f"/api/conversations/{conv['id']}/reply-settings",json={'expected_version':0,'mode':'paused','close_ms':600}))
                chain=uid();previous=None;sequence=0
                def capture(raw,repair=None,failed=False):
                    nonlocal previous,sequence
                    sequence+=1;rate=sf.info(io.BytesIO(raw)).samplerate;count=sf.info(io.BytesIO(raw)).frames
                    metadata={'table_session_id':table['id'],'sequence':sequence,'source':'upload','multi_speaker':True,'chain_id':chain,'previous_sequence':previous,'frame_clock':{'stream_id':uid(),'sample_rate':rate,'start_frame':0,'end_frame':count}};previous=sequence
                    if repair:metadata['repair']={'recording_id':repair['id'],'reason':'FORBIDDEN_REPAIR_INTENT','confirm':True}
                    result=checked(client.post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=raw))
                    async def wait():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
                    client.portal.call(wait);result=app.state.conversations.recording(result['id']);assert result['state']==('failed' if failed else 'review'),result['error'];return result
                def contribution(recording,ids,selection):
                    analysis=recording['analysis'];words=analysis['transcript']['words']
                    return {'id':uid(),'text':''.join(words[i]['text'] for i in ids).strip(),'attribution':selection,'source':{'recording_id':recording['id'],'analysis_id':analysis['id'],'word_ids':ids,'review_confirmed':True}}
                raw=fixture.read_bytes();real_asr=app.state.coordinator.transcriber.transcribe_detailed
                async def fail_once(path,language='en'):raise RuntimeError('Injected transient ASR failure for whole-source recovery verification.')
                app.state.coordinator.transcriber.transcribe_detailed=fail_once
                try:held_original=capture(raw,failed=True)
                finally:app.state.coordinator.transcriber.transcribe_detailed=real_asr
                assert not held_original.get('analysis')
                started=perf_counter();original=capture(raw,repair=held_original);analysis_seconds=perf_counter()-started;words=original['analysis']['transcript']['words']

                if code=='en':
                    boundary=next(i for i,w in enumerate(words) if re.search(r'\bwhere\b',w['text'],re.I));original_members=[contribution(original,list(range(boundary)),selections[0]),contribution(original,list(range(boundary,len(words))),selections[1])]
                else:
                    original_members=[contribution(original,list(range(len(words))),selections[0])]
                    # Explicit test-GM transcript correction. The actual ASR's
                    # fantasy-place-name error remains in the immutable source.
                    original_members[0]['text']=re.sub(r'Vandalim|Vandalin','Phandalin',original_members[0]['text'],flags=re.I)
                before=len(language.calls);preview=checked(client.get(f"/api/activations/{active['id']}/recordings/{original['id']}/repair-source",params={'client_id':active['client_id']}))
                body={'client_id':active['client_id'],'command_id':uid(),'original_recording_id':held_original['id'],'expected_etag':preview['expected_etag'],'members':original_members,'reason':'FORBIDDEN_WHOLE_REASON','confirm':True}
                started=perf_counter();result=checked(client.post(f"/api/activations/{active['id']}/capture-replacements",json=body));replacement_seconds=perf_counter()-started
                assert result['created'] and not result['held'] and result['turn']['input_group'] and len(language.calls)==before
                retry=checked(client.post(f"/api/activations/{active['id']}/capture-replacements",json=body));assert not retry['created'] and retry['turn']['id']==result['turn']['id']
                sources=checked(client.get(f"/api/activations/{active['id']}/turns/{result['turn']['id']}/source-analyses",params={'client_id':active['client_id']}));assert sources[-1]['whole_source_superseded'] and sources[-1]['recording_id']==held_original['id']
                replay=client.get(f"/api/activations/{active['id']}/recordings/{held_original['id']}/source-audio",params={'client_id':active['client_id']});assert replay.content==raw
                started=perf_counter();reply=checked(client.post(f"/api/activations/{active['id']}/answer-pending",json={'client_id':active['client_id'],'command_id':uid()}));client.portal.call(app.state.coordinator.queue.join);reply=app.state.conversations.turn(reply['id']);elapsed=perf_counter()-started;assert reply['state']=='completed',reply['error'];text=reply['assistant_text'];assert re.search(r'\b(?:10|ten|dez)\b',text,re.I),text
                if code=='en':assert 'Phandalin' in text and re.search(r'\b(?:leave|depart|ready|ahead|morning)\b',text,re.I),text
                else:
                    # The Portuguese source asks only about payment. Repeating
                    # its destination is optional; leaking the ASR error is not.
                    assert 'Phandalin' in original_members[0]['text'] and not re.search(r'Vandalim|Vandalin',text,re.I),text

                assert len(language.calls)==before+1
                report['languages'][code]={'original_words':len(words),'all_word_ids':list(range(len(words))),'original_asr_text':original['original_text'],'reviewed_text':[m['text'] for m in original_members],'manual_proper_name_correction':code=='pt-BR','analysis_seconds':analysis_seconds,'whole_replacement_seconds':replacement_seconds,'original_raw_bytes_unchanged':True,'original_no_fabricated_words':True,'exact_replacement_retry_did_not_duplicate':True,'no_model_call_before_review_and_explicit_close':True,'private_canaries_absent':True,'reply_seconds':elapsed,'reply':text}
                print(json.dumps({code:report['languages'][code]},ensure_ascii=True),flush=True)
        report['passed']=True
    finally:
        settings.data_dir.mkdir(parents=True,exist_ok=True);(settings.data_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(settings.data_dir,flush=True)


if __name__=='__main__':main()
