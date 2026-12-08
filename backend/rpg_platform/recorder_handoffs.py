"""Resume another device's PC-acknowledged sources without rewriting ownership."""
import hashlib
import json
from uuid import UUID,uuid5

from .conversation_models import Activate
from .library import LibraryError,identifier,timestamp


def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True)
def digest(value):return hashlib.sha256(encoded(value).encode()).hexdigest()
def supported(db):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recorder_handoffs'").fetchone())


class RecorderHandoffs:
    def __init__(self,store):self.store=store;self.library=store.library

    def batches(self,db,active):
        rows=db.execute("SELECT * FROM recordings WHERE conversation_id=? AND character_id=? AND client_id!=? AND state NOT IN ('submitted','cancelled') AND turn_id IS NULL ORDER BY created_at,id",(active['conversation_id'],active['character_id'],active['client_id'])).fetchall()
        groups={}
        for row in rows:
            rid=row['id'];speaker=db.execute('SELECT * FROM recording_speakers WHERE recording_id=?',(rid,)).fetchone()
            analyses=[dict(r) for r in db.execute('SELECT id,revision,source_sha256,normalized_sha256 FROM recording_analyses WHERE recording_id=? ORDER BY revision',(rid,))]
            source={k:row[k] for k in ('id','client_id','activation_id','character_id','conversation_id','state','request_hash','updated_at')}
            source['recording_id']=source.pop('id');source['transcript_hash']=digest([row['original_text'],row['review_text']])
            source['speaker_version']=speaker['version'] if speaker else None;source['capture_hash']=digest(json.loads(speaker['capture_json'])) if speaker else None
            source['analyses']=analyses
            source['recovery_event_ids']=[r[0] for r in db.execute('SELECT id FROM source_recovery_events WHERE recording_id=? ORDER BY created_at,id',(rid,))]
            source['frame_event_ids']=[r[0] for r in db.execute('SELECT id FROM frame_review_events WHERE recording_id=? ORDER BY created_at,id',(rid,))]
            group=groups.setdefault(row['client_id'],{'recorder_client_id':row['client_id'],'sources':[],'previews':[]})
            group['sources'].append(source);group['previews'].append({'recording_id':rid,'state':row['state'],'text':row['review_text'] or row['original_text'],'table_session_id':speaker['table_session_id'] if speaker else None,'capture_sequence':speaker['capture_sequence'] if speaker else None})
        return [{**g,'expected_etag':digest({'character_id':active['character_id'],'conversation_id':active['conversation_id'],'recorder_client_id':g['recorder_client_id'],'sources':g['sources']})} for g in groups.values()]

    def preview(self,aid,client):
        with self.library.db.connect() as db:
            active=self.store._active(db,aid,client)
            if not supported(db):return []
            return [{k:g[k] for k in ('recorder_client_id','expected_etag','previews')} for g in self.batches(db,active)]

    def result(self,db,row,created):
        active=self.store._activation(db,row['result_activation_id']);current=db.execute('SELECT active_id FROM coordinator_state WHERE id=1').fetchone()[0]
        return {'handoff_id':row['id'],'created':created,'activation':self.store._public_activation(active),'currently_active':current==active['id'] and active['state']=='ready','source_recording_ids':[s['recording_id'] for s in json.loads(row['source_snapshot_json'])]}

    def take_over(self,aid,body,*,busy_sources=()):
        values=body.model_dump(mode='json');client=values['client_id'];command=values['command_id'];request_hash=digest(values)
        with self.library.transaction() as db:
            if not supported(db):raise LibraryError(503,'Restart the updated application to enable recorder handoff.')
            scope=self.store._activation(db,aid)
            if scope['client_id']!=client:raise LibraryError(409,'Handoff belongs to its initiating browser session.')
            known=db.execute('SELECT * FROM recorder_handoffs WHERE initiating_client_id=? AND command_id=?',(client,command)).fetchone()
            if known:
                if known['request_hash']!=request_hash or known['source_activation_id']!=aid:raise LibraryError(409,'Handoff command belongs to another request.')
                return self.result(db,known,False)
            active=self.store._active(db,aid,client)
            if not body.reason.strip():raise LibraryError(422,'Record why you are taking over the original recorder session.')
            batch=next((g for g in self.batches(db,active) if g['recorder_client_id']==str(body.recorder_client_id)),None)
            if not batch or batch['expected_etag']!=body.expected_etag:raise LibraryError(409,'Pending recordings changed. Refresh the source preview and confirm again.')
            if any(s['recording_id'] in busy_sources or s['state'] in {'queued','transcribing'} for s in batch['sources']):raise LibraryError(409,'Original recording analysis is still running. Wait for its owned operation to finish before taking over.')
            if db.execute("SELECT 1 FROM recordings WHERE conversation_id=? AND client_id=? AND state NOT IN ('submitted','cancelled') AND turn_id IS NULL",(active['conversation_id'],client)).fetchone():raise LibraryError(409,'Review or explicitly discard this device’s pending PC recordings before taking over another recorder session.')
            previous=db.execute('SELECT selection_sequence FROM coordinator_clients WHERE id=?',(batch['recorder_client_id'],)).fetchone()
            request=Activate(client_id=batch['recorder_client_id'],command_id=uuid5(UUID(command),'original-recorder-handoff:'+client),selection_sequence=(previous[0] if previous else 0)+1,character_id=active['character_id'],conversation_id=active['conversation_id'])
            result=self.store.activate(request,_db=db)
            if result['state']!='ready':raise LibraryError(409,'The original session could not be prepared; no handoff was committed. '+str(result.get('error')))
            rid=identifier()
            db.execute('INSERT INTO recorder_handoffs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',(rid,client,command,aid,batch['recorder_client_id'],result['id'],active['character_id'],active['conversation_id'],request_hash,body.expected_etag,encoded(batch['sources']),body.reason.strip(),timestamp()))
            self.store._event(db,self.store._activation(db,result['id']),'recorder.handed_off',{'handoff_id':rid,'recording_ids':[s['recording_id'] for s in batch['sources']]})
            return self.result(db,db.execute('SELECT * FROM recorder_handoffs WHERE id=?',(rid,)).fetchone(),True)


