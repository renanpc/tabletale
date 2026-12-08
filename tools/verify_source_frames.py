"""Actual local ASR/CPU diarization/LM on synthetic speech with reused PCM."""
import asyncio,io,json,re
from dataclasses import replace
from time import perf_counter
from uuid import uuid4
import soundfile as sf
from fastapi.testclient import TestClient
from rpg_platform.app import create_app
from rpg_platform.config import ROOT,Settings
from verify_input_corrections import checked,AuditedLanguage

def uid():return str(uuid4())
def main():
    settings=replace(Settings.load(),data_dir=ROOT/'work'/('source-frame-runtime-'+uuid4().hex));language=AuditedLanguage(settings)
    fixture=ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav';samples,rate=sf.read(fixture,dtype='int16');assert rate==16000
    report={'scope':'synthetic Windows Hazel/Zira speech; actual local Whisper, CPU diarization and Qwen; explicit manual assignments and PCM reuse review; no real-player recognition or room echo accuracy claim','passed':False}
    try:
        with TestClient(create_app(settings,language_engine=language)) as client:
            app=client.app;campaign=checked(client.post('/api/campaigns',json={'name':'Isolated source frames'}));cid=campaign['id'];npc=checked(client.post(f'/api/campaigns/{cid}/characters',json={'name':'Gundren','template_id':'gundren'}));conv=checked(client.post(f"/api/characters/{npc['id']}/conversations",json={'title':'Synthetic frame review'}))
            table=checked(client.post(f'/api/campaigns/{cid}/table-sessions',json={'title':'Fixture'}));checked(client.put(f"/api/table-sessions/{table['id']}",json={'expected_version':1,'title':table['title'],'enabled':True}))
            selections=[]
            for suffix in ('A','B'):
                player=checked(client.post(f'/api/campaigns/{cid}/players',json={'label':'FORBIDDEN_HUMAN_'+suffix}));pc=checked(client.post(f'/api/campaigns/{cid}/player-characters',json={'name':'FORBIDDEN_PC_'+suffix}));cast=checked(client.post(f"/api/table-sessions/{table['id']}/castings",json={'player_id':player['id'],'player_character_id':pc['id']}));selections.append({'table_session_id':table['id'],'casting_id':cast['id'],'expected_casting_version':1,'role':'player_character'})
            active=checked(client.post('/api/coordinator/activate',json={'client_id':uid(),'command_id':uid(),'selection_sequence':1,'character_id':npc['id'],'conversation_id':conv['id']}));stream,chain=uid(),uid()
            def capture(sequence,start,end):
                output=io.BytesIO();sf.write(output,samples[start:end],rate,format='WAV',subtype='PCM_16');metadata={'table_session_id':table['id'],'sequence':sequence,'source':'upload','multi_speaker':True,'chain_id':chain,'previous_sequence':None if sequence==1 else 1,'frame_clock':{'stream_id':stream,'sample_rate':rate,'start_frame':start,'end_frame':end}}
                started=perf_counter();r=checked(client.post(f"/api/activations/{active['id']}/recordings",params={'client_id':active['client_id'],'command_id':uid(),'capture':json.dumps(metadata)},content=output.getvalue()))
                async def wait():await asyncio.gather(*list(app.state.coordinator.recording_tasks.values()))
                client.portal.call(wait);r=app.state.conversations.recording(r['id']);assert r['state']=='review',r['error'];return r,perf_counter()-started
            first,first_seconds=capture(1,0,len(samples));words=first['analysis']['transcript']['words'];boundary=next(i for i,w in enumerate(words) if re.search(r'\bwhere\b',w['text'],re.I));members=[]
            for index,ids in enumerate([list(range(boundary)),list(range(boundary,len(words)))]):members.append({'id':uid(),'text':''.join(words[i]['text'] for i in ids).strip(),'attribution':selections[index],'source':{'recording_id':first['id'],'analysis_id':first['analysis']['id'],'word_ids':ids,'review_confirmed':True}})
            reply=checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':members}));client.portal.call(app.state.coordinator.queue.join);reply=app.state.conversations.turn(reply['id']);assert reply['state']=='completed',reply['error'];before=len(language.calls)
            # Reuse the exact original second half, with the original clock.
            repeated,repeat_seconds=capture(2,len(samples)//2,len(samples));state=repeated['source_frames'];repeat_words=repeated['analysis']['transcript']['words'];ids=list(range(len(repeat_words)))
            assert state['excluded_word_ids']==ids and not state['eligible'] and not state['ambiguous_word_ids'],state
            checked(client.post(f"/api/activations/{active['id']}/recordings/{repeated['id']}/review-frames",json={'client_id':active['client_id'],'command_id':uid(),'expected_etag':state['expected_etag'],'reason':'FORBIDDEN_FRAME_REVIEW_REASON','confirm':True}));repeated=app.state.conversations.recording(repeated['id'])
            replayed=checked(client.post(f"/api/activations/{active['id']}/input-groups",json={'client_id':active['client_id'],'command_id':uid(),'members':[{'id':uid(),'text':repeated['analysis']['transcript']['text'],'role':'gm_narration','audible':False,'source':{'recording_id':repeated['id'],'analysis_id':repeated['analysis']['id'],'word_ids':ids,'review_confirmed':True,'frame_review_event_id':repeated['source_frames']['review_event_id']}}]}));client.portal.call(app.state.coordinator.queue.join);replayed=app.state.conversations.turn(replayed['id'])
            assert replayed['state']=='completed' and not replayed['assistant_text'] and len(language.calls)==before
            report.update(passed=True,first_analysis_seconds_including_cold_load=first_seconds,reused_analysis_seconds=repeat_seconds,original_transcript=first['analysis']['transcript'],reused_transcript=repeated['analysis']['transcript'],frame_review=repeated['source_frames'],first_reply=reply['assistant_text'],reused_source_kept_inaudibly=True,no_second_model_call=True,asr_metadata=app.state.coordinator.transcriber.metadata)
    finally:
        settings.data_dir.mkdir(parents=True,exist_ok=True);(settings.data_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8');print(settings.data_dir,flush=True)
    print(json.dumps({'passed':report['passed'],'first_analysis_seconds':report['first_analysis_seconds_including_cold_load'],'reused_analysis_seconds':report['reused_analysis_seconds'],'reused_word_count':len(report['reused_transcript']['words'])}),flush=True)

if __name__=='__main__':main()
