"""Atomic model selection with append-only re-encoding of consented voices."""
from dataclasses import replace
import hashlib,json,re,os
from pathlib import Path
from .config import ROOT
from .library import LibraryError,identifier,timestamp
from .speaker_catalog import MODELS,model_identity
from .speaker_engine import ProcessSpeakerEngine
from .speaker_matching import unit_vector

LABELS={'resnet34':'WeSpeaker ResNet34','campp':'WeSpeaker CAM++','ecapa':'SpeechBrain ECAPA-TDNN'}


def signature(rows):return sorted((r['sha256'],r['sample_tag']) for r in rows)


def settings_content(raw,key):
    text=raw.decode('utf-8') if raw else ''
    match=re.search(r'(?ms)^\[speaker\][ \t]*\r?\n(.*?)(?=^\[|\Z)',text)
    if match:
        section=match.group(0)
        if re.search(r'(?m)^model\s*=',section):updated=re.sub(r'(?m)^model\s*=.*$',lambda match:f'model = "{key}"'+('\r' if match.group(0).endswith('\r') else ''),section,count=1)
        else:updated=section.rstrip()+f'\nmodel = "{key}"\n'
        text=text[:match.start()]+updated+text[match.end():]
    else:text=text.rstrip()+f'\n\n[speaker]\nmodel = "{key}"\n'
    return text.encode('utf-8')