def validate_package(rows):
    activations={a['id']:a for a in rows['activations']};recordings={r['id']:r for r in rows['recordings']}
    analyses={a['id']:a for a in rows['recording_analyses']}
    recoveries={e['id']:e for e in rows['source_recovery_events']};frames={e['id']:e for e in rows['frame_review_events']}
    for row in rows['recorder_handoffs']:
        source=activations[row['source_activation_id']];result=activations[row['result_activation_id']]
        if source['client_id']!=row['initiating_client_id'] or result['client_id']!=row['recorder_client_id'] or row['initiating_client_id']==row['recorder_client_id'] or not row['reason'].strip():raise ValueError('handoff recorder scope')
        if any(a['conversation_id']!=row['conversation_id'] or a['character_id']!=row['character_id'] for a in (source,result)):raise ValueError('handoff conversation scope')
        snapshot=json.loads(row['source_snapshot_json'])
        if not snapshot or len({s['recording_id'] for s in snapshot})!=len(snapshot):raise ValueError('handoff source set')
        for item in snapshot:
            recording=recordings[item['recording_id']];original=activations[item['activation_id']]
            if any(item[k]!=row[k] or recording[k]!=row[k] for k in ('character_id','conversation_id')) or item['client_id']!=row['recorder_client_id'] or recording['client_id']!=row['recorder_client_id'] or original['client_id']!=row['recorder_client_id'] or original['conversation_id']!=row['conversation_id']:raise ValueError('handoff original source scope')
            # Later retries may change a recording's active worker activation and
            # text; the immutable handoff snapshot retains its former version.
            if recording['request_hash']!=item['request_hash'] or item['state'] not in {'review','failed'}:raise ValueError('handoff source evidence')
            for analysis in item['analyses']:
                actual=analyses[analysis['id']]
                if actual['recording_id']!=recording['id'] or any(actual[k]!=analysis[k] for k in ('revision','source_sha256','normalized_sha256')):raise ValueError('handoff analysis evidence')
            if any(recoveries[e]['recording_id']!=recording['id'] for e in item['recovery_event_ids']) or any(frames[e]['recording_id']!=recording['id'] for e in item['frame_event_ids']):raise ValueError('handoff source decision scope')
