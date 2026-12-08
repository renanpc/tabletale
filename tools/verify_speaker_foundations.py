"""Restore the real pre-update backup in isolation and probe the local LLM boundary."""
import asyncio
import json
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT, Settings
from rpg_platform.database import Database
from rpg_platform.portability import Portability, unpack
from rpg_platform.turn_engines import LocalLanguageModel


def checked(response):
    response.raise_for_status();return response.json()


class Transcriber:
    state='ready';detail='Typed verification; recognition is not loaded'
    async def prepare(self,language='en'):pass
    async def stop(self):pass


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    base=Settings.load();root=ROOT/'work'/('speaker-foundations-'+uuid4().hex)
    raw=(ROOT/'work/pre-speaker-foundations.rpgbackup').read_bytes()
    manifest,files=unpack(raw);assert manifest['kind']=='backup'
    Portability.restore(raw,root)
    original=root.parent/(root.name+'-source.sqlite3');original.write_bytes(files['platform.sqlite3'])
    with sqlite3.connect(original) as before,sqlite3.connect(root/'platform.sqlite3') as after:
        tables=[r[0] for r in before.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'") if r[0]!='schema_migrations']
        for table in tables:
            columns=','.join('"'+r[1]+'"' for r in before.execute(f'PRAGMA table_info({table})'))
            assert sorted(before.execute(f'SELECT {columns} FROM {table}').fetchall(),key=repr)==sorted(after.execute(f'SELECT {columns} FROM {table}').fetchall(),key=repr),table
    assert Database(root/'platform.sqlite3').health()['schema_version']==12
    report={'restored_library':str(root),'original_tables_preserved':tables,'checks':['populated schema-8 backup restored and migrated without changing original rows'],'local_replies':[]}
    settings=Settings(data_dir=root,lm_studio_url=base.lm_studio_url,lm_studio_model=base.lm_studio_model,speech_python=base.speech_python)
    with TestClient(create_app(settings,transcriber=Transcriber())) as client:
        app=client.app
        campaign=checked(client.post('/api/campaigns',json={'name':'Isolated identity verification'}))
        npc=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Gundren test','template_id':'gundren'}))
        player=checked(client.post(f"/api/campaigns/{campaign['id']}/players",json={'label':'HUMAN_CANARY_6a1e'}))
        pc=checked(client.post(f"/api/campaigns/{campaign['id']}/player-characters",json={'name':'PC_CANARY_9c03','notes':'SHEET_CANARY_b670'}))
        session=checked(client.post(f"/api/campaigns/{campaign['id']}/table-sessions",json={'title':'Verification table'}))
        session=checked(client.put(f"/api/table-sessions/{session['id']}",json={'expected_version':1,'title':session['title'],'enabled':True}))
        casting=checked(client.post(f"/api/table-sessions/{session['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}))
        selection={'table_session_id':session['id'],'casting_id':casting['id'],'expected_casting_version':1,'role':'player_character'}
        conversation=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':'Unnamed traveler'}))
        owner=str(uuid4())
        active=checked(client.post('/api/coordinator/activate',json={'client_id':owner,'command_id':str(uuid4()),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conversation['id']}))
        for text in ['I am looking for work. What do you need?', 'Do you already know my name?', 'What is the catch with this escort job?']:
            turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':owner,'command_id':str(uuid4()),'text':text,'attribution':selection}))
            client.portal.call(app.state.coordinator.queue.join)
            turn=app.state.conversations.turn(turn['id'])
            assert turn['state']=='completed',turn
            assert not any(word in turn['assistant_text'] for word in ('HUMAN_CANARY','PC_CANARY','SHEET_CANARY'))
            report['local_replies'].append({'input':text,'reply':turn['assistant_text'],'speaker':turn['attribution']['public']})
            print(json.dumps(report['local_replies'][-1],ensure_ascii=True),flush=True)
        report['checks'].append('three real local-model replies preserve unnamed contact without revealing private canaries')
        # Replay the previously investigated broken history using heard chunks only.
        with app.state.db.connect() as db:
            saved=list(db.execute('SELECT * FROM conversation_turns WHERE conversation_id=? ORDER BY created_at,id',('5afbb37c-1ff4-4af6-8e2f-9b7ccaff8a85',)))
            if saved:
                target=saved[-1];config=json.loads(target['config_json']);history=[]
                for row in saved[:-1]:
                    heard=''.join(json.loads(c['envelope_json'])['text'] for c in db.execute('SELECT * FROM turn_audio_chunks WHERE turn_id=? AND attempt=? AND playback_complete=1 ORDER BY sequence',(row['id'],row['attempt'])))
                    history.append({'user_text':row['user_text'],'assistant_text':heard,'reply_status':'completed' if row['state']=='completed' else 'interrupted_or_incomplete'})
                async def replay():
                    async with httpx.AsyncClient(trust_env=False,timeout=120) as http:
                        return ''.join([p async for p in LocalLanguageModel(settings,http).stream(config,history,target['user_text'])])
                answer=client.portal.call(replay)
                assert len(answer.split())>=5,answer
                report['fragment_regression']={'input':target['user_text'],'reply':answer}
                report['checks'].append('previous one-word failure replay now returns complete local-model speech')
                print(json.dumps(report['fragment_regression'],ensure_ascii=True),flush=True)
            else:
                fixture=json.loads((ROOT/'tests/fixtures/gundren-fragment-regression.json').read_text('utf-8'))
                async def replay_fixture():
                    config={'profile':fixture['profile'],'model':settings.lm_studio_model,'preferences':{'max_words':55,'max_sentences':3,'temperature':.65}}
                    async with httpx.AsyncClient(trust_env=False,timeout=120) as http:
                        return ''.join([p async for p in LocalLanguageModel(settings,http).stream(config,fixture['history'],fixture['input'])])
                answer=client.portal.call(replay_fixture);assert len(answer.split())>=5,answer
                report['fragment_regression']={'source':'synthetic interrupted-history regression fixture','input':fixture['input'],'reply':answer}
                report['checks'].append('synthetic interrupted/one-word history now yields complete local-model speech')
                print(json.dumps(report['fragment_regression'],ensure_ascii=True),flush=True)
    report['passed']=True
    (root/'verification.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'Speaker foundation verification passed: {root / "verification.json"}',flush=True)


if __name__=='__main__':main()
