"""Explicit, atomic links from retained unclear words to reviewed repetitions."""
import copy
import hashlib
import json
from uuid import UUID, uuid5

from .conversation_models import CorrectGroup, SubmitGroup
from .input_groups import InputGroups, command_values, encoded
from .library import LibraryError, identifier, timestamp


def supported(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='overlap_replacements'").fetchone())


def validate_package(rows):
    groups={g['id']:g for g in rows['input_groups']};corrections={c['id']:c for c in rows['input_corrections']}
    activations={a['id']:a for a in rows['activations']};owned=set()
    revisions={}
    for member in sorted(rows['input_group_members'],key=lambda m:m['position']):
        revisions.setdefault((member['group_id'],member['revision']),[]).extend(json.loads(member['source_json'])['contributions'])
    for link in rows['overlap_replacements']:
        old=groups[link['original_group_id']];new=groups[link['replacement_group_id']];correction=corrections[link['correction_id']]
        if old['id']==new['id'] or any(g['conversation_id']!=link['conversation_id'] for g in (old,new)) or old['character_id']!=new['character_id']:raise ValueError('replacement scope')
        active=activations[link['activation_id']]
        if any(g['client_id']!=link['client_id'] for g in (old,new)) or new['activation_id']!=link['activation_id'] or active['client_id']!=link['client_id'] or active['conversation_id']!=link['conversation_id'] or correction['client_id']!=link['client_id'] or not link['reason'].strip() or new['created_at']<old['created_at']:raise ValueError('replacement command scope')
        if link['superseded_revision']!=link['original_revision']+1 or correction['turn_id']!=old['turn_id'] or correction['revision']!=link['superseded_revision']:raise ValueError('replacement correction')
        before={s['id']:s for s in revisions[(old['id'],link['original_revision'])]};after={s['id']:s for s in revisions[(old['id'],link['superseded_revision'])]}
        mapping=json.loads(link['mapping_json']);targets=mapping['original'];repeats=mapping['replacement']
        if not targets or len({s['id'] for s in targets})!=len(targets):raise ValueError('replacement original words')
        if repeats!=[{'id':s['id'],'source':s['source']} for s in revisions[(new['id'],1)]]:raise ValueError('replacement new words')
        new_recordings={s['source']['recording_id'] for s in repeats};old_recordings={s['source']['recording_id'] for s in before.values() if s.get('source')}
        if new_recordings&old_recordings:raise ValueError('replacement reuses old recording')
        for item in targets:
            source=item['source'];original=before[item['id']];superseded=after[item['id']]
            if not source or original.get('source')!=source or superseded.get('source')!=source or superseded.get('audible',True):raise ValueError('replacement original mismatch')
            words={(source['recording_id'],source['analysis_id'],i) for i in source['word_ids']}
            if words&owned:raise ValueError('original words have multiple replacements')
            owned.update(words)
            for (gid,revision),members in revisions.items():
                if gid!=old['id'] or revision<link['superseded_revision']:continue
                for member in members:
                    candidate=member.get('source')
                    if candidate and candidate['recording_id']==source['recording_id'] and candidate['analysis_id']==source['analysis_id'] and set(candidate['word_ids'])&set(source['word_ids']) and member.get('audible',True):raise ValueError('superseded words became audible')


def validate_exclusions(db, members):
    """Later revisions cannot silently make superseded source words audible."""
    if not supported(db):return
    by_source={}
    for row in db.execute('SELECT mapping_json FROM overlap_replacements'):
        for item in json.loads(row[0])['original']:
            source=item['source'];by_source.setdefault((source['recording_id'],source['analysis_id']),set()).update(source['word_ids'])
    for member in members:
        source=member.source
        if source and by_source.get((str(source.recording_id),str(source.analysis_id)),set()).intersection(source.word_ids) and member.audible:
            raise LibraryError(409,'These original words were superseded by a linked repetition. Keep them inaudible; their original recording and replacement remain in the audit.')


class OverlapReplacements:
    def __init__(self,store):self.store=store;self.library=store.library

    def replace(self,aid,body):
        values=command_values(body);client=values['client_id'];command=values['command_id']
        request_hash=hashlib.sha256(encoded(values).encode()).hexdigest()
        groups=InputGroups(self.store)
        with self.library.transaction() as db:
            if not supported(db):raise LibraryError(503,'Restart the updated application to enable linked repetition.')
            known=db.execute('SELECT * FROM overlap_replacements WHERE client_id=? AND command_id=?',(client,command)).fetchone()
            if known:
                if known['request_hash']!=request_hash or known['activation_id']!=aid:raise LibraryError(409,'Replacement command belongs to different input.')
                tid=db.execute('SELECT turn_id FROM input_groups WHERE id=?',(known['replacement_group_id'],)).fetchone()[0]
                return known['id'],tid,False
            active=self.store._active(db,aid,client)
            original=db.execute('SELECT * FROM conversation_turns WHERE id=?',(str(body.original_turn_id),)).fetchone()
            if not original:raise LibraryError(404,'Original source turn not found.')
            if any(original[k]!=active[k] for k in ('character_id','conversation_id','client_id')):raise LibraryError(409,'A linked repetition belongs to the original NPC, conversation and recorder session.')
            group=db.execute('SELECT * FROM input_groups WHERE turn_id=?',(original['id'],)).fetchone()
            if not group or group['revision']!=body.expected_group_revision or original['attempt']!=body.expected_attempt:raise LibraryError(409,'Original source revision or reply attempt changed. Reload before linking a repetition.')
            sources=[s for m in groups.members(db,group) for s in json.loads(m['source_json'])['contributions']]
            selected=set(map(str,body.superseded_contribution_ids));targets=[s for s in sources if s['id'] in selected]
            if len(targets)!=len(selected) or any(not s.get('source') for s in targets):raise LibraryError(422,'Choose complete original recorded contributions. Split an accepted boundary first to replace only part of one.')
            for existing in db.execute('SELECT mapping_json FROM overlap_replacements WHERE conversation_id=?',(active['conversation_id'],)):
                for prior in json.loads(existing[0])['original']:
                    a=prior['source']
                    if any((b:=target['source'])['recording_id']==a['recording_id'] and b['analysis_id']==a['analysis_id'] and set(b['word_ids'])&set(a['word_ids']) for target in targets):raise LibraryError(409,'These words already have a linked repetition. Correct or replace that replacement recording instead of accepting a second replacement of the same words.')
            original_recordings={s['source']['recording_id'] for s in sources if s.get('source')}
            if any(str(m.source.recording_id) in original_recordings for m in body.members):raise LibraryError(422,'A repetition needs a separate new source recording, not another copy of the original accepted words.')
            if not any(m.audible and (m.attribution.role if m.attribution else m.role)!='out_of_character' for m in body.members):raise LibraryError(422,'Review at least one audible replacement contribution for the NPC.')
            # Validate the new complete source before changing any old identity effects.
            from .recording_analysis import RecordingAnalysis
            RecordingAnalysis(self.store).validate_sources(db,active,body.members)
            corrected=copy.deepcopy(sources)
            for item in corrected:
                if item['id'] in selected:item['audible']=False
            correction_body=CorrectGroup.model_validate({
                'client_id':client,'command_id':str(uuid5(UUID(command),'overlap-original')),
                'members':corrected,'expected_attempt':body.expected_attempt,'expected_group_revision':body.expected_group_revision,
                'reason':body.reason,'later_turns':body.later_turns,'confirm_retcon':True})
            correction_id,_=groups.correct(aid,original['id'],correction_body,_db=db,_allow_noop=True)
            replacement=SubmitGroup.model_validate({'client_id':client,'command_id':str(uuid5(UUID(command),'overlap-repetition')),'members':values['members'],'close_now':body.close_now})
            tid,_=groups.accept(aid,replacement,_db=db)
            new_group=db.execute('SELECT * FROM input_groups WHERE turn_id=?',(tid,)).fetchone()
            changed=self.store._turn(db.execute('SELECT * FROM conversation_turns WHERE id=?',(original['id'],)).fetchone(),True,db)
            if changed['context']['input_correction']['mode']=='retained_reply':
                context=json.loads(db.execute('SELECT context_json FROM conversation_turns WHERE id=?',(tid,)).fetchone()[0])
                context['input_correction']={'id':correction_id,'mode':'retained_reply','needs_resolution':True,'revision':1}
                db.execute("UPDATE conversation_turns SET state='interrupted',context_json=?,error=? WHERE id=?",(encoded(context),'Linked repetition retained. Resolve the original generated/heard reply as GM, then explicitly answer pending input.',tid))
            mapping={'original':[{'id':s['id'],'source':s['source']} for s in targets],
                     'replacement':[{'id':s['id'],'source':s['source']} for s in values['members']]}
            rid=identifier()
            db.execute('INSERT INTO overlap_replacements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (rid,client,command,aid,active['conversation_id'],request_hash,group['id'],group['revision'],group['revision']+1,correction_id,new_group['id'],encoded(mapping),body.reason.strip(),timestamp()))
            self.store._event(db,active,'input.replaced',{'replacement_id':rid,'original_turn_id':original['id']},tid)
            return rid,tid,True

    def history(self,conversation_id):
        with self.library.db.connect() as db:
            self.store._conversation(db,conversation_id)
            if not supported(db):return []
            return [{**{k:row[k] for k in ('id','original_revision','superseded_revision','correction_id','reason','created_at')},
                     'original_turn_id':row['original_turn_id'],'replacement_turn_id':row['replacement_turn_id'],'mapping':json.loads(row['mapping_json'])}
                    for row in db.execute('SELECT r.*,o.turn_id AS original_turn_id,n.turn_id AS replacement_turn_id FROM overlap_replacements r JOIN input_groups o ON o.id=r.original_group_id JOIN input_groups n ON n.id=r.replacement_group_id WHERE r.conversation_id=? ORDER BY r.created_at,r.id',(conversation_id,))]
