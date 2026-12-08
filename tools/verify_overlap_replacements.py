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
    settings=replace(Settings.load(),data_dir=ROOT/'work'/('overlap-runtime-'+uuid4().hex));language=AuditedLanguage(settings)
    en=ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav'
    # This cached synthetic local TTS source was previously timestamp-verified.
    import hashlib
    pt=next(p for p in (ROOT/'work/portuguese-check-0d91a286e94b4a71a6ba484f80867abd/assets').rglob('*.wav') if hashlib.sha256(p.read_bytes()).hexdigest()=='ed7ac9bec6af05fe7781e3469d9bb104c16d0b64e0c5652ed2c5614c6657431a')
    report={'passed':False,'scope':'Actual local CUDA Whisper, CPU segmentation and Qwen; synthetic Windows Hazel/Zira English and previously verified cached local Chatterbox Portuguese audio. Manual source attribution; no real-player accuracy, physical echo, new TTS generation or latency percentile claim.','languages':{}}
    try:
        with TestClient(create_app(settings,language_engine=language)) as client:
            app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated repetition verification'}));cid=campaign['id']
            table=checked(client.post(f'/api/campaigns/{cid}/table-sessions',json={'title':'Fixture'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            selections=[]
            for suffix in ('A','B'):
                player=checked(client.post(f'/api/campaigns/{cid}/players',json={'label':'FORBIDDEN_HUMAN_'+suffix}));pc=checked(client.post(f'/api/campaigns/{cid}/player-characters',json={'name':'FORBIDDEN_PC_'+suffix}));cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}));selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
            for code,fixture in [('en',en),('pt-BR',pt)]:
                npc=checked(client.post(f'/api/campaigns/{cid}/characters',json={'name':'Gundren '+code,'template_id':'gundren'}));values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':code,'max_words':90,'max_sentences':5,'temperature':.4});npc=checked(client.put(f"/api/characters/{npc['id']}",json=values));conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':code+' repetition'}));active=checked(client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}));checked(client.put(f"/api/conversations/{conv['id']}/reply-settings",json={'expected_version':0,'mode':'paused','close_ms':600}))
                chain=uid();previous=None;sequence=0
                def capture(raw):
                    nonlocal previous,sequence
                    sequence+=1;rate=sf.info(io.BytesIO(raw)).samplerate;count=sf.info(io.BytesIO(raw)).frames
                    metadata={'table_session_id':table['id'],'sequence':sequence,'source':'upload','multi_speaker':True,'chain_id':chain,'previous_sequence':previous,'frame_clock':{'stream_id':uid(),'sample_rate':rate,'start_frame':0,'end_frame':count}};previous=sequence
                    result=checked(client.post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=raw))
                    async def wait():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
                    client.portal.call(wait);result=app.state.conversations.recording(result['id']);assert result['state']=='review',result['error'];return result
                def contribution(recording,ids,selection):
                    analysis=recording['analysis'];words=analysis['transcript']['words']
                    return {'id':uid(),'text':''.join(words[i]['text'] for i in ids).strip(),'attribution':selection,'source':{'recording_id':recording['id'],'analysis_id':analysis['id'],'word_ids':ids,'review_confirmed':True}}
                started=perf_counter();original=capture(fixture.read_bytes());analysis_seconds=perf_counter()-started;words=original['analysis']['transcript']['words']
                if code=='en':
                    boundary=next(i for i,w in enumerate(words) if re.search(r'\bwhere\b',w['text'],re.I));original_members=[contribution(original,list(range(boundary)),selections[0]),contribution(original,list(range(boundary,len(words))),selections[1])]
                    samples,rate=sf.read(fixture,dtype='int16');end=words[boundary]['start_sample'];out=io.BytesIO();sf.write(out,samples[:end],rate,format='WAV',subtype='PCM_16');repeat_audio=out.getvalue()
                else:
                    original_members=[contribution(original,list(range(len(words))),selections[0])];repeat_audio=fixture.read_bytes()
                turn=checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':original_members}));started=perf_counter();repetition=capture(repeat_audio);repeat_seconds=perf_counter()-started;repeat_words=repetition['analysis']['transcript']['words'];new_members=[contribution(repetition,list(range(len(repeat_words))),selections[0])];before=len(language.calls)
                body={'client_id':active['client_id'],'command_id':uid(),'original_turn_id':turn['id'],'expected_attempt':1,'expected_group_revision':1,'superseded_contribution_ids':[original_members[0]['id']],'members':new_members,'reason':'FORBIDDEN_RECOVERY_REASON','confirm_retcon':True}
                result=checked(client.post(f"/api/activations/{active['id']}/overlap-replacements",json=body));assert len(language.calls)==before and result['turn']['state']=='queued'
                started=perf_counter();reply=checked(client.post(f"/api/activations/{active['id']}/answer-pending",json={'client_id':active['client_id'],'command_id':uid()}));client.portal.call(app.state.coordinator.queue.join);reply=app.state.conversations.turn(reply['id']);elapsed=perf_counter()-started;assert reply['state']=='completed',reply['error'];text=reply['assistant_text'];assert re.search(r'\b(?:10|ten|dez)\b',text,re.I),text
                if code=='en':assert 'Phandalin' in text and re.search(r'\b(?:leave|depart|ready|ahead|morning)\b',text,re.I),text
                audit=checked(client.get(f"/api/conversations/{conv['id']}/overlap-replacements"));assert len(audit)==1 and audit[0]['mapping']['original'][0]['source']['word_ids']==original_members[0]['source']['word_ids']
                report['languages'][code]={'original_words':len(words),'replacement_words':len(repeat_words),'replacement_asr_text':repetition['original_text'],'analysis_seconds':analysis_seconds,'replacement_analysis_seconds':repeat_seconds,'reply_seconds':elapsed,'reply':text,'source_words_retained':True,'no_model_call_before_explicit_close':True,'private_canaries_absent':True}
                print(json.dumps({code:report['languages'][code]},ensure_ascii=True),flush=True)
        report['passed']=True
    finally:
        settings.data_dir.mkdir(parents=True,exist_ok=True);(settings.data_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(settings.data_dir,flush=True)


if __name__=='__main__':main()
