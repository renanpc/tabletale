"""Verify one-pass Qwen replies and cooperative cancellation in a disposable library."""
import argparse,io,json,sqlite3,tempfile,time
from pathlib import Path
from dataclasses import replace
from uuid import uuid4
import httpx,numpy as np,soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import Settings,ROOT

ANSWER='Preciso de escoltas para levar esta carroça em segurança até Phandalin. São dez moedas de ouro para cada um, quando entregarem a carga. Se estiverem de acordo, podemos partir.'
QUESTION_ANSWER='A carroça está pronta para partir. São dez moedas de ouro para cada um, quando entregarem a carga em segurança. Vocês aceitam o trabalho?'
class Language:
    def __init__(self,answer=ANSWER):self.answer=answer
    async def stream(self,config,history,text):
        for offset in range(0,len(self.answer),60):yield self.answer[offset:offset+60]
def checked(r):r.raise_for_status();return r.json()
def main(questions=False):
    answer=QUESTION_ANSWER if questions else ANSWER
    prefix='qwen-question-delivery-' if questions else 'continuous-qwen-'
    actual=Settings.load();folder=Path(tempfile.mkdtemp(prefix=prefix,dir=ROOT/'work'));config=replace(actual,data_dir=folder/'data',qwen_streaming=False);report={'folder':str(folder),'text':answer}
    with sqlite3.connect((actual.data_dir/'platform.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        row=db.execute("SELECT a.normalized_path,r.settings_json FROM characters c JOIN campaigns camp ON camp.id=c.campaign_id JOIN voice_presets p ON p.id=c.voice_preset_id JOIN voice_revisions r ON r.id=p.active_revision_id JOIN voice_assets a ON a.id=r.asset_id WHERE c.name LIKE 'Gundren%' ORDER BY camp.archived,c.archived,c.created_at DESC LIMIT 1").fetchone()
    raw=(actual.data_dir/row[0]).read_bytes();reference_text=json.loads(row[1])['reference_text']
    with TestClient(create_app(config,language_engine=Language(answer),transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'models':[]})))) as client:
        campaign=checked(client.post('/api/campaigns',json={'name':'Continuous voice check','language':'pt-BR'}))
        char=checked(client.post(f"/api/campaigns/{campaign['id']}/characters",json={'name':'Continuity test'}))
        asset=checked(client.post(f"/api/campaigns/{campaign['id']}/voice-assets?filename=sample.wav",content=raw))
        body={'expected_character_version':char['version'],'expected_voice_revision_id':None,'engine':'qwen3','source':'recording','asset_id':asset['id'],'reference_text':reference_text}
        char=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=body))
        checked(client.post('/api/speech/prepare',params={'character_id':char['id']}));client.portal.call(lambda:client.app.state.speech.preparation)
        assert client.app.state.speech.engine.state=='ready'
        conv=checked(client.post(f"/api/characters/{char['id']}/conversations",json={'title':'Continuity'}))
        active=checked(client.post('/api/coordinator/activate',json={'client_id':str(uuid4()),'command_id':str(uuid4()),'selection_sequence':1,'character_id':char['id'],'conversation_id':conv['id']}))
        start=time.perf_counter();turn=checked(client.post(f"/api/activations/{active['id']}/turns",json={'client_id':active['client_id'],'command_id':str(uuid4()),'text':'Qual é o trabalho?'}));client.portal.call(client.app.state.coordinator.queue.join)
        elapsed=time.perf_counter()-start;turn=client.app.state.conversations.turn(turn['id']);assert turn['state']=='completed',turn
        assert len(turn['audio_chunks'])==1 and turn['audio_chunks'][0]['text']==answer
        clip=turn['audio_chunks'][0];job=checked(client.get(f"/api/speech/jobs/{clip['speech_job_id']}"));assert job['metadata']['decode_strategy']=='full-utterance' and not job['metadata']['streamed']
        assert job['metadata']['delivery_style']==('pt-BR-question-v1' if questions else 'default')
        audio=client.get(job['audio_url']);audio.raise_for_status();samples,rate=sf.read(io.BytesIO(audio.content));assert np.isfinite(samples).all() and np.sqrt(np.mean(samples**2))>.00001
        (folder/'continuous-reply.wav').write_bytes(audio.content);report.update(reply_seconds=elapsed,audio_seconds=len(samples)/rate,metadata=job['metadata'],conversation_audio_clips=len(turn['audio_chunks']))
        print('CONTINUOUS_QWEN_REPLY_OK',round(elapsed,3),round(len(samples)/rate,3),flush=True)
        setup=checked(client.get(f"/api/characters/{char['id']}/voice-settings"));body={k:setup[k] for k in ['expected_character_version','expected_voice_revision_id','source','engine','asset_id','reference_text','volume','playback_speed','builtin_voice']}
        owner=client.app.state.speech.engine.process.pid
        pending=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json={**body,'text':answer*2}))
        for _ in range(200):
            state=checked(client.get(f"/api/speech/jobs/{pending['id']}"))['state']
            if state=='synthesizing':break
            time.sleep(.025)
        assert state=='synthesizing';checked(client.post(f"/api/speech/jobs/{pending['id']}/cancel"));client.portal.call(client.app.state.speech.queue.join)
        assert checked(client.get(f"/api/speech/jobs/{pending['id']}"))['state']=='cancelled' and client.app.state.speech.engine.process.pid==owner
        following=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json={**body,'text':'A carroça está pronta. Podemos partir.'}));client.portal.call(client.app.state.speech.queue.join)
        following=checked(client.get(f"/api/speech/jobs/{following['id']}"));assert following['state']=='completed' and following['metadata']['conditioning_cache_hit'] and client.app.state.speech.engine.process.pid==owner
        assert following['metadata']['delivery_style']=='default' and following['metadata']['text_conditioning']=='full-text'
        report['cancel_and_next_reply_same_worker']=True
        if questions:
            wh_text='Quanto vocês cobram pelo serviço? Preciso de escoltas em quem possa confiar.'
            wh=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json={**body,'text':wh_text}));client.portal.call(client.app.state.speech.queue.join)
            wh=checked(client.get(f"/api/speech/jobs/{wh['id']}"));assert wh['state']=='completed' and wh['metadata']['delivery_style']=='pt-BR-question-v1' and wh['metadata']['decode_strategy']=='full-utterance'
            wh_audio=client.get(wh['audio_url']);wh_audio.raise_for_status();(folder/'wh-question.wav').write_bytes(wh_audio.content)
            report['wh_question']={'text':wh_text,'metadata':wh['metadata']}
        campaign=checked(client.put(f"/api/campaigns/{campaign['id']}",json={'expected_version':campaign['version'],'name':campaign['name'],'description':'','language':'en'}))
        setup=checked(client.get(f"/api/characters/{char['id']}/voice-settings"));body={k:setup[k] for k in body}
        english=checked(client.post(f"/api/characters/{char['id']}/voice-draft-preview",json={**body,'text':'The wagon is ready. Are you coming?' if questions else 'The wagon is ready. We leave at dawn.'}));client.portal.call(client.app.state.speech.queue.join)
        english=checked(client.get(f"/api/speech/jobs/{english['id']}"));assert english['state']=='completed' and english['metadata']['language']=='en' and english['metadata']['decode_strategy']=='full-utterance';report['english_passed']=True
        assert english['metadata']['delivery_style']=='default' and english['metadata']['text_conditioning']=='full-text'
    report['passed']=True;(folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');(ROOT/'work'/(prefix+'current.txt')).write_text(str(folder),encoding='utf-8');print('CONTINUOUS_QWEN_PASSED',folder,flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--questions',action='store_true');main(parser.parse_args().questions)