async def switch(service,key,expected_model_id,*,persist=True,engine_factory=None):
    if os.getenv('RPG_SPEAKER_MODEL') and os.environ['RPG_SPEAKER_MODEL']!=key:raise LibraryError(409,'Recognition model is controlled by RPG_SPEAKER_MODEL. Update the server environment before switching.')
    if key not in MODELS:raise LibraryError(422,'Choose an installed speaker recognition model.')
    if expected_model_id!=service.identity:raise LibraryError(409,'Recognition model changed. Reload Players before switching.')
    if getattr(service,'switching',False) or service.pending:raise LibraryError(409,'Wait for voice analysis to finish before changing the recognition model.')
    service.switching=True;engine=None;published=False
    try:
        async with service.operation():
            settings=replace(service.settings,speaker_model=key);target_id=model_identity(key);dimension=MODELS[key]['dimension']
            raw=settings.settings_path.read_bytes() if settings.settings_path.exists() else b''
            with service.library.db.connect() as db:
                profiles=[dict(r) for r in db.execute('SELECT p.*,r.sample_ids_json,r.model_id FROM speaker_profiles p JOIN speaker_profile_revisions r ON r.id=p.active_revision_id JOIN campaign_players u ON u.id=p.player_id WHERE u.archived=0')]
                samples={r['id']:dict(r) for r in db.execute('SELECT * FROM speaker_enrollments')}
                revisions=[dict(r) for r in db.execute('SELECT * FROM speaker_profile_revisions')]
            engine=(engine_factory or ProcessSpeakerEngine)(settings)
            try:await engine.prepare()
            except Exception as exc:raise LibraryError(503,'Recognition model could not start. Run setup-ecapa.ps1 for ECAPA, or setup-speaker.ps1 for WeSpeaker. Your saved voices and current model were retained.') from exc
            prepared=[]
            for p in profiles:
                if p['model_id']==target_id:continue
                original=[samples[rid] for rid in json.loads(p['sample_ids_json'])]
                if len(original)<3 or any(r['state']!='confirmed' for r in original):raise LibraryError(409,'Only confirmed enrollment audio can be reused. Complete voice setup first.')
                for row in original:
                    if not service._path(row['normalized_path']).is_file() or hashlib.sha256(service._path(row['normalized_path']).read_bytes()).hexdigest()!=row['sha256']:raise LibraryError(409,'Original enrollment audio is missing or changed. Current voices were retained.')
                prior=next((r for r in reversed(revisions) if r['profile_id']==p['id'] and r['model_id']==target_id and signature([samples[rid] for rid in json.loads(r['sample_ids_json'])])==signature(original)),None)
                if prior:
                    prepared.append((p,prior['id'],[]));continue
                derived=[]
                for sample in original:
                    path=service._path(sample['normalized_path'])
                    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sample['sha256']:raise LibraryError(409,'An original enrollment recording is missing or changed. Current model and saved voices were retained.')
                    result=await engine.embed(path,min_voiced_seconds=3.)
                    if not result.get('eligible') or result.get('metadata',{}).get('model_id')!=target_id:raise LibraryError(409,'A saved recording could not be encoded with the selected model. Current voices were retained; update that player’s recordings before switching.')
                    vector=unit_vector(result['embedding'],dimension).tolist()
                    derived.append({**sample,'id':identifier(),'model_id':target_id,'dimension':dimension,'embedding_json':json.dumps(vector),'quality_json':json.dumps({**result['quality'],'reencoded_from_sha256':sample['sha256'],'source_model_id':sample['model_id']}),'created_at':timestamp()})
                if sum(json.loads(v['quality_json']).get('voiced_seconds',0) for v in derived)<20:raise LibraryError(409,'The selected model found less than 20 seconds of enrollment speech. Current voices were retained; add clearer enrollment recordings first.')
                prepared.append((p,None,derived))
            changed_settings=False
            try:
                with service.library.transaction() as db:
                    if persist and (settings.settings_path.read_bytes() if settings.settings_path.exists() else b'')!=raw:raise LibraryError(409,'Settings changed while preparing voices. Reload and retry.')
                    for p,revision,derived in prepared:
                        current=db.execute('SELECT active_revision_id,version FROM speaker_profiles WHERE id=?',(p['id'],)).fetchone()
                        if not current or current['active_revision_id']!=p['active_revision_id'] or current['version']!=p['version']:raise LibraryError(409,'A player voice changed during conversion. Reload and retry.')
                        if not revision:
                            revision=identifier();number=db.execute('SELECT max(revision)+1 FROM speaker_profile_revisions WHERE profile_id=?',(p['id'],)).fetchone()[0]
                            for row in derived:
                                if hashlib.sha256(service._path(row['normalized_path']).read_bytes()).hexdigest()!=row['sha256']:raise LibraryError(409,'Original voice audio changed during conversion.')
                                keys=('id','player_id','campaign_id','model_id','dimension','original_path','normalized_path','sha256','embedding_json','quality_json','sample_tag','state','created_at')
                                db.execute('INSERT INTO speaker_enrollments VALUES ('+','.join('?' for _ in keys)+')',tuple(row[k] for k in keys))
                            db.execute('INSERT INTO speaker_profile_revisions VALUES (?,?,?,?,?,?,?)',(revision,p['id'],number,target_id,dimension,json.dumps([v['id'] for v in derived]),timestamp()))
                        db.execute('UPDATE speaker_profiles SET active_revision_id=?,version=version+1,updated_at=? WHERE id=?',(revision,timestamp(),p['id']))
                    if persist:
                        temporary=settings.settings_path.with_suffix('.speaker-model.tmp');temporary.write_bytes(settings_content(raw,key));temporary.replace(settings.settings_path);changed_settings=True
            except BaseException:
                if changed_settings:
                    if raw:settings.settings_path.write_bytes(raw)
                    else:settings.settings_path.unlink(missing_ok=True)
                raise
            previous=service.engine
            service.engine=engine;service.settings=settings;service.identity=target_id;service.dimension=dimension;published=True
            service.short_answer_banks.clear()
            await previous.stop()
            return {'model':key,'model_id':target_id,'converted_profiles':len(prepared),'detail':'Recognition model selected. Saved voices were reused; previous voiceprints and conversation history are retained. Room voice checks are specific to each model.'}
    finally:
        service.switching=False
        if engine is not None and not published:await engine.stop()
