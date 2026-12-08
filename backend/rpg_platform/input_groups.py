"""Atomic ordered utterances, with private source snapshots and public projections."""
import copy
from contextlib import nullcontext
import hashlib
import json
from uuid import UUID,uuid5

from .acquaintance import AcquaintanceStore
from .knowledge import KnowledgeStore
from .library import LibraryError,identifier,timestamp
from .speaker_context import public_speaker,public_introductions
from .table_store import TableStore


def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True)


def contribution_values(member):
    value=member.model_dump(mode='json')
    if value.get('source') is None:value.pop('source',None)
    else:
        for key in ('recovery_event_id','frame_review_event_id'):
            if value['source'].get(key) is None:value['source'].pop(key,None)
        if value['source'].get('automatic') is False:value['source'].pop('automatic',None)
    return value


def command_values(body):
    value=body.model_dump(mode='json');value['members']=[contribution_values(member) for member in body.members]
    if value.get('close_now') is True:value.pop('close_now',None)
    return value


class InputGroups:
    def __init__(self,store):self.store=store;self.library=store.library

    @staticmethod
    def members(db,group):
        return [dict(r) for r in db.execute('SELECT * FROM input_group_members WHERE group_id=? AND revision=? ORDER BY position',(group['id'],group['revision']))]

    @staticmethod
    def directed(member):
        return json.loads(member['public_json']).get('role')!='out_of_character' and json.loads(member['delivery_json']).get('audible',True)

    @classmethod
    def describe(cls,db,tid):
        group=db.execute('SELECT * FROM input_groups WHERE turn_id=?',(tid,)).fetchone()
        if not group:return None
        return {**dict(group),'source':json.loads(group['source_json']),'members':[
            {**{k:m[k] for k in ('id','member_key','position','original_text','user_text')},
             'source':json.loads(m['source_json']),'attribution':json.loads(m['attribution_json']) if m['attribution_json'] else None,
             'delivery':json.loads(m['delivery_json']),'public':json.loads(m['public_json'])} for m in cls.members(db,group)]}

    def prepare(self,db,npc_id,members,frozen=None):
        fused=[];roster=TableStore(self.library)
        # Contacts and events roll back if even the last selection is stale.
        for member in members:
            source=contribution_values(member);original=(frozen or {}).get(str(member.id))
            unchanged=original and original.get('freeze_actor',True) and source['attribution']==original['source']['attribution'] and source['role']==original['source']['role']
            actor=copy.deepcopy(original['actor']) if unchanged else roster.resolve(db,npc_id,member.attribution,accepted=True,count=False)
            if actor and member.source and member.source.automatic:
                actor['method']='voice_match'
                actor['evidence']={'analysis_id':str(member.source.analysis_id),'recording_id':str(member.source.recording_id),'automatic':True}
            if actor and member.source and member.source.capture_confirmed:
                actor['method']='manual_capture'
                actor['evidence']={'analysis_id':str(member.source.analysis_id),'recording_id':str(member.source.recording_id),'basis':'quick_start'}
            public=actor['public'] if actor else {'role':member.role or 'gm_narration','contact_ref':None}
            delivery=member.delivery() or {}
            subjects=copy.deepcopy(original.get('subject_contacts',{})) if original and source.get('introduction_subject')==original['source'].get('introduction_subject') else {}
            rebind=bool(original and (original.get('rebind_subject') or source.get('introduction_subject')!=original['source'].get('introduction_subject')))
            key=encoded({'participant':actor.get('private') if actor else None,'role':public['role'],'delivery':delivery,'frozen_subjects':subjects,'rebind_subject':rebind})
            text=member.text.strip()
            if fused and fused[-1]['fusion_key']==key:
                fused[-1]['text']+=' '+text;fused[-1]['sources'].append(source)
            else:fused.append({'fusion_key':key,'actor':actor,'public':public,'delivery':delivery,'subject_contacts':subjects,'rebind_subject':rebind,'text':text,'sources':[source]})
        return fused

    def write_members(self,db,tid,gid,revision,fused,now):
        acq=AcquaintanceStore(self.library);npc=db.execute('SELECT character_id FROM conversation_turns WHERE id=?',(tid,)).fetchone()[0]
        for position,member in enumerate(fused):
            mid=str(uuid5(UUID(gid),':'.join(s['id'] for s in member['sources'])))
            actor=copy.deepcopy(member['actor']);public=member['public'];directed=public['role']!='out_of_character' and member['delivery'].get('audible',True)
            if directed:
                actor=acq.accept(db,tid,member['delivery'],revision=revision,utterance={'member_id':mid,'order':position,'text':member['text'],'attribution':actor,'frozen_introduction_subjects':member.get('subject_contacts',{}),'rebind_introduction_subject':member.get('rebind_subject',False)})
                public=actor['public'] if actor else public
                contact=acq.actor_contact(db,npc,actor)
                if contact:db.execute('UPDATE npc_contacts SET accepted_count=accepted_count+1 WHERE id=?',(contact['id'],))
            current=json.loads(db.execute('SELECT config_json FROM conversation_turns WHERE id=?',(tid,)).fetchone()[0])
            context={k:current.get(k,[]) if directed else [] for k in ('accepted_introductions','unresolved_introductions')}
            db.execute('INSERT INTO input_group_members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (identifier(),gid,revision,position,mid,encoded({'contributions':member['sources']}),member['text'],member['text'],encoded(actor) if actor else None,encoded(member['delivery']),encoded(public),encoded(context),now))

    def accept(self,aid,body,*,_db=None,_repair_original=None):
        values=command_values(body);client=values['client_id'];command=values['command_id']
        request_hash=hashlib.sha256(encoded(values).encode()).hexdigest()
        with self.library.transaction() if _db is None else nullcontext(_db) as db:
            previous=db.execute('SELECT * FROM conversation_turns WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if previous:
                group=db.execute('SELECT * FROM input_groups WHERE turn_id=?',(previous['id'],)).fetchone()
                if not group or group['request_hash']!=request_hash or group['activation_id']!=aid:raise LibraryError(409,'Group command already belongs to different input.')
                return previous['id'],False
            active=self.store._active(db,aid,client)
            from .recording_analysis import RecordingAnalysis
            bindings=RecordingAnalysis(self.store).validate_sources(db,active,body.members,repair_original=_repair_original)
            pending=db.execute("SELECT count(*) FROM conversation_turns WHERE activation_id=? AND state NOT IN ('completed','failed','obsolete','interrupted')",(aid,)).fetchone()[0]
            if pending>=self.store.settings.turn_queue_limit:raise LibraryError(429,'Input queue is full. Retain the whole group and retry after processing.')
            gid,tid,now=identifier(),identifier(),timestamp()
            fused=self.prepare(db,active['character_id'],body.members)
            config={**active['config'],'knowledge':KnowledgeStore(self.library).snapshot(db,active['character_id'])}
            has_directed=any(m['public']['role']!='out_of_character' and m['delivery'].get('audible',True) for m in fused)
            state='queued' if has_directed else 'completed';raw_text='\n'.join(m['text'] for m in fused)
            db.execute('INSERT INTO conversation_turns(id,client_id,command_id,request_hash,activation_id,character_id,conversation_id,config_json,state,input_kind,user_text,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (tid,client,command,request_hash,aid,active['character_id'],active['conversation_id'],encoded(config),state,'text',raw_text,now,now))
            db.execute('INSERT INTO input_groups(id,turn_id,character_id,conversation_id,activation_id,client_id,command_id,request_hash,source_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (gid,tid,active['character_id'],active['conversation_id'],aid,client,command,request_hash,encoded({'kind':'reviewed_contributions','member_ids':[str(m.id) for m in body.members]}),now,now))
            self.write_members(db,tid,gid,1,fused,now)
            RecordingAnalysis.bind(db,gid,tid,bindings)
            self.refresh(db,tid)
            from .reply_sources import ReplySources
            if ReplySources.supported(db):
                ReplySources.controls(db,tid,body.close_now)
                ReplySources(self.store).check_acceptance(db,active['conversation_id'])
            db.execute("UPDATE conversations SET draft='',updated_at=? WHERE id=?",(now,active['conversation_id']))
            self.store._event(db,active,'turn.queued',{'input_kind':'group','members':len(fused)},tid)
            return tid,True

    def correct(self,aid,tid,body,*,boundaries=False,_db=None,_allow_noop=False):
        from .input_corrections import invalidate_later,queued_replacement,check_queued_budget
        values=command_values(body);client=values['client_id'];command=values['command_id'];request_hash=hashlib.sha256((('boundaries-v1\x00' if boundaries else '')+encoded(values)).encode()).hexdigest()
        with self.library.transaction() if _db is None else nullcontext(_db) as db:
            scope=self.store._activation(db,aid);row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
            if not row:raise LibraryError(404,'Turn not found.')
            if scope['client_id']!=client or scope['conversation_id']!=row['conversation_id']:raise LibraryError(409,'Group correction belongs to another conversation or browser session.')
            known=db.execute('SELECT * FROM input_corrections WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if known:
                if known['turn_id']!=tid or known['request_hash']!=request_hash:raise LibraryError(409,'Correction command belongs to different input.')
                return known['id'],False
            active=self.store._active(db,aid,client);group=db.execute('SELECT * FROM input_groups WHERE turn_id=?',(tid,)).fetchone()
            if not group:raise LibraryError(409,'Use the single-input correction editor for this turn.')
            if row['attempt']!=body.expected_attempt or group['revision']!=body.expected_group_revision:raise LibraryError(409,'Group or reply attempt changed. Reload before correcting.')
            if not body.reason.strip():raise LibraryError(422,'Record the reason for the correction.')
            previous=self.members(db,group);sources=[s for m in previous for s in json.loads(m['source_json'])['contributions']]
            proposed=[contribution_values(m) for m in body.members]
            mapping=None
            if boundaries:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='input_boundary_revisions'").fetchone():raise LibraryError(503,'Restart the updated application to enable accepted boundary revisions.')
                from .boundary_revisions import lineage
                mapping=lineage(sources,proposed)
                if [s.get('source') for s in sources]==[s.get('source') for s in proposed]:raise LibraryError(422,'Change a source-word boundary, or use ordinary transcript/speaker correction.')
            else:
                if [s['id'] for s in sources]!=[str(m.id) for m in body.members]:raise LibraryError(422,'Keep every contribution ID in its original order. Mark excluded speech OOC or inaudible explicitly.')
                if any(old.get('source')!=new.get('source') for old,new in zip(sources,proposed)):raise LibraryError(422,'Keep original source-word ownership when correcting accepted contributions.')
            from .recording_analysis import RecordingAnalysis
            RecordingAnalysis(self.store).validate_sources(db,active,body.members,correcting_group=group['id'])
            if proposed==sources and not _allow_noop:raise LibraryError(422,'Correct at least one contribution, participant, role or delivery setting.')
            frozen={}
            for m in previous:
                subjects={}
                for event in db.execute("SELECT npc_id,contact_id FROM identity_events WHERE source_turn_id=? AND source_revision<=? AND kind='perception' AND json_extract(evidence_json,'$.basis')='introduced_subject_selection' AND json_extract(receipt_json,'$.source_member_id')=? ORDER BY source_revision DESC,created_at DESC",(tid,group['revision'],m['member_key'])):subjects.setdefault(event['npc_id'],event['contact_id'])
                for s in json.loads(m['source_json'])['contributions']:frozen[s['id']]={'source':s,'actor':json.loads(m['attribution_json']) if m['attribution_json'] else None,'subject_contacts':subjects}
            if boundaries:
                from .boundary_revisions import frozen_sources
                frozen=frozen_sources(sources,frozen,proposed)
            fused=self.prepare(db,row['character_id'],body.members,frozen);before=self.store._turn(row,True,db)
            replace=queued_replacement(self.store,db,row,active)
            revision=group['revision']+1;rid=identifier();now=timestamp();acq=AcquaintanceStore(self.library)
            for member in previous:
                if not self.directed(member) or not member['attribution_json']:continue
                actor=json.loads(member['attribution_json']);contact=acq.actor_contact(db,row['character_id'],actor)
                if contact:db.execute('UPDATE npc_contacts SET accepted_count=max(0,accepted_count-1) WHERE id=?',(contact['id'],))
            context=json.loads(row['context_json']);context['input_correction']={'id':rid,'revision':revision,'needs_resolution':not replace,'mode':'queued_replace' if replace else 'retained_reply'}
            directed=any(m['public']['role']!='out_of_character' and m['delivery'].get('audible',True) for m in fused)
            next_state=('queued' if replace else 'interrupted') if directed else 'completed'
            db.execute('UPDATE input_groups SET revision=?,updated_at=? WHERE id=?',(revision,now,group['id']))
            db.execute('UPDATE conversation_turns SET user_text=?,context_json=?,state=?,error=?,updated_at=? WHERE id=?',
                       ('\n'.join(m['text'] for m in fused),encoded(context),next_state,None if replace else 'GM corrected ordered input. Original reply/audio is retained; resolve or retry explicitly.',now,tid))
            acq.withdraw_source(db,tid,revision)
            self.write_members(db,tid,group['id'],revision,fused,now);self.refresh(db,tid)
            affected=[] if replace else invalidate_later(self.store,db,row,rid,body.later_turns,now)
            if replace:check_queued_budget(self.store,db,aid)
            after=self.store._turn(db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone(),True,db)
            after['attribution_version']=revision
            db.execute('INSERT INTO input_corrections VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (rid,tid,client,command,request_hash,revision,row['attempt'],encoded(before),encoded(after),body.reason.strip(),body.later_turns,encoded(affected),now))
            if boundaries:db.execute('INSERT INTO input_boundary_revisions VALUES (?,?,?,?,?,?,?)',(identifier(),group['id'],revision,revision-1,rid,encoded(mapping),now))
            from .reply_sources import ReplySources
            if ReplySources.supported(db):ReplySources(self.store).check_acceptance(db,row['conversation_id'])
            self.store._event(db,active,'input.corrected',{'correction_id':rid,'attribution_version':revision,'affected_turn_ids':affected},tid)
            return rid,True

    def model_view(self,db,turn,position):
        group=db.execute('SELECT * FROM input_groups WHERE turn_id=?',(turn['id'],)).fetchone()
        if not group:return None
        acq=AcquaintanceStore(self.library);result=[];revised=False;projection_revised=False
        for member in self.members(db,group):
            if not self.directed(member):continue
            actor=json.loads(member['attribution_json']) if member['attribution_json'] else None
            item={**turn,'user_text':member['user_text'],'attribution':actor,'source_member_id':member['member_key'],'source_order':member['position'],
                  'config':{**turn['config'],'speaker_context':json.loads(member['public_json'])}}
            view=acq.render_evidence(db,turn['character_id'],item,position)
            concurrent=set()
            for contribution in json.loads(member['source_json'])['contributions']:
                source=contribution.get('source')
                if source:
                    analysis=db.execute('SELECT transcript_json FROM recording_analyses WHERE id=?',(source['analysis_id'],)).fetchone()
                    if analysis:
                        words=json.loads(analysis[0])['words'];concurrent.update(words[i]['overlap_group_id'] for i in source['word_ids'] if words[i].get('overlap_group_id'))
            result.append({'position':member['position'],**({'simultaneous_groups':sorted(concurrent)} if concurrent else {}),'speaker':public_speaker(view['speaker_context']),
                           'text':view['user_text'],'accepted_introductions':public_introductions(view['accepted_introductions'],True),
                           'unresolved_introductions':public_introductions(view['unresolved_introductions'])})
            revised|=view['identity_evidence_revised'];projection_revised|=view['identity_projection_revised']
        return {'members':result,'text':'\n'.join(m['text'] for m in result),'identity_evidence_revised':revised,'identity_projection_revised':projection_revised}

    def refresh(self,db,tid):
        row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone();config=json.loads(row['config_json'])
        npc=self.library._row(db,row['character_id']);acq=AcquaintanceStore(self.library)
        position=min(config.get('knowledge',{}).get('scene_position',0),acq.scene(db,npc['campaign_id'])['position'])
        if config.get('knowledge'):config['knowledge']={**config['knowledge'],'scene_position':position,'entries':[e for e in config['knowledge'].get('entries',[]) if e['position']<=position]}
        turn={**dict(row),'config':config,'attribution':json.loads(row['attribution_json']) if row['attribution_json'] else None}
        view=self.model_view(db,turn,position)
        if view is None:return False
        members=view['members'];config['group_utterances']=members
        config['speaker_context']=members[-1]['speaker'] if members else {'role':'out_of_character','contact_ref':None}
        config['accepted_introductions']=[c for m in members for c in m['accepted_introductions']]
        config['unresolved_introductions']=[c for m in members for c in m['unresolved_introductions']]
        config['personal_acquaintance']=acq.public_memory(db,row['character_id'],position,asof=row['created_at'])
        group=db.execute('SELECT * FROM input_groups WHERE turn_id=?',(tid,)).fetchone();primary=None
        for member in self.members(db,group):
            if self.directed(member):primary=json.loads(member['attribution_json']) if member['attribution_json'] else None
        if primary:primary['public']=config['speaker_context']
        db.execute('UPDATE conversation_turns SET config_json=?,attribution_json=? WHERE id=?',(encoded(config),encoded(primary) if primary else None,tid))
        return True
