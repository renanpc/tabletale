"""NPC-personal reported identity beliefs; never approves campaign knowledge."""
import hashlib
import json
import re

from .introduction_extractor import extract_introductions
from .knowledge import KnowledgeStore
from .library import LibraryError,identifier,timestamp

NAME_KINDS={'self_introduction','alias','third_party','gm_prior','amend_name'}


class AcquaintanceStore:
    def __init__(self,library):self.library=library

    def backfill(self):
        """One transactional replay of accepted evidence from earlier schemas."""
        with self.library.transaction() as db:
            if db.execute("SELECT 1 FROM runtime_settings WHERE key='identity_backfill_v13'").fetchone():return
            turns=list(db.execute("SELECT id FROM conversation_turns t WHERE attribution_json IS NOT NULL AND user_text!='' AND NOT EXISTS (SELECT 1 FROM identity_events e WHERE e.source_turn_id=t.id) ORDER BY created_at,id"))
            for row in turns:self.accept(db,row['id'],historical=True)
            for row in list(db.execute('SELECT * FROM npc_contacts c WHERE accepted_count>0 AND NOT EXISTS (SELECT 1 FROM identity_events e WHERE e.contact_id=c.id)')):
                self.emit(db,dict(row),'encounter',0,1,{'basis':'legacy_anonymous_contact'},{'source_kind':'legacy_contact_counter'},key=row['id']+':legacy')
            db.execute("INSERT INTO runtime_settings(key,value_json) VALUES ('identity_backfill_v13','true')")

    def emit(self,db,contact,kind,position,scene_version,evidence,receipt=None,source=None,revision=None,key=None,supersedes=None):
        rid=identifier()
        db.execute('INSERT OR IGNORE INTO identity_events(id,campaign_id,npc_id,contact_id,kind,position,scene_version,source_turn_id,source_revision,evidence_json,receipt_json,supersedes_id,event_key,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (rid,contact['campaign_id'],contact['npc_id'],contact['id'],kind,position,scene_version,source,revision,json.dumps(evidence,ensure_ascii=False),json.dumps(receipt or {},ensure_ascii=False),supersedes,key or rid,timestamp()))
        return db.execute('SELECT id FROM identity_events WHERE event_key=?',(key or rid,)).fetchone()[0]

    def contact(self,db,contact_id,npc_id=None):
        row=db.execute('SELECT * FROM npc_contacts WHERE id=?',(contact_id,)).fetchone()
        if not row or npc_id and row['npc_id']!=npc_id:raise LibraryError(404,'NPC contact not found.')
        return dict(row)

    def by_ref(self,db,npc_id,reference):
        row=db.execute('SELECT * FROM npc_contacts WHERE npc_id=? AND public_ref=?',(npc_id,reference)).fetchone()
        return dict(row) if row else None

    def actor_contact(self,db,npc_id,actor):
        if not actor:return None
        original=actor.get('private',{}).get('contact_id')
        return self.contact(db,original,npc_id) if original else self.by_ref(db,npc_id,actor.get('public',{}).get('contact_ref'))

    def scene(self,db,campaign):return KnowledgeStore(self.library).scene(campaign,db)

    def perception_key(self,db,npc_id,campaign,session,subject,position=None):
        if position is None:position=self.scene(db,campaign)['position']
        row=db.execute("SELECT evidence_json FROM identity_events WHERE npc_id=? AND kind='perception' AND position<=? AND json_extract(evidence_json,'$.session_id')=? AND json_extract(evidence_json,'$.subject_key')=? ORDER BY position DESC,created_at DESC,id DESC LIMIT 1",(npc_id,position,session,subject)).fetchone()
        return json.loads(row[0])['perception_key'] if row else 'base'

    def listener_actor(self,db,npc,original_npc,actor,position):
        """Route a frozen accepted portrayal without consulting today's casting."""
        source=self.actor_contact(db,original_npc,actor)
        if not source:return actor
        column='player_character_id' if source['player_character_id'] else 'guest_id';subject=source[column]
        key=self.perception_key(db,npc['id'],npc['campaign_id'],actor['private']['session_id'],subject,position)
        row=db.execute(f'SELECT * FROM npc_contacts WHERE npc_id=? AND {column}=? AND perception_key=?',(npc['id'],subject,key)).fetchone()
        if not row:
            rid=identifier();db.execute(f'INSERT INTO npc_contacts(id,campaign_id,npc_id,{column},public_ref,created_at,perception_key) VALUES (?,?,?,?,?,?,?)',(rid,npc['campaign_id'],npc['id'],subject,identifier(),timestamp(),key));row=db.execute('SELECT * FROM npc_contacts WHERE id=?',(rid,)).fetchone()
        return {**actor,'private':{**actor['private'],'contact_id':row['id']},'public':self.project(db,dict(row),position)}

    def _events(self,db,contact_id,npc_id=None):
        result=[]
        for row in db.execute('SELECT * FROM identity_events WHERE contact_id IS ? AND (? IS NULL OR npc_id=?) ORDER BY position,created_at,id',(contact_id,npc_id,npc_id)):
            value=dict(row);value['evidence']=json.loads(value.pop('evidence_json'));value['receipt']=json.loads(value.pop('receipt_json'));result.append(value)
        return result

    @staticmethod
    def source_revision(db,tid):
        row=db.execute('SELECT context_json FROM conversation_turns WHERE id=?',(tid,)).fetchone()
        if not row:return None
        stored=db.execute('SELECT COALESCE(max(revision),1) FROM input_corrections WHERE turn_id=?',(tid,)).fetchone()[0]
        return max(stored,json.loads(row[0]).get('input_correction',{}).get('revision',1))

    def active(self,db,contact_id,position,asof=None,before_source=None):
        events=[e for e in self._events(db,contact_id) if e['position']<=position and not(before_source and e['source_turn_id']==before_source[0] and e['receipt'].get('source_order',0)>before_source[1])]
        removed={e['supersedes_id'] for e in events if e['kind'] in {'retcon','amend_name'} and e['supersedes_id']}
        result=[]
        for event in events:
            if event['id'] in removed or event['kind'] in {'retcon','source_deleted','perception','contact_link','contact_unlink'}:continue
            origin=event['receipt'].get('source_created_at')
            if asof and origin and origin>asof:continue
            if event['source_turn_id']:
                revision=self.source_revision(db,event['source_turn_id'])
                if revision is not None and revision!=event['source_revision']:continue
                if revision is None and not any(e['kind']=='source_deleted' and e['source_turn_id']==event['source_turn_id'] and e['source_revision']==event['source_revision'] and e['evidence'].get('policy')=='keep' for e in events):continue
            result.append(event)
        return sorted(result,key=lambda e:(e['position'],e['receipt'].get('source_created_at',''),e['receipt'].get('source_order',0),e['created_at'],e['id']))

    def project(self,db,contact,position=None,asof=None,current_source=None,relationship_events=None,before_source=None):
        if position is None:position=self.scene(db,contact['campaign_id'])['position']
        from .contact_relationships import component
        canonical,members=component(self,db,contact,position,relationship_events)
        events=[e for member in members for e in self.active(db,member,position,asof,before_source)]
        events.sort(key=lambda e:(e['position'],e['receipt'].get('source_created_at',''),e['receipt'].get('source_order',0),e['created_at'],e['id']))
        claims=[e for e in events if e['kind'] in NAME_KINDS]
        aliases=list(dict.fromkeys(e['evidence']['name'] for e in claims));latest=claims[-1] if claims else None
        met=any(e['kind']=='encounter' and e['source_turn_id']!=current_source for e in events)
        result={'role':'player_character','contact_ref':canonical['public_ref'],
                'familiarity':'conflicting_claims' if len(aliases)>1 and latest['evidence'].get('basis')!='preferred_alias' else 'introduced' if latest else 'heard_before' if met else 'new_unnamed',
                'name_known_to_npc':{'value':latest['evidence']['name'],'basis':latest['evidence'].get('basis',latest['kind']),'certainty':'reported'} if latest else None,
                'known_aliases':aliases[-8:]}
        if canonical.get('perception_key','base')!='base':result['recognition']='unrecognized_portrayal'
        return result

    def accept(self,db,tid,delivery=None,revision=None,historical=False,utterance=None):
        """Called in the same transaction that accepts/corrects an utterance."""
        from .table_store import TableStore
        row=dict(db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone());config=json.loads(row['config_json']);actor=json.loads(row['attribution_json']) if row['attribution_json'] else None
        member_id=utterance['member_id'] if utterance else None;order=utterance['order'] if utterance else 0;cutoff=(tid,order) if utterance else None
        if utterance:
            if not isinstance(order,int) or order<0:raise ValueError('Invalid source utterance order.')
            row['user_text']=utterance['text'];actor=utterance['attribution']
        config['personal_acquaintance']=self.public_memory(db,row['character_id'],config.get('knowledge',{}).get('scene_position',0),before_source=cutoff)
        delivery=delivery or config.get('input_delivery',{});audible=delivery.get('audible',True)
        legacy_actor=actor is None
        if not audible or actor and actor['public']['role']=='out_of_character':
            db.execute('UPDATE conversation_turns SET config_json=? WHERE id=?',(json.dumps(config),tid));return actor
        if actor is None:actor={'selection':None,'public':{'role':'gm_narration','contact_ref':None}}
        revision=revision or self.source_revision(db,tid);knowledge=config.get('knowledge',{});position=knowledge.get('scene_position',0);scene_version=knowledge.get('scene_version',1)
        # A listener list is explicit GM presence, scoped to this campaign.
        listeners=list(dict.fromkeys([row['character_id'],*delivery.get('listeners',[])]));npc=self.library._row(db,row['character_id'])
        for listener in listeners:
            other=self.library._row(db,listener)
            if other['campaign_id']!=npc['campaign_id'] or other['archived'] and revision==1 and not historical:raise LibraryError(422,'Every listening NPC must be active in this campaign.')
        claims=extract_introductions(row['user_text'])
        for listener in listeners:
            speaker=actor if listener==row['character_id'] or legacy_actor else self.listener_actor(db,self.library._row(db,listener),row['character_id'],actor,position)
            contact=self.actor_contact(db,listener,speaker)
            receipt={'source_created_at':row['created_at'],'conversation_id':row['conversation_id'],'accepted_text':row['user_text'],'attribution_revision':revision,'listener_npc_id':listener,'source_kind':'accepted_dialogue'}
            prefix=f'{tid}:{revision}:{listener}'
            if utterance:receipt.update(source_member_id=member_id,source_order=order);prefix+=':utterance:'+member_id
            introduced=None
            if delivery.get('introduction_subject'):
                preserved=(utterance or {}).get('frozen_introduction_subjects',{}).get(listener)
                frozen=db.execute("SELECT contact_id FROM identity_events WHERE source_turn_id=? AND npc_id=? AND kind='perception' AND json_extract(evidence_json,'$.basis')='introduced_subject_selection' AND json_extract(receipt_json,'$.source_member_id') IS ? ORDER BY source_revision DESC,created_at DESC LIMIT 1",(tid,listener,member_id)).fetchone()
                if preserved:introduced=self.contact(db,preserved,listener)
                elif frozen and not (utterance or {}).get('rebind_introduction_subject'):introduced=self.contact(db,frozen[0],listener)
                else:
                    target=TableStore(self.library).resolve(db,listener,{**delivery['introduction_subject'],'role':'player_character'},accepted=True,count=False)
                    introduced=self.actor_contact(db,listener,target)
                # This private subject snapshot establishes neither an encounter
                # nor a name. It survives later recasting and transcript fixes.
                self.emit(db,introduced,'perception',position,scene_version,{'basis':'introduced_subject_selection'},receipt,tid,revision,key=prefix+':subject')
            if contact:self.emit(db,contact,'encounter',position,scene_version,{},receipt,tid,revision,key=prefix+':encounter')
            for claim in claims:
                subject=contact if claim['subject']=='self' and actor['public']['role']=='player_character' else None
                if claim['subject']=='self' and actor['public']['role']!='player_character':continue
                if claim['subject']=='other' and introduced:subject=introduced
                if not subject:
                    # Attach an unresolved-subject suggestion to the speaker
                    # only as a review item; it is never a name projection.
                    unresolved=contact or {'id':None,'campaign_id':npc['campaign_id'],'npc_id':listener}
                    self.emit(db,unresolved,'suggestion',position,scene_version,{**claim,'reason':'Choose the introduced participant explicitly.'},receipt,tid,revision,key=prefix+f":suggestion:{claim['start']}")
                    continue
                kind='suggestion' if claim['confidence']!='direct' else 'third_party' if claim['subject']=='other' else 'alias' if claim['basis']=='preferred_alias' else 'self_introduction'
                self.emit(db,subject,kind,position,scene_version,claim,receipt,tid,revision,key=prefix+f":{kind}:{claim['start']}")
            if listener==row['character_id'] and contact:
                actor['public']=self.project(db,contact,position,current_source=tid,before_source=cutoff);config['speaker_context']=actor['public']
        config['personal_acquaintance']=self.public_memory(db,row['character_id'],position,before_source=cutoff)
        config['unresolved_introductions']=self.pending_claims(db,tid,position,row['character_id'],member_id,cutoff)
        config['accepted_introductions']=self.accepted_claims(db,tid,position,row['character_id'],member_id,cutoff)
        db.execute('UPDATE conversation_turns SET config_json=?,attribution_json=? WHERE id=?',(json.dumps(config,ensure_ascii=False),None if legacy_actor else json.dumps(actor,ensure_ascii=False),tid))
        return None if legacy_actor else actor

    def pending_claims(self,db,tid,position,npc_id,member_id=None,before_source=None):
        rows=db.execute("SELECT e.* FROM identity_events e WHERE e.source_turn_id=? AND e.npc_id=? AND e.kind='suggestion' AND e.position<=? AND NOT EXISTS (SELECT 1 FROM identity_events r WHERE r.supersedes_id=e.id AND r.kind IN ('retcon','amend_name') AND r.position<=?)",(tid,npc_id,position,position))
        return [{'name_candidate':claim.get('name'),'subject':claim.get('subject'),'status':'unresolved_no_participant_binding'} for row in rows if row['source_revision']==self.source_revision(db,tid) and (member_id is None or json.loads(row['receipt_json']).get('source_member_id')==member_id) and (not before_source or json.loads(row['receipt_json']).get('source_order',0)<=before_source[1]) for claim in [json.loads(row['evidence_json'])]]

    def accepted_claims(self,db,tid,position,npc_id,member_id=None,before_source=None):
        result=[]
        for contact in db.execute('SELECT * FROM npc_contacts WHERE npc_id=?',(npc_id,)):
            for event in self.active(db,contact['id'],position,before_source=before_source):
                if event['source_turn_id']!=tid or event['kind'] not in NAME_KINDS or member_id is not None and event['receipt'].get('source_member_id')!=member_id:continue
                claim=event['evidence'];view=self.project(db,dict(contact),position,before_source=before_source)
                result.append({'name':claim['name'],'subject':claim.get('subject',claim.get('original_evidence',{}).get('subject','self')),'contact_ref':view['contact_ref'],'certainty':'reported'})
        return result

    def public_memory(self,db,npc_id,position,asof=None,before_source=None):
        contacts=list(db.execute('SELECT * FROM npc_contacts WHERE npc_id=? ORDER BY created_at DESC,id DESC',(npc_id,)))
        result=[]
        for row in contacts:
            value=self.project(db,dict(row),position,asof=asof,before_source=before_source)
            if value['name_known_to_npc'] and not any(v['contact_ref']==value['contact_ref'] for v in result):result.append(value)
            if len(result)>=32:break
        return result

    def refresh(self,db,tid):
        """Reproject current evidence before a retry; never replay introduction events."""
        from .input_groups import InputGroups
        if db.execute('SELECT 1 FROM input_groups WHERE turn_id=?',(tid,)).fetchone():
            InputGroups(self).refresh(db,tid);return
        row=db.execute('SELECT * FROM conversation_turns WHERE id=?',(tid,)).fetchone()
        config=json.loads(row['config_json']);actor=json.loads(row['attribution_json']) if row['attribution_json'] else None
        npc=self.library._row(db,row['character_id']);position=min(config.get('knowledge',{}).get('scene_position',0),self.scene(db,npc['campaign_id'])['position'])
        if config.get('knowledge'):
            config['knowledge']={**config['knowledge'],'scene_position':position,'entries':[e for e in config['knowledge'].get('entries',[]) if e['position']<=position]}
        if actor:
            contact=self.actor_contact(db,row['character_id'],actor)
            if contact:actor['public']=self.project(db,contact,position,asof=row['created_at'],current_source=tid)
            config['speaker_context']=actor['public']
        config['personal_acquaintance']=self.public_memory(db,row['character_id'],position,asof=row['created_at'])
        config['unresolved_introductions']=self.pending_claims(db,tid,position,row['character_id'])
        config['accepted_introductions']=self.accepted_claims(db,tid,position,row['character_id'])
        db.execute('UPDATE conversation_turns SET config_json=?,attribution_json=? WHERE id=?',(json.dumps(config,ensure_ascii=False),json.dumps(actor,ensure_ascii=False) if actor else None,tid))

    def render_evidence(self,db,npc_id,item,position):
        """Produce model data without resurrecting withdrawn claims from raw text.

        Durable transcripts and audio remain untouched for GM inspection.
        """
        result={k:item.get(k,'') for k in ('id','user_text','assistant_text')}
        historical_position=min(position,item.get('config',{}).get('knowledge',{}).get('scene_position',0))
        member_id=item.get('source_member_id');cutoff=(item['id'],item['source_order']) if 'source_order' in item else None
        withdrawn=list(db.execute("SELECT old.evidence_json FROM identity_events old WHERE old.npc_id=? AND old.source_turn_id=? AND old.source_revision=? AND json_extract(old.receipt_json,'$.source_member_id') IS ? AND EXISTS (SELECT 1 FROM identity_events r WHERE r.supersedes_id=old.id AND r.kind IN ('retcon','amend_name') AND r.position<=? AND json_extract(r.evidence_json,'$.resolution_event_id') IS NULL)",(npc_id,item['id'],self.source_revision(db,item['id']),member_id,position)))
        spans=[]
        for row in withdrawn:
            claim=json.loads(row[0]);start=claim.get('statement_start');end=claim.get('statement_end')
            if isinstance(start,int) and isinstance(end,int) and 0<=start<end<=len(result['user_text']):spans.append((start,end))
        for start,end in sorted(set(spans),reverse=True):result['user_text']=result['user_text'][:start]+'[Name claim withdrawn by GM]'+result['user_text'][end:]
        public=item.get('config',{}).get('speaker_context')
        original_public=public
        contact=self.actor_contact(db,npc_id,item.get('attribution')) or self.by_ref(db,npc_id,(public or {}).get('contact_ref'))
        if contact:
            public=self.project(db,contact,historical_position,asof=item.get('created_at'),current_source=item['id'],before_source=cutoff)
        original_name=(original_public or {}).get('name_known_to_npc') or {}
        current_name=(public or {}).get('name_known_to_npc') or {}
        revised=bool(original_public and ((original_public.get('contact_ref')!=(public or {}).get('contact_ref')) or original_name.get('value')!=current_name.get('value')))
        if revised:
            superseded=set((original_public or {}).get('known_aliases',[]))|({original_name['value']} if original_name.get('value') else set())
            superseded-=set((public or {}).get('known_aliases',[]))
            for name in sorted(superseded,key=len,reverse=True):result['assistant_text']=re.sub(r'(?<!\w)'+re.escape(name)+r'(?!\w)','[superseded address]',result['assistant_text'],flags=re.I)
        # A reply to another participant/GM may also repeat a withdrawn name.
        # Filter all NPC-heard output against this NPC's valid name claims.
        valid=set();invalid=set()
        for row in db.execute('SELECT * FROM npc_contacts WHERE npc_id=?',(npc_id,)):
            known=self.project(db,dict(row),position,asof=item.get('created_at'))
            valid.update(known['known_aliases'])
            invalid.update(e['evidence']['name'] for e in self._events(db,row['id']) if e['kind'] in NAME_KINDS and e['evidence'].get('name'))
        for name in sorted(invalid-valid,key=len,reverse=True):result['assistant_text']=re.sub(r'(?<!\w)'+re.escape(name)+r'(?!\w)','[withdrawn name]',result['assistant_text'],flags=re.I)
        result['speaker_context']=public
        result['unresolved_introductions']=self.pending_claims(db,item['id'],historical_position,npc_id,member_id,cutoff)
        result['accepted_introductions']=self.accepted_claims(db,item['id'],historical_position,npc_id,member_id,cutoff)
        result['identity_evidence_revised']=bool(spans)
        result['identity_projection_revised']=revised
        return result

    def withdraw_source(self,db,tid,revision):
        # Source revision is authoritative even when a prior event was already
        # explicitly withdrawn. Never mutate the original claim or receipt.
        old=list(db.execute('SELECT * FROM identity_events WHERE source_turn_id=? AND source_revision<? AND kind IN (\'encounter\',\'self_introduction\',\'alias\',\'third_party\',\'amend_name\',\'suggestion\')',(tid,revision)))
        for event in old:
            contact=self.contact(db,event['contact_id']) if event['contact_id'] else {'id':None,'campaign_id':event['campaign_id'],'npc_id':event['npc_id']}
            self.emit(db,contact,'retcon',event['position'],event['scene_version'],{'reason':'Accepted input was explicitly corrected.','basis':'input_correction'},key=f'{tid}:{revision}:withdraw:{event["id"]}',supersedes=event['id'])

    def correct_source(self,db,tid,revision):
        self.withdraw_source(db,tid,revision)
        self.accept(db,tid,revision=revision)

    def command(self,campaign,body,operation):
        values=body.model_dump(mode='json');digest=hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()
        with self.library.transaction() as db:
            if self.library._campaign(db,campaign)['archived']:raise LibraryError(409,'Restore this campaign before changing acquaintance.')
            known=db.execute('SELECT * FROM identity_commands WHERE id=?',(values['command_id'],)).fetchone()
            if known:
                if known['campaign_id']!=campaign or known['request_hash']!=digest:raise LibraryError(409,'Identity command already used with different details.')
                return json.loads(known['result_json'])
            if not values['reason'].strip():raise LibraryError(422,'Record the reason for this identity change.')
            result=operation(db,values)
            contact=self.contact(db,result['contact_id']) if result.get('contact_id') else dict(db.execute('SELECT npc_id FROM identity_events WHERE id=?',(result['event_id'],)).fetchone())
            # A GM identity edit may invalidate an answer already in flight.
            # Keep its evidence, suppress further output and require explicit retry.
            now=timestamp()
            db.execute("UPDATE conversation_turns SET state='interrupted',error='GM changed NPC acquaintance. Original reply is retained; retry explicitly after reviewing the identity evidence.',updated_at=? WHERE character_id=? AND (state NOT IN ('completed','failed','obsolete','interrupted') OR (state='completed' AND audio_json IS NOT NULL AND playback_complete=0))",(now,contact['npc_id']))
            db.execute('INSERT INTO identity_commands VALUES (?,?,?,?,?)',(values['command_id'],campaign,digest,json.dumps(result),timestamp()))
            return result

    def prior(self,npc_id,body):
        npc=self.library.get(npc_id)
        def apply(db,values):
            from .table_store import TableStore
            if not values['name'].strip():raise LibraryError(422,'Enter the name this NPC already knows.')
            selection={**values['selection'],'role':'player_character'}
            actor=TableStore(self.library).resolve(db,npc_id,selection,accepted=True,count=False);contact=self.actor_contact(db,npc_id,actor);scene=self.scene(db,npc['campaign_id'])
            event=self.emit(db,contact,'gm_prior',values['position'],scene['version'],{'name':values['name'].strip(),'basis':'gm_prior_acquaintance','reason':values['reason']},{'source_kind':'explicit_gm_prior'},key=values['command_id']+':prior')
            return {'event_id':event,'contact_id':contact['id'],'public':self.project(db,contact)}
        return self.command(npc['campaign_id'],body,apply)

    def retcon(self,event_id,body):
        with self.library.db.connect() as db:
            event=db.execute('SELECT * FROM identity_events WHERE id=?',(event_id,)).fetchone()
            if not event:raise LibraryError(404,'Identity evidence not found.')
            event=dict(event)
        def apply(db,values):
            contact=self.contact(db,event['contact_id']) if event['contact_id'] else {'id':None,'campaign_id':event['campaign_id'],'npc_id':event['npc_id']};receipt=json.loads(event['receipt_json']);evidence=json.loads(event['evidence_json']);replacement=values['replacement']
            if event['kind'] not in NAME_KINDS|{'suggestion','encounter'}:raise LibraryError(422,'Choose a name claim, suggestion or encounter to revise.')
            if event['kind']=='suggestion' and replacement:raise LibraryError(422,'Approve this suggestion with an explicit participant before correcting its name.')
            if replacement is not None and not replacement.strip():raise LibraryError(422,'Enter the corrected reported name.')
            rid=self.emit(db,contact,'amend_name' if replacement else 'retcon',event['position'],event['scene_version'],{'name':replacement.strip() if replacement else None,'basis':'gm_spelling_correction','reason':values['reason'],'original_evidence':evidence},receipt,source=event['source_turn_id'],revision=event['source_revision'],key=values['command_id']+':retcon',supersedes=event_id)
            return {'event_id':rid,'contact_id':contact['id'],'public':self.project(db,contact) if contact['id'] else None}
        return self.command(event['campaign_id'],body,apply)

    def approve(self,event_id,body):
        with self.library.db.connect() as db:
            event=db.execute('SELECT * FROM identity_events WHERE id=?',(event_id,)).fetchone()
            if not event:raise LibraryError(404,'Introduction suggestion not found.')
            event=dict(event)
        def apply(db,values):
            from .table_store import TableStore
            if event['kind']!='suggestion':raise LibraryError(422,'Choose an introduction suggestion.')
            if self.source_revision(db,event['source_turn_id'])!=event['source_revision']:raise LibraryError(409,'This introduction source was corrected or deleted. Review its current evidence.')
            original=self.contact(db,event['contact_id']) if event['contact_id'] else {'id':None,'campaign_id':event['campaign_id'],'npc_id':event['npc_id']}
            if event_id not in {e['id'] for e in self.active(db,original['id'],1000000)}:raise LibraryError(409,'This suggestion was already resolved.')
            actor=TableStore(self.library).resolve(db,event['npc_id'],{**values['selection'],'role':'player_character'},accepted=True,count=False)
            target=self.actor_contact(db,event['npc_id'],actor);claim=json.loads(event['evidence_json']);claim['reason']=values['reason'];claim['basis']='gm_confirmed_reported_introduction'
            new=self.emit(db,target,'third_party' if claim['subject']=='other' else 'self_introduction',event['position'],event['scene_version'],claim,json.loads(event['receipt_json']),event['source_turn_id'],event['source_revision'],key=values['command_id']+':approve')
            self.emit(db,original,'retcon',event['position'],event['scene_version'],{'reason':values['reason'],'resolution_event_id':new},key=values['command_id']+':resolve',supersedes=event_id)
            return {'event_id':new,'contact_id':target['id'],'public':self.project(db,target)}
        return self.command(event['campaign_id'],body,apply)

    def perception(self,npc_id,body):
        npc=self.library.get(npc_id)
        def apply(db,values):
            from .table_store import TableStore
            selection={**values['selection'],'role':'player_character'};roster=TableStore(self.library)
            actor=roster.resolve(db,npc_id,selection,accepted=True,count=False);contact=self.actor_contact(db,npc_id,actor)
            subject=contact['player_character_id'] or contact['guest_id'];session=selection['table_session_id']
            previous=db.execute('SELECT * FROM npc_perception_rules WHERE npc_id=? AND session_id=? AND subject_key=?',(npc_id,session,subject)).fetchone()
            if values['expected_version']!=(previous['version'] if previous else 0):raise LibraryError(409,'NPC perception changed. Reload before editing it.')
            key=identifier() if values['mode']=='separate' else 'base';now=timestamp()
            db.execute('INSERT INTO npc_perception_rules VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(npc_id,session_id,subject_key) DO UPDATE SET perception_key=excluded.perception_key,description=excluded.description,version=npc_perception_rules.version+1,updated_at=excluded.updated_at',(identifier(),npc_id,session,subject,key,values['description'],1,now,now))
            scene=self.scene(db,npc['campaign_id'])
            # Resolve the selected target directly while recording the transition;
            # subsequent routing uses the event visible at the current timeline.
            column='player_character_id' if contact['player_character_id'] else 'guest_id'
            target_row=db.execute(f'SELECT * FROM npc_contacts WHERE npc_id=? AND {column}=? AND perception_key=?',(npc_id,subject,key)).fetchone()
            if not target_row:
                rid=identifier();db.execute(f'INSERT INTO npc_contacts(id,campaign_id,npc_id,{column},public_ref,created_at,perception_key) VALUES (?,?,?,?,?,?,?)',(rid,npc['campaign_id'],npc_id,subject,identifier(),now,key));target_row=db.execute('SELECT * FROM npc_contacts WHERE id=?',(rid,)).fetchone()
            target=dict(target_row)
            event=self.emit(db,target,'perception',scene['position'],scene['version'],{'mode':values['mode'],'reason':values['reason'],'description':values['description'],'previous_contact_id':contact['id'],'session_id':session,'subject_key':subject,'perception_key':key},key=values['command_id']+':perception')
            version=previous['version']+1 if previous else 1
            return {'event_id':event,'contact_id':target['id'],'version':version,'public':self.project(db,target)}
        return self.command(npc['campaign_id'],body,apply)

    def list(self,npc_id):
        with self.library.db.connect() as db:
            npc=self.library._row(db,npc_id);position=self.scene(db,npc['campaign_id'])['position'];result=[]
            for row in db.execute('SELECT * FROM npc_contacts WHERE npc_id=? ORDER BY created_at,id',(npc_id,)):
                contact=dict(row);events=self._events(db,contact['id']);active={e['id'] for e in self.active(db,contact['id'],position)}
                result.append({'contact':contact,'public':self.project(db,contact,position),'events':[{**e,'active':e['id'] in active,'source_live':bool(e['source_turn_id'] and db.execute('SELECT 1 FROM conversation_turns WHERE id=?',(e['source_turn_id'],)).fetchone())} for e in events]})
            rules=[dict(r) for r in db.execute('SELECT * FROM npc_perception_rules WHERE npc_id=?',(npc_id,))]
            unbound_active={e['id'] for e in self.active(db,None,position)}
            unbound=[{**e,'active':e['id'] in unbound_active} for e in self._events(db,None,npc_id)]
            from .contact_relationships import events,edges_at
            relationships=events(db,npc_id);removed={e['supersedes_id'] for e in relationships if e['kind']=='contact_unlink' and e['position']<=position}
            relationships=[{**e,'active':e['kind']=='contact_link' and e['position']<=position and e['id'] not in removed} for e in relationships]
            return {'scene_position':position,'contacts':result,'perception_rules':rules,'unresolved':unbound,'relationships':relationships}
