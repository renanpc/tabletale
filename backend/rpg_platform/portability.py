"""Versioned local packages, verified online backups and append-only imports."""
import base64
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import tempfile
from uuid import UUID
import zipfile
from . import __version__
from .database import Database, MIGRATIONS
from .library import LibraryError, identifier, timestamp

MAX_PACKAGE=512*1024*1024
TABLES=('campaigns','portraits','characters','profile_revisions','voice_assets','voice_presets','voice_revisions','speech_jobs','conversations','activations','conversation_turns','recordings','turn_audio_chunks','turn_attempts','turn_retries','conversation_summaries','interruption_commands','campaign_scenes','knowledge_entries','knowledge_revisions')
LEGACY_TABLES=TABLES
TABLES+=('campaign_players','player_characters','table_sessions','session_castings','npc_contacts')
TABLES_V9=TABLES
SPEAKER_TABLES=('speaker_profiles','speaker_enrollments','speaker_profile_revisions','speaker_probes','speaker_calibrations','speaker_clusters')
TABLES+=SPEAKER_TABLES
TABLES_V10=TABLES
TABLES+=('recording_speakers',)
TABLES_V11=TABLES
TABLES+=('input_corrections',)
TABLES_V12=TABLES
TABLES+=('npc_perception_rules','identity_events','identity_commands')
TABLES_V13=TABLES
TABLES+=('input_groups','input_group_members','identity_receipt_redactions')
TABLES_V14=TABLES
TABLES+=('recording_analyses','recording_group_sources')
TABLES_V15=TABLES
TABLES+=('capture_chains','capture_chain_links','source_recovery_events')
TABLES_V16=TABLES
TABLES+=('input_resolution_events','reply_source_snapshots','reply_delivery_events','conversation_reply_settings','turn_reply_controls')
TABLES_V17=TABLES
TABLES+=('microphone_streams','recording_frame_sources','frame_review_events','recording_frame_acceptances')
TABLES_V18=TABLES
TABLES+=('input_boundary_revisions',)
TABLES_V19=TABLES
TABLES+=('overlap_replacements',)
TABLES_V20=TABLES
TABLES+=('recorder_handoffs',)
TABLES_V21=TABLES
TABLES+=('capture_repair_intents','capture_recovery_reservations','capture_replacements')
TABLES_V25=TABLES
TABLES+=('recording_voice_tracks',)
TABLES_V26=TABLES
from .model_providers.packages import TABLES as MODEL_TABLES
TABLES+=MODEL_TABLES
JSON_COLUMNS={'tags_json','response_overrides_json','source_json','normalized_json','settings_json','snapshot_json','metadata_json','config_json','audio_json','envelope_json','context_json','source_ids_json','recipients_json','attribution_json'}
JSON_COLUMNS|={'embedding_json','quality_json','windows_json','sample_ids_json','profile_set_json','probe_ids_json','metrics_json'}
JSON_COLUMNS|={'capture_json','decision_json'}
JSON_COLUMNS|={'before_json','after_json','affected_turn_ids_json'}
JSON_COLUMNS|={'evidence_json','receipt_json','result_json'}
JSON_COLUMNS|={'delivery_json','public_json','minimized_receipt_json'}
JSON_COLUMNS|={'transcript_json','diarization_json','draft_json'}
JSON_COLUMNS|={'projection_json'}
JSON_COLUMNS|={'mapping_json'}
JSON_COLUMNS|={'source_snapshot_json'}
JSON_COLUMNS|={'original_snapshot_json'}
JSON_COLUMNS|={'proposed_group_json'}
JSON_COLUMNS|={'model_json'}
PATH_KEYS={'original_path','normalized_path','artifact_path','input_path','artifact'}
TEXT_KEYS={'text','title','name','description','profile','draft_profile','user_text','assistant_text','original_transcript','original_text','review_text','source_quote','provenance','change_note','label','reason','error','spoken_text','preview_text','written','spoken','context_summary','notes','player_label','character_name','value'}
TEXT_KEYS|={'quote','accepted_text','reference_text'}
TEXT_KEYS|={'source_text','original_text'}
TEXT_KEYS|={'request_id'}

def digest(data):return hashlib.sha256(data).hexdigest()

def safe_relative(value):
    if not isinstance(value,str) or '\\' in value or ':' in value or '\x00' in value:raise LibraryError(422,'Unsafe package path.')
    path=PurePosixPath(value)
    if path.is_absolute() or any(p in {'..','.'} for p in value.split('/')) or not path.parts:raise LibraryError(422,'Unsafe package path.')
    return path.as_posix()

def asset_path(root,relative):
    relative=safe_relative(relative)
    if not relative.startswith('assets/'):raise LibraryError(422,'Assets must stay under assets/.')
    root=Path(root).resolve();path=(root/relative).resolve()
    if not path.is_relative_to(root/'assets'):raise LibraryError(422,'Asset escapes the data directory.')
    return path

def pack(manifest,files):
    if sum(len(data) for data in files.values())>MAX_PACKAGE-1024*1024:raise LibraryError(413,'Package exceeds the 512 MiB portability limit. Export fewer characters or exclude derived audio.')
    manifest={**manifest,'format':'rpg-platform','format_version':1,'application_version':__version__,'schema_version':len(MIGRATIONS),'created_at':timestamp(),'files':{name:{'sha256':digest(data),'bytes':len(data)} for name,data in files.items()}}
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False));
        for name,data in files.items():archive.writestr(name,data)
    return output.getvalue()

def unpack(raw):
    if len(raw)>MAX_PACKAGE:raise LibraryError(413,'Package exceeds 512 MiB.')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos=archive.infolist();names=[i.filename for i in infos]
            if len(names)!=len(set(names)) or len(names)>20000:raise LibraryError(422,'Duplicate or excessive package members.')
            if sum(i.file_size for i in infos)>MAX_PACKAGE:raise LibraryError(413,'Expanded package exceeds 512 MiB.')
            for i in infos:
                safe_relative(i.filename)
                if ((i.external_attr>>16)&0o170000)==0o120000:raise LibraryError(422,'Package links are not supported.')
            manifest=json.loads(archive.read('manifest.json'))
            if manifest.get('format')!='rpg-platform' or manifest.get('format_version')!=1:raise LibraryError(422,'Unsupported package format.')
            if manifest.get('schema_version') not in set(range(8,len(MIGRATIONS)+1)):raise LibraryError(422,'Package schema differs from this release. Use a matching release to export it again.')
            declared=manifest.get('files',{})
            if set(names)!={'manifest.json',*declared}:raise LibraryError(422,'Package manifest members do not match.')
            files={}
            for name,meta in declared.items():
                data=archive.read(name)
                if len(data)!=meta['bytes'] or digest(data)!=meta['sha256']:raise LibraryError(422,'Package content hash mismatch.')
                files[name]=data
            return manifest,files
    except (zipfile.BadZipFile,KeyError,ValueError,TypeError,AttributeError,RuntimeError,UnicodeError,OverflowError) as exc:raise LibraryError(422,'Invalid or corrupt package.') from exc

def clean_json(value,key='',paths=None,ids=None):
    """Remap structured references; never rewrite transcript/profile prose."""
    paths=paths or {};ids=ids or {}
    if isinstance(value,dict):
        result={(ids.get(k,k) if key in {'casting_versions','frozen_introduction_subjects','subject_contacts'} else k):clean_json(v,k,paths,ids) for k,v in value.items() if k not in {'reference_path','audio_url'}}
        if value.get('reference_sha256'):result['reference_path']='assets/voice-references/'+value['reference_sha256']+'.wav'
        elif 'reference_sha256' in value:result['reference_path']=None
        return result
    if isinstance(value,list):return [clean_json(v,key,paths,ids) for v in value]
    if isinstance(value,str):
        if key in TEXT_KEYS:return value
        if key in PATH_KEYS:return paths.get(value,value)
        return ids.get(value,value)
    return value

