"""Whole unaccepted-source recovery without invented original word alignment."""
import hashlib
import json
from uuid import UUID,uuid5

from .conversation_models import SubmitGroup,ReplaceCapture
from .input_groups import InputGroups,command_values,encoded
from .library import LibraryError,identifier,timestamp


def digest(value):return hashlib.sha256(encoded(value).encode()).hexdigest()


class CaptureRepairs:
    def __init__(self,store):self.store=store;self.library=store.library
    @staticmethod
    def supported(db):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='capture_repair_intents'").fetchone())

    @staticmethod
    def waiting_count(db,conversation,client):
        if not CaptureRepairs.supported(db):return db.execute("SELECT count(*) FROM recordings WHERE conversation_id=? AND client_id=? AND state IN ('queued','transcribing','review')",(conversation,client)).fetchone()[0]
        return db.execute("SELECT count(*) FROM recordings r WHERE r.conversation_id=? AND r.client_id=? AND r.state IN ('queued','transcribing','review') AND NOT EXISTS(SELECT 1 FROM capture_recovery_reservations s WHERE s.recording_id=r.id)",(conversation,client)).fetchone()[0]

    def original(self,db,active,rid,*,allow_cancelled=False):
        row=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone()
        if not row:raise LibraryError(404,'Original held recording not found.')
        if any(row[k]!=active[k] for k in ('character_id','conversation_id','client_id')):raise LibraryError(409,'Whole-capture recovery belongs to the original NPC, conversation and recorder session.')
        if row['turn_id'] or row['state']=='submitted':raise LibraryError(409,'This recording was already accepted. Use accepted source-word correction and linked repetition.')
        if row['state'] not in ({'review','failed','cancelled'} if allow_cancelled else {'review','failed'}):raise LibraryError(409,'Wait for the original operation to finish or recover the held recording before repeating it.')
        if db.execute('SELECT 1 FROM capture_replacements WHERE original_recording_id=?',(rid,)).fetchone():raise LibraryError(409,'This whole recording already has a replacement. Correct its accepted replacement source instead.')
        if db.execute('SELECT 1 FROM capture_repair_intents WHERE recording_id=?',(rid,)).fetchone():raise LibraryError(409,'This is a replacement attempt. Retry or discard it, then repeat its original held source; do not create nested repair chains.')
        return row

    def snapshot(self,db,row):
        from .source_frames import SourceFrames
        raw=SourceFrames(self.store).raw(row)
        speaker=db.execute('SELECT version,capture_json FROM recording_speakers WHERE recording_id=?',(row['id'],)).fetchone()
        return {**{k:row[k] for k in ('client_id','character_id','conversation_id','activation_id','state','request_hash','updated_at')},'recording_id':row['id'],
                'source_sha256':hashlib.sha256(raw).hexdigest(),'source_bytes':len(raw),'transcript_hash':digest([row['original_text'],row['review_text'],row['error']]),
                'speaker_version':speaker['version'] if speaker else None,'capture_hash':digest(json.loads(speaker['capture_json'])) if speaker else None,
                'capture_metadata':json.loads(speaker['capture_json']) if speaker else None,
                'analyses':[dict(r) for r in db.execute('SELECT id,revision,source_sha256,normalized_sha256 FROM recording_analyses WHERE recording_id=? ORDER BY revision',(row['id'],))],
                'recovery_event_ids':[r[0] for r in db.execute('SELECT id FROM source_recovery_events WHERE recording_id=? ORDER BY created_at,id',(row['id'],))],
                'frame_event_ids':[r[0] for r in db.execute('SELECT id FROM frame_review_events WHERE recording_id=? ORDER BY created_at,id',(row['id'],))]}

    def prepare(self,db,active,values):
        repair=(values or {}).get('repair')
        if not self.supported(db):
            if repair:raise LibraryError(503,'Restart the updated application to enable whole-capture recovery.')
            return None
        if not values:return None
        pending=self.waiting_count(db,active['conversation_id'],active['client_id'])
        if pending>=self.store.settings.turn_queue_limit+(1 if repair else 0):raise LibraryError(429,'Capture intake is full. Review pending sources before recording more speech.')
        if not repair:return None
        if not values.get('multi_speaker') or not repair.get('confirm') or not repair['reason'].strip():raise LibraryError(422,'Confirm the full-source recovery reason and use complete source-word review.')
        reserved=db.execute('SELECT 1 FROM capture_recovery_reservations WHERE original_recording_id=?',(str(repair['recording_id']),)).fetchone()
        self.original(db,active,str(repair['recording_id']),allow_cancelled=bool(reserved))
        # A single extra durable source can repair a blocked backlog. It never
        # creates an extra actual worker slot or an unlimited intake bypass.
        if db.execute("SELECT 1 FROM capture_repair_intents i JOIN recordings r ON r.id=i.recording_id WHERE r.conversation_id=? AND r.client_id=? AND r.state NOT IN ('submitted','cancelled') AND NOT EXISTS(SELECT 1 FROM capture_recovery_reservations s WHERE s.recording_id=r.id)",(active['conversation_id'],active['client_id'])).fetchone():raise LibraryError(409,'An unreviewed replacement attempt is already pending for this recorder. Review, retry or explicitly discard it first.')
        return repair

    def validate_intents(self,db,members,correcting_group,repair_original):
        if not self.supported(db):return
        for rid in {str(m.source.recording_id) for m in members if m.source}:
            intent=db.execute('SELECT * FROM capture_repair_intents WHERE recording_id=?',(rid,)).fetchone()
            if not intent:continue
            accepted=db.execute('SELECT group_id FROM recording_group_sources WHERE recording_id=?',(rid,)).fetchone()
            if accepted and accepted['group_id']==correcting_group:continue
            if intent['original_recording_id']!=repair_original:raise LibraryError(409,'This recording was made to recover an original held source. Use its explicit whole-capture replacement operation or discard this attempt.')

    def preview(self,aid,rid,client):
        with self.library.db.connect() as db:
            active=self.store._active(db,aid,client)
            if not self.supported(db):raise LibraryError(503,'Restart the updated application to review whole-capture recovery.')
            new=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone();intent=db.execute('SELECT * FROM capture_repair_intents WHERE recording_id=?',(rid,)).fetchone()
            if not new or not intent or any(new[k]!=active[k] for k in ('character_id','conversation_id','client_id')):raise LibraryError(409,'The repair recording belongs to its original conversation and recorder.')
            old=self.original(db,active,intent['original_recording_id'],allow_cancelled=True);snapshot=self.snapshot(db,old)
            reservation=db.execute('SELECT id FROM capture_recovery_reservations WHERE original_recording_id=? AND NOT EXISTS(SELECT 1 FROM capture_recovery_reservations later WHERE later.supersedes_id=capture_recovery_reservations.id) ORDER BY created_at DESC,id DESC LIMIT 1',(old['id'],)).fetchone()
            return {'original_recording_id':old['id'],'expected_etag':digest(snapshot),'reservation_id':reservation[0] if reservation else None,'reason':intent['reason'],'original':{'state':old['state'],'original_text':old['original_text'],'review_text':old['review_text'],'error':old['error'],'has_word_analysis':bool(snapshot['analyses'])}}

    @staticmethod
    def result(db,reservation,created,reason=None):
        link=db.execute('SELECT * FROM capture_replacements WHERE reservation_id=?',(reservation['id'],)).fetchone()
        turn=db.execute('SELECT turn_id FROM input_groups WHERE id=?',(link['replacement_group_id'],)).fetchone()[0] if link else None
        return {'replacement_id':link['id'] if link else None,'turn_id':turn,'created':created,'held':not bool(link),'reservation_id':reservation['id'],'held_reason':reason}

    def commit_in(self,db,active,reservation):
        link=db.execute('SELECT * FROM capture_replacements WHERE reservation_id=?',(reservation['id'],)).fetchone()
        if link:return self.result(db,reservation,False)
        if db.execute('SELECT 1 FROM capture_recovery_reservations WHERE supersedes_id=?',(reservation['id'],)).fetchone():raise LibraryError(409,'A newer reviewed draft superseded this saved recovery. Review the current reservation.')
        original=self.original(db,active,reservation['original_recording_id'],allow_cancelled=True)
        before=json.loads(reservation['original_snapshot_json']);current=self.snapshot(db,original)
        # Structured capture metadata is remapped with imported identities;
        # its original hash remains provenance in the pre-import namespace.
        if any(current[k]!=before[k] for k in before if k not in {'state','updated_at','capture_hash'}):raise LibraryError(409,'The retained original source changed after recovery was saved. Restore or explicitly review it before commitment.')
        proposed=json.loads(reservation['proposed_group_json'])
        group=SubmitGroup.model_validate({'client_id':active['client_id'],'command_id':str(uuid5(UUID(reservation['command_id']),'whole-capture-repetition')),'members':proposed['members'],'close_now':proposed.get('close_now',True)})
        db.execute('SAVEPOINT recovery_accept')
        try:tid,_=InputGroups(self.store).accept(active['id'],group,_db=db,_repair_original=original['id'])
        except LibraryError as exc:
            db.execute('ROLLBACK TO recovery_accept');db.execute('RELEASE recovery_accept')
            text=str(exc.detail).lower()
            if exc.status==429 or exc.status==409 and any(term in text for term in ('earlier capture','earlier upload','arrived late','source order')):return self.result(db,reservation,False,exc.detail)
            raise
        db.execute('RELEASE recovery_accept')
        gid=db.execute('SELECT id FROM input_groups WHERE turn_id=?',(tid,)).fetchone()[0];link=identifier()
        db.execute('INSERT INTO capture_replacements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',(link,reservation['client_id'],reservation['command_id'],reservation['activation_id'],active['conversation_id'],original['id'],gid,reservation['request_hash'],reservation['expected_etag'],reservation['original_snapshot_json'],reservation['reason'],timestamp(),reservation['id']))
        self.store._event(db,active,'capture.replaced',{'replacement_id':link,'original_recording_id':original['id']},tid)
        return self.result(db,reservation,True)

    def commit(self,aid,reservation_id,client):
        with self.library.transaction() as db:
            reservation=db.execute('SELECT * FROM capture_recovery_reservations WHERE id=?',(reservation_id,)).fetchone()
            if not reservation:raise LibraryError(404,'Saved recovery not found.')
            scope=self.store._activation(db,aid)
            if reservation['client_id']!=client or scope['client_id']!=client or scope['conversation_id']!=reservation['conversation_id']:raise LibraryError(409,'Saved recovery belongs to its original conversation and recorder session.')
            if db.execute('SELECT 1 FROM capture_replacements WHERE reservation_id=?',(reservation_id,)).fetchone():return self.result(db,reservation,False)
            active=self.store._active(db,aid,client)
            return self.commit_in(db,active,reservation)

    def saved(self,aid,reservation_id,client):
        with self.library.db.connect() as db:
            active=self.store._active(db,aid,client);row=db.execute('SELECT * FROM capture_recovery_reservations WHERE id=?',(reservation_id,)).fetchone()
            if not row or row['client_id']!=client or row['conversation_id']!=active['conversation_id']:raise LibraryError(409,'Saved recovery belongs to its original conversation and recorder session.')
            result=self.result(db,row,False)
            following=db.execute('SELECT id FROM capture_recovery_reservations WHERE supersedes_id=?',(reservation_id,)).fetchone()
            return {**result,'recording_id':row['recording_id'],'original_recording_id':row['original_recording_id'],'reason':row['reason'],'created_at':row['created_at'],'superseded_by':following[0] if following else None,'proposed':json.loads(row['proposed_group_json'])}

    def replace(self,aid,body,*,busy_sources=()):
        values=command_values(body);client=values['client_id'];command=values['command_id'];request_hash=digest(values)
        with self.library.transaction() as db:
            if not self.supported(db):raise LibraryError(503,'Restart the updated application to enable whole-capture replacement.')
            known=db.execute('SELECT * FROM capture_replacements WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if known:
                if known['request_hash']!=request_hash or known['activation_id']!=aid:raise LibraryError(409,'Whole-capture replacement command belongs to different input.')
                tid=db.execute('SELECT turn_id FROM input_groups WHERE id=?',(known['replacement_group_id'],)).fetchone()[0]
                return {'replacement_id':known['id'],'turn_id':tid,'created':False,'held':False,'reservation_id':known['reservation_id']}
            reserved=db.execute('SELECT * FROM capture_recovery_reservations WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if reserved:
                if reserved['request_hash']!=request_hash or reserved['activation_id']!=aid:raise LibraryError(409,'Saved recovery command belongs to different input.')
                return self.result(db,reserved,False,'Recovery review is saved on the PC. Commit it explicitly after earlier sources are resolved.')
            active=self.store._active(db,aid,client);original=self.original(db,active,str(body.original_recording_id),allow_cancelled=True)
            if original['id'] in busy_sources:raise LibraryError(409,'The original local analysis is still running. Wait for its actual operation to finish.')
            snapshot=self.snapshot(db,original)
            if digest(snapshot)!=body.expected_etag:raise LibraryError(409,'The original held recording changed. Refresh its preview and confirm again.')
            rid=str(body.members[0].source.recording_id);intent=db.execute('SELECT * FROM capture_repair_intents WHERE recording_id=?',(rid,)).fetchone()
            if not intent or intent['original_recording_id']!=original['id'] or rid==original['id']:raise LibraryError(422,'Select the complete separate recording made for this original held source.')
            if not body.reason.strip():raise LibraryError(422,'Record the whole-capture replacement reason.')
            if not any(m.audible and (m.attribution.role if m.attribution else m.role)!='out_of_character' for m in body.members):raise LibraryError(422,'Review at least one audible replacement contribution for the NPC.')
            latest=db.execute('SELECT * FROM capture_recovery_reservations WHERE original_recording_id=? AND NOT EXISTS(SELECT 1 FROM capture_recovery_reservations later WHERE later.supersedes_id=capture_recovery_reservations.id) ORDER BY created_at DESC,id DESC LIMIT 1',(original['id'],)).fetchone()
            if (latest['id'] if latest else None)!=(str(body.supersedes_reservation_id) if body.supersedes_reservation_id else None):raise LibraryError(409,'Saved recovery review changed. Refresh its preview before revising it.')
            from .recording_analysis import RecordingAnalysis
            RecordingAnalysis(self.store).validate_sources(db,active,body.members,repair_original=original['id'],defer_order=True)
            for member in body.members:
                source=member.source
                for event,table in ((source.recovery_event_id,'source_recovery_events'),(source.frame_review_event_id,'frame_review_events')):
                    if event and not db.execute('SELECT 1 FROM '+table+' WHERE id=? AND recording_id=?',(str(event),rid)).fetchone():raise LibraryError(422,'Reviewed recovery decisions must belong to this replacement recording.')
            db.execute('SAVEPOINT recovery_speakers')
            try:
                InputGroups(self.store).prepare(db,active['character_id'],body.members)
                from .table_store import TableStore
                npc=self.library._row(db,active['character_id'])
                for member in body.members:
                    if not member.audible or (member.attribution.role if member.attribution else member.role)=='out_of_character':continue
                    for listener in member.listening_npc_ids:
                        target=self.library._row(db,str(listener))
                        if target['campaign_id']!=npc['campaign_id'] or target['archived']:raise LibraryError(422,'Every listening NPC must be active in this campaign.')
                    if member.introduction_subject:TableStore(self.library).resolve(db,active['character_id'],member.introduction_subject)
            finally:db.execute('ROLLBACK TO recovery_speakers');db.execute('RELEASE recovery_speakers')
            # A complete reviewed reservation is durable before this dependency
            # is resolved. Names/counts are accepted only at its source position.
            reservation=identifier()
            db.execute('INSERT INTO capture_recovery_reservations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(reservation,client,command,aid,active['conversation_id'],original['id'],rid,request_hash,body.expected_etag,encoded(snapshot),encoded(values),body.reason.strip(),latest['id'] if latest else None,timestamp()))
            if latest and latest['recording_id']!=rid:db.execute("UPDATE recordings SET state='cancelled',updated_at=? WHERE id=? AND turn_id IS NULL",(timestamp(),latest['recording_id']))
            db.execute("UPDATE recordings SET state='cancelled',updated_at=? WHERE id=?",(timestamp(),original['id']))
            row=db.execute('SELECT * FROM capture_recovery_reservations WHERE id=?',(reservation,)).fetchone()
            result=self.commit_in(db,active,row);result['created']=True
            self.store._event(db,active,'capture.recovery_saved',{'reservation_id':reservation,'original_recording_id':original['id']})
            return result


def validate_package(rows,files):
    recordings={r['id']:r for r in rows['recordings']};speakers={s['recording_id']:json.loads(s['capture_json']) for s in rows['recording_speakers']}
    intents={i['recording_id']:i for i in rows['capture_repair_intents']};groups={g['id']:g for g in rows['input_groups']};activations={a['id']:a for a in rows['activations']}
    analyses={a['id']:a for a in rows['recording_analyses']};recoveries={e['id']:e for e in rows['source_recovery_events']};frames={e['id']:e for e in rows['frame_review_events']}
    reservations={r['id']:r for r in rows['capture_recovery_reservations']}
    for rid,intent in intents.items():
        new=recordings[rid];old=recordings[intent['original_recording_id']];metadata=speakers[rid].get('repair')
        if rid==old['id'] or old['id'] in intents or any(new[k]!=old[k] for k in ('character_id','conversation_id','client_id')):raise ValueError('repair intent source scope')
        if not metadata or metadata['recording_id']!=old['id'] or metadata['reason'].strip()!=intent['reason'] or metadata.get('confirm') is not True:raise ValueError('repair intent upload evidence')
    for row in reservations.values():
        old=recordings[row['original_recording_id']];new=recordings[row['recording_id']];active=activations[row['activation_id']];snapshot=json.loads(row['original_snapshot_json']);proposed=ReplaceCapture.model_validate(json.loads(row['proposed_group_json']))
        if old['turn_id'] or old['state']!='cancelled' or any(old[k]!=new[k] or old[k]!=active[k] or old[k]!=snapshot[k] for k in ('character_id','conversation_id','client_id')) or row['conversation_id']!=old['conversation_id'] or row['client_id']!=old['client_id']:raise ValueError('recovery reservation scope')
        if snapshot['recording_id']!=old['id'] or snapshot['request_hash']!=old['request_hash'] or str(proposed.original_recording_id)!=old['id'] or str(proposed.client_id)!=row['client_id'] or str(proposed.command_id)!=row['command_id'] or str(proposed.members[0].source.recording_id)!=new['id'] or intents[new['id']]['original_recording_id']!=old['id']:raise ValueError('recovery proposal ownership')
        if proposed.expected_etag!=row['expected_etag'] or proposed.reason.strip()!=row['reason']:raise ValueError('recovery reviewed decision')
        seen=set();current=row
        while current['supersedes_id']:
            if current['id'] in seen:raise ValueError('cyclic recovery review history')
            seen.add(current['id']);current=reservations[current['supersedes_id']]
        prior_activation=activations[snapshot['activation_id']]
        if any(prior_activation[k]!=old[k] for k in ('character_id','conversation_id','client_id')):raise ValueError('reserved original activation')
        for item in snapshot['analyses']:
            actual=analyses[item['id']]
            if actual['recording_id']!=old['id'] or any(actual[k]!=item[k] for k in ('revision','source_sha256','normalized_sha256')):raise ValueError('reserved original analysis')
        if any(recoveries[e]['recording_id']!=old['id'] for e in snapshot['recovery_event_ids']) or any(frames[e]['recording_id']!=old['id'] for e in snapshot['frame_event_ids']):raise ValueError('reserved original decision')
        if row['supersedes_id']:
            previous=reservations[row['supersedes_id']]
            if previous['original_recording_id']!=old['id'] or previous['client_id']!=row['client_id'] or previous['created_at']>row['created_at'] or str(proposed.supersedes_reservation_id)!=previous['id']:raise ValueError('recovery reservation revision')
        elif proposed.supersedes_reservation_id:raise ValueError('missing recovery predecessor')
        if old['input_path'] in files and hashlib.sha256(files[old['input_path']]).hexdigest()!=snapshot['source_sha256']:raise ValueError('reserved original raw hash')
        analysis=analyses[str(proposed.members[0].source.analysis_id)]
        ids=[i for member in proposed.members for i in member.source.word_ids]
        if analysis['recording_id']!=new['id'] or any(str(m.source.analysis_id)!=analysis['id'] for m in proposed.members) or ids!=list(range(len(json.loads(analysis['transcript_json'])['words']))):raise ValueError('reserved complete replacement words')
        for member in proposed.members:
            if member.source.recovery_event_id and recoveries[str(member.source.recovery_event_id)]['recording_id']!=new['id']:raise ValueError('reserved new recovery decision')
            if member.source.frame_review_event_id and frames[str(member.source.frame_review_event_id)]['recording_id']!=new['id']:raise ValueError('reserved new frame decision')
    for link in rows['capture_replacements']:
        old=recordings[link['original_recording_id']];group=groups[link['replacement_group_id']];active=activations[link['activation_id']];snapshot=json.loads(link['original_snapshot_json'])
        if old['turn_id'] or old['state']!='cancelled' or snapshot['recording_id']!=old['id'] or snapshot['request_hash']!=old['request_hash'] or snapshot['state'] not in {'failed','review','cancelled'}:raise ValueError('whole replacement original evidence')
        if old['conversation_id']!=link['conversation_id'] or any(group[k]!=old[k] or active[k]!=old[k] or snapshot[k]!=old[k] for k in ('character_id','conversation_id','client_id')) or link['client_id']!=old['client_id'] or not link['reason'].strip():raise ValueError('whole replacement scope')
        reserved=reservations[link['reservation_id']]
        if any(link[k]!=reserved[k] for k in ('client_id','command_id','activation_id','conversation_id','original_recording_id','request_hash','expected_etag','original_snapshot_json','reason')) or any(r['supersedes_id']==reserved['id'] for r in reservations.values()):raise ValueError('whole replacement reservation receipt')
        members=[s for m in sorted(rows['input_group_members'],key=lambda m:m['position']) if m['group_id']==group['id'] and m['revision']==1 for s in json.loads(m['source_json'])['contributions']]
        if not members or any(not m.get('source') for m in members):raise ValueError('whole replacement complete source')
        if members!=json.loads(reserved['proposed_group_json'])['members']:raise ValueError('accepted recovery differs from reviewed proposal')
        sources={s['source']['recording_id'] for s in members}
        if len(sources)!=1 or intents[next(iter(sources))]['original_recording_id']!=old['id']:raise ValueError('whole replacement intent binding')
        if old['input_path'] in files and (len(files[old['input_path']])!=snapshot['source_bytes'] or hashlib.sha256(files[old['input_path']]).hexdigest()!=snapshot['source_sha256']):raise ValueError('whole replacement raw hash')
        for item in snapshot['analyses']:
            actual=analyses[item['id']]
            if actual['recording_id']!=old['id'] or any(actual[k]!=item[k] for k in ('revision','source_sha256','normalized_sha256')):raise ValueError('whole replacement analysis reference')
        if any(recoveries[e]['recording_id']!=old['id'] for e in snapshot['recovery_event_ids']) or any(frames[e]['recording_id']!=old['id'] for e in snapshot['frame_event_ids']):raise ValueError('whole replacement decision scope')
