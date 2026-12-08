"""Opt-in, account-neutral release measurements; never submits saved dialogue."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlparse
from uuid import UUID
import httpx
from rpg_platform.config import ROOT


def run_probe(client,connection,model,*,allow_billable=False,speech_character=None,measure_playback=False,language='pt-BR',origin='http://127.0.0.1:3002'):
    listed=client.get('/api/model-connections');listed.raise_for_status()
    row=next((c for c in listed.json()['connections'] if c['id']==connection),None)
    if row is None:raise ValueError('Saved connection not found.')
    report={'provider':row['provider'],'mode':row['mode'],'requested_model':model,'resolved_model':None,'api_mode':None,'generation_verified':False,
            'sample':'neutral_roleplay','campaign_dialogue_submitted':False,'measurements':{'first_text_seconds':None,'complete_generation_seconds':None,'test_request_wall_seconds':None,'local_tts_seconds':None,'first_playback_seconds':None,'browser_play_start_seconds':None},'usage':None,
            'local_speech':{'state':'not_requested'},'playback':{'state':'not_requested','measurement':'Browser playing event, not physical acoustic latency.'}}
    if not allow_billable:
        response=client.post(f'/api/model-connections/{connection}/check',json={'expected_version':row['version'],**({'model':model} if model else {})});response.raise_for_status()
        metadata=response.json();report.update(state='metadata_only' if metadata['state']=='ready' else 'unavailable',metadata=metadata,detail='No generation performed. Use --allow-billable with an exact model ID to authorize one neutral request.')
        return report
    if not model:raise ValueError('Choose an exact model for a billable test.')
    started=time.perf_counter();started_epoch=time.time();response=client.post(f'/api/model-connections/{connection}/test-reply',json={'expected_version':row['version'],'model':model,'allow_billable':True,'language':language,'sample':'roleplay'});response.raise_for_status();value=response.json()
    report['measurements']['test_request_wall_seconds']=time.perf_counter()-started
    result=value.get('result') or {};report.update(state=value['state'],detail=value['detail'],resolved_model=result.get('model'),api_mode=result.get('api_mode'),usage=result.get('usage'),generation_verified=value['state']=='ready')
    report['measurements'].update(first_text_seconds=result.get('first_text_seconds'),complete_generation_seconds=result.get('total_seconds'))
    if value['state']!='ready':return report
    report['reply']=value['text']
    if speech_character:
        if len(value['text'])>400:
            report['local_speech']={'state':'not_measured','reason':'The complete reply exceeds the voice-preview limit; it was not truncated.'};return report
        response=client.get('/api/characters/'+speech_character);response.raise_for_status();character=response.json()
        if not character.get('voice_revision_id'):
            report['local_speech']={'state':'not_measured','reason':'This NPC has no assigned voice.'};return report
        # Only version/voice IDs are used locally. Its profile and history are
        # never inserted into the neutral cloud request or saved report.
        speech_started=time.perf_counter();response=client.post(f'/api/characters/{speech_character}/voice-preview',json={'expected_character_version':character['version'],'voice_revision_id':character['voice_revision_id'],'text':value['text']});response.raise_for_status();job=response.json()
        deadline=time.monotonic()+660
        while job['state'] not in {'completed','failed','cancelled'}:
            if time.monotonic()>deadline:raise TimeoutError('Local voice preview timed out; inspect its job before explicitly retrying.')
            time.sleep(.15);response=client.get('/api/speech/jobs/'+job['id']);response.raise_for_status();job=response.json()
        report['measurements']['local_tts_seconds']=time.perf_counter()-speech_started
        report['local_speech']={'state':job['state'],'job_id':job['id'],'duration_seconds':job.get('metadata',{}).get('duration_seconds')}
        if measure_playback and job['state']=='completed':
            node=ROOT/'frontend/e2e/probe-playback.mjs'
            result=subprocess.run(['node',str(node),origin,job['id']],cwd=ROOT,capture_output=True,text=True,timeout=180,creationflags=0x08000000 if sys.platform=='win32' else 0)
            if result.returncode:report['playback']={'state':'not_measured','reason':'Browser playback probe failed; no physical audio quality claim.'}
            else:
                timing=json.loads(result.stdout);report['measurements']['first_playback_seconds']=max(0,timing['first_playback_epoch_ms']/1000-started_epoch);report['measurements']['browser_play_start_seconds']=timing['play_start_seconds'];report['playback']={'state':'played','measurement':'Browser playing event; physical output/intonation not verified.'}
    return report


def main():
    parser=argparse.ArgumentParser(description='Metadata by default; an explicit flag authorizes one neutral roleplay model request.')
    parser.add_argument('--url',default='http://127.0.0.1:3002');parser.add_argument('--connection',required=True,type=UUID);parser.add_argument('--model');parser.add_argument('--allow-billable',action='store_true');parser.add_argument('--language',choices=('pt-BR','en'),default='pt-BR')
    parser.add_argument('--speech-character',type=UUID,help='Optional assigned NPC voice used locally for the neutral reply. Adds a preview job, never conversation dialogue.')
    parser.add_argument('--measure-playback',action='store_true',help='Explicitly play the generated preview in a headless test browser and measure its playing event.')
    parser.add_argument('--report',type=Path,help='Optional local JSON measurements, never provider keys.')
    args=parser.parse_args();url=urlparse(args.url)
    if url.scheme!='http' or url.hostname not in {'127.0.0.1','localhost','::1'} or url.path or url.query or url.fragment or url.username or url.password:parser.error('Use the PC loopback HTTP origin only.')
    if args.allow_billable and not args.model:parser.error('--allow-billable requires an exact --model.')
    if (args.speech_character or args.measure_playback) and not args.allow_billable:parser.error('Speech/playback measurement requires the explicit generation flag.')
    if args.measure_playback and not args.speech_character:parser.error('--measure-playback requires --speech-character.')
    try:
        with httpx.Client(base_url=args.url,trust_env=False,follow_redirects=False,timeout=200) as client:report=run_probe(client,str(args.connection),args.model,allow_billable=args.allow_billable,speech_character=str(args.speech_character) if args.speech_character else None,measure_playback=args.measure_playback,language=args.language,origin=args.url)
        if args.report:args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2));return 0 if report['state'] in {'ready','metadata_only'} else 1
    except (httpx.HTTPError,ValueError,KeyError,TimeoutError,subprocess.TimeoutExpired):
        print('Probe did not complete. Inspect the PC connection or preview job; no generation was retried and no provider secret is printed.',file=sys.stderr);return 1


if __name__=='__main__':raise SystemExit(main())
