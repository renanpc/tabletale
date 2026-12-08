"""Real offline pt-BR voice round trip in an isolated library; LM Studio stays external."""
import asyncio
import argparse
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import shutil
import sys
import time
import unicodedata
from uuid import uuid4

from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT, Settings


def checked(response):
    response.raise_for_status()
    return response.json()


def normalized(text):
    return re.sub(r'[^a-z0-9 ]', '', unicodedata.normalize('NFKD', text.lower()).encode('ascii', 'ignore').decode())


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser();parser.add_argument('--table',action='store_true');args=parser.parse_args()
    base = Settings.load()
    data = ROOT / 'work' / ('portuguese-check-' + uuid4().hex)
    settings = Settings(data_dir=data, speech_python=base.speech_python, transcription_device=base.transcription_device,
                        transcription_model=base.transcription_model, speech_device=base.speech_device,
                        lm_studio_model=base.lm_studio_model, lm_studio_url=base.lm_studio_url)
    report = {'data_dir': str(data), 'checks': []}
    print(f'Isolated Portuguese verification: {data}', flush=True)
    with TestClient(create_app(settings)) as client:
        app = client.app
        def finish_speech():
            async def wait():
                async with asyncio.timeout(240): await app.state.speech.queue.join()
            client.portal.call(wait)
        campaign = checked(client.post('/api/campaigns', json={'name':'Portuguese voice verification'}))
        char = checked(client.post(f"/api/campaigns/{campaign['id']}/characters", json={'name':'Gundren Rockseeker','template_id':'gundren'}))
        def language(value):
            nonlocal char
            body = {k:char[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')}
            body.update(expected_version=char['version'], response_overrides={'language':value,'max_words':45,'max_sentences':2})
            char = checked(client.put(f"/api/characters/{char['id']}", json=body))
        language('pt-BR')
        reference = ROOT.parent / 'gundren-qwen-voice-npc/voices/gundren.wav'
        asset = checked(client.post(f"/api/campaigns/{campaign['id']}/voice-assets?filename=gundren.wav", content=reference.read_bytes()))
        voice = checked(client.post(f"/api/campaigns/{campaign['id']}/voice-presets", json={'name':'Test Gundren','asset_id':asset['id']}))
        char = checked(client.put(f"/api/characters/{char['id']}/voice", json={'preset_id':voice['id'],'expected_version':char['version']}))
        question = 'Olá, Gundren. Qual é o pagamento para escoltar a carroça até Phandalin?'
        start = time.monotonic()
        job = checked(client.post(f"/api/characters/{char['id']}/voice-preview", json={'expected_character_version':char['version'],'voice_revision_id':voice['revision_id'],'text':question}))
        print('Generating Portuguese question with local Chatterbox Multilingual…', flush=True)
        finish_speech(); job = app.state.voice_store.job(job['id'], True)
        assert job['state']=='completed', job
        assert job['metadata']['engine']=='chatterbox-multilingual' and job['snapshot']['language']=='pt-BR'
        report['question_generation_seconds'] = round(time.monotonic()-start,3)
        audio = (data/job['artifact_path']).read_bytes()
        conversation = checked(client.post(f"/api/characters/{char['id']}/conversations", json={'title':'Portuguese audio round trip'}))
        attribution=None
        if args.table:
            player=checked(client.post(f"/api/campaigns/{campaign['id']}/players",json={'label':'PRIVATE_PT_HUMAN_CANARY'}))
            pc=checked(client.post(f"/api/campaigns/{campaign['id']}/player-characters",json={'name':'PRIVATE_PT_PC_CANARY','notes':'PRIVATE_PT_SHEET_CANARY'}))
            table=checked(client.post(f"/api/campaigns/{campaign['id']}/table-sessions",json={'title':'Portuguese table'}))
            checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            casting=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}))
            attribution={'table_session_id':table['id'],'casting_id':casting['id'],'expected_casting_version':1,'role':'player_character'}
        owner = str(uuid4())
        active = checked(client.post('/api/coordinator/activate', json={'client_id':owner,'command_id':str(uuid4()),'selection_sequence':1,'character_id':char['id'],'conversation_id':conversation['id']}))
        async def finish_preparing():
            await asyncio.gather(*list(app.state.coordinator.preparation_tasks))
        print('Preparing multilingual recognition…', flush=True)
        client.portal.call(finish_preparing)
        assert app.state.coordinator.preparations[active['id']]['state']=='ready', app.state.coordinator.preparations
        start = time.monotonic()
        if attribution:
            capture=checked(client.post(f"/api/activations/{active['id']}/recordings?client_id={owner}&command_id={uuid4()}",content=audio))
            async def finish_recording():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
            client.portal.call(finish_recording)
            capture=app.state.conversations.recording(capture['id'])
            assert capture['state']=='review',capture
            turn=checked(client.post(f"/api/activations/{active['id']}/recordings/{capture['id']}/submit",json={'client_id':owner,'command_id':str(uuid4()),'text':capture['review_text'],'attribution':attribution}))
        else:
            turn = checked(client.post(f"/api/activations/{active['id']}/audio-turns?client_id={owner}&command_id={uuid4()}", content=audio))
        async def finish_turn():
            async with asyncio.timeout(240): await app.state.coordinator.queue.join()
        print('Running Portuguese audio → Whisper → LM Studio → spoken NPC reply…', flush=True)
        client.portal.call(finish_turn)
        turn = app.state.conversations.turn(turn['id'])
        assert turn['state']=='completed', turn
        assert 'pagamento' in turn['user_text'].lower(), turn['user_text']
        assert re.search(r'dez|ouro|moedas', turn['assistant_text'], re.I), turn['assistant_text']
        assert turn['audio_chunks'] and all(c['duration_seconds']>0 for c in turn['audio_chunks'])
        if attribution:
            assert turn['attribution']['public']['name_known_to_npc'] is None
            assert 'CANARY' not in turn['assistant_text']
            report['checks'].append('manual speaker attributed on reviewed pt-BR audio; private roster identity stays hidden')
        report.update(transcript=turn['user_text'], reply=turn['assistant_text'], round_trip_seconds=round(time.monotonic()-start,3))
        print(json.dumps({'transcript':report['transcript'],'reply':report['reply']},ensure_ascii=True), flush=True)
        # Recognize every generated reply chunk to check intelligibility.
        recognized = []
        for index, chunk in enumerate(turn['audio_chunks']):
            generated = app.state.voice_store.job(chunk['speech_job_id'],True)
            path = data/'assets/input-audio'/f'reply-{index}.wav'
            shutil.copyfile(data/generated['artifact_path'],path)
            recognized.append(client.portal.call(app.state.coordinator.transcriber.transcribe,path,'pt-BR'))
        report['reply_audio_transcript'] = ' '.join(recognized)
        report['reply_audio_similarity'] = SequenceMatcher(None,normalized(turn['assistant_text']),normalized(report['reply_audio_transcript'])).ratio()
        assert report['reply_audio_similarity']>.65, report
        report['checks'].extend(['pt-BR profile persists','multilingual TTS preview','Portuguese STT input','Portuguese NPC reply','Portuguese speech chunks','spoken reply recognized back in Portuguese'])
        old_pid = app.state.speech.engine.metadata['pid']
        language('en')
        english = checked(client.post(f"/api/characters/{char['id']}/voice-preview", json={'expected_character_version':char['version'],'voice_revision_id':voice['revision_id'],'text':'There is honest work ahead. The wagon needs an escort to Phandalin.'}))
        print('Checking switch back to English Turbo in the same worker…',flush=True)
        finish_speech(); english = app.state.voice_store.job(english['id'],True)
        assert english['state']=='completed',english
        assert english['metadata']['engine']=='chatterbox-turbo' and english['metadata']['pid']==old_pid
        report['checks'].append('English Turbo remains available; language switch reuses one speech worker')
    report['passed'] = True
    (data/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'Portuguese verification passed: {data / "report.json"}', flush=True)


if __name__=='__main__': main()
