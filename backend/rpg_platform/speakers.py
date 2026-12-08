"""Private biometric storage. Nothing in this service builds NPC prompt context."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import io
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from .library import LibraryError, identifier, timestamp
from .speaker_catalog import MODELS, model_identity
from .speaker_engine import ProcessSpeakerEngine
from .speaker_matching import CALIBRATION_PROTOCOL, CALIBRATION_STRATEGY, ENROLLMENT_PROTOCOL, ENROLLMENT_THRESHOLD, ENROLLMENT_MARGIN, calibrate, decide, decide_enrolled, unit_vector
from .table_store import TableStore

MAX_UPLOAD = 8 * 1024 * 1024
BIOMETRIC_FOLDERS = ('speaker-enrollment', 'speaker-validation')


class SpeakerService:
    def __init__(self, library, settings, engine=None):
        self.library, self.settings = library, settings
        self.roster = TableStore(library)
        self.engine = engine or ProcessSpeakerEngine(settings)
        self.lock = asyncio.Lock()
        self.pending = 0
        self.closing = False
        self.tasks = set()
        self.npc_hash_cache = {}
        self.switching=False
        self.short_answer_banks={}
        self.identity = model_identity(settings.speaker_model)
        self.dimension = MODELS[settings.speaker_model]['dimension']
        from .separation import SeparationEngine
        self.separation=SeparationEngine(settings)

    @asynccontextmanager
    async def operation(self):
        if self.closing:raise LibraryError(503, 'Speaker service is shutting down.')
        if self.pending >= self.settings.speaker_queue_limit:raise LibraryError(429, 'Speaker queue is full. Wait or use manual attribution.')
        self.pending += 1
        task = asyncio.current_task();self.tasks.add(task)
        try:
            async with self.lock:yield
        finally:
            self.pending -= 1;self.tasks.discard(task)

    async def close(self):
        self.closing = True
        self.short_answer_banks.clear()
        tasks = list(self.tasks)
        for task in tasks:task.cancel()
        if tasks:await asyncio.gather(*tasks, return_exceptions=True)
        await self.engine.stop()
        await self.separation.stop()

    def status(self):
        if hasattr(self.engine, 'refresh_state'):self.engine.refresh_state()
        return {'state':self.engine.state, 'detail':self.engine.detail, 'model_id':self.identity,
                'provider':'cpu', 'queued':self.pending, 'queue_limit':self.settings.speaker_queue_limit,
                'release_quality_proven':False, 'metadata':self.engine.metadata,
                'model_key':self.settings.speaker_model,'switching':self.switching,'models':self.model_choices()}

    def model_choices(self):
        from .config import ROOT
        from .speaker_catalog import model_paths
        from .speaker_switch import LABELS
        return [{'key':key,'label':LABELS[key],'installed':model_paths(ROOT,key)[0].is_file() and (ROOT/'.ecapa-venv/Scripts/python.exe' if key=='ecapa' else self.settings.speaker_python).is_file()} for key in MODELS]

    async def prepare(self):
        async with self.operation():
            try:await self.engine.prepare()
            except Exception as exc:raise LibraryError(503, 'Local speaker preparation failed. Run setup-speaker.ps1; manual attribution remains available. '+str(exc)) from exc
            return self.status()

    async def prepare_short_answers(self,campaign_id=None):
        from .short_answers import bank
        if not hasattr(self.engine,'short_references'):return
        async with self.operation():
            with self.library.db.connect() as db:
                sessions=[r[0] for r in db.execute('SELECT id FROM table_sessions WHERE enabled=1'+(' AND campaign_id=?' if campaign_id else '')+' LIMIT 8',(campaign_id,) if campaign_id else ())]
            for session in sessions:
                with self.library.db.connect() as db:profiles=self._profiles(db,session)
                try:await bank(self,session,profiles)
                except (ValueError,RuntimeError,TimeoutError,OSError):pass # Normal/manual matching remains available.

    def _player(self, db, player_id):
        player = self.roster.row(db, 'campaign_players', player_id)
        self.roster.writable(db, player['campaign_id'])
        if player['archived']:raise LibraryError(409, 'Restore this player before changing voice enrollment.')
        return player

    def _session(self, db, session_id):
        session = self.roster.row(db, 'table_sessions', session_id)
        self.roster.writable(db, session['campaign_id'])
        return session

    def _path(self, relative):
        path = (self.settings.data_dir / relative).resolve()
        if not any(path.is_relative_to((self.settings.data_dir/'assets'/folder).resolve()) for folder in BIOMETRIC_FOLDERS):
            raise LibraryError(422, 'Invalid private speaker asset path.')
        return path

    def _files(self, raw, folder):
        if not raw or len(raw)>MAX_UPLOAD:raise LibraryError(413, 'Use an audio recording smaller than 8 MiB.')
        try:
            with sf.SoundFile(io.BytesIO(raw)) as audio:
                if audio.format not in {'WAV','WAVEX','FLAC','OGG','MP3','MPEG'}:raise LibraryError(422,'Use WAV, FLAC, Ogg or MP3 audio.')
                if audio.channels not in (1,2) or not 8000<=audio.samplerate<=96000 or not 1.5<=len(audio)/audio.samplerate<=30:
                    raise LibraryError(422, 'Use 1.5–30 seconds of mono or stereo speech at 8–96 kHz.')
                samples=audio.read(dtype='float32',always_2d=True).mean(axis=1);rate=audio.samplerate
        except (RuntimeError, ValueError, sf.LibsndfileError) as exc:raise LibraryError(422, 'Unsupported or corrupt audio. Record or upload WAV, FLAC, Ogg or MP3.') from exc
        if not np.isfinite(samples).all():raise LibraryError(422, 'Audio contains invalid samples.')
        from math import gcd
        divisor=gcd(rate,16000)
        normalized=resample_poly(samples,16000//divisor,rate//divisor) if rate!=16000 else samples
        output=io.BytesIO();sf.write(output,normalized,16000,format='WAV',subtype='PCM_16')
        payload=output.getvalue();sha=hashlib.sha256(payload).hexdigest()
        if self._known_npc_audio({sha,hashlib.sha256(raw).hexdigest()}):raise LibraryError(422,'Known NPC reference or generated speech cannot enroll a physical player. Record the player speaking.')
        rid=identifier();prefix=f'assets/{folder}/{rid}'
        files={'original_path':prefix+'.source','normalized_path':prefix+'.wav','sha256':sha}
        self._path(files['original_path']).parent.mkdir(parents=True,exist_ok=True)
        try:
            self._path(files['original_path']).write_bytes(raw);self._path(files['normalized_path']).write_bytes(payload)
        except BaseException:
            self._remove_files([files]);raise
        return files

    def _known_npc_audio(self, hashes):
        with self.library.db.connect() as db:
            if any(row[0] in hashes or row[1] in hashes for row in db.execute('SELECT original_sha256,normalized_sha256 FROM voice_assets')):return True
            for row in db.execute('SELECT artifact_path,metadata_json FROM speech_jobs WHERE artifact_path IS NOT NULL'):
                known=json.loads(row['metadata_json']).get('artifact_sha256')
                if not known:
                    artifact=(self.settings.data_dir/row['artifact_path']).resolve()
                    if artifact.is_relative_to((self.settings.data_dir/'assets/generated-audio').resolve()) and artifact.is_file():
                        stat=artifact.stat();stamp=(stat.st_mtime_ns,stat.st_size);cached=self.npc_hash_cache.get(str(artifact))
                        if cached and cached[0]==stamp:known=cached[1]
                        else:
                            known=hashlib.sha256(artifact.read_bytes()).hexdigest()
                            if len(self.npc_hash_cache)>=512:self.npc_hash_cache.pop(next(iter(self.npc_hash_cache)))
                            self.npc_hash_cache[str(artifact)]=(stamp,known)
                if known in hashes:return True
        return False

    def _remove_files(self, rows):
        # Imported campaigns may share immutable hash-addressed assets.
        with self.library.db.connect() as db:
            referenced={value for table in ('speaker_enrollments','speaker_probes') for row in db.execute('SELECT original_path,normalized_path FROM '+table) for value in row}
        for row in rows:
            for key in ('original_path','normalized_path'):
                if row[key] not in referenced:self._path(row[key]).unlink(missing_ok=True)

    async def upload(self, owner_id, raw, *, sample_tag='natural', split=None, expected_player_id=None):
        if sample_tag not in ('natural','acting') or split not in (None,'calibration','held_out'):raise LibraryError(422,'Invalid sample purpose.')
        async with self.operation():
            with self.library.db.connect() as db:
                owner=self._session(db,owner_id) if split else self._player(db,owner_id)
                if expected_player_id:
                    expected=self._player(db,expected_player_id)
                    if expected['campaign_id']!=owner['campaign_id']:raise LibraryError(422,'Choose a player in this campaign.')
            files=await asyncio.to_thread(self._files,raw,'speaker-validation' if split else 'speaker-enrollment')
            try:
                try:result=await self.engine.embed(self._path(files['normalized_path']),min_voiced_seconds=1.5 if split else 3.)
                except (RuntimeError,TimeoutError,OSError) as exc:raise LibraryError(503,'Local speaker analysis failed. Prepare the speaker model and retry, or use manual attribution. '+str(exc)) from exc
                if not result.get('eligible'):raise LibraryError(422,result.get('reason') or result.get('detail') or 'Use a cleaner recording with more speech.')
                if result.get('metadata',{}).get('model_id')!=self.identity:raise LibraryError(503,'Speaker worker model differs from configured model.')
                vector=unit_vector(result['embedding'],self.dimension).tolist()
                windows=[unit_vector(w,self.dimension).tolist() for w in result.get('windows',[])]
                rid,now=identifier(),timestamp()
                with self.library.transaction() as db:
                    current=self._session(db,owner_id) if split else self._player(db,owner_id)
                    if current['version']!=owner['version']:raise LibraryError(409,'Player or table changed during extraction. Retry the upload.')
                    if db.execute('SELECT 1 FROM speaker_enrollments WHERE campaign_id=? AND sha256=? UNION ALL SELECT 1 FROM speaker_probes WHERE campaign_id=? AND sha256=?',(owner['campaign_id'],files['sha256'],owner['campaign_id'],files['sha256'])).fetchone():
                        raise LibraryError(409,'This audio was already used. Record an independent sample; calibration and held-out clips must stay separate.')
                    common=(self.identity,self.dimension,files['original_path'],files['normalized_path'],files['sha256'],json.dumps(vector))
                    if split:
                        db.execute('INSERT INTO speaker_probes(id,campaign_id,session_id,expected_player_id,split,model_id,dimension,original_path,normalized_path,sha256,embedding_json,windows_json,quality_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                   (rid,owner['campaign_id'],owner_id,expected_player_id,split,*common,json.dumps(windows),json.dumps(result['quality']),now))
                    else:
                        db.execute('INSERT INTO speaker_enrollments(id,player_id,campaign_id,model_id,dimension,original_path,normalized_path,sha256,embedding_json,quality_json,sample_tag,state,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                                   (rid,owner_id,owner['campaign_id'],*common,json.dumps(result['quality']),sample_tag,'pending',now))
                return {'id':rid,'quality':result['quality'],'model_id':self.identity,'state':'validation' if split else 'pending','elapsed_seconds':result.get('elapsed_seconds')}
            except BaseException:
                self._remove_files([files]);raise

    def list(self, campaign_id):
        with self.library.db.connect() as db:
            self.library._campaign(db,campaign_id)
            profiles=[dict(r) for r in db.execute('SELECT * FROM speaker_profiles WHERE campaign_id=?',(campaign_id,))]
            samples=[]
            for row in db.execute('SELECT id,player_id,model_id,sample_tag,state,quality_json,created_at FROM speaker_enrollments WHERE campaign_id=? ORDER BY created_at',(campaign_id,)):
                item=dict(row);item['quality']=json.loads(item.pop('quality_json'));samples.append(item)
            probes=[]
            for row in db.execute('SELECT id,session_id,expected_player_id,split,model_id,quality_json,created_at FROM speaker_probes WHERE campaign_id=? ORDER BY created_at',(campaign_id,)):
                item=dict(row);item['quality']=json.loads(item.pop('quality_json'));probes.append(item)
            return {'profiles':profiles,'samples':samples,'probes':probes,'runtime':self.status()}

    async def discard_draft(self, player_id, ids):
        async with self.operation():
            with self.library.transaction() as db:
                self._player(db,player_id)
                if len(set(ids))!=len(ids):raise LibraryError(422,'Choose distinct draft recordings.')
                rows=[db.execute('SELECT * FROM speaker_enrollments WHERE id=? AND player_id=?',(rid,player_id)).fetchone() for rid in ids]
                if any(row is None or row['state']!='pending' for row in rows):raise LibraryError(409,'These recordings changed or belong to a saved voice. Reload voice setup.')
                referenced={rid for row in db.execute('SELECT sample_ids_json FROM speaker_profile_revisions') for rid in json.loads(row['sample_ids_json'])}
                if referenced.intersection(ids):raise LibraryError(409,'A saved voice uses these recordings. Its recordings were retained.')
                db.executemany('DELETE FROM speaker_enrollments WHERE id=?',[(rid,) for rid in ids])
            self._remove_files(rows)
            return {'discarded':len(rows)}

    async def confirm(self, player_id, body):
        async with self.operation():
            with self.library.transaction() as db:
                player=self._player(db,player_id)
                profile=db.execute('SELECT * FROM speaker_profiles WHERE player_id=?',(player_id,)).fetchone()
                if (profile['version'] if profile else 0)!=body.expected_profile_version:raise LibraryError(409,'Speaker profile changed. Reload before confirming.')
                ids=[str(v) for v in body.sample_ids]
                if len(set(ids))!=len(ids):raise LibraryError(422,'Select distinct enrollment clips.')
                rows=[db.execute('SELECT * FROM speaker_enrollments WHERE id=? AND player_id=?',(rid,player_id)).fetchone() for rid in ids]
                if any(r is None or r['model_id']!=self.identity or r['dimension']!=self.dimension for r in rows):raise LibraryError(422,'Choose compatible clips recorded for this player.')
                if sum(json.loads(r['quality_json'])['voiced_seconds'] for r in rows)<20:raise LibraryError(422,'Record at least 20 seconds of detected speech across three or more independent clips.')
                profile_id=profile['id'] if profile else identifier();now=timestamp();revision_id=identifier()
                if not profile:db.execute('INSERT INTO speaker_profiles(id,player_id,campaign_id,created_at,updated_at) VALUES (?,?,?,?,?)',(profile_id,player_id,player['campaign_id'],now,now))
                revision=db.execute('SELECT COALESCE(max(revision),0)+1 FROM speaker_profile_revisions WHERE profile_id=?',(profile_id,)).fetchone()[0]
                db.execute('INSERT INTO speaker_profile_revisions(id,profile_id,revision,model_id,dimension,sample_ids_json,created_at) VALUES (?,?,?,?,?,?,?)',(revision_id,profile_id,revision,self.identity,self.dimension,json.dumps(ids),now))
                db.execute('UPDATE speaker_profiles SET active_revision_id=?,version=?,updated_at=? WHERE id=?',(revision_id,body.expected_profile_version+1,now,profile_id))
                db.executemany("UPDATE speaker_enrollments SET state='confirmed' WHERE id=?",[(v,) for v in ids])
                self.short_answer_banks.clear()
                return dict(db.execute('SELECT * FROM speaker_profiles WHERE id=?',(profile_id,)).fetchone())

    def _profiles(self, db, session_id):
        result=[]
        rows=db.execute('SELECT p.*,r.model_id,r.dimension,r.sample_ids_json FROM speaker_profiles p JOIN speaker_profile_revisions r ON r.id=p.active_revision_id JOIN session_castings c ON c.player_id=p.player_id JOIN campaign_players u ON u.id=p.player_id WHERE c.session_id=? AND u.archived=0',(session_id,))
        for row in rows:
            if row['model_id']!=self.identity or row['dimension']!=self.dimension:continue
            samples=[]
            for rid in json.loads(row['sample_ids_json']):
                sample=db.execute('SELECT * FROM speaker_enrollments WHERE id=? AND player_id=?',(rid,row['player_id'])).fetchone()
                if not sample:raise LibraryError(409,'Speaker profile is missing an enrollment sample. Re-enroll this player.')
                samples.append({'tag':sample['sample_tag'],'embedding':json.loads(sample['embedding_json'])})
            result.append({'id':row['id'],'player_id':row['player_id'],'revision_id':row['active_revision_id'],'samples':samples})
        return result

    @staticmethod
    def _profile_set(profiles):return sorted([{'id':p['id'],'revision_id':p['revision_id']} for p in profiles],key=lambda p:p['id'])

    def _calibration_scope(self, db, session_id, profiles):
        # Include un-enrolled and archived castings too: roster changes must not
        # silently reuse the operating point for a different room group.
        castings=[dict(r) for r in db.execute('SELECT c.id,c.player_id,c.version,p.archived FROM session_castings c JOIN campaign_players p ON p.id=c.player_id WHERE c.session_id=? ORDER BY c.id',(session_id,))]
        return {'profiles':self._profile_set(profiles),'castings':castings}

    async def calibrate(self, session_id, ids):
        async with self.operation():
            with self.library.transaction() as db:
                self._session(db,session_id);profiles=self._profiles(db,session_id)
                return self._fit_calibration(db,session_id,profiles,ids)

    def _fit_calibration(self,db,session_id,profiles,ids,previous_id=None):
        ids=[str(v) for v in ids]
        if len(set(ids))!=len(ids):raise LibraryError(422,'Select distinct calibration recordings.')
        probes=[]
        for rid in ids:
            row=db.execute('SELECT * FROM speaker_probes WHERE id=? AND session_id=?',(rid,session_id)).fetchone()
            if not row or row['split']!='calibration' or row['model_id']!=self.identity:raise LibraryError(422,'Use compatible calibration clips from this table; held-out recordings cannot tune thresholds.')
            if row['expected_player_id'] and not any(p['player_id']==row['expected_player_id'] for p in profiles):raise LibraryError(422,'Enroll and cast every known calibration speaker first.')
            probes.append({'expected_player_id':row['expected_player_id'],'embedding':json.loads(row['embedding_json']),'windows':json.loads(row['windows_json'])})
        result=calibrate(profiles,probes);rid=identifier()
        if previous_id:result['metrics']['replaces_calibration_id']=previous_id
        db.execute('INSERT INTO speaker_calibrations(id,session_id,model_id,profile_set_json,probe_ids_json,threshold,margin,metrics_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(rid,session_id,self.identity,json.dumps(self._calibration_scope(db,session_id,profiles)),json.dumps(ids),result['threshold'],result['margin'],json.dumps(result['metrics']),timestamp()))
        return {'id':rid,**result}

    async def identify(self, session_id, probe_id, allow_anonymous=True):
        async with self.operation():
            with self.library.transaction() as db:
                self._session(db,session_id);profiles=self._profiles(db,session_id)
                probe=db.execute('SELECT * FROM speaker_probes WHERE id=? AND session_id=?',(str(probe_id),session_id)).fetchone()
                if not probe or probe['model_id']!=self.identity:raise LibraryError(422,'Choose a compatible recording from this table.')
                return self._match(db,session_id,profiles,json.loads(probe['embedding_json']),json.loads(probe['windows_json']),allow_anonymous)

    def _match(self, db, session_id, profiles, embedding, windows, allow_anonymous=True):
        calibration=next((dict(r) for r in db.execute('SELECT * FROM speaker_calibrations WHERE session_id=? AND model_id=? ORDER BY created_at DESC,id DESC',(session_id,self.identity)) if json.loads(r['metrics_json']).get('protocol_version')==CALIBRATION_PROTOCOL and json.loads(r['profile_set_json'])==self._calibration_scope(db,session_id,profiles)),None)
        if calibration and json.loads(calibration['metrics_json']).get('operating_point_strategy')!=CALIBRATION_STRATEGY:
            # Reuse only the original calibration probes, never the incoming
            # live utterance or held-out test labels. Retain the old receipt.
            try:
                updated=self._fit_calibration(db,session_id,profiles,json.loads(calibration['probe_ids_json']),calibration['id'])
                calibration=dict(db.execute('SELECT * FROM speaker_calibrations WHERE id=?',(updated['id'],)).fetchone())
            except LibraryError:
                # Missing/incompatible old probes must not loosen its gate.
                pass
        if not profiles:return {'state':'needs_enrollment','player_id':None,'reason':'No saved compatible player voices. Save a player voice in Players to enable recognition.','candidates':[]}
        if calibration:
            result=decide(embedding,profiles,calibration['threshold'],calibration['margin'],windows)
            result.update(calibration_id=calibration['id'],matching_basis=CALIBRATION_PROTOCOL,calibration_strategy=json.loads(calibration['metrics_json']).get('operating_point_strategy'))
            result['operating_point']={'threshold':calibration['threshold'],'margin':calibration['margin']}
        else:
            if self.settings.speaker_model=='ecapa':
                from .speaker_matching import decide_ecapa
                result=decide_ecapa(embedding,profiles,windows)
            else:result=decide_enrolled(embedding,profiles,windows)
            result.update(calibration_id=None,matching_basis=ENROLLMENT_PROTOCOL,profile_scope=self._calibration_scope(db,session_id,profiles))
            result.setdefault('operating_point',{'threshold':ENROLLMENT_THRESHOLD,'margin':ENROLLMENT_MARGIN})
        result.update(release_quality_proven=False)
        if allow_anonymous and result['state']=='unknown':
            vector=unit_vector(embedding);clusters=list(db.execute('SELECT * FROM speaker_clusters WHERE session_id=? AND model_id=?',(session_id,self.identity)))
            scores=sorted([(float(np.dot(vector,unit_vector(json.loads(c['embedding_json'])))),c) for c in clusters],key=lambda v:-v[0])
            threshold=min(.99,(calibration['threshold'] if calibration else ENROLLMENT_THRESHOLD)+.05)
            if scores and scores[0][0]>=threshold:
                if len(scores)>1 and scores[0][0]-scores[1][0]<(calibration['margin'] if calibration else ENROLLMENT_MARGIN):
                    result.update(state='uncertain',reason='Anonymous speakers are too similar. Select the speaker manually.')
                    return result
                cluster=scores[0][1];result['anonymous_id']=cluster['id']
            elif len(clusters)<32:
                rid,now=identifier(),timestamp();db.execute('INSERT INTO speaker_clusters(id,session_id,model_id,embedding_json,created_at,updated_at) VALUES (?,?,?,?,?,?)',(rid,session_id,self.identity,json.dumps(vector.tolist()),now,now));result['anonymous_id']=rid
            else:result.update(state='uncertain',reason='Anonymous speaker limit reached. Review the table roster.')
        return result

    async def segment_capture(self,session_id,path):
        async with self.operation():
            with self.library.db.connect() as db:self._session(db,session_id)
            return await self.engine.diarize(path)

    async def verify_capture_phrases(self,session_id,path,phrases):
        from .phrase_consistency import verify_phrases
        async with self.operation():
            if await asyncio.to_thread(self._known_npc_audio,{hashlib.sha256(path.read_bytes()).hexdigest()}):return None
            return await verify_phrases(self,session_id,path,phrases)

    async def excludes_capture(self,hashes):
        return await asyncio.to_thread(self._known_npc_audio,set(hashes))

    async def verify_complete_turns(self,session_id,path,turns):
        from .complete_turns import verify
        async with self.operation():
            if await asyncio.to_thread(self._known_npc_audio,{hashlib.sha256(path.read_bytes()).hexdigest()}):return None
            return await verify(self,session_id,path,turns)

    async def analyze_capture(self, session_id, path,*,start_sample=None,end_sample=None):
        async with self.operation():
            if await asyncio.to_thread(self._known_npc_audio,{hashlib.sha256(path.read_bytes()).hexdigest()}):
                return {'state':'excluded_echo','player_id':None,'reason':'Known NPC reference/generated audio. No player or anonymous identity was created. Discard this capture or explicitly review it as GM.','candidates':[]}
            try:
                if start_sample is None and end_sample is None:result=await self.engine.embed(path,min_voiced_seconds=1.5)
                else:result=await self.engine.embed(path,min_voiced_seconds=1.5,start_sample=start_sample,end_sample=end_sample)
            except (RuntimeError,TimeoutError,OSError) as exc:
                return {'state':'uncertain','player_id':None,'reason':'Speaker analysis unavailable; select the speaker manually. '+str(exc),'candidates':[]}
            if not result.get('eligible'):
                return {'state':'uncertain','player_id':None,'reason':result.get('reason') or 'Insufficient clean speech. Select the speaker manually.','quality':result.get('quality',{}),'candidates':[]}
            if result.get('metadata',{}).get('model_id')!=self.identity:raise LibraryError(503,'Speaker worker model differs from configured model.')
            embedding=unit_vector(result['embedding'],self.dimension).tolist()
            windows=[unit_vector(w,self.dimension).tolist() for w in result.get('windows',[])]
            with self.library.transaction() as db:
                self._session(db,session_id)
                decision=self._match(db,session_id,self._profiles(db,session_id),embedding,windows)
                decision.update(quality=result['quality'],model_id=self.identity,compute_seconds=result.get('elapsed_seconds'))
                if decision['state']=='matched':
                    casting=db.execute('SELECT * FROM session_castings WHERE session_id=? AND player_id=?',(session_id,decision['player_id'])).fetchone()
                    if casting:decision['suggested_selection']={'table_session_id':session_id,'casting_id':casting['id'],'expected_casting_version':casting['version'],'role':casting['role']}
                elif decision.get('anonymous_id'):
                    decision['suggested_selection']={'table_session_id':session_id,'anonymous_id':decision['anonymous_id'],'role':'player_character'}
                return decision

    def validate_decision(self, decision):
        selection=decision.get('suggested_selection') or {}
        with self.library.db.connect() as db:
            if decision.get('model_id')!=self.identity or not selection.get('table_session_id'):return False
            profiles=self._profiles(db,selection['table_session_id'])
            from .short_answers import valid
            for check in decision.get('context_evidence',{}).get('checks',[]):
                if check.get('duration_matched') and not valid(self,db,selection['table_session_id'],profiles,check['duration_matched']):return False
            if decision.get('matching_basis')==ENROLLMENT_PROTOCOL:
                if decision.get('short_answer_evidence'):
                    return bool(profiles) and valid(self,db,selection['table_session_id'],profiles,decision)
                return bool(profiles) and decision.get('profile_scope')==self._calibration_scope(db,selection['table_session_id'],profiles)
            calibration=db.execute('SELECT * FROM speaker_calibrations WHERE id=? AND session_id=? AND model_id=?',(decision.get('calibration_id'),selection.get('table_session_id'),self.identity)).fetchone()
            if not calibration or decision.get('model_id')!=self.identity or json.loads(calibration['metrics_json']).get('protocol_version')!=CALIBRATION_PROTOCOL:return False
            profiles=self._profiles(db,selection['table_session_id'])
            return json.loads(calibration['profile_set_json'])==self._calibration_scope(db,selection['table_session_id'],profiles)

    async def delete_profile(self, player_id, expected_version):
        async with self.operation():
            with self.library.transaction() as db:
                # Deletion remains available for archived players and campaigns.
                player=self.roster.row(db,'campaign_players',player_id)
                profile=db.execute('SELECT * FROM speaker_profiles WHERE player_id=?',(player_id,)).fetchone()
                if (profile['version'] if profile else 0)!=expected_version:raise LibraryError(409,'Speaker profile changed. Reload before deleting.')
                rows=[dict(r) for r in db.execute('SELECT * FROM speaker_enrollments WHERE player_id=?',(player_id,))]
                rows += [dict(r) for r in db.execute('SELECT * FROM speaker_probes WHERE expected_player_id=?',(player_id,))]
                if profile:
                    db.execute('DELETE FROM speaker_profile_revisions WHERE profile_id=?',(profile['id'],));db.execute('DELETE FROM speaker_profiles WHERE id=?',(profile['id'],))
                db.execute('DELETE FROM speaker_enrollments WHERE player_id=?',(player_id,));db.execute('DELETE FROM speaker_probes WHERE expected_player_id=?',(player_id,))
                sessions=[r[0] for r in db.execute('SELECT id FROM table_sessions WHERE campaign_id=?',(player['campaign_id'],))]
                for session in sessions:
                    db.execute('DELETE FROM speaker_calibrations WHERE session_id=?',(session,));db.execute('DELETE FROM speaker_clusters WHERE session_id=?',(session,))
            self.short_answer_banks.clear()
            self._remove_files(rows)
            return {'deleted':True,'detail':'Local enrollment, known validation recordings and derived matching data removed. Existing exported files and backups are separate copies; remove those separately if needed.'}
