"""Finite real-loopback capture timings and owned-worker recovery validation."""
import argparse
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
from time import perf_counter,sleep
from uuid import uuid4

import httpx
import numpy as np
import soundfile as sf

from rpg_platform.config import ROOT,Settings
from rpg_platform.maintenance import gpu_info


def uid():return str(uuid4())


def run(repetitions,recovery_only=False,timings_only=False,local_only_network=False,network_only=False):
    base=Settings.load();folder=ROOT/'work'/('capture-path-'+uuid4().hex);folder.mkdir();assets=folder/'assets/input-audio';assets.mkdir(parents=True)
    with sqlite3.connect(base.data_dir/'platform.sqlite3') as db:
        assert db.execute('SELECT active_id FROM coordinator_state').fetchone()[0] is None,'Active real conversation: defer engine probes.'
        voice=copy.deepcopy(json.loads(db.execute('SELECT config_json FROM activations ORDER BY created_at DESC LIMIT 1').fetchone()[0])['voice'])
    raw=Path(voice['reference_path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==voice['reference_sha256'];reference=folder/'assets/voice-references/reference.wav';reference.parent.mkdir();reference.write_bytes(raw);voice['reference_path']=str(reference)
    (folder/'probe-config.json').write_text(json.dumps({'voice':voice}),'utf-8')
    en=ROOT/'work/segmentation-runtime-6a200b128bc3428d8189c06f791be44d/assets/input-audio/sequential.wav'
    pt=next(p for p in (ROOT/'work/portuguese-check-0d91a286e94b4a71a6ba484f80867abd/assets').rglob('*.wav') if hashlib.sha256(p.read_bytes()).hexdigest()=='ed7ac9bec6af05fe7781e3469d9bb104c16d0b64e0c5652ed2c5614c6657431a')
    sources={'en':en.read_bytes(),'pt-BR':pt.read_bytes()}
    for language,value in sources.items():(assets/('probe-'+language+'.wav')).write_bytes(value)
    samples,rate=sf.read(io.BytesIO(sources['en']),dtype='float32');long=io.BytesIO();sf.write(long,np.tile(samples,8)[:rate*55],rate,format='WAV',subtype='PCM_16');long=long.getvalue()
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    origin=f'http://127.0.0.1:{port}';key=secrets.token_urlsafe(32);env={**os.environ,'RPG_CAPTURE_PROBE_KEY':key};host=None;log=None;expected_guard_pids=set();client=httpx.Client(base_url=origin,headers={'x-probe-key':key},trust_env=False,timeout=240)
    if local_only_network:
        guard=folder/'network-guard';guard.mkdir();audit=folder/'network-audit.jsonl'
        (guard/'sitecustomize.py').write_text('''import ipaddress,json,os,socket,sys
def audit(operation,host):
    with open(os.environ['RPG_NETWORK_AUDIT'],'a',encoding='utf-8') as stream:stream.write(json.dumps({'pid':os.getpid(),'role':os.path.basename(sys.argv[0]),'operation':operation,'host':str(host)})+'\\n')
def allowed(host):
    if host is None or host in ('localhost','') or isinstance(host,bytes) and host==b'localhost':return True
    try:return ipaddress.ip_address(host.decode() if isinstance(host,bytes) else host).is_loopback
    except ValueError:return False
original_dns=socket.getaddrinfo;original_connect=socket.socket.connect;original_connect_ex=socket.socket.connect_ex
def dns(host,*args,**kwargs):
    if not allowed(host):audit('denied_dns',host);raise PermissionError('Isolated validation allows loopback DNS/connect only.')
    return original_dns(host,*args,**kwargs)
def connect(self,address):
    if self.family in (socket.AF_INET,socket.AF_INET6) and not allowed(address[0]):audit('denied_connect',address[0]);raise PermissionError('Isolated validation allows loopback DNS/connect only.')
    return original_connect(self,address)
def connect_ex(self,address):
    if self.family in (socket.AF_INET,socket.AF_INET6) and not allowed(address[0]):audit('denied_connect_ex',address[0]);raise PermissionError('Isolated validation allows loopback DNS/connect only.')
    return original_connect_ex(self,address)
socket.getaddrinfo=dns;socket.socket.connect=connect;socket.socket.connect_ex=connect_ex;socket.rpg_local_only=True;audit('guard_loaded','')
''','utf-8');env.update(PYTHONPATH=str(guard)+os.pathsep+env.get('PYTHONPATH',''),RPG_NETWORK_AUDIT=str(audit))
    report={'passed':False,'scope':'Actual loopback HTTP/ASGI/SQLite/files and installed local engines; reused synthetic EN/PT inputs. No enrolled/calibrated players, real-room recognition, physical echo/phone or sustained table claim. Empty-roster matching does not measure real calibrated profile scoring.','phase':'network' if network_only else 'recovery' if recovery_only else 'timings' if timings_only else 'all','repetitions_per_condition':1 if network_only else repetitions,'settings_changed':False,'configured_model':base.speaker_model,'speaker_threads':base.speaker_threads,'transcription_device':base.transcription_device,'gpu_before':gpu_info(),'conditions':{},'recovery':{},'limitations':['Polling every 20 ms, HTTP serialization and durable storage included in capture wall time; microphone/endpoint/browser playback excluded.','ASR baseline uses the same normalized source but excludes normalization/database costs. Component traces, not just difference of wall times, explain actual work.','Busy comparisons use independent finite Qwen/TTS operations; their stochastic durations/overlap are recorded, not assumed equal.','No held-out trials or speaker accuracy are inferred from repeated synthetic clips.']}
    def save(): (folder/'report.json').write_text(json.dumps(report,indent=2),'utf-8')
    def api(path,method='GET',body=None):
        response=client.request(method,path,json=body);response.raise_for_status();result=response.json()
        if local_only_network and path=='/probe/state':
            expected_guard_pids.add(result['host_pid'])
            for name in ('asr','speaker','speech'):
                if result[name]['metadata'].get('pid'):expected_guard_pids.add(result[name]['metadata']['pid'])
        return result
    def start():
        nonlocal host,log
        log=(folder/('host-'+uid()+'.log')).open('w',encoding='utf-8');host=subprocess.Popen([sys.executable,str(ROOT/'tools/capture_probe_host.py'),str(folder),str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=0x08000000)
        for _ in range(150):
            if host.poll() is not None:raise RuntimeError('Probe host exited; see local log.')
            try:
                result=api('/probe/state');assert result['root']==str(folder)
                if local_only_network:api('/probe/network-check','POST')
                return
            except httpx.TransportError:sleep(.1)
        raise TimeoutError('Probe host did not become ready.')
    def stop():
        nonlocal host,log
        if host is not None and host.poll() is None:
            try:api('/probe/shutdown','POST');host.wait(timeout=45)
            except Exception:
                if host.poll() is None:
                    subprocess.run(['taskkill.exe','/PID',str(host.pid),'/T','/F'],check=True,capture_output=True,creationflags=0x08000000);host.wait(timeout=15);report['forced_owned_host_cleanup']=True
        if log:log.close()
        host=None;log=None
    sequence=0;chain=uid();previous=None;activation=None;table=None;owner=uid();selection_sequence=0
    def activate(npc,conversation):
        nonlocal activation,selection_sequence,chain,previous
        selection_sequence+=1;activation=api('/api/coordinator/activate','POST',{'client_id':owner,'command_id':uid(),'selection_sequence':selection_sequence,'character_id':npc['id'],'conversation_id':conversation['id']});chain=uid();previous=None
        return activation
    def upload(raw,repair=None):
        nonlocal sequence,previous
        sequence+=1;info=sf.info(io.BytesIO(raw));capture={'table_session_id':table['id'],'sequence':sequence,'source':'upload','multi_speaker':True,'chain_id':chain,'previous_sequence':previous,'frame_clock':{'stream_id':uid(),'sample_rate':info.samplerate,'start_frame':0,'end_frame':info.frames}}
        if repair:capture['repair']={'recording_id':repair['id'],'reason':'FORBIDDEN_PROBE_REPAIR','confirm':True}
        response=client.post(f"/api/activations/{activation['id']}/recordings",params={'client_id':owner,'command_id':uid(),'capture':json.dumps(capture)},content=raw)
        if response.is_success:previous=sequence
        return response
    def capture(raw,repair=None):
        response=upload(raw,repair);response.raise_for_status();return response.json()
    def wait_recording(rid,timeout=180):
        until=perf_counter()+timeout
        while perf_counter()<until:
            state=api('/api/coordinator/state?client_id='+owner+'&recording_id='+rid);recording=next((r for r in state['recordings'] if r['id']==rid),None)
            if recording and recording['state'] in {'failed','review'}:return recording
            sleep(.02)
        raise TimeoutError('Recording did not finish: '+rid)
    def discard(recording):api(f"/api/activations/{activation['id']}/recordings/{recording['id']}/discard",'POST',{'client_id':owner})
    def settle(timeout=180):
        until=perf_counter()+timeout
        while perf_counter()<until:
            state=api('/probe/state')
            if not state['recording_tasks'] and not state['speaker_pending']:return state
            sleep(.05)
        raise TimeoutError('Actual source workers did not settle.')
    def wait_busy(name,timeout=10):
        until=perf_counter()+timeout
        while perf_counter()<until:
            state=api('/probe/state')
            if state[name]['busy'] and state[name]['pid'] and state[name]['returncode'] is None:return state
            sleep(.005)
        raise TimeoutError('No actual busy '+name+' fixture worker observed.')
    def reviewed(recording):
        assert recording['state']=='review',recording.get('error');analysis=recording['analysis'];words=analysis['transcript']['words'];ids=[i for s in analysis['draft']['utterances'] for i in s['word_ids']]
        assert ids==list(range(len(words))) and analysis['source_sha256']==hashlib.sha256(sources[language]).hexdigest()
        assert not any(s['decision'].get('suggested_selection') for s in analysis['draft']['utterances'])
        return analysis
    try:
        start();campaign=api('/api/campaigns','POST',{'name':'Isolated capture processing probes'});table=api(f"/api/campaigns/{campaign['id']}/table-sessions",'POST',{'title':'Synthetic source timing only'});api(f"/api/table-sessions/{table['id']}",'PUT',{'title':table['title'],'expected_version':1,'enabled':True})
        for language in (() if recovery_only else ('en','pt-BR')):
            npc=api(f"/api/campaigns/{campaign['id']}/characters",'POST',{'name':'Gundren '+language,'template_id':'gundren'});values={k:npc[k] for k in ('name','description','tags','favorite','draft_profile','response_overrides')};values.update(expected_version=npc['version'],response_overrides={'language':language});npc=api(f"/api/characters/{npc['id']}",'PUT',values);conversation=api(f"/api/characters/{npc['id']}/conversations",'POST',{'title':language+' timing'});activate(npc,conversation);api(f"/api/conversations/{conversation['id']}/reply-settings",'PUT',{'expected_version':0,'mode':'paused','close_ms':600})
            prepare=api('/probe/prepare/'+language,'POST')
            for mode in (('contended',) if network_only else ('idle','contended')):
                if mode=='contended':report.setdefault('speech_prepare',{})[language]=api('/probe/prepare-speech/'+language,'POST')
                rows=[]
                for repetition in range(1 if network_only else repetitions):
                    bg=api(f"/probe/contend/{activation['id']}/{language}",'POST') if mode=='contended' else None
                    baseline=api('/probe/baseline/'+language,'POST')
                    if bg:api('/probe/wait/'+bg['id'],'POST')
                    bg=api(f"/probe/contend/{activation['id']}/{language}",'POST') if mode=='contended' else None
                    before=api('/probe/state');started=perf_counter();recording=capture(sources[language]);result=wait_recording(recording['id']);seconds=perf_counter()-started;analysis=reviewed(result);after=api('/probe/state')
                    trace=[t for t in after['traces'] if t['start']>=before['at'] and t.get('end')]
                    background=api('/probe/wait/'+bg['id'],'POST') if bg else None
                    row={'repetition':repetition,'baseline_asr_seconds':baseline['seconds'],'capture_to_durable_review_seconds':seconds,'paired_wall_difference_seconds':seconds-baseline['seconds'],'words':len(analysis['transcript']['words']),'independent_matching_seconds':analysis['draft']['timings']['independent_matching_seconds'],'clean_crop_calls':len([t for t in trace if t['kind']=='embedding']),'trace':trace,'background':background,'source_sha256':analysis['source_sha256'],'normalized_sha256':analysis['normalized_sha256']};rows.append(row);discard(result)
                    report['conditions'][language+':'+mode]={'prepare_and_warm':prepare,'measurements':rows};save();print(json.dumps({'language':language,'mode':mode,'repetition':repetition,'capture_seconds':seconds,'asr_baseline':baseline['seconds'],'clean_crop_calls':row['clean_crop_calls']}),flush=True)
            api('/probe/release','POST')
        if not recovery_only:report['timings_passed']=True;save()
        if timings_only or network_only:report['passed']=True;return
        # Actual queue pressure: long source keeps real engines occupied while
        # later HTTP captures enter the same bounded recorder queue.
        language='en';npc=api(f"/api/campaigns/{campaign['id']}/characters",'POST',{'name':'Recovery fixture','template_id':'blank'});conversation=api(f"/api/characters/{npc['id']}/conversations",'POST',{'title':'Actual worker recovery'});activate(npc,conversation);api(f"/api/conversations/{conversation['id']}/reply-settings",'PUT',{'expected_version':0,'mode':'paused','close_ms':600});api('/probe/prepare/en','POST')
        first=capture(long);busy=wait_busy('asr');batch=[first,*[capture(long) for _ in range(3)]];filled=api('/probe/state');assert len(filled['recording_tasks'])==4,filled
        before_files={p.name for p in assets.iterdir()};rejected=upload(long);assert rejected.status_code==429,rejected.text;assert before_files=={p.name for p in assets.iterdir()}
        discard(batch[-1]);still=api('/probe/state');assert batch[-1]['id'] in still['recording_tasks'];rejected_after_discard=upload(long);assert rejected_after_discard.status_code==429,rejected_after_discard.text
        running=wait_busy('asr',30);killed_source=running['running_recording'];assert killed_source in {r['id'] for r in batch[:-1]}
        kill=api('/probe/kill/asr','POST');assert kill['was_busy'];failed=wait_recording(killed_source);assert failed['state']=='failed',failed;settled=settle();assert not settled['recording_tasks']
        for item in batch[:-1]:
            if item['id']!=killed_source:discard(wait_recording(item['id']))
        retried=api(f"/api/activations/{activation['id']}/recordings/{killed_source}/retry",'POST',{'client_id':owner});restored=wait_recording(killed_source);assert restored['state']=='review' and restored['id']==killed_source;assert restored['analysis']['source_sha256']==hashlib.sha256(long).hexdigest();discard(restored)
        report['recovery']['actual_queue_and_asr_crash']={'four_tasks_before_rejection':filled['recording_tasks'],'rejected_status':rejected.status_code,'rejected_upload_created_no_file':True,'discard_kept_actual_pending_task':True,'retry_after_discard_still_bounded':rejected_after_discard.status_code,'killed_owned_asr':kill,'failed_source_id':failed['id'],'recovered_same_source':True,'actual_asr_pid_changed':api('/probe/state')['asr']['pid']!=kill['pid']};save()
        # A dying CPU segmenter cannot discard otherwise valid ASR words.
        source=capture(long);wait_busy('speaker');killed=api('/probe/kill/speaker','POST');assert killed['was_busy'];fallback=wait_recording(source['id']);assert fallback['state']=='review' and fallback['analysis']['transcript']['words'];assert fallback['analysis']['diarization'].get('unavailable_reason');assert not any(s['decision'].get('suggested_selection') for s in fallback['analysis']['draft']['utterances']);discard(fallback)
        api('/api/speaker-engine/prepare','POST');warm=capture(sources['en']);warm=wait_recording(warm['id']);assert warm['state']=='review' and not warm['analysis']['diarization'].get('unavailable_reason');discard(warm)
        report['recovery']['actual_segmenter_crash']={'killed_owned_speaker':killed,'source_words_retained':len(fallback['analysis']['transcript']['words']),'manual_fallback':True,'no_identity_suggestion':True,'next_capture_recovered':True};save()
        # Keep a complete real-engine review across a real host restart. Its
        # accepted command is retried only after explicit resume, never on boot.
        source=wait_recording(capture(sources['en'])['id']);snapshot=source['analysis'];stop();start();state=api('/api/coordinator/state?client_id='+owner);assert state['activation'] is None
        activate(npc,conversation);state=api('/api/coordinator/state?client_id='+owner+'&recording_id='+source['id']);retained=next(r for r in state['recordings'] if r['id']==source['id']);assert retained['analysis']==snapshot
        members=[{'id':s['id'],'text':s['text'],'role':'gm_narration','source':{'recording_id':source['id'],'analysis_id':snapshot['id'],'word_ids':s['word_ids'],'review_confirmed':True}} for s in snapshot['draft']['utterances']];body={'client_id':owner,'command_id':uid(),'members':members};path=f"/api/activations/{activation['id']}/input-groups";accepted=api(path,'POST',body);assert accepted['input_group'];stop();start();known=api(path,'POST',body);assert known['id']==accepted['id'];counts=api('/probe/state')['counts'];assert counts['input_groups']==1 and counts['conversation_turns']==1 and counts['identity_events']==0 and counts['speaker_profiles']==0 and counts['npc_contacts']==0
        report['recovery']['host_restart_and_acceptance_ack']={'original_analysis_unchanged':True,'explicit_resume_required':True,'exact_accepted_command_replayed_after_second_restart':True,'single_group':counts['input_groups'],'no_name_or_profile':True};report['passed']=True
    except Exception as exc:
        report['error']=type(exc).__name__+': '+str(exc);raise
    finally:
        try:stop()
        finally:
            client.close();report['gpu_after_release']=gpu_info();report['fixture_host_stopped']=host is None
            if local_only_network:
                audit_path=folder/'network-audit.jsonl';events=[json.loads(line) for line in audit_path.read_text('utf-8').splitlines()] if audit_path.is_file() else [];loaded={e['pid'] for e in events if e['operation']=='guard_loaded'}
                roles={e['role']:sum(x.get('role')==e['role'] for x in events if x['operation']=='guard_loaded') for e in events if e['operation']=='guard_loaded' and e.get('role')};required={'capture_probe_host.py','speaker_runtime.py','transcription_runtime.py'}|({'speech_runtime.py'} if not recovery_only else set())
                report['network_boundary']={'scope':'Python DNS/connect/connect_ex loopback-only in isolated host and owned Python workers. System network and external LM Studio process unchanged; not a physical air-gap test.','known_processes_guarded':expected_guard_pids<=loaded,'known_pids':sorted(expected_guard_pids),'guard_loaded_pids':sorted(loaded),'guard_loaded_roles':roles,'denied_operations':[e for e in events if e['operation']!='guard_loaded'],'system_network_changed':False}
                if not expected_guard_pids or not expected_guard_pids<=loaded or not required<=roles.keys():report['passed']=False;report.setdefault('error','An actual Python host/worker role lacked the isolated network guard.')
            save();print(folder,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--repetitions',type=int,default=6);parser.add_argument('--local-only-network',action='store_true');phases=parser.add_mutually_exclusive_group();phases.add_argument('--timings-only',action='store_true');phases.add_argument('--recovery-only',action='store_true');phases.add_argument('--network-only',action='store_true');args=parser.parse_args()
    if not 3<=args.repetitions<=20:parser.error('Use 3–20 finite repeated probes per condition.')
    run(args.repetitions,args.recovery_only,args.timings_only,args.local_only_network or args.network_only,args.network_only)