class Portability:
    def __init__(self,library,root):self.library,self.root=library,Path(root).resolve()

    def _rows(self,db,campaign_id,character_id=None,include_biometrics=False):
        self.library._campaign(db,campaign_id)
        allrows={t:[dict(r) for r in db.execute('SELECT * FROM '+t)] for t in TABLES}
        chars={r['id'] for r in allrows['characters'] if r['campaign_id']==campaign_id and (not character_id or r['id']==character_id)}
        if character_id and character_id not in chars:raise LibraryError(404,'Character not found in campaign.')
        convs={r['id'] for r in allrows['conversations'] if r['character_id'] in chars}
        turns={r['id'] for r in allrows['conversation_turns'] if r['conversation_id'] in convs}
        activations={r['id'] for r in allrows['activations'] if r['conversation_id'] in convs}
        presets={r['voice_preset_id'] for r in allrows['characters'] if r['id'] in chars}
        # Keep historical voices referenced by immutable turn configurations/jobs.
        revs={r['voice_revision_id'] for r in allrows['speech_jobs'] if r['character_id'] in chars}
        revs|={r['voice_revision_id'] for r in allrows['conversations'] if r['id'] in convs}
        presets|={r['preset_id'] for r in allrows['voice_revisions'] if r['id'] in revs}
        if not character_id:presets|={r['id'] for r in allrows['voice_presets'] if r['campaign_id']==campaign_id}
        assets={r['asset_id'] for r in allrows['voice_revisions'] if r['preset_id'] in presets}
        portraits={r['portrait_id'] for r in allrows['characters'] if r['id'] in chars}
        active_knowledge={r['active_revision_id'] for r in allrows['knowledge_entries'] if r['campaign_id']==campaign_id}
        permitted=lambda r:r['visibility']=='common' or (r['visibility']=='selected' and character_id in json.loads(r['recipients_json']))
        entries={r['entry_id'] for r in allrows['knowledge_revisions'] if r['id'] in active_knowledge and (not character_id or permitted(r))}
        attributions=[json.loads(r['attribution_json']) for r in allrows['conversation_turns'] if r['id'] in turns and r['attribution_json']]
        corrections=[r for r in allrows['input_corrections'] if r['turn_id'] in turns]
        groups=[r for r in allrows['input_groups'] if r['turn_id'] in turns];group_ids={r['id'] for r in groups}
        members=[r for r in allrows['input_group_members'] if r['group_id'] in group_ids]
        attributions+=[json.loads(r['attribution_json']) for r in members if r['attribution_json']]
        attributions+=[value for r in corrections if (value:=json.loads(r['before_json']).get('attribution'))]
        scoped_recordings={r['id'] for r in allrows['recordings'] if r['conversation_id'] in convs}
        draft_decisions=[span.get('decision',{}) for r in allrows['recording_analyses'] if r['recording_id'] in scoped_recordings for span in json.loads(r['draft_json'])['utterances']]
        attributions+=[decision['preview'] for decision in draft_decisions if decision.get('preview')]
        casting_ids={r['private']['casting_id'] for r in attributions}
        session_ids={r['private']['session_id'] for r in attributions}
        # A third-party introduction can target a participant who did not speak.
        # Preserve its frozen casting reference in character-only packages too.
        selections=[]
        selections+=[decision['suggested_selection'] for decision in draft_decisions if decision.get('suggested_selection')]
        captures=[r for r in allrows['recording_speakers'] if r['activation_id'] in activations]
        selections+=[choice for r in captures if (choice:=json.loads(r['capture_json']).get('manual_speaker'))]
        for member in members:
            delivery=json.loads(member['delivery_json'])
            if delivery.get('introduction_subject'):selections.append(delivery['introduction_subject'])
        for selection in selections:
            casting_ids.add(selection.get('casting_id'));session_ids.add(selection['table_session_id'])
        session_ids|={r['table_session_id'] for r in captures}
        capture_previews=[json.loads(r['decision_json']).get('preview') for r in captures]
        capture_previews=[p for p in capture_previews if p]
        casting_ids|={p['private']['casting_id'] for p in capture_previews}
        contacts=[r for r in allrows['npc_contacts'] if r['npc_id'] in chars]
        player_ids={r['player_id'] for r in allrows['session_castings'] if r['id'] in casting_ids}
        pc_ids={r['player_character_id'] for r in contacts}|{r['player_character_id'] for r in allrows['session_castings'] if r['id'] in casting_ids}|{r['private']['player_character_id'] for r in attributions}
        pc_ids|={p['private']['player_character_id'] for p in capture_previews}
        selected={
            'campaigns':lambda r:r['id']==campaign_id,'portraits':lambda r:r['id'] in portraits,'characters':lambda r:r['id'] in chars,'profile_revisions':lambda r:r['character_id'] in chars,
            'voice_assets':lambda r:r['id'] in assets or (not character_id and r['campaign_id']==campaign_id),'voice_presets':lambda r:r['id'] in presets,'voice_revisions':lambda r:r['preset_id'] in presets,
            'speech_jobs':lambda r:r['character_id'] in chars,'conversations':lambda r:r['id'] in convs,'activations':lambda r:r['id'] in activations,'conversation_turns':lambda r:r['id'] in turns,
            'recordings':lambda r:r['conversation_id'] in convs,'turn_audio_chunks':lambda r:r['turn_id'] in turns,'turn_attempts':lambda r:r['turn_id'] in turns,'turn_retries':lambda r:r['turn_id'] in turns,
            'conversation_summaries':lambda r:r['conversation_id'] in convs,'interruption_commands':lambda r:r['activation_id'] in activations,'campaign_scenes':lambda r:r['campaign_id']==campaign_id,
            'knowledge_entries':lambda r:r['id'] in entries,'knowledge_revisions':lambda r:r['entry_id'] in entries and (not character_id or permitted(r)),
            'campaign_players':lambda r:r['campaign_id']==campaign_id and (not character_id or r['id'] in player_ids),
            'player_characters':lambda r:r['campaign_id']==campaign_id and (not character_id or r['id'] in pc_ids),
            'table_sessions':lambda r:r['campaign_id']==campaign_id and (not character_id or r['id'] in session_ids),
            'session_castings':lambda r:r['session_id'] in {s['id'] for s in allrows['table_sessions'] if s['campaign_id']==campaign_id} and (not character_id or r['id'] in casting_ids),
            'npc_contacts':lambda r:r['npc_id'] in chars}
        result={t:[r for r in allrows[t] if selected[t](r)] for t in TABLES_V9}
        result['recording_speakers']=[r for r in allrows['recording_speakers'] if r['activation_id'] in activations]
        result['input_corrections']=corrections
        result['input_groups']=groups;result['input_group_members']=members
        recording_ids={r['id'] for r in result['recordings']}
        result['recording_analyses']=[r for r in allrows['recording_analyses'] if r['recording_id'] in recording_ids]
        result['recording_voice_tracks']=[r for r in allrows['recording_voice_tracks'] if r['recording_id'] in recording_ids]
        result['recording_group_sources']=[r for r in allrows['recording_group_sources'] if r['group_id'] in group_ids]
        result['capture_chains']=[r for r in allrows['capture_chains'] if r['conversation_id'] in convs]
        result['capture_chain_links']=[r for r in allrows['capture_chain_links'] if r['recording_id'] in recording_ids]
        result['source_recovery_events']=[r for r in allrows['source_recovery_events'] if r['recording_id'] in recording_ids]
        result['input_resolution_events']=[r for r in allrows['input_resolution_events'] if r['source_turn_id'] in turns]
        result['reply_source_snapshots']=[r for r in allrows['reply_source_snapshots'] if r['reply_turn_id'] in turns]
        result['reply_delivery_events']=[r for r in allrows['reply_delivery_events'] if r['reply_turn_id'] in turns]
        result['conversation_reply_settings']=[r for r in allrows['conversation_reply_settings'] if r['conversation_id'] in convs]
        result['turn_reply_controls']=[r for r in allrows['turn_reply_controls'] if r['turn_id'] in turns]
        result['microphone_streams']=[r for r in allrows['microphone_streams'] if r['conversation_id'] in convs]
        for table in ('recording_frame_sources','frame_review_events','recording_frame_acceptances'):result[table]=[r for r in allrows[table] if r['recording_id'] in recording_ids]
        result['input_boundary_revisions']=[r for r in allrows['input_boundary_revisions'] if r['group_id'] in group_ids]
        result['overlap_replacements']=[r for r in allrows['overlap_replacements'] if r['original_group_id'] in group_ids and r['replacement_group_id'] in group_ids]
        result['recorder_handoffs']=[r for r in allrows['recorder_handoffs'] if r['conversation_id'] in convs]
        result['capture_repair_intents']=[r for r in allrows['capture_repair_intents'] if r['recording_id'] in recording_ids]
        result['capture_recovery_reservations']=[r for r in allrows['capture_recovery_reservations'] if r['conversation_id'] in convs]
        result['capture_replacements']=[r for r in allrows['capture_replacements'] if r['conversation_id'] in convs]
        result['identity_events']=[r for r in allrows['identity_events'] if r['npc_id'] in chars]
        event_ids={r['id'] for r in result['identity_events']}
        result['identity_receipt_redactions']=[r for r in allrows['identity_receipt_redactions'] if r['event_id'] in event_ids]
        # A listening NPC can know a name whose utterance was in another NPC's
        # conversation. A character package carries an explicit archived receipt
        # rather than exporting that other NPC's private conversation wholesale.
        archived=set()
        for event in list(result['identity_events']):
            reference=(event['contact_id'],event['source_turn_id'])
            if not event['source_turn_id'] or event['source_turn_id'] in turns or reference in archived:continue
            from .acquaintance import AcquaintanceStore
            current_revision=AcquaintanceStore.source_revision(db,event['source_turn_id'])
            if current_revision is None or event['source_revision']!=current_revision:continue
            archived.add(reference)
            result['identity_events'].append({**event,'id':identifier(),'kind':'source_deleted','evidence_json':json.dumps({'policy':'keep','reason':'Source is outside this NPC package; archived evidence receipt retained.'}),'receipt_json':'{}','supersedes_id':None,'event_key':event['id']+':scope-archive'})
        # Source dialogue outside this character's scope is never exported in
        # encounter receipts. Preserve only the exact name clause and its hash.
        from .identity_receipt_deletion import minimized_receipt
        for event in result['identity_events']:
            if not event['source_turn_id'] or event['source_turn_id'] in turns:continue
            encoded=minimized_receipt(event)
            if encoded is None:continue
            receipt=json.loads(event['receipt_json'])
            result['identity_receipt_redactions'].append({'event_id':event['id'],'source_turn_id':event['source_turn_id'],'source_conversation_id':receipt.get('conversation_id'),'policy':'keep','original_receipt_sha256':digest(event['receipt_json'].encode()),'minimized_receipt_json':encoded,'created_at':timestamp()})
            event['receipt_json']=encoded
        result['npc_perception_rules']=[r for r in allrows['npc_perception_rules'] if r['npc_id'] in chars]
        # A command receipt can include another NPC's private evidence. The
        # immutable events carry the history needed by character-only packages.
        result['identity_commands']=[r for r in allrows['identity_commands'] if r['campaign_id']==campaign_id and not character_id]
        for table in SPEAKER_TABLES:result[table]=[]
        if include_biometrics:
            if character_id:raise LibraryError(422,'Private biometric export is available only for a trusted campaign export.')
            result['speaker_profiles']=[r for r in allrows['speaker_profiles'] if r['campaign_id']==campaign_id]
            profile_ids={r['id'] for r in result['speaker_profiles']}
            result['speaker_enrollments']=[r for r in allrows['speaker_enrollments'] if r['campaign_id']==campaign_id]
            result['speaker_profile_revisions']=[r for r in allrows['speaker_profile_revisions'] if r['profile_id'] in profile_ids]
            result['speaker_probes']=[r for r in allrows['speaker_probes'] if r['campaign_id']==campaign_id]
            sessions={r['id'] for r in result['table_sessions']}
            for table in ('speaker_calibrations','speaker_clusters'):result[table]=[r for r in allrows[table] if r['session_id'] in sessions]
        for row in result['characters']:
            defaults=self.library.defaults(db)['preferences'];overrides=json.loads(row['response_overrides_json']);row['response_overrides_json']=json.dumps({**defaults,**{k:v for k,v in overrides.items() if v is not None}})
        for row in result['knowledge_revisions']:
            if row['source_turn_id'] not in turns:row.update(source_turn_id=None,source_quote='Evidence outside exported character scope; original source retained in source library.')
            if character_id and row['visibility']=='selected':row['recipients_json']=json.dumps([character_id])
        for row in result['portraits']:row['png']={'base64':base64.b64encode(row['png']).decode()}
        from .model_providers.packages import export_rows
        export_rows(result,allrows,campaign_id,chars,turns)
        return result

    def export(self,campaign_id,character_id=None,include_audio=True,include_biometrics=False):
        files={};missing=[];pathmap={}
        with self.library.transaction() as db:
            rows=self._rows(db,campaign_id,character_id,include_biometrics)
            for table,items in rows.items():
                for row in items:
                    for key,value in list(row.items()):
                        if key not in PATH_KEYS or not value:continue
                        path=asset_path(self.root,value)
                        source=table in {'voice_assets','speaker_enrollments','speaker_probes'}
                        if not path.is_file():
                            if source:raise LibraryError(410,'A source voice asset is missing. Repair it before exporting.')
                            missing.append(value);continue
                        if not source and not include_audio:missing.append(value);continue
                        data=path.read_bytes();name='assets/'+PurePosixPath(value).parts[1]+'/'+digest(data)+path.suffix.lower()
                        files[name]=data;pathmap[value]=name
            for items in rows.values():
                for row in items:
                    for key,value in list(row.items()):
                        if key in JSON_COLUMNS and value is not None:row[key]=json.dumps(clean_json(json.loads(value),paths=pathmap))
                        elif key in PATH_KEYS and value:row[key]=pathmap.get(value,value)
            files['records.json']=json.dumps(rows,ensure_ascii=False).encode()
        return pack({'kind':'character' if character_id else 'campaign','campaign_id':campaign_id,'character_id':character_id,'name':rows['characters'][0]['name'] if character_id else rows['campaigns'][0]['name'],'counts':{t:len(v) for t,v in rows.items()},'includes_biometrics':include_biometrics,'missing_or_excluded_derived_assets':missing},files)

    def validate_import(self,raw):
        manifest,files=unpack(raw)
        if manifest.get('kind') not in {'campaign','character'} or 'records.json' not in files:raise LibraryError(422,'Choose a campaign or character package, not a backup.')
        try:
            rows=json.loads(files['records.json'])
            if manifest['schema_version']==8:
                if set(rows)!=set(LEGACY_TABLES):raise ValueError('legacy tables')
                for table in set(TABLES_V9)-set(LEGACY_TABLES):rows[table]=[]
                for row in rows['conversation_turns']:
                    if 'attribution_json' in row:raise ValueError('legacy column')
                    row['attribution_json']=None
            if manifest['schema_version'] in {8,9}:
                if set(rows)!=set(TABLES_V9):raise ValueError('schema 9 tables')
                for table in SPEAKER_TABLES:rows[table]=[]
            if manifest['schema_version'] in {8,9,10}:
                if set(rows)!=set(TABLES_V10):raise ValueError('schema 10 tables')
                rows['recording_speakers']=[]
            if manifest['schema_version'] in {8,9,10,11}:
                if set(rows)!=set(TABLES_V11):raise ValueError('schema 11 tables')
                rows['input_corrections']=[]
            if manifest['schema_version'] in {8,9,10,11,12}:
                if set(rows)!=set(TABLES_V12):raise ValueError('schema 12 tables')
                for table in set(TABLES_V13)-set(TABLES_V12):rows[table]=[]
                for row in rows['npc_contacts']:row['perception_key']='base'
            if manifest['schema_version'] in {8,9,10,11,12,13}:
                if set(rows)!=set(TABLES_V13):raise ValueError('schema 13 tables')
                for table in set(TABLES_V14)-set(TABLES_V13):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14}:
                if set(rows)!=set(TABLES_V14):raise ValueError('schema 14 tables')
                for table in set(TABLES_V15)-set(TABLES_V14):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14,15}:
                if set(rows)!=set(TABLES_V15):raise ValueError('schema 15 tables')
                for table in set(TABLES_V16)-set(TABLES_V15):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14,15,16}:
                if set(rows)!=set(TABLES_V16):raise ValueError('schema 16 tables')
                for table in set(TABLES_V17)-set(TABLES_V16):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14,15,16,17}:
                if set(rows)!=set(TABLES_V17):raise ValueError('schema 17 tables')
                for table in set(TABLES_V18)-set(TABLES_V17):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14,15,16,17,18}:
                if set(rows)!=set(TABLES_V18):raise ValueError('schema 18 tables')
                for table in set(TABLES_V19)-set(TABLES_V18):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14,15,16,17,18,19}:
                if set(rows)!=set(TABLES_V19):raise ValueError('schema 19 tables')
                for table in set(TABLES_V20)-set(TABLES_V19):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14,15,16,17,18,19,20}:
                if set(rows)!=set(TABLES_V20):raise ValueError('schema 20 tables')
                for table in set(TABLES_V21)-set(TABLES_V20):rows[table]=[]
            if manifest['schema_version'] in {8,9,10,11,12,13,14,15,16,17,18,19,20,21}:
                if set(rows)!=set(TABLES_V21):raise ValueError('schema 21 tables')
                for table in set(TABLES_V25)-set(TABLES_V21):rows[table]=[]
            if manifest['schema_version']<=25:
                if set(rows)!=set(TABLES_V25):raise ValueError('schema 25 tables')
                rows['recording_voice_tracks']=[]
            if manifest['schema_version']<=26:
                if set(rows)!=set(TABLES_V26):raise ValueError('schema 26 tables')
                for table in MODEL_TABLES:rows[table]=[]
            if manifest['schema_version']<=22:
                for row in rows.get('table_sessions',[]):
                    if 'campaign_workspace' in row:raise ValueError('legacy workspace column')
                    row['campaign_workspace']=0
            if set(rows)!=set(TABLES) or any(not isinstance(v,list) for v in rows.values()):raise ValueError('tables')
            if manifest['schema_version']<24:
                for campaign in rows['campaigns']:
                    if 'language' in campaign:raise ValueError('legacy campaign language column')
                    candidates=sorted((r for r in rows['characters'] if r['campaign_id']==campaign['id']),key=lambda r:(bool(r['archived']),-__import__('datetime').datetime.fromisoformat(r['updated_at']).timestamp(),r['id']))
                    campaign['language']=next((v for r in candidates if (v:=json.loads(r['response_overrides_json']).get('language')) in ('en','pt-BR')),'en')
            if manifest['schema_version']<28:
                for character in rows['characters']:
                    if 'automatic_expression' in character:raise ValueError('legacy expression column')
                    character['automatic_expression']=1
            if len(rows['campaigns'])!=1 or sum(len(v) for v in rows.values())>100000:raise ValueError('records')
            for table,items in rows.items():
                with self.library.db.connect() as db:columns={r['name'] for r in db.execute('PRAGMA table_info('+table+')')}
                for row in items:
                    if set(row)!=columns:raise ValueError('columns')
                    for key,value in row.items():
                        if (key=='id' or key.endswith('_id')) and key not in {'template_id','model_id'} and value is not None:UUID(value)
                        if key in PATH_KEYS and value:
                            asset_path(self.root,value)
                            if table in {'voice_assets','speaker_enrollments','speaker_probes'} and value not in files:raise ValueError('missing source')
                        if key in JSON_COLUMNS and value is not None:json.loads(value)
            campaign=rows['campaigns'][0]['id'];characters={r['id']:r for r in rows['characters']}
            from .knowledge import KnowledgeInput
            for row in rows['knowledge_revisions']:
                values={k:row[k] for k in ('title','text','kind','classification','visibility','status','position','provenance','change_note')};values['recipients']=json.loads(row['recipients_json']);KnowledgeInput.model_validate(values)
                if any(cid not in characters or characters[cid]['campaign_id']!=campaign for cid in values['recipients']):raise ValueError('knowledge recipient')
            from .voice_models import VoiceSettings
            for row in rows['voice_revisions']:
                settings=VoiceSettings.model_validate_json(row['settings_json'])
                if row['asset_id'] is None and settings.engine!='kokoro':raise ValueError('reference-free voice must use the local preset engine')
                if settings.engine=='qwen3':
                    asset=next((a for a in rows['voice_assets'] if a['id']==row['asset_id']),None)
                    if not asset or not settings.reference_text or not settings.reference_text.strip() or settings.reference_text_sha256!=asset['normalized_sha256']:raise ValueError('Qwen reference transcript does not match its recording')
            for row in rows['voice_assets']:
                for prefix in ('original','normalized'):
                    if digest(files[row[prefix+'_path']])!=row[prefix+'_sha256']:raise ValueError('voice hash')
                if row['normalized_path']!='assets/voice-references/'+row['normalized_sha256']+'.wav':raise ValueError('normalized path')
                import soundfile as sf
                info=sf.info(io.BytesIO(files[row['normalized_path']]))
                if info.samplerate!=24000 or info.channels!=1 or info.frames<=0:raise ValueError('normalized audio')
            from .model_providers.packages import validate_rows
            validate_rows(rows)
            self._validate_speakers(rows,files,campaign)
            self._validate_identity(rows,campaign)
            self._validate_groups(rows,campaign)
            self._validate_boundaries(rows)
            from .overlap_replacements import validate_package
            validate_package(rows)
            from .recorder_handoffs import validate_package as validate_handoffs
            validate_handoffs(rows)
            from .capture_repairs import validate_package as validate_capture_repairs
            validate_capture_repairs(rows,files)
            self._validate_recordings(rows,files)
            self._validate_capture_chains(rows)
            self._validate_replies(rows)
            self._validate_frames(rows,files)
            for name in files:
                if name!='records.json':asset_path(self.root,name)
            # Validate relationships/schema/immutable constraints in a disposable DB.
            with tempfile.TemporaryDirectory(prefix='rpg-import-check-') as folder:
                test=Database(Path(folder)/'platform.sqlite3');test.migrate();self._insert(test,rows,{},{},validate=True)
                from .contact_relationships import events,edges_at
                with test.connect() as db:
                    for npc in characters:
                        links=events(db,npc)
                        for position in {e['position'] for e in links}:
                            try:edges_at(links,position)
                            except LibraryError as exc:raise ValueError('circular contact relationship') from exc
            return manifest,files,rows
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,sqlite3.Error,RuntimeError) as exc:raise LibraryError(422,'Package records fail schema, asset integrity or relationship validation.') from exc

    @staticmethod
    def _validate_boundaries(rows):
        from .boundary_revisions import lineage
        groups={r['id']:r for r in rows['input_groups']};corrections={r['id']:r for r in rows['input_corrections']}
        changes={(r['group_id'],r['revision']):r for r in rows['input_boundary_revisions']}
        def contributions(gid,revision):return [s for m in sorted((m for m in rows['input_group_members'] if m['group_id']==gid and m['revision']==revision),key=lambda m:m['position']) for s in json.loads(m['source_json'])['contributions']]
        for gid,group in groups.items():
            for revision in range(2,group['revision']+1):
                before=contributions(gid,revision-1);after=contributions(gid,revision);record=changes.get((gid,revision))
                changed=[(s['id'],s.get('source')) for s in before]!=[(s['id'],s.get('source')) for s in after]
                if changed and not record:raise ValueError('changed accepted boundaries lack lineage')
                if record:
                    correction=corrections[record['correction_id']]
                    if record['before_revision']!=revision-1 or correction['turn_id']!=group['turn_id'] or correction['revision']!=revision:raise ValueError('boundary correction scope')
                    try:expected=lineage(before,after)
                    except LibraryError as exc:raise ValueError('boundary word lineage') from exc
                    if json.loads(record['mapping_json'])!=expected:raise ValueError('boundary revision mapping')
        if any(record['group_id'] not in groups or record['revision']>groups[record['group_id']]['revision'] for record in rows['input_boundary_revisions']):raise ValueError('orphan boundary revision')

    @staticmethod
    def _validate_frames(rows,files):
        from .source_frames import pcm,word_dispositions
        streams={r['id']:r for r in rows['microphone_streams']};sources={r['recording_id']:r for r in rows['recording_frame_sources']};recordings={r['id']:r for r in rows['recordings']}
        activations={r['id']:r for r in rows['activations']};characters={r['id']:r for r in rows['characters']};sessions={r['id']:r for r in rows['table_sessions']}
        turns={r['id']:r for r in rows['conversation_turns']};analyses={r['id']:r for r in rows['recording_analyses']};captures={r['recording_id']:json.loads(r['capture_json']) for r in rows['recording_speakers']}
        events={r['id']:r for r in rows['frame_review_events']};accepted={r['recording_id']:r for r in rows['recording_frame_acceptances']};audio={}
        for stream in streams.values():
            active=activations[stream['activation_id']]
            if any(stream[k]!=active[k] for k in ('character_id','conversation_id','client_id')) or sessions[stream['table_session_id']]['campaign_id']!=characters[stream['character_id']]['campaign_id']:raise ValueError('frame stream scope')
        for rid,source in sources.items():
            recording=recordings[rid];stream=streams[source['stream_id']];clock={**source,'sample_rate':stream['sample_rate']};metadata=captures[rid];declared=metadata['frame_clock']
            if any(recording[k]!=stream[k] for k in ('character_id','conversation_id','client_id')) or metadata['table_session_id']!=stream['table_session_id'] or (metadata.get('origin_activation_id') or recording['activation_id'])!=stream['activation_id']:raise ValueError('frame source scope')
            if any(declared[k]!=clock[k] for k in ('stream_id','sample_rate','start_frame','end_frame')) or bool(declared.get('interrupted'))!=bool(source['interrupted']):raise ValueError('frame clock declaration')
            if not re.fullmatch('[a-f0-9]{64}',source['pcm_sha256']):raise ValueError('frame PCM hash')
            if recording['input_path'] in files:
                try:audio[rid]=pcm(files[recording['input_path']],clock)
                except LibraryError as exc:raise ValueError('frame PCM source') from exc
                if digest(audio[rid])!=source['pcm_sha256']:raise ValueError('frame PCM integrity')
        for rid,raw in audio.items():
            source=sources[rid]
            for oid,other in sources.items():
                if oid<=rid or oid not in audio or other['stream_id']!=source['stream_id']:continue
                left=max(source['start_frame'],other['start_frame']);right=min(source['end_frame'],other['end_frame'])
                if left<right and raw[(left-source['start_frame'])*2:(right-source['start_frame'])*2]!=audio[oid][(left-other['start_frame'])*2:(right-other['start_frame'])*2]:raise ValueError('frame overlap PCM differs')
        for event in events.values():
            source=sources[event['recording_id']];stream=streams[source['stream_id']];evidence=json.loads(event['evidence_json']);clock={k:source[k] for k in ('stream_id','start_frame','end_frame')};clock['sample_rate']=stream['sample_rate']
            if event['client_id']!=stream['client_id'] or evidence['clock']!=clock or evidence['analysis_id']!=event['analysis_id'] or not event['reason'].strip() or bool(evidence['interrupted'])!=bool(source['interrupted']):raise ValueError('frame review scope')
            intervals=[]
            for owner in evidence['owners']:
                oid=owner['recording_id'];other=sources[oid];binding=accepted[oid]
                if owner!={**other,'turn_id':binding['turn_id']} or other['stream_id']!=source['stream_id'] or binding['created_at']>event['created_at']:raise ValueError('frame owner evidence')
                left=max(source['start_frame'],other['start_frame']);right=min(source['end_frame'],other['end_frame'])
                if left>=right:raise ValueError('frame nonoverlap owner')
                intervals.append([left,right])
            if intervals!=evidence['overlap_intervals']:raise ValueError('frame overlap geometry')
            excluded,ambiguous=[],[]
            if event['analysis_id']:
                analysis=analyses[event['analysis_id']]
                if analysis['recording_id']!=event['recording_id']:raise ValueError('frame analysis scope')
                excluded,ambiguous=word_dispositions(clock,json.loads(analysis['transcript_json']),intervals)
            elif intervals:raise ValueError('frame review lacks word clock')
            if excluded!=evidence['excluded_word_ids'] or ambiguous!=evidence['ambiguous_word_ids']:raise ValueError('frame word exclusion proof')
        for rid,binding in accepted.items():
            recording=recordings[rid];source=sources[rid];turn=turns[binding['turn_id']]
            if recording['turn_id']!=turn['id'] or any(recording[k]!=turn[k] for k in ('character_id','conversation_id','client_id')):raise ValueError('accepted frame source scope')
            if binding['review_event_id']:
                if events[binding['review_event_id']]['recording_id']!=rid:raise ValueError('accepted frame review owner')
            elif source['interrupted'] or any(oid!=rid and sources[oid]['stream_id']==source['stream_id'] and sources[oid]['start_frame']<source['end_frame'] and sources[oid]['end_frame']>source['start_frame'] and owner['created_at']<binding['created_at'] for oid,owner in accepted.items()):raise ValueError('accepted reused frames lack review')
        for member in rows['input_group_members']:
            for contribution in json.loads(member['source_json'])['contributions']:
                source=contribution.get('source') or {};rid=source.get('recording_id');eid=source.get('frame_review_event_id')
                if rid not in accepted:
                    if eid:raise ValueError('unbound frame review')
                    continue
                if eid!=accepted[rid]['review_event_id']:raise ValueError('accepted frame review binding')
                if eid:
                    excluded=set(json.loads(events[eid]['evidence_json'])['excluded_word_ids']);ids=set(source['word_ids'])
                    if ids&excluded and (not ids<=excluded or contribution.get('audible') is not False):raise ValueError('audible reused words')

    @staticmethod
    def _validate_replies(rows):
        from .speaker_context import public_speaker,public_introductions
        turns={r['id']:r for r in rows['conversation_turns']};events={r['id']:r for r in rows['input_resolution_events']}
        contacts={r['public_ref']:r for r in rows['npc_contacts']}
        attempts={(r['turn_id'],r['attempt']) for r in rows['turn_attempts']}|{(r['id'],r['attempt']) for r in turns.values()}
        outputs={(r['turn_id'],r['attempt']):json.loads(r['snapshot_json']) for r in rows['turn_attempts']}
        outputs.update({(r['id'],r['attempt']):{**r,'config':json.loads(r['config_json'])} for r in turns.values()})
        revisions={tid:max([1]+[r['revision'] for r in rows['input_corrections'] if r['turn_id']==tid]) for tid in turns}
        for event in events.values():
            source=turns[event['source_turn_id']]
            if source['input_kind']=='reply_only' or not event['reason'].strip() or not 1<=event['source_revision']<=revisions[source['id']]:raise ValueError('resolution source')
        for snapshot in rows['reply_source_snapshots']:
            reply=turns[snapshot['reply_turn_id']];source=turns[snapshot['source_turn_id']]
            if any(reply[key]!=source[key] for key in ('character_id','conversation_id')) or (reply['id'],snapshot['reply_attempt']) not in attempts:raise ValueError('reply source scope')
            if source['input_kind']=='reply_only' or not 1<=snapshot['source_revision']<=revisions[source['id']] or (source['created_at'],source['id'])>(reply['created_at'],reply['id']):raise ValueError('reply source revision/order')
            if snapshot['source_resolution_id']:
                event=events[snapshot['source_resolution_id']]
                if event['source_turn_id']!=source['id'] or event['source_revision']!=snapshot['source_revision'] or event['kind']!='reopened':raise ValueError('reply resolution epoch')
            projection=json.loads(snapshot['projection_json'])
            if set(projection)!={'members','is_group'} or not 1<=len(projection['members'])<=32:raise ValueError('reply projection')
            for member in projection['members']:
                if set(member)-{'position','speaker','text','accepted_introductions','unresolved_introductions','simultaneous_groups'} or not isinstance(member['text'],str):raise ValueError('reply public member')
                simultaneous=member.get('simultaneous_groups',[])
                if not isinstance(simultaneous,list) or len(simultaneous)>8 or any(not isinstance(value,str) or not (re.fullmatch(r'overlap-[1-8]',value) or re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',value)) for value in simultaneous):raise ValueError('reply simultaneous evidence')
                speaker=member['speaker']
                if public_speaker(speaker)!=speaker:raise ValueError('reply private identity')
                if speaker.get('contact_ref') and contacts[speaker['contact_ref']]['npc_id']!=reply['character_id']:raise ValueError('reply contact scope')
                for key in ('accepted_introductions','unresolved_introductions'):
                    claims=member.get(key,[])
                    if public_introductions(claims,key=='accepted_introductions')!=claims:raise ValueError('reply private claim')
                    for claim in claims:
                        if claim.get('contact_ref') and contacts[claim['contact_ref']]['npc_id']!=reply['character_id']:raise ValueError('reply claim scope')
        for event in rows['reply_delivery_events']:
            output=outputs[(event['reply_turn_id'],event['reply_attempt'])];evidence=json.loads(event['evidence_json'])
            if evidence.get('text_sha256')!=digest(output['assistant_text'].encode()) or not output['assistant_text'].strip():raise ValueError('reply delivery text')
            if event['kind']=='text_available':
                if output['config'].get('voice_revision_id'):raise ValueError('reply text availability')
            else:
                chunks=sorted((r for r in rows['turn_audio_chunks'] if r['turn_id']==event['reply_turn_id'] and r['attempt']==event['reply_attempt']),key=lambda r:r['sequence'])
                if not output['config'].get('voice_revision_id') or not chunks or evidence.get('chunk_ids')!=[r['id'] for r in chunks] or not all(r['playback_complete'] for r in chunks):raise ValueError('reply heard evidence')
                from .speech_delivery import streams_complete
                if not streams_complete(chunks):raise ValueError('incomplete streamed sentence evidence')
                cursor=0
                for chunk in chunks:
                    envelope=json.loads(chunk['envelope_json']);end=envelope.get('text_end')
                    if envelope.get('text_start')!=cursor or not isinstance(end,int) or end<cursor or envelope.get('text')!=output['assistant_text'][cursor:end]:raise ValueError('reply heard coverage')
                    cursor=end
                if cursor!=len(output['assistant_text']):raise ValueError('reply heard remainder')

    @staticmethod
    def _validate_capture_chains(rows):
        chains={r['id']:r for r in rows['capture_chains']};recordings={r['id']:r for r in rows['recordings']};activations={r['id']:r for r in rows['activations']}
        characters={r['id']:r for r in rows['characters']};sessions={r['id']:r for r in rows['table_sessions']};captures={r['recording_id']:r for r in rows['recording_speakers']}
        links={r['recording_id']:r for r in rows['capture_chain_links']};events={r['id']:r for r in rows['source_recovery_events']}
        for chain in chains.values():
            active=activations[chain['activation_id']]
            if any(chain[key]!=active[key] for key in ('character_id','conversation_id','client_id')) or sessions[chain['table_session_id']]['campaign_id']!=characters[chain['character_id']]['campaign_id']:raise ValueError('capture chain scope')
        for link in links.values():
            recording=recordings[link['recording_id']];chain=chains[link['chain_id']];capture=captures[recording['id']];metadata=json.loads(capture['capture_json'])
            if any(recording[key]!=chain[key] for key in ('character_id','conversation_id','client_id')):raise ValueError('capture link owner')
            if metadata.get('chain_id')!=chain['id'] or metadata.get('previous_sequence')!=link['previous_sequence'] or capture['capture_sequence']!=link['capture_sequence']:raise ValueError('capture link evidence')
            if (metadata.get('origin_activation_id') or capture['activation_id'])!=chain['activation_id']:raise ValueError('capture original activation')
        for event in events.values():
            recording=recordings[event['recording_id']];link=links.get(recording['id']);context=json.loads(event['context_json'])
            if event['client_id']!=recording['client_id'] or event['chain_id']!=(link['chain_id'] if link else None):raise ValueError('recovery scope')
            if context.get('conversation_id')!=recording['conversation_id'] or context.get('character_id')!=recording['character_id']:raise ValueError('recovery evidence scope')
        for member in rows['input_group_members']:
            for contribution in json.loads(member['source_json'])['contributions']:
                source=contribution.get('source') or {};event_id=source.get('recovery_event_id')
                if event_id:
                    event=events[event_id]
                    if event['recording_id']!=source['recording_id'] or event['kind'] not in {'late_as_current','legacy_order_confirmed'}:raise ValueError('accepted recovery binding')

    @staticmethod
    def _validate_recordings(rows,files):
        from .capture_choices import validate_package_choices
        validate_package_choices(rows)
        from .utterance_alignment import align_utterances
        from .table_models import AttributionSelection
        recordings={r['id']:r for r in rows['recordings']};analyses={r['id']:r for r in rows['recording_analyses']};groups={r['id']:r for r in rows['input_groups']}
        characters={r['id']:r for r in rows['characters']};sessions={r['id']:r for r in rows['table_sessions']};castings={r['id']:r for r in rows['session_castings']};players={r['id']:r for r in rows['campaign_players']};pcs={r['id']:r for r in rows['player_characters']};contacts={r['public_ref']:r for r in rows['npc_contacts']}
        bindings={r['recording_id']:r for r in rows['recording_group_sources']}
        tracks={r['id']:r for r in rows['recording_voice_tracks']}
        for track in tracks.values():
            analysis=analyses.get(track['analysis_id'])
            if not analysis or analysis['recording_id']!=track['recording_id'] or track['channel'] not in (0,1):raise ValueError('separated track owner')
            if not 0<=track['start_sample']<track['end_sample']<=json.loads(analysis['transcript_json'])['sample_count'] or not re.fullmatch('[a-f0-9]{64}',track['sha256']):raise ValueError('separated track clock/hash')
            if track['normalized_path'] in files:
                import soundfile as sf
                raw=files[track['normalized_path']];info=sf.info(io.BytesIO(raw))
                if digest(raw)!=track['sha256'] or info.samplerate!=16000 or info.channels!=1 or info.frames!=track['end_sample']-track['start_sample']:raise ValueError('separated track artifact')
        for analysis in analyses.values():
            if analysis['recording_id'] not in recordings:raise ValueError('analysis recording')
            if not re.fullmatch('[a-f0-9]{64}',analysis['source_sha256']):raise ValueError('analysis source hash')
            align_utterances(json.loads(analysis['transcript_json']),json.loads(analysis['diarization_json']))
            transcript=json.loads(analysis['transcript_json']);draft=json.loads(analysis['draft_json'])
            for word in transcript['words']:
                if word.get('source_track_id'):
                    track=tracks.get(word['source_track_id'])
                    if not track or track['analysis_id']!=analysis['id'] or word.get('overlap_group_id')!=track['overlap_group_id'] or not track['start_sample']<=word['start_sample']<=word['end_sample']<=track['end_sample']:raise ValueError('separated word provenance')
            ids=[i for span in draft['utterances'] for i in span['word_ids']]
            if ids!=list(range(len(transcript['words']))) or draft['source_word_count']!=len(ids):raise ValueError('recording draft word ownership')
            npc=recordings[analysis['recording_id']]['character_id'];campaign=characters[npc]['campaign_id']
            for span in draft['utterances']:
                decision=span.get('decision',{});selection=decision.get('suggested_selection');preview=decision.get('preview')
                if selection:
                    AttributionSelection.model_validate(selection)
                    if sessions[selection['table_session_id']]['campaign_id']!=campaign or selection.get('casting_id') and castings[selection['casting_id']]['session_id']!=selection['table_session_id']:raise ValueError('analysis hint scope')
                if preview:
                    private=preview['private'];public=preview['public']
                    if private.get('player_id') and players[private['player_id']]['campaign_id']!=campaign or private.get('player_character_id') and pcs[private['player_character_id']]['campaign_id']!=campaign:raise ValueError('analysis private hint owner')
                    if public.get('contact_ref') and contacts[public['contact_ref']]['npc_id']!=npc:raise ValueError('analysis public hint owner')
            original=recordings[analysis['recording_id']]['input_path'];normalized=analysis['normalized_path']
            if original in files and digest(files[original])!=analysis['source_sha256']:raise ValueError('recording source hash')
            if normalized and normalized in files:
                import soundfile as sf
                if digest(files[normalized])!=analysis['normalized_sha256']:raise ValueError('recording normalized hash')
                info=sf.info(io.BytesIO(files[normalized]))
                if info.samplerate!=16000 or info.channels!=1 or info.frames!=transcript['sample_count']:raise ValueError('recording normalized clock')
        for binding in bindings.values():
            recording=recordings[binding['recording_id']];analysis=analyses[binding['analysis_id']];group=groups[binding['group_id']]
            if analysis['recording_id']!=recording['id'] or recording['turn_id']!=group['turn_id'] or recording['state']!='submitted':raise ValueError('recording group binding')
            if any(recording[key]!=group[key] for key in ('character_id','conversation_id','client_id')):raise ValueError('recording group scope')
        for group in groups.values():
            members=[r for r in rows['input_group_members'] if r['group_id']==group['id']]
            for revision in {m['revision'] for m in members}:
                sources={}
                for member in sorted((m for m in members if m['revision']==revision),key=lambda m:m['position']):
                    for contribution in json.loads(member['source_json'])['contributions']:
                        source=contribution.get('source')
                        if not source:continue
                        binding=bindings[source['recording_id']]
                        if binding['group_id']!=group['id'] or binding['analysis_id']!=source['analysis_id']:raise ValueError('group word binding')
                        sources.setdefault(source['analysis_id'],[]).extend(source['word_ids'])
                for aid,ids in sources.items():
                    if ids!=list(range(len(json.loads(analyses[aid]['transcript_json'])['words']))):raise ValueError('group word ownership')

    @staticmethod
    def _validate_groups(rows,campaign):
        from .conversation_models import GroupMember
        turns={r['id']:r for r in rows['conversation_turns']};groups={r['id']:r for r in rows['input_groups']}
        contacts={r['public_ref']:r for r in rows['npc_contacts']};contact_ids={r['id']:r for r in rows['npc_contacts']}
        chars={r['id']:r for r in rows['characters']};convs={r['id']:r for r in rows['conversations']};activations={r['id']:r for r in rows['activations']}
        players={r['id']:r for r in rows['campaign_players']};sessions={r['id']:r for r in rows['table_sessions']};castings={r['id']:r for r in rows['session_castings']}
        recordings={r['id']:r for r in rows['recordings']};analyses={r['id']:r for r in rows['recording_analyses']}
        def selection_scope(selection):
            if not selection:return
            if sessions[selection['table_session_id']]['campaign_id']!=campaign:raise ValueError('group selection campaign')
            if selection.get('casting_id') and castings[selection['casting_id']]['session_id']!=selection['table_session_id']:raise ValueError('group casting table')
            reviewed=selection.get('unidentified_source')
            if reviewed:
                analysis=analyses.get(reviewed['analysis_id']);recording=recordings.get(selection.get('unidentified_id'));ids=reviewed['word_ids']
                if not analysis or not recording or analysis['recording_id']!=recording['id'] or recording['character_id']!=group['character_id'] or not ids or ids!=list(range(ids[0],ids[-1]+1)) or ids[0]<0 or ids[-1]>=len(json.loads(analysis['transcript_json'])['words']):raise ValueError('unidentified phrase source scope')
        for group in groups.values():
            turn=turns[group['turn_id']];activation=activations[group['activation_id']]
            if chars[group['character_id']]['campaign_id']!=campaign or convs[group['conversation_id']]['character_id']!=group['character_id']:raise ValueError('group campaign')
            for key in ('character_id','conversation_id','activation_id','client_id','command_id','request_hash'):
                if group[key]!=turn[key]:raise ValueError('group turn scope')
            if activation['conversation_id']!=group['conversation_id'] or activation['client_id']!=group['client_id']:raise ValueError('group activation scope')
            all_members=[m for m in rows['input_group_members'] if m['group_id']==group['id']]
            revisions={m['revision'] for m in all_members}
            if revisions!=set(range(1,group['revision']+1)):raise ValueError('group revisions')
            for revision in revisions:
                ordered=sorted((m for m in all_members if m['revision']==revision),key=lambda m:m['position'])
                if not 1<=len(ordered)<=32 or [m['position'] for m in ordered]!=list(range(len(ordered))):raise ValueError('group order')
                if sum(len(m['user_text'])+1 for m in ordered)>8000:raise ValueError('group text budget')
                source_ids=[]
                for member in ordered:
                    UUID(member['member_key'])
                    if not member['user_text'].strip():raise ValueError('group empty text')
                    source=json.loads(member['source_json'])['contributions']
                    if not 1<=len(source)<=32:raise ValueError('group source count')
                    for item in source:
                        GroupMember.model_validate(item);source_ids.append(item['id']);selection_scope(item.get('attribution'));selection_scope(item.get('introduction_subject'))
                        selection=item.get('attribution') or {};reviewed=selection.get('unidentified_source');word_source=item.get('source') or {}
                        if reviewed and (selection.get('unidentified_span_id')!=item['id'] or selection['unidentified_id']!=word_source.get('recording_id') or reviewed['analysis_id']!=word_source.get('analysis_id') or reviewed['word_ids']!=word_source.get('word_ids')):raise ValueError('unidentified phrase word ownership')
                    public=json.loads(member['public_json']);actor=json.loads(member['attribution_json']) if member['attribution_json'] else None
                    if public.get('role') not in {'player_character','gm_narration','out_of_character'}:raise ValueError('group role')
                    reference=public.get('contact_ref')
                    if reference and contacts[reference]['npc_id']!=group['character_id']:raise ValueError('group public contact owner')
                    if actor:
                        private=actor['private'];selection_scope(actor.get('selection'))
                        if private.get('player_id') and players[private['player_id']]['campaign_id']!=campaign:raise ValueError('group private player owner')
                        if private.get('contact_id') and contact_ids[private['contact_id']]['npc_id']!=group['character_id']:raise ValueError('group private contact owner')
                    delivery=json.loads(member['delivery_json']);selection_scope(delivery.get('introduction_subject'))
                    if any(chars[npc]['campaign_id']!=campaign for npc in delivery.get('listeners',[])):raise ValueError('group listener campaign')
                if len(set(source_ids))!=len(source_ids):raise ValueError('duplicate group source')
                if revision==group['revision'] and turn['user_text']!='\n'.join(m['user_text'] for m in ordered):raise ValueError('group canonical transcript')
        if any(m['group_id'] not in groups for m in rows['input_group_members']):raise ValueError('orphan group member')

    @staticmethod
    def _validate_identity(rows,campaign):
        characters={r['id']:r for r in rows['characters']};contacts={r['id']:r for r in rows['npc_contacts']};sessions={r['id']:r for r in rows['table_sessions']};events={r['id']:r for r in rows['identity_events']}
        for contact in contacts.values():
            if contact['campaign_id']!=campaign or characters[contact['npc_id']]['campaign_id']!=campaign:raise ValueError('contact campaign')
        for event in events.values():
            npc=event['npc_id'];contact=contacts.get(event['contact_id'])
            if npc not in characters or event['campaign_id']!=campaign or contact and contact['npc_id']!=npc:raise ValueError('identity owner')
            if event['contact_id'] and not contact:raise ValueError('identity contact')
            claim=json.loads(event['evidence_json'])
            if event['kind'] in {'contact_link','contact_unlink'}:
                target=contacts.get(claim.get('target_contact_id'))
                if not contact or not target or target['npc_id']!=npc or target['id']==contact['id']:raise ValueError('contact link ownership')
            if event['supersedes_id']:
                previous=events[event['supersedes_id']]
                if previous['npc_id']!=npc or previous['contact_id']!=event['contact_id']:raise ValueError('identity supersession')
                if event['kind']=='contact_unlink' and (previous['kind']!='contact_link' or event['position']<previous['position']):raise ValueError('identity split')
        for rule in rows['npc_perception_rules']:
            if rule['npc_id'] not in characters or sessions[rule['session_id']]['campaign_id']!=campaign:raise ValueError('perception owner')
        for redaction in rows['identity_receipt_redactions']:
            event=events[redaction['event_id']]
            if event['source_turn_id']!=redaction['source_turn_id'] or json.loads(event['receipt_json'])!=json.loads(redaction['minimized_receipt_json']):raise ValueError('receipt minimization provenance')
            receipt=json.loads(redaction['minimized_receipt_json'])
            if not receipt.get('minimal_deleted_source') or not re.fullmatch('[a-f0-9]{64}',redaction['original_receipt_sha256']):raise ValueError('receipt minimization audit')

    @staticmethod
    def _validate_speakers(rows,files,campaign):
        from .speaker_catalog import MODELS,model_identity
        from .speaker_matching import unit_vector
        import soundfile as sf
        models={model_identity(key):value['dimension'] for key,value in MODELS.items()}
        players={r['id']:r for r in rows['campaign_players']}
        sessions={r['id']:r for r in rows['table_sessions']}
        samples={r['id']:r for r in rows['speaker_enrollments']}
        profiles={r['id']:r for r in rows['speaker_profiles']}
        revisions={r['id']:r for r in rows['speaker_profile_revisions']}
        for table,folder in [('speaker_enrollments','speaker-enrollment'),('speaker_probes','speaker-validation')]:
            for row in rows[table]:
                if row['campaign_id']!=campaign or models.get(row['model_id'])!=row['dimension']:raise ValueError('speaker model scope')
                player=players.get(row.get('player_id') or row.get('expected_player_id'))
                if (table=='speaker_enrollments' or row['expected_player_id']) and (not player or player['campaign_id']!=campaign):raise ValueError('speaker player scope')
                if table=='speaker_probes' and (row['session_id'] not in sessions or sessions[row['session_id']]['campaign_id']!=campaign):raise ValueError('speaker table scope')
                if any(not row[key].startswith('assets/'+folder+'/') for key in ('original_path','normalized_path')):raise ValueError('speaker asset folder')
                if digest(files[row['normalized_path']])!=row['sha256']:raise ValueError('speaker hash')
                info=sf.info(io.BytesIO(files[row['normalized_path']]))
                if info.samplerate!=16000 or info.channels!=1 or not 1.5<=info.duration<=30:raise ValueError('speaker normalized audio')
                unit_vector(json.loads(row['embedding_json']),row['dimension'])
                if table=='speaker_probes':
                    for vector in json.loads(row['windows_json']):unit_vector(vector,row['dimension'])
        for revision in revisions.values():
            profile=profiles.get(revision['profile_id']);ids=json.loads(revision['sample_ids_json'])
            if not profile or models.get(revision['model_id'])!=revision['dimension'] or len(set(ids))!=len(ids) or not 3<=len(ids)<=20:raise ValueError('speaker revision')
            if any(rid not in samples or samples[rid]['player_id']!=profile['player_id'] or samples[rid]['model_id']!=revision['model_id'] for rid in ids):raise ValueError('speaker revision samples')
        for profile in profiles.values():
            if profile['campaign_id']!=campaign or profile['player_id'] not in players:raise ValueError('speaker profile scope')
            if profile['active_revision_id'] and (profile['active_revision_id'] not in revisions or revisions[profile['active_revision_id']]['profile_id']!=profile['id']):raise ValueError('speaker active revision')
        for cluster in rows['speaker_clusters']:
            if cluster['session_id'] not in sessions or cluster['model_id'] not in models:raise ValueError('speaker cluster scope')
            unit_vector(json.loads(cluster['embedding_json']),models[cluster['model_id']])

    def preview(self,raw):
        manifest,files,rows=self.validate_import(raw)
        collisions=0
        with self.library.db.connect() as db:
            for table,items in rows.items():
                if items and 'id' in items[0]:collisions+=sum(bool(db.execute('SELECT 1 FROM '+table+' WHERE id=?',(r['id'],)).fetchone()) for r in items)
        return {'sha256':digest(raw),'kind':manifest['kind'],'name':manifest['name'],'counts':{t:len(v) for t,v in rows.items()},'asset_count':len(files)-1,'collisions':collisions,'policy':'Import as a new campaign with fresh identities; existing records are never overwritten.','missing_or_excluded_derived_assets':manifest.get('missing_or_excluded_derived_assets',[])}

    def _insert(self,database,rows,ids,pathmap,validate=False,receipt=None):
        with database.connect() as db:
            db.execute('BEGIN IMMEDIATE');db.execute('PRAGMA defer_foreign_keys=ON')
            try:
                for table,items in rows.items():
                    for original in items:
                        row={}
                        for key,value in original.items():
                            if table=='portraits' and key=='png':value=base64.b64decode(value['base64'],validate=True)
                            elif key in JSON_COLUMNS and value is not None:value=json.dumps(clean_json(json.loads(value),paths=pathmap,ids=ids))
                            elif key in PATH_KEYS and value:value=pathmap.get(value,value)
                            elif key=='event_key':value=':'.join(ids.get(part,part) for part in value.split(':'))
                            elif key in {'perception_key','subject_key','member_key'}:value=ids.get(value,value)
                            elif key.endswith('_id') or key in {'id','public_ref'}:value=ids.get(value,value)
                            row[key]=value
                        if not validate:
                            if table=='model_connections':row.update(enabled=0,managed=0)
                            if table=='model_selections':row.update(managed=0)
                            if table=='activations':row.update(state='obsolete',error='Imported history; resume explicitly.')
                            if table in {'conversation_turns','speech_jobs','recordings'} and row['state'] in {'queued','preparing','transcribing','generating','synthesizing'}:row.update(state='failed',error='Imported unfinished operation. Retry explicitly.')
                        keys=list(row);db.execute('INSERT INTO '+table+' ('+','.join(keys)+') VALUES ('+','.join('?' for _ in keys)+')',[row[k] for k in keys])
                from .identity_receipt_deletion import minimize_missing_in_db
                minimize_missing_in_db(db)
                if db.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('foreign keys')
                if receipt:db.execute('INSERT INTO package_imports VALUES (?,?,?,?)',(receipt['id'],receipt['sha256'],json.dumps(receipt['result']),timestamp()))
                db.execute('COMMIT')
            except BaseException:db.execute('ROLLBACK');raise

    def apply_import(self,raw,expected_sha,command=None):
        if digest(raw)!=expected_sha:raise LibraryError(409,'Package changed after preview. Preview it again.')
        if command:
            with self.library.db.connect() as db:known=db.execute('SELECT * FROM package_imports WHERE id=?',(command,)).fetchone()
            if known:
                if known['sha256']!=expected_sha:raise LibraryError(409,'Import identity already used for another package.')
                return json.loads(known['result_json'])
        manifest,files,rows=self.validate_import(raw);ids={}
        # Remap identifiers in structured data, including client/command/chunk IDs.
        def collect(value,key=''):
            if key in TEXT_KEYS:return
            if key=='event_key' and isinstance(value,str):
                for part in value.split(':'):collect(part,'id')
                return
            if isinstance(value,dict):
                for k,v in value.items():collect(v,k)
            elif isinstance(value,list):
                for v in value:collect(v,key)
            elif isinstance(value,str):
                try:UUID(value);ids.setdefault(value,identifier())
                except ValueError:pass
        for items in rows.values():
            for row in items:
                for key,value in row.items():
                    if key in JSON_COLUMNS and value is not None:collect(json.loads(value))
                    else:collect(value,key)
        for name,data in files.items():
            if name=='records.json':continue
            path=asset_path(self.root,name);path.parent.mkdir(parents=True,exist_ok=True)
            if path.exists() and digest(path.read_bytes())!=digest(data):raise LibraryError(409,'Existing asset content differs; import was not applied.')
            if not path.exists():
                temporary=path.with_name(identifier()+'.tmp');temporary.write_bytes(data);temporary.replace(path)
        result={'campaign_id':ids[rows['campaigns'][0]['id']],'character_ids':[ids[r['id']] for r in rows['characters']],'imported':True}
        self._insert(self.library.db,rows,ids,{},receipt={'id':command,'sha256':expected_sha,'result':result} if command else None)
        return result

    def backup(self,include_biometrics=True):
        files={}
        with tempfile.TemporaryDirectory(prefix='rpg-backup-') as folder:
            target=Path(folder)/'platform.sqlite3'
            # Reserve writes throughout DB snapshot + immutable asset capture.
            with self.library.transaction():
                with self.library.db.connect() as source,closing(sqlite3.connect(target)) as dest:source.backup(dest)
                if not include_biometrics:
                    with closing(sqlite3.connect(target)) as dest:
                        tables={r[0] for r in dest.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        for table in reversed(SPEAKER_TABLES):
                            if table in tables:dest.execute('DELETE FROM '+table)
                        dest.commit();dest.execute('VACUUM')
                for path in (self.root/'assets').rglob('*'):
                    if path.is_file():
                        relative=path.relative_to(self.root).as_posix();asset_path(self.root,relative)
                        if not include_biometrics and PurePosixPath(relative).parts[1] in {'speaker-enrollment','speaker-validation'}:continue
                        if path.suffix!='.tmp':files[relative]=path.read_bytes()
                files['platform.sqlite3']=target.read_bytes()
        return pack({'kind':'backup','name':'Full library backup','includes_biometrics':include_biometrics},files)

    @staticmethod
    def restore(raw,destination):
        manifest,files=unpack(raw);destination=Path(destination).resolve()
        if manifest.get('kind')!='backup' or 'platform.sqlite3' not in files:raise LibraryError(422,'Choose a full library backup.')
        if destination.exists():raise LibraryError(409,'Restore destination must be a new directory.')
        for name in files:
            if name!='platform.sqlite3':asset_path(destination,name)
        destination.parent.mkdir(parents=True,exist_ok=True)
        staging=Path(tempfile.mkdtemp(prefix='rpg-restore-',dir=destination.parent))
        try:
            for name,data in files.items():
                path=staging/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            try:
                db=Database(staging/'platform.sqlite3');db.migrate();db.health()
                from .model_providers.packages import validate_database
                validate_database(db)
                with db.connect() as conn:
                    conn.execute('UPDATE model_connections SET managed=0')
                    conn.execute('UPDATE model_selections SET managed=0')
                from .identity_receipt_deletion import minimize_deleted_sources
                from .library import SQLiteLibrary
                minimize_deleted_sources(SQLiteLibrary(db))
                with db.connect() as conn:
                    if conn.execute('PRAGMA foreign_key_check').fetchall():raise LibraryError(422,'Backup relationships are invalid.')
            except (sqlite3.Error,RuntimeError,ValueError,KeyError) as exc:raise LibraryError(422,'Backup database is invalid or incompatible. The running library was not changed.') from exc
            staging.rename(destination)
        finally:
            if staging.exists():
                resolved=staging.resolve()
                if not resolved.is_relative_to(destination.parent.resolve()) or not resolved.name.startswith('rpg-restore-'):raise LibraryError(422,'Restore staging path changed; cleanup refused.')
                shutil.rmtree(resolved)
        return {'restored_to':str(destination),'schema_version':len(MIGRATIONS)}
