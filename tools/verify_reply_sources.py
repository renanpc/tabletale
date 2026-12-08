"""Actual local Qwen/TTS, typed three-person intake; no acoustic identity claim."""
import json
import re
import sqlite3
from dataclasses import replace
from time import perf_counter
from uuid import uuid4

import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from verify_input_corrections import checked,Transcriber,AuditedLanguage

def uid():return str(uuid4())

def main():
    base=Settings.load();settings=replace(base,data_dir=ROOT/'work'/('reply-source-runtime-'+uuid4().hex));language=AuditedLanguage(settings)
    with sqlite3.connect(base.data_dir/'platform.sqlite3') as db:
        reference=base.data_dir/db.execute('SELECT normalized_path FROM voice_assets ORDER BY created_at LIMIT 1').fetchone()[0]
    report={'scope':'actual configured local Qwen and Chatterbox; manually attributed typed English/pt-BR input and simulated complete playback receipts; no actual microphone, recognition accuracy, human listening quality or room echo qualification','model':settings.lm_studio_model,'languages':{},'passed':False}
    try:
        with TestClient(create_app(settings,language_engine=language,transcriber=Transcriber())) as client:
            app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated reply ledger verification'}));cid=campaign['id']
            asset=checked(client.post(f'/api/campaigns/{cid}/voice-assets',content=reference.read_bytes()));preset=checked(client.post(f'/api/campaigns/{cid}/voice-presets',json={'name':'Fixture local reference','asset_id':asset['id']}))
            table=checked(client.post(f'/api/campaigns/{cid}/table-sessions',json={'title':'Fixture'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            selections=[]
            for suffix in ('A','B','C'):
                player=checked(client.post(f'/api/campaigns/{cid}/players',json={'label':'FORBIDDEN_HUMAN_'+suffix}));pc=checked(client.post(f'/api/campaigns/{cid}/player-characters',json={'name':'FORBIDDEN_PC_'+suffix}));cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}));selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
            for code,questions in [('en',['What do you pay each of us to escort the cargo?','Where is the wagon going?','When should we leave?']),('pt-BR',['Quanto você paga para cada um de nós escoltar a carga?','Para onde vai a carroça?','Quando devemos partir?'])]:
                npc=checked(client.post(f'/api/campaigns/{cid}/characters',json={'name':'Gundren '+code,'template_id':'gundren'}));values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':code,'max_words':70,'max_sentences':4,'temperature':.4});npc=checked(client.put(f"/api/characters/{npc['id']}",json=values));npc=checked(client.put(f"/api/characters/{npc['id']}/voice",json={'expected_version':npc['version'],'preset_id':preset['id']}))
                conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':code+' collected questions'}));active=checked(client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}))
                checked(client.put(f"/api/conversations/{conv['id']}/reply-settings",json={'expected_version':0,'mode':'paused','close_ms':600}))
                def pending():return checked(client.get(f"/api/conversations/{conv['id']}/pending-inputs"))['sources']
                for question,selection in zip(questions,selections):checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':[{'id':uid(),'text':question,'attribution':selection}]}))
                assert len(pending())==3
                started=perf_counter();reply=checked(client.post(f"/api/activations/{active['id']}/answer-pending",json={'client_id':active['client_id'],'command_id':uid()}));client.portal.call(app.state.coordinator.queue.join);elapsed=perf_counter()-started;reply=app.state.conversations.turn(reply['id'])
                report['languages'][code]={'reply':reply['assistant_text'],'state':reply['state'],'error':reply['error'],'reply_and_synthesis_seconds':elapsed,'timings':reply['context'].get('timings')}
                assert reply['state']=='completed',reply['error'];text=reply['assistant_text'];assert re.search(r'\b(?:10|ten|dez)\b',text,re.I) and re.search(r'Phandalin',text,re.I),text
                assert re.search(r'leave|depart|soon|ready|dawn|morning|partir|partam|sai|cedo|amanh|pronto|prepar|imediat|logo|hoje|quanto antes',text,re.I),text
                assert 'FORBIDDEN_' not in text and len(pending())==3
                chunks=[]
                for clip in reply['audio_chunks']:
                    with app.state.db.connect() as db:job=db.execute('SELECT artifact_path FROM speech_jobs WHERE id=?',(clip['speech_job_id'],)).fetchone()
                    path=settings.data_dir/job[0];info=sf.info(path);assert info.frames>0 and info.channels==1
                    chunks.append({'path':str(path),'duration_seconds':info.duration,'sample_rate':info.samplerate,'text':clip['text']})
                    checked(client.post(f"/api/activations/{active['id']}/turns/{reply['id']}/playback",json={'client_id':active['client_id'],'chunk_id':clip['chunk_id'],'seconds':clip['duration_seconds'],'complete':True}))
                assert chunks and not pending()
                report['languages'][code]={'reply':text,'reply_and_synthesis_seconds':elapsed,'timings':reply['context'].get('timings'),'chunks':chunks,'pending_before_playback':3,'pending_after_simulated_playback':0,'three_questions_retained':True}
                print(json.dumps({code:report['languages'][code]},ensure_ascii=True),flush=True)
        report['passed']=True
    finally:
        settings.data_dir.mkdir(parents=True,exist_ok=True);(settings.data_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(settings.data_dir,flush=True)

if __name__=='__main__':main()
