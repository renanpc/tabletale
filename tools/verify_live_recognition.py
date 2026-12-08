"""Replay a rejected live utterance with real CPU recognition in a private copy."""
import asyncio,json,shutil,sqlite3,tempfile
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
import httpx,soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import Settings,ROOT
from rpg_platform.database import Database
from rpg_platform.library import SQLiteLibrary
from rpg_platform.speakers import SpeakerService
from rpg_platform.speaker_matching import CALIBRATION_STRATEGY

def verify_chat_pipeline(settings,path,session_id,expected_player):
    class Text:
        async def stream(self,config,history,text):yield 'Vamos conversar sobre a carga.'
    class Transcript:
        state='ready';detail='Deterministic transcript; real speaker embedding.'
        async def prepare(self,language='en'):pass
        async def transcribe(self,path,language='en'):return 'Quero saber mais sobre a carga.'
        async def stop(self):pass
    def checked(response):response.raise_for_status();return response.json()
    with TestClient(create_app(settings,language_engine=Text(),transcriber=Transcript(),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))) as client:
        with client.app.state.library.db.connect() as db:campaign=db.execute('SELECT campaign_id FROM table_sessions WHERE id=?',(session_id,)).fetchone()[0]
        npc=checked(client.post(f'/api/campaigns/{campaign}/characters',json={'name':'Isolated live recognition verification'}))
        conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':'Replay check'}))
        owner=str(uuid4());active=checked(client.post('/api/coordinator/activate',json={'client_id':owner,'command_id':str(uuid4()),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}))
        async def prepared():await asyncio.gather(*list(client.app.state.coordinator.preparation_tasks))
        client.portal.call(prepared)
        info=sf.info(path);metadata={'table_session_id':session_id,'sequence':1,'source':'automatic','frame_clock':{'stream_id':str(uuid4()),'sample_rate':info.samplerate,'start_frame':0,'end_frame':info.frames}}
        rec=checked(client.post(f"/api/activations/{active['id']}/recordings",params={'client_id':owner,'command_id':str(uuid4()),'capture':json.dumps(metadata)},content=path.read_bytes()))
        async def analyzed():await asyncio.gather(*list(client.app.state.coordinator.recording_tasks.values()))
        client.portal.call(analyzed);rec=client.app.state.conversations.recording(rec['id'])
        assert rec['speaker']['decision']['state']=='matched' and rec['source_frames']['eligible']
        turn=checked(client.post(f"/api/activations/{active['id']}/recordings/{rec['id']}/submit",json={'client_id':owner,'command_id':str(uuid4()),'text':rec['review_text'],'use_speaker_suggestion':True,'expected_speaker_version':rec['speaker']['version']}))
        client.portal.call(client.app.state.coordinator.queue.join)
        assert turn['attribution']['method']=='voice_match' and turn['attribution']['private']['player_id']==expected_player
        assert turn['attribution']['public']['name_known_to_npc'] is None
        assert client.app.state.conversations.turn(turn['id'])['state']=='completed'
    return {'real_speaker_analysis':True,'source_frames_eligible':True,'accepted_detected_speaker_without_manual_attribution':True,'npc_reply_completed':True,'private_name_not_disclosed':True,'transcript_and_reply_models':'deterministic fixtures'}

async def main():
    actual=Settings.load();folder=Path(tempfile.mkdtemp(prefix='live-recognition-replay-',dir=ROOT/'work'));root=folder/'data';root.mkdir()
    with sqlite3.connect((actual.data_dir/'platform.sqlite3').as_uri()+'?mode=ro',uri=True) as source,sqlite3.connect(root/'platform.sqlite3') as target:source.backup(target)
    shutil.copytree(actual.data_dir/'assets',root/'assets')
    settings=replace(actual,data_dir=root);db=Database(root/'platform.sqlite3');db.migrate();service=SpeakerService(SQLiteLibrary(db),settings)
    with db.connect() as conn:
        row=conn.execute("SELECT r.id,r.input_path,s.table_session_id,s.decision_json FROM recording_speakers s JOIN recordings r ON r.id=s.recording_id WHERE json_extract(s.decision_json,'$.state')='unknown' AND json_extract(s.decision_json,'$.calibration_id') IS NOT NULL ORDER BY r.created_at DESC LIMIT 1").fetchone()
        assert row,'No rejected calibrated live recording is available.'
        old=json.loads(row['decision_json']);old_cal=conn.execute('SELECT * FROM speaker_calibrations WHERE id=?',(old['calibration_id'],)).fetchone()
        probes=[dict(conn.execute('SELECT * FROM speaker_probes WHERE id=?',(rid,)).fetchone()) for rid in json.loads(old_cal['probe_ids_json'])]
    try:
        decision=await service.analyze_capture(row['table_session_id'],root/row['input_path'])
        assert decision['state']=='matched' and decision['calibration_strategy']==CALIBRATION_STRATEGY,decision
        assert service.validate_decision(decision)
        results=[]
        for probe in probes:
            result=await service.identify(row['table_session_id'],probe['id'],allow_anonymous=False)
            assert result['player_id']==probe['expected_player_id'],result
            results.append({'known':bool(probe['expected_player_id']),'state':result['state']})
        with db.connect() as conn:new_cal=conn.execute('SELECT * FROM speaker_calibrations WHERE id=?',(decision['calibration_id'],)).fetchone()
        report={'passed':True,'folder':str(folder),'scope':'Disposable copy only. Incoming live speech and held-out labels are never used to fit calibration.','recording_id':row['id'],'previous_state':old['state'],'replay_state':decision['state'],'same_top_candidate':decision['player_id']==old['candidates'][0]['player_id'],'score':decision['score'],'previous_threshold':old_cal['threshold'],'threshold':new_cal['threshold'],'previous_margin':old_cal['margin'],'margin':new_cal['margin'],'original_calibration_samples':results,'valid_live_suggestion':True}
    finally:await service.close()
    report['chat_pipeline']=verify_chat_pipeline(settings,root/row['input_path'],row['table_session_id'],decision['player_id'])
    (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');(ROOT/'work/live-recognition-replay-current.txt').write_text(str(folder),encoding='utf-8');print('LIVE_RECOGNITION_REPLAY_PASSED',folder)

if __name__=='__main__':asyncio.run(main())
