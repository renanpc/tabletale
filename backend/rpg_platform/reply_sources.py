"""Accepted words survive interrupted output; delivery requires actual evidence."""
import hashlib
import json

from .acquaintance import AcquaintanceStore
from .input_groups import InputGroups
from .knowledge import KnowledgeStore
from .library import LibraryError,identifier,timestamp
from .speaker_context import public_speaker,public_introductions

MAX_SOURCE_TURNS=16
MAX_MEMBERS=32
MAX_CHARACTERS=8000


def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True)


class ReplySources:
    def __init__(self,store):self.store=store;self.library=store.library

    @staticmethod
    def supported(db):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reply_source_snapshots'").fetchone())

    def settings(self,db,cid):
        self.store._conversation(db,cid)
        row=db.execute('SELECT * FROM conversation_reply_settings WHERE conversation_id=?',(cid,)).fetchone()
        return dict(row) if row else {'conversation_id':cid,'mode':'immediate','close_ms':600,'version':0}

    def update_settings(self,cid,body):
        with self.library.transaction() as db:
            old=self.settings(db,cid);conv=self.store._conversation(db,cid);char=self.library._row(db,conv['character_id'])
            if conv['archived'] or char['archived'] or self.library._campaign(db,char['campaign_id'])['archived']:raise LibraryError(409,'Restore this conversation and its character/campaign before changing reply timing.')
            if old['version']!=body.expected_version:raise LibraryError(409,'Reply timing changed. Reload before editing it.')
            db.execute('INSERT INTO conversation_reply_settings VALUES (?,?,?,?,?) ON CONFLICT(conversation_id) DO UPDATE SET mode=excluded.mode,close_ms=excluded.close_ms,version=excluded.version,updated_at=excluded.updated_at',(cid,body.mode,body.close_ms,old['version']+1,timestamp()))
            return self.settings(db,cid)

    @staticmethod
    def controls(db,tid,close_now=True,manual=False):
        if ReplySources.supported(db):db.execute('INSERT INTO turn_reply_controls VALUES (?,?,?,?)',(tid,int(close_now),int(manual),timestamp()))

    def source_view(self,db,row,position):
        if row['input_kind']=='reply_only' or not row['user_text'].strip():return None
        config=json.loads(row['config_json'])
        if config.get('knowledge',{}).get('scene_position',0)>position:return None
        item={**dict(row),'config':config,'attribution':json.loads(row['attribution_json']) if row['attribution_json'] else None}
        view=InputGroups(self.store).model_view(db,item,position)
        grouped=view is not None
        if view is not None:members=view['members']
        else:
            if config.get('input_delivery',{}).get('audible',True) is False or (config.get('speaker_context') or {}).get('role')=='out_of_character':return None
            view=AcquaintanceStore(self.library).render_evidence(db,row['character_id'],item,position)
            members=[{'position':0,'speaker':public_speaker(view['speaker_context']) or public_speaker({'role':'gm_narration'}),'text':view['user_text'],
                      'accepted_introductions':public_introductions(view['accepted_introductions'],True),'unresolved_introductions':public_introductions(view['unresolved_introductions'])}]
        if not members:return None
        revision=AcquaintanceStore.source_revision(db,row['id'])
        resolution=db.execute('SELECT * FROM input_resolution_events WHERE source_turn_id=? AND source_revision=? ORDER BY created_at DESC,id DESC LIMIT 1',(row['id'],revision)).fetchone()
        return {'source_id':row['id'],'revision':revision,'resolution_id':resolution['id'] if resolution else None,'dismissed':bool(resolution and resolution['kind']=='dismissed'),
                'created_at':row['created_at'],'members':members,'is_group':grouped}

    def _snapshot(self,db,reply,source,ordinal,basis='accepted_input'):
        db.execute('INSERT OR IGNORE INTO reply_source_snapshots VALUES (?,?,?,?,?,?,?,?,?,?)',
                   (identifier(),reply['id'],reply['attempt'],source['source_id'],source['revision'],source['resolution_id'] if basis=='accepted_input' else None,ordinal,encoded({'members':source['members'],'is_group':source['is_group']}),basis,timestamp()))

    def reconcile(self,db,cid):
        """Record delivery without treating generated/unplayed speech as heard."""
        if not self.supported(db):return
        current=list(db.execute('SELECT * FROM conversation_turns WHERE conversation_id=? ORDER BY created_at,id',(cid,)))
        rows=[]
        for row in current:
            for attempt in db.execute('SELECT snapshot_json FROM turn_attempts WHERE turn_id=? ORDER BY attempt',(row['id'],)):
                old=json.loads(attempt['snapshot_json'])
                rows.append({**old,'config_json':encoded(old['config']),'context_json':encoded(old.get('context',{})),'attribution_json':encoded(old['attribution']) if old.get('attribution') else None})
            rows.append(row)
        for row in rows:
            if not row['assistant_text'].strip():continue
            config=json.loads(row['config_json']);context=json.loads(row['context_json'])
            chunks=list(db.execute('SELECT * FROM turn_audio_chunks WHERE turn_id=? AND attempt=? ORDER BY sequence',(row['id'],row['attempt'])))
            cursor=0;contiguous=True
            for chunk in chunks:
                envelope=json.loads(chunk['envelope_json']);start=envelope.get('text_start');end=envelope.get('text_end')
                if start!=cursor or not isinstance(end,int) or end<cursor or envelope.get('text')!=row['assistant_text'][cursor:end]:contiguous=False;break
                cursor=end
            voice=bool(config.get('voice_revision_id'))
            from .speech_delivery import streams_complete
            evidence=None;kind=None
            if not voice and row['state']=='completed':kind='text_available';evidence={'text_sha256':hashlib.sha256(row['assistant_text'].encode()).hexdigest()}
            elif voice and chunks and contiguous and cursor==len(row['assistant_text']) and all(c['playback_complete'] for c in chunks) and streams_complete(chunks):
                kind='speech_heard';evidence={'chunk_ids':[c['id'] for c in chunks],'text_sha256':hashlib.sha256(row['assistant_text'].encode()).hexdigest()}
            if not kind:continue
            snapshots=db.execute('SELECT 1 FROM reply_source_snapshots WHERE reply_turn_id=? AND reply_attempt=?',(row['id'],row['attempt'])).fetchone()
            if not snapshots:
                # Older outputs only establish delivery of their own input.
                # They do not prove which earlier interrupted points were answered.
                if any(context.get(k,{}).get('needs_resolution') for k in ('input_correction','input_correction_dependency')):continue
                # A legacy attempt cannot establish delivery of a later corrected revision.
                if row['attempt']!=next(r['attempt'] for r in current if r['id']==row['id']):continue
                source=self.source_view(db,row,config.get('knowledge',{}).get('scene_position',0))
                if not source:continue
                self._snapshot(db,row,source,0,'legacy_own_reply')
            db.execute('INSERT OR IGNORE INTO reply_delivery_events VALUES (?,?,?,?,?,?)',(identifier(),row['id'],row['attempt'],kind,encoded(evidence),timestamp()))

    def pending(self,db,cid,*,cutoff=None,position=None,reconcile=True):
        if reconcile:self.reconcile(db,cid)
        conv=self.store._conversation(db,cid);char=self.library._row(db,conv['character_id'])
        if position is None:position=KnowledgeStore(self.library).scene(char['campaign_id'],db)['position']
        result=[]
        for row in db.execute('SELECT * FROM conversation_turns WHERE conversation_id=? ORDER BY created_at,id',(cid,)):
            if cutoff and (row['created_at'],row['id'])>cutoff:continue
            source=self.source_view(db,row,position)
            if not source or source['dismissed']:continue
            delivered=db.execute('SELECT 1 FROM reply_source_snapshots s JOIN reply_delivery_events e ON e.reply_turn_id=s.reply_turn_id AND e.reply_attempt=s.reply_attempt WHERE s.source_turn_id=? AND s.source_revision=? AND s.source_resolution_id IS ? LIMIT 1',(row['id'],source['revision'],source['resolution_id'])).fetchone()
            if not delivered:result.append(source)
        return result

    @staticmethod
    def check_budget(sources):
        members=[m for source in sources for m in source['members']]
        if len(sources)>MAX_SOURCE_TURNS or len(members)>MAX_MEMBERS or sum(len(m['text'])+1 for m in members)>MAX_CHARACTERS:
            raise LibraryError(429,'Unanswered contributions exceed the reply budget. Resolve or dismiss earlier input explicitly; all original words are retained.')

    def check_acceptance(self,db,cid):
        if self.supported(db):self.check_budget(self.pending(db,cid))

    def freeze(self,db,tid):
        row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone();config=json.loads(row['config_json'])
        existing=list(db.execute('SELECT * FROM reply_source_snapshots WHERE reply_turn_id=? AND reply_attempt=? ORDER BY source_ordinal',(tid,row['attempt'])))
        if existing:sources=[{**json.loads(s['projection_json']),'source_id':s['source_turn_id'],'revision':s['source_revision']} for s in existing]
        else:
            sources=self.pending(db,row['conversation_id'],cutoff=(row['created_at'],row['id']),position=config.get('knowledge',{}).get('scene_position',0))
            self.check_budget(sources)
            for ordinal,source in enumerate(sources):self._snapshot(db,row,source,ordinal)
        members=[m for source in sources for m in source['members']]
        if not members:return None
        config['speaker_context']=members[-1]['speaker'];config['accepted_introductions']=[c for m in members for c in m.get('accepted_introductions',[])];config['unresolved_introductions']=[c for m in members for c in m.get('unresolved_introductions',[])]
        if len(members)>1 or any(source.get('is_group') for source in sources):config['group_utterances']=members
        else:config.pop('group_utterances',None)
        config['carried_input']=len(sources)>1 or any(s['source_id']!=tid for s in sources)
        references=list(dict.fromkeys([m['speaker']['contact_ref'] for m in members if m['speaker'].get('contact_ref')]+[c['contact_ref'] for m in members for c in m.get('accepted_introductions',[])]))
        config['allowed_reply_contacts']=references
        db.execute('UPDATE conversation_turns SET config_json=? WHERE id=?',(encoded(config),tid))
        return config,'\n'.join(m['text'] for m in members),[s['source_id'] for s in sources]

    def summary(self,cid):
        with self.library.transaction() as db:
            sources=self.pending(db,cid)
            conv=self.store._conversation(db,cid);npc=self.library._row(db,conv['character_id']);position=KnowledgeStore(self.library).scene(npc['campaign_id'],db)['position']
            pending_ids={s['source_id'] for s in sources};resolved=[]
            for row in db.execute('SELECT * FROM conversation_turns WHERE conversation_id=? ORDER BY created_at,id',(cid,)):
                source=self.source_view(db,row,position)
                if source and source['source_id'] not in pending_ids:resolved.append({**source,'status':'dismissed' if source['dismissed'] else 'delivered'})
            return {'sources':sources,'settings':self.settings(db,cid),'characters':sum(len(m['text'])+1 for s in sources for m in s['members']),
                    'resolved':resolved,
                    'limits':{'source_turns':MAX_SOURCE_TURNS,'members':MAX_MEMBERS,'characters':MAX_CHARACTERS}}

    def suppress_unheard_before(self,tid):
        with self.library.transaction() as db:
            row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
            self.reconcile(db,row['conversation_id'])
            db.execute("UPDATE conversation_turns SET state='interrupted',error='Unplayed output superseded by a reply carrying pending contributions. Heard chunks and accepted input are retained.',updated_at=? WHERE conversation_id=? AND id!=? AND (created_at<? OR (created_at=? AND id<?)) AND state='completed' AND audio_json IS NOT NULL AND playback_complete=0 AND NOT EXISTS (SELECT 1 FROM reply_delivery_events e WHERE e.reply_turn_id=conversation_turns.id AND e.reply_attempt=conversation_turns.attempt)",
                       (timestamp(),row['conversation_id'],tid,row['created_at'],row['created_at'],tid))

    def answer(self,aid,body):
        client,command=str(body.client_id),str(body.command_id);request_hash=hashlib.sha256(b'answer-pending-v1').hexdigest()
        with self.library.transaction() as db:
            known=db.execute('SELECT * FROM conversation_turns WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if known:
                if known['input_kind']!='reply_only' or known['request_hash']!=request_hash:raise LibraryError(409,'Command belongs to another operation.')
                return known['id'],False
            active=self.store._active(db,aid,client);sources=self.pending(db,active['conversation_id']);self.check_budget(sources)
            if not sources:raise LibraryError(409,'There are no unanswered directed contributions. Activation remains silent.')
            tid,now=identifier(),timestamp();config={**active['config'],'knowledge':KnowledgeStore(self.library).snapshot(db,active['character_id'])}
            db.execute('INSERT INTO conversation_turns(id,client_id,command_id,request_hash,activation_id,character_id,conversation_id,config_json,state,input_kind,user_text,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (tid,client,command,request_hash,aid,active['character_id'],active['conversation_id'],encoded(config),'queued','reply_only','',now,now))
            self.controls(db,tid,True,True)
            db.execute("UPDATE conversation_turns SET state='interrupted',error='Output replaced by an explicit reply to pending input; accepted words are retained.',updated_at=? WHERE conversation_id=? AND id!=? AND (state NOT IN ('completed','failed','obsolete','interrupted') OR (state='completed' AND audio_json IS NOT NULL AND playback_complete=0))",(now,active['conversation_id'],tid))
            self.store._event(db,active,'reply.pending_closed',{'source_turn_ids':[s['source_id'] for s in sources]},tid)
            return tid,True

    def resolve(self,aid,tid,body):
        values=body.model_dump(mode='json');request_hash=hashlib.sha256(encoded(values).encode()).hexdigest();client=values['client_id']
        with self.library.transaction() as db:
            known=db.execute('SELECT * FROM input_resolution_events WHERE client_id=? AND command_id=?',(client,values['command_id'])).fetchone()
            if known:
                if known['source_turn_id']!=tid or known['request_hash']!=request_hash:raise LibraryError(409,'Resolution command belongs to another input.')
                return {'event_id':known['id'],'created':False}
            active=self.store._active(db,aid,client);row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
            if not row or row['conversation_id']!=active['conversation_id']:raise LibraryError(409,'Input resolution belongs to another conversation.')
            source=self.source_view(db,row,KnowledgeStore(self.library).scene(self.library._row(db,row['character_id'])['campaign_id'],db)['position'])
            if not source or source['revision']!=body.expected_source_revision:raise LibraryError(409,'Directed input changed or is unavailable. Reload before resolving it.')
            if not body.reason.strip():raise LibraryError(422,'Record why this input is being resolved.')
            covered=db.execute('SELECT 1 FROM reply_source_snapshots s JOIN reply_delivery_events e ON e.reply_turn_id=s.reply_turn_id AND e.reply_attempt=s.reply_attempt WHERE s.source_turn_id=? AND s.source_revision=? AND s.source_resolution_id IS ? LIMIT 1',(tid,source['revision'],source['resolution_id'])).fetchone()
            if body.action=='dismissed' and source['dismissed'] or body.action=='reopened' and not source['dismissed'] and not covered:raise LibraryError(409,'This input is already in that resolution state.')
            event=identifier();db.execute('INSERT INTO input_resolution_events VALUES (?,?,?,?,?,?,?,?,?)',(event,tid,source['revision'],body.action,client,values['command_id'],request_hash,body.reason.strip(),timestamp()))
            db.execute("UPDATE conversation_turns SET state='interrupted',error='A source contribution was resolved by the GM. Original output retained; close pending input explicitly.',updated_at=? WHERE id IN (SELECT reply_turn_id FROM reply_source_snapshots WHERE source_turn_id=? AND source_revision=?) AND (state NOT IN ('completed','failed','obsolete','interrupted') OR (state='completed' AND audio_json IS NOT NULL AND playback_complete=0))",(timestamp(),tid,source['revision']))
            if body.action=='reopened':self.check_acceptance(db,row['conversation_id'])
            self.store._event(db,active,'input.resolved',{'source_turn_id':tid,'resolution_event_id':event,'action':body.action})
            return {'event_id':event,'created':True}
