"""Actual local ASR, CPU segmentation/crops and LM with manual source review."""
import asyncio
from dataclasses import replace
import json
import re
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from verify_input_corrections import checked,AuditedLanguage


def uid():return str(uuid4())


def main():
    settings=replace(Settings.load(),data_dir=ROOT/'work'/('recording-group-runtime-'+uuid4().hex));language=AuditedLanguage(settings)
    fixture=ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav'
    report={'scope':'synthetic local Windows Hazel/Zira speech; actual local ASR + CPU segmentation + independent crop embeddings + manually reviewed word grouping + actual local Qwen; no real-player accuracy claim','real_player_corpus':False,'recognition_accuracy_measured':False,'passed':False}
    try:
        with TestClient(create_app(settings,language_engine=language)) as client:
            app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated audio group check'}));cid=campaign['id']
            npc=checked(client.post(f'/api/campaigns/{cid}/characters',json={'name':'Gundren','template_id':'gundren'}));conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':'Synthetic source review'}))
            table=checked(client.post(f'/api/campaigns/{cid}/table-sessions',json={'title':'Synthetic fixture'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            selections=[]
            for suffix in ('A','B'):
                player=checked(client.post(f'/api/campaigns/{cid}/players',json={'label':'FORBIDDEN_HUMAN_'+suffix}));pc=checked(client.post(f'/api/campaigns/{cid}/player-characters',json={'name':'FORBIDDEN_PC_'+suffix}));cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}));selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
            active=checked(client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}))
            started=perf_counter();metadata={'table_session_id':table['id'],'sequence':1,'source':'upload','multi_speaker':True,'chain_id':uid(),'previous_sequence':None}
            recording=checked(client.post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=fixture.read_bytes()))
            async def wait():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
            client.portal.call(wait);recording=app.state.conversations.recording(recording['id']);analysis_seconds=perf_counter()-started
            assert recording['state']=='review',recording['error'];analysis=recording['analysis'];words=analysis['transcript']['words']
            assert [i for span in analysis['draft']['utterances'] for i in span['word_ids']]==list(range(len(words)))
            boundary=next(i for i,w in enumerate(words) if re.search(r'\bwhere\b',w['text'],re.I));assert 0<boundary<len(words)
            # Explicit deterministic GM review, using the original word units.
            # We do not trust coarse labels to separate these synthetic voices.
            members=[]
            for index,ids in enumerate([list(range(boundary)),list(range(boundary,len(words)))]):
                members.append({'id':uid(),'text':''.join(words[i]['text'] for i in ids).strip(),'attribution':selections[index],
                                'source':{'recording_id':recording['id'],'analysis_id':analysis['id'],'word_ids':ids,'review_confirmed':True}})
            started=perf_counter();turn=checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':members}));client.portal.call(app.state.coordinator.queue.join);turn=app.state.conversations.turn(turn['id']);reply_seconds=perf_counter()-started
            assert turn['state']=='completed',turn['error'];reply=turn['assistant_text']
            assert re.search(r'\b(?:10|ten)\b',reply,re.I) and re.search(r'Phandalin',reply,re.I),reply
            assert 'FORBIDDEN_' not in reply
            report.update(passed=True,analysis_seconds_including_cold_load=analysis_seconds,group_reply_seconds=reply_seconds,original_transcript=analysis['transcript'],original_diarization=analysis['diarization'],original_review_draft=analysis['draft'],manual_review_members=members,reply=reply,all_source_words_retained_once=True,actual_speaker_metadata=app.state.speakers.engine.metadata,actual_asr_metadata=app.state.coordinator.transcriber.metadata)
    finally:
        settings.data_dir.mkdir(parents=True,exist_ok=True);(settings.data_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(settings.data_dir,flush=True)
    print(json.dumps({'passed':report['passed'],'analysis_seconds':report['analysis_seconds_including_cold_load'],'reply_seconds':report['group_reply_seconds'],'reply':report['reply']},ensure_ascii=True),flush=True)


if __name__=='__main__':main()
