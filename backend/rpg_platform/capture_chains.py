"""Immutable capture predecessors and explicit GM recovery of missing/late audio."""
import hashlib
import json

from .library import LibraryError,identifier,timestamp


def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True)


class CaptureChains:
    def __init__(self,store):self.store=store;self.library=store.library

    @staticmethod
    def supported(db):
        # Older running processes may lazily import this module while an update
        # is being prepared. Their schema-15 legacy path remains unchanged.
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='capture_chains'").fetchone())

    def prepare(self,db,origin,values):
        chain=values.get('chain_id')
        if not chain:return
        previous=values.get('previous_sequence');sequence=values['sequence']
        row=db.execute('SELECT * FROM capture_chains WHERE id=?',(chain,)).fetchone()
        if row:
            if any(row[key]!=origin[key] for key in ('character_id','conversation_id','client_id')) or row['activation_id']!=origin['id'] or row['table_session_id']!=values['table_session_id']:raise LibraryError(422,'Capture chain belongs to another original activation, table or recorder session.')
        else:
            db.execute('INSERT INTO capture_chains VALUES (?,?,?,?,?,?,?)',(chain,origin['id'],origin['character_id'],origin['conversation_id'],values['table_session_id'],origin['client_id'],timestamp()))
        if db.execute('SELECT 1 FROM capture_chain_links WHERE chain_id=? AND (capture_sequence=? OR previous_sequence IS ?)',(chain,sequence,previous)).fetchone():raise LibraryError(409,'This chain sequence or predecessor already belongs to another capture. Retry the original upload command unchanged.')

    @staticmethod
    def link(db,rid,values):
        if values.get('chain_id'):db.execute('INSERT INTO capture_chain_links VALUES (?,?,?,?,?)',(rid,values['chain_id'],values['sequence'],values.get('previous_sequence'),timestamp()))

    def state(self,db,rid):
        row=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone()
        if not row:raise LibraryError(404,'Source recording not found.')
        if not self.supported(db):return {'eligible':True,'state':'legacy_runtime','legacy':True}
        link=db.execute('SELECT l.*,c.activation_id,c.created_at AS chain_created_at FROM capture_chain_links l JOIN capture_chains c ON c.id=l.chain_id WHERE l.recording_id=?',(rid,)).fetchone()
        speaker=db.execute('SELECT * FROM recording_speakers WHERE recording_id=?',(rid,)).fetchone()
        if not speaker:return {'eligible':True,'state':'not_applicable','legacy':True}
        metadata=json.loads(speaker['capture_json'])
        events=[dict(r) for r in db.execute('SELECT * FROM source_recovery_events WHERE recording_id=? ORDER BY created_at,id',(rid,))]
        result={'eligible':True,'state':'ready','legacy':not bool(link),'chain_id':link['chain_id'] if link else None,
                'sequence':link['capture_sequence'] if link else speaker['capture_sequence'],'missing_sequences':[],'blocked_recording_ids':[],'late':False,
                'recovery_event_id':None,'events':[{**{k:e[k] for k in ('id','kind','sequence','reason','created_at')},'context':json.loads(e['context_json'])} for e in events]}
        origin_id=metadata.get('origin_activation_id') or speaker['activation_id']
        origin=db.execute('SELECT created_at FROM activations WHERE id=?',(origin_id,)).fetchone()
        order=(origin['created_at'] if origin else row['created_at'],result['sequence'],'')
        rows=list(db.execute("SELECT r.id,r.state,r.turn_id,r.created_at AS received_at,s.capture_sequence,COALESCE(o.created_at,a.created_at) AS origin_created_at,l.chain_id,g.gap_at,e.context_json AS recovered_context FROM recordings r JOIN recording_speakers s ON s.recording_id=r.id JOIN activations a ON a.id=s.activation_id LEFT JOIN activations o ON o.id=json_extract(s.capture_json,'$.origin_activation_id') LEFT JOIN capture_chain_links l ON l.recording_id=r.id LEFT JOIN (SELECT chain_id,sequence,min(created_at) AS gap_at FROM source_recovery_events WHERE kind='gap_acknowledged' GROUP BY chain_id,sequence) g ON g.chain_id=l.chain_id AND g.sequence=l.capture_sequence LEFT JOIN source_recovery_events e ON e.id=(SELECT z.id FROM source_recovery_events z WHERE z.recording_id=r.id AND z.kind='late_as_current' ORDER BY z.created_at DESC,z.id DESC LIMIT 1) WHERE r.conversation_id=? AND r.client_id=?",(row['conversation_id'],row['client_id'])))
        def sibling_order(sibling):
            recovered=json.loads(sibling['recovered_context']) if sibling['recovered_context'] else {}
            return tuple(recovered.get('effective_order',[sibling['origin_created_at'],sibling['capture_sequence'],'']))
        def waived(sibling):return bool(sibling['gap_at'] and sibling['received_at']>sibling['gap_at'] and not sibling['recovered_context'])
        snapshot={'recording':dict(row),'link':dict(link) if link else None,'chain_links':[],'events':events,'siblings':[dict(r) for r in rows]}
        if link:
            snapshot['chain_links']=[dict(r) for r in db.execute('SELECT * FROM capture_chain_links WHERE chain_id=? ORDER BY capture_sequence',(link['chain_id'],))]
            # Walk the complete predecessor chain. A middle packet may arrive
            # while its own predecessor is still in the browser outbox.
            lookup={r['capture_sequence']:r for r in snapshot['chain_links']};previous=link['previous_sequence'];seen=set()
            while previous is not None:
                if previous in seen:raise LibraryError(422,'Capture predecessor cycle.')
                seen.add(previous);parent=lookup.get(previous)
                acknowledgements=list(db.execute("SELECT * FROM source_recovery_events WHERE chain_id=? AND sequence=? AND kind='gap_acknowledged' ORDER BY created_at,id",(link['chain_id'],previous)))
                snapshot.setdefault('predecessor_gap_decisions',[]).extend(dict(e) for e in acknowledgements)
                if not parent:
                    if not acknowledgements:result['missing_sequences'].append(previous)
                    break
                if acknowledgements:
                    # A packet which arrived after an acknowledged gap remains
                    # late; it cannot re-block the chain it was removed from.
                    parent_record=db.execute('SELECT created_at,state FROM recordings WHERE id=?',(parent['recording_id'],)).fetchone()
                    if parent_record['created_at']>acknowledgements[0]['created_at']:break
                previous=parent['previous_sequence']
        elif metadata.get('multi_speaker'):
            accepted=next((e for e in reversed(events) if e['kind']=='legacy_order_confirmed'),None)
            if accepted:result['recovery_event_id']=accepted['id']
            else:result.update(eligible=False,state='legacy_order_review')
        for sibling in rows:
            if sibling['id']==rid:continue
            key=sibling_order(sibling)
            if key<order and sibling['state'] not in {'cancelled','submitted'}:
                if not waived(sibling):result['blocked_recording_ids'].append(sibling['id'])
            if key>order and sibling['state']=='submitted':result['late']=True
        if link:
            gap=db.execute("SELECT created_at FROM source_recovery_events WHERE chain_id=? AND sequence=? AND kind='gap_acknowledged' ORDER BY created_at,id LIMIT 1",(link['chain_id'],link['capture_sequence'])).fetchone()
            if gap and row['created_at']>gap['created_at']:result['late']=True
        current=next((e for e in reversed(events) if e['kind']=='late_as_current'),None)
        if result['late'] and current:
            result['recovery_event_id']=current['id'];result['state']='recovered_as_current';result['eligible']=True
            result['effective_order']=json.loads(current['context_json'])['effective_order']
            result['blocked_recording_ids']=[s['id'] for s in rows if s['id']!=rid and s['state'] not in {'cancelled','submitted'} and sibling_order(s)<tuple(result['effective_order']) and not waived(s)]
            if any(s['id']!=rid and s['state']=='submitted' and sibling_order(s)>tuple(result['effective_order']) for s in rows):result.update(eligible=False,state='late_source_review',recovery_event_id=None)
        elif result['late']:result.update(eligible=False,state='late_source_review')
        if (result['missing_sequences'] and not current) or result['blocked_recording_ids']:result.update(eligible=False,state='missing_predecessor' if result['missing_sequences'] and not current else 'earlier_capture_unresolved')
        result.setdefault('effective_order',list(order))
        result['expected_etag']=hashlib.sha256(encoded(snapshot).encode()).hexdigest()
        return result

    def decide(self,aid,rid,body):
        values=body.model_dump(mode='json');request_hash=hashlib.sha256(encoded(values).encode()).hexdigest();client=values['client_id']
        with self.library.transaction() as db:
            known=db.execute('SELECT * FROM source_recovery_events WHERE client_id=? AND command_id=?',(client,values['command_id'])).fetchone()
            if known:
                if known['recording_id']!=rid or known['request_hash']!=request_hash:raise LibraryError(409,'Recovery command belongs to another decision.')
                return {'event_id':known['id'],'created':False,'recovery':self.state(db,rid)}
            active=self.store._active(db,aid,client);row=db.execute('SELECT * FROM recordings WHERE id=?',(rid,)).fetchone()
            if not row or any(row[key]!=active[key] for key in ('character_id','conversation_id','client_id')):raise LibraryError(409,'Recovery belongs to the original NPC, conversation and recorder session.')
            if row['state'] in {'submitted','cancelled'}:raise LibraryError(409,'This recording is already resolved; its original recovery evidence remains unchanged.')
            state=self.state(db,rid)
            if state['expected_etag']!=body.expected_etag:raise LibraryError(409,'Capture ordering changed. Reload the recovery preview before deciding.')
            if not body.reason.strip():raise LibraryError(422,'Record why this source needs recovery.')
            action=body.action
            if action=='gap_acknowledged':
                if not state['missing_sequences']:raise LibraryError(409,'There is no missing predecessor to acknowledge. Review received earlier captures explicitly.')
                sequence=state['missing_sequences'][0]
            elif action=='late_as_current':
                if not state['late']:raise LibraryError(409,'This source is not late. Resolve its earlier capture dependencies first.')
                sequence=state['sequence']
            else:
                if not state['legacy'] or state['state']!='legacy_order_review':raise LibraryError(409,'This recording does not need a legacy ordering decision.')
                sequence=state['sequence']
            event=identifier();context={k:state[k] for k in ('state','sequence','missing_sequences','blocked_recording_ids','late')}
            context.update(conversation_id=row['conversation_id'],character_id=row['character_id'],decision_activation_id=aid)
            if action=='late_as_current':
                maximum=db.execute('SELECT COALESCE(max(s.capture_sequence),0) FROM recording_speakers s JOIN recordings r ON r.id=s.recording_id WHERE r.conversation_id=? AND r.client_id=? AND COALESCE(json_extract(s.capture_json,\'$.origin_activation_id\'),s.activation_id)=?',(row['conversation_id'],client,aid)).fetchone()[0]
                context['effective_order']=[active['created_at'],maximum,timestamp()]
            db.execute('INSERT INTO source_recovery_events VALUES (?,?,?,?,?,?,?,?,?,?,?)',(event,state['chain_id'],rid,action,sequence,client,values['command_id'],request_hash,body.reason.strip(),encoded(context),timestamp()))
            self.store._event(db,active,'source.recovery_decided',{'recording_id':rid,'recovery_event_id':event,'action':action})
            return {'event_id':event,'created':True,'recovery':self.state(db,rid)}

    def validate(self,db,active,grouped,*,correcting=False):
        if correcting or not self.supported(db):return {}
        result={}
        for rid,members in grouped.items():
            state=self.state(db,rid)
            remaining=[r for r in state.get('blocked_recording_ids',[]) if r not in grouped]
            eligible=state['eligible'] or state['state']=='earlier_capture_unresolved' and not remaining
            if not eligible:raise LibraryError(409,{'missing_predecessor':'An earlier upload has not reached the PC. Recover it from the audio outbox or explicitly acknowledge the missing capture as GM.','late_source_review':'This recording arrived late. Review it and explicitly recover it as current input; it cannot silently rewrite earlier dialogue.','legacy_order_review':'This older recording has no predecessor chain. Refresh the app and confirm its source order explicitly.','earlier_capture_unresolved':'Review or explicitly discard the earlier capture before sending this group.'}.get(state['state'],'Source order requires GM recovery.'))
            expected=state.get('recovery_event_id')
            if any((str(m.source.recovery_event_id) if getattr(m.source,'recovery_event_id',None) else None)!=expected for m in members):raise LibraryError(409,'Use the current reviewed source-recovery decision when accepting these words.')
            result[rid]=state
        return result
