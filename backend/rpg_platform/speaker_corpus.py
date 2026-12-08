"""Private corpus preparation/validation, independent of the live library."""
import hashlib
import io
import json
from math import gcd
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4
from typing import Annotated,Literal

from pydantic import BaseModel,ConfigDict,Field
import soundfile as sf
import numpy as np
from scipy.signal import resample_poly

from .database import Database
from .library import SQLiteLibrary
from .portability import Portability
from .speaker_matching import CALIBRATION_PROTOCOL

MAX_CORPUS_BYTES=512*1024*1024
ID=Annotated[str,Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$')]
HASH=Annotated[str,Field(pattern=r'^[0-9a-f]{64}$')]


def sha(raw):return hashlib.sha256(raw).hexdigest()


class Annotation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    language:Literal['en','pt-BR','mixed','unknown']='unknown'
    style:Literal['natural','acting','stress','unknown']='unknown'
    condition:Annotated[str,Field(pattern=r'^[a-z0-9_-]{1,80}$')]='unknown'
    sitting:Annotated[str,Field(pattern=r'^[A-Za-z0-9._-]{0,80}$')]=''
    source_group:Annotated[str,Field(pattern=r'^[A-Za-z0-9._-]{0,80}$')]=''


class Recording(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:ID
    audio:str
    sha256:HASH
    original_sha256:HASH|None=None
    split:Literal['enrollment','calibration','held_out']
    truth_kind:Literal['known','guest','mixed','npc_playback']
    expected_speaker_id:ID|None=None
    physical_speaker_id:ID|None=None
    annotations:Annotation=Field(default_factory=Annotation)


class Corpus(BaseModel):
    model_config=ConfigDict(extra='forbid')
    format:Literal['rpg-speaker-corpus']='rpg-speaker-corpus'
    version:Literal[1]=1
    calibration_protocol:str=CALIBRATION_PROTOCOL
    corpus_kind:Literal['actual_room','synthetic_software_fixture','unspecified']='unspecified'
    consent_confirmed:bool=False
    source_split_confirmed:bool=False
    origin:dict=Field(default_factory=dict)
    enrolled_speakers:dict[ID,list[ID]]
    recordings:Annotated[list[Recording],Field(min_length=1,max_length=10000)]


def prepare_package(raw,destination,session_id=None):
    """Validate in disposable DBs; write only selected normalized biometrics."""
    destination=Path(destination).resolve()
    if destination.exists():raise ValueError('Corpus destination must be a new directory.')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='rpg-corpus-stage-',dir=destination.parent) as temp:
        staging=Path(temp).resolve();assert staging.is_relative_to(destination.parent)
        db=Database(staging/'schema.sqlite3');db.migrate()
        manifest,files,rows=Portability(SQLiteLibrary(db),staging).validate_import(raw)
        if manifest.get('kind')!='campaign' or manifest.get('includes_biometrics') is not True:raise ValueError('Use a campaign export with private player recordings/voiceprints explicitly included. Default redacted/character exports cannot prepare a corpus.')
        sessions={r['id']:r for r in rows['table_sessions']}
        if session_id is None and len(sessions)==1:session_id=next(iter(sessions))
        if session_id not in sessions:raise ValueError('Select one table-session UUID from this package.')
        players={p['id']:p for p in rows['campaign_players']};active={c['player_id'] for c in rows['session_castings'] if c['session_id']==session_id and not players[c['player_id']]['archived']}
        revisions={r['id']:r for r in rows['speaker_profile_revisions']};samples={r['id']:r for r in rows['speaker_enrollments']}
        selected={p['player_id']:revisions[p['active_revision_id']] for p in rows['speaker_profiles'] if p['player_id'] in active and p['active_revision_id']}
        if len(selected)<2:raise ValueError('The selected table needs at least two active confirmed physical-speaker profiles.')
        profiles={pid:json.loads(rev['sample_ids_json']) for pid,rev in sorted(selected.items())};clips=[];payload={}
        def append(row,split,expected,style='unknown'):
            rid=row['id'];relative='assets/speaker-validation/'+rid+'.wav';audio=files[row['normalized_path']]
            if sha(audio)!=row['sha256']:raise ValueError('Normalized source hash mismatch.')
            clips.append(Recording(id=rid,audio=relative,sha256=sha(audio),original_sha256=sha(files[row['original_path']]),split=split,truth_kind='known' if expected in profiles else 'guest',expected_speaker_id=expected if expected in profiles else None,physical_speaker_id=expected,annotations=Annotation(style=style)).model_dump())
            payload[relative]=audio
        for pid,ids in profiles.items():
            for rid in ids:append(samples[rid],'enrollment',pid,samples[rid]['sample_tag'])
        for probe in sorted(rows['speaker_probes'],key=lambda r:(r['created_at'],r['id'])):
            if probe['session_id']==session_id:append(probe,probe['split'],probe['expected_player_id'])
        corpus=Corpus(enrolled_speakers=profiles,recordings=clips,origin={'package_sha256':sha(raw),'package_schema_version':manifest['schema_version'],'table_session_id':session_id,'profile_revisions':{pid:r['id'] for pid,r in selected.items()},'package_sources_quality_filtered':True,'raw_added_recording_ids':[]})
        if len({name.casefold() for name in payload})!=len(payload):raise ValueError('Corpus source IDs collide on a case-insensitive filesystem.')
        target=staging/'corpus';target.mkdir()
        for name,audio in payload.items():
            file=target/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(audio)
        (target/'corpus.json').write_text(json.dumps(corpus.model_dump(),indent=2,ensure_ascii=False),'utf-8')
        relevant={c['physical_speaker_id'] for c in clips if c['physical_speaker_id']}
        (target/'private-speaker-labels.json').write_text(json.dumps({pid:players[pid]['label'] for pid in sorted(relevant) if pid in players},indent=2,ensure_ascii=False),'utf-8')
        if destination.exists():raise ValueError('Corpus destination appeared during preparation; it was not overwritten.')
        assert target.resolve().is_relative_to(destination.parent) and destination.parent==staging.parent
        target.rename(destination)
    return {'destination':str(destination),'manifest':str(destination/'corpus.json'),'recordings':len(clips),'enrolled_speakers':len(profiles),'requires_annotations_and_confirmation':True}


def load_corpus(path,*,require_confirmation=True,require_splits=True):
    path=Path(path).resolve();root=path.parent;raw=path.read_bytes()
    if len(raw)>8*1024*1024:raise ValueError('Corpus manifest exceeds 8 MiB.')
    corpus=Corpus.model_validate_json(raw)
    if corpus.calibration_protocol!=CALIBRATION_PROTOCOL:raise ValueError('Corpus calibration protocol differs from the current runtime. Review/recreate this manifest before a new evaluation.')
    if require_confirmation and (not corpus.consent_confirmed or not corpus.source_split_confirmed or corpus.corpus_kind=='unspecified'):raise ValueError('Confirm consent, original-source split independence and actual/synthetic corpus kind before evaluating.')
    records={r.id:r for r in corpus.recordings}
    if len(records)!=len(corpus.recordings) or len({r.id.casefold() for r in corpus.recordings})!=len(corpus.recordings):raise ValueError('Corpus recording IDs must be unique, including on a case-insensitive filesystem.')
    if len(corpus.enrolled_speakers)<2:raise ValueError('Evaluate at least two enrolled physical speakers.')
    used=[]
    for pid,ids in corpus.enrolled_speakers.items():
        if not 3<=len(ids)<=20 or len(set(ids))!=len(ids):raise ValueError('Each profile needs 3–20 distinct enrollment sources.')
        for rid in ids:
            r=records.get(rid)
            if not r or r.split!='enrollment' or r.expected_speaker_id!=pid or r.truth_kind!='known':raise ValueError('Enrollment profile source ownership/split differs.')
            used.append(rid)
    if set(used)!={r.id for r in corpus.recordings if r.split=='enrollment'} or len(used)!=len(set(used)):raise ValueError('Every enrollment source must belong to exactly one chosen profile.')
    hashes={};originals={};groups={};total=0;inputs={}
    for r in corpus.recordings:
        if r.audio!='assets/speaker-validation/'+r.id+'.wav':raise ValueError('Corpus audio paths must be their scoped normalized WAV filenames.')
        file=(root/r.audio).resolve()
        if not file.is_relative_to(root/'assets/speaker-validation') or not file.is_file():raise ValueError('Missing source or corpus path escape.')
        size=file.stat().st_size;total+=size
        if size>8*1024*1024 or total>MAX_CORPUS_BYTES:raise ValueError('Corpus exceeds the per-file/512 MiB audio bound.')
        audio=file.read_bytes()
        if sha(audio)!=r.sha256:raise ValueError('Corpus source hash changed: '+r.id)
        info=sf.info(io.BytesIO(audio))
        if info.samplerate!=16000 or info.channels!=1 or info.subtype!='PCM_16' or not .2<=info.duration<=60:raise ValueError('Corpus requires normalized 16 kHz mono PCM16 WAV, 0.2–60 seconds.')
        if r.sha256 in hashes or r.original_sha256 and r.original_sha256 in originals:raise ValueError('Duplicate original/normalized recording; do not count repeated files as independent trials.')
        hashes[r.sha256]=r.id
        if r.original_sha256:originals[r.original_sha256]=r.id
        if r.truth_kind=='known':
            if r.expected_speaker_id not in corpus.enrolled_speakers or r.physical_speaker_id!=r.expected_speaker_id:raise ValueError('Known ground truth must name the enrolled physical person, independently of any PC.')
        elif r.expected_speaker_id is not None or r.physical_speaker_id in corpus.enrolled_speakers:raise ValueError('Negative truth cannot be relabelled as a known single speaker.')
        if r.split=='enrollment' and r.annotations.style not in {'natural','acting'}:raise ValueError('Enrollment style must be natural or acting, matching the runtime prototypes.')
        if r.split=='calibration' and r.truth_kind not in {'known','guest'}:raise ValueError('Fit calibration with known single speakers and actual guests; mixed/playback stress is held-out only.')
        a=r.annotations
        if require_confirmation and (not a.source_group or not a.sitting):raise ValueError('Annotate original recording group and sitting for every source before evaluating.')
        if a.source_group:
            if a.source_group in groups and groups[a.source_group]!=r.split:raise ValueError('Original recording group crosses enrollment/calibration/held-out splits.')
            groups[a.source_group]=r.split
        inputs[r.id]={'path':file,'bytes':size,'sha256':r.sha256,'duration_seconds':info.duration}
    if require_splits and (not any(r.split=='calibration' for r in corpus.recordings) or not any(r.split=='held_out' for r in corpus.recordings)):raise ValueError('Separate calibration and held-out sources are required.')
    if require_confirmation:
        for ids in corpus.enrolled_speakers.values():
            if len({records[rid].annotations.source_group for rid in ids})!=len(ids):raise ValueError('Enrollment samples must come from distinct original recording groups, not several crops of one source.')
    return corpus,inputs,sha(raw),raw


def add_recording(path,raw,*,split,truth_kind,expected_speaker_id=None,physical_speaker_id=None,annotations=None,recording_id=None):
    """Append a raw evaluation trial without a speaker-quality prefilter."""
    if split not in {'calibration','held_out'}:raise ValueError('Add raw evaluation/calibration sources; chosen enrollment comes from confirmed profiles.')
    if truth_kind=='known' and physical_speaker_id not in {None,expected_speaker_id}:raise ValueError('Known ground truth must use the same enrolled physical speaker ID.')
    if len(raw)>8*1024*1024:raise ValueError('Raw audio exceeds 8 MiB.')
    with sf.SoundFile(io.BytesIO(raw)) as audio:
        rate=audio.samplerate
        if audio.channels not in (1,2) or not 8000<=rate<=96000 or not .2<=len(audio)/rate<=60:raise ValueError('Use 0.2–60 seconds mono/stereo audio at 8–96 kHz.')
        samples=audio.read(dtype='float32',always_2d=True).mean(axis=1)
    if not np.isfinite(samples).all():raise ValueError('Raw audio contains non-finite samples.')
    if rate!=16000:
        divisor=gcd(rate,16000);samples=resample_poly(samples,16000//divisor,rate//divisor)
    stream=io.BytesIO();sf.write(stream,samples,16000,format='WAV',subtype='PCM_16');normalized=stream.getvalue();path=Path(path).resolve();root=path.parent
    rid=recording_id or str(uuid4());r=Recording(id=rid,audio='assets/speaker-validation/'+rid+'.wav',sha256=sha(normalized),original_sha256=sha(raw),split=split,truth_kind=truth_kind,expected_speaker_id=expected_speaker_id,physical_speaker_id=expected_speaker_id if truth_kind=='known' else physical_speaker_id,annotations=annotations or Annotation())
    lock=root/(path.name+'.lock');nonce=str(uuid4());target=None;temporary=root/('corpus-update-'+nonce+'.json');committed=False;created_audio=False;created_temporary=False
    try:
        with lock.open('x',encoding='utf-8') as file:file.write(json.dumps({'pid':os.getpid(),'nonce':nonce}))
    except FileExistsError as exc:raise ValueError('A corpus writer lock exists. Confirm its process stopped before removing a stale lock; do not edit the manifest during an add.') from exc
    try:
        corpus,_,before,_=load_corpus(path,require_confirmation=False,require_splits=False)
        if any(c.id.casefold()==rid.casefold() or c.sha256==r.sha256 or c.original_sha256==r.original_sha256 for c in corpus.recordings):raise ValueError('Duplicate recording ID/original/normalized source; no trial was added.')
        if sum((root/c.audio).stat().st_size for c in corpus.recordings)+len(normalized)>MAX_CORPUS_BYTES:raise ValueError('Corpus would exceed 512 MiB.')
        target=root/r.audio
        if not target.resolve().is_relative_to(root/'assets/speaker-validation'):raise ValueError('New normalized audio path escapes this corpus.')
        with target.open('xb') as file:created_audio=True;file.write(normalized)
        values=corpus.model_dump();values['recordings'].append(r.model_dump());values.update(consent_confirmed=False,source_split_confirmed=False)
        added=values['origin'].setdefault('raw_added_recording_ids',[])
        if not isinstance(added,list):raise ValueError('Corpus origin raw-added IDs must be a list.')
        added.append(rid)
        with temporary.open('x',encoding='utf-8') as file:created_temporary=True;file.write(json.dumps(values,indent=2,ensure_ascii=False))
        load_corpus(temporary,require_confirmation=False,require_splits=False)
        if sha(path.read_bytes())!=before:raise ValueError('Corpus manifest changed during addition; the new trial was not committed.')
        temporary.replace(path);committed=True
        return {'recording_id':rid,'sha256':r.sha256,'quality_prefilter_applied':False,'requires_reconfirmation':True}
    finally:
        if created_temporary:temporary.unlink(missing_ok=True)
        if target and created_audio and not committed:target.unlink(missing_ok=True)
        try:
            if json.loads(lock.read_text('utf-8')).get('nonce')==nonce:lock.unlink()
        except (FileNotFoundError,json.JSONDecodeError):pass
