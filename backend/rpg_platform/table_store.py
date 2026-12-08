"""Private players/casting and a server-owned, NPC-specific contact projection."""
from .library import LibraryError, identifier, timestamp
from .table_models import selection_values


class TableStore:
    def __init__(self, library):
        self.library = library

    def row(self, db, table, record_id):
        if table not in {'campaign_players', 'player_characters', 'table_sessions', 'session_castings'}:
            raise ValueError('Unsupported private roster table.')
        row = db.execute(f'SELECT * FROM {table} WHERE id=?', (str(record_id),)).fetchone()
        if not row:
            raise LibraryError(404, 'Player, character, table or casting not found.')
        return dict(row)

    def writable(self, db, campaign):
        if self.library._campaign(db, str(campaign))['archived']:
            raise LibraryError(409, 'Restore the campaign before changing its players or table.')

    def list(self, campaign):
        with self.library.db.connect() as db:
            self.library._campaign(db, campaign)
            result = {key:[dict(r) for r in db.execute(f'SELECT * FROM {table} WHERE campaign_id=? ORDER BY created_at,id', (campaign,))]
                      for key,table in [('players','campaign_players'),('player_characters','player_characters'),('sessions','table_sessions')]}
            result['castings'] = [dict(r) for r in db.execute('SELECT c.* FROM session_castings c JOIN table_sessions s ON s.id=c.session_id WHERE s.campaign_id=? ORDER BY c.created_at,c.id', (campaign,))]
            return result

    def create(self, campaign, kind, values):
        with self.library.transaction() as db:
            self.writable(db, campaign)
            rid, now = identifier(), timestamp()
            if kind == 'player':
                if not values['label'].strip():raise LibraryError(422,'Enter a private player label.')
                table='campaign_players'
                db.execute('INSERT INTO campaign_players(id,campaign_id,label,created_at,updated_at) VALUES (?,?,?,?,?)', (rid,campaign,values['label'].strip(),now,now))
            elif kind == 'pc':
                if not values['name'].strip():raise LibraryError(422,'Enter a private character name.')
                table='player_characters'
                db.execute('INSERT INTO player_characters(id,campaign_id,name,notes,created_at,updated_at) VALUES (?,?,?,?,?,?)', (rid,campaign,values['name'].strip(),values['notes'],now,now))
            elif kind == 'session':
                if not values['title'].strip():raise LibraryError(422,'Enter a table title.')
                table='table_sessions'
                db.execute('INSERT INTO table_sessions(id,campaign_id,title,created_at,updated_at) VALUES (?,?,?,?,?)', (rid,campaign,values['title'].strip(),now,now))
            else:raise ValueError('Unsupported private roster kind.')
            return self.row(db,table,rid)

    def edit(self, kind, rid, values):
        tables={'player':('campaign_players',('label','archived')),'pc':('player_characters',('name','notes','archived')),'session':('table_sessions',('title','enabled'))}
        table, keys=tables[kind]
        with self.library.transaction() as db:
            row=self.row(db,table,rid);self.writable(db,row['campaign_id']);self.library._check(row,values['expected_version'])
            label=next(k for k in keys if k in {'name','label','title'})
            if not values[label].strip():raise LibraryError(422,'Enter a meaningful label.')
            values={**values,label:values[label].strip()}
            db.execute(f'UPDATE {table} SET '+','.join(k+'=?' for k in keys)+',version=version+1,updated_at=? WHERE id=?', [values[k] for k in keys]+[timestamp(),rid])
            return self.row(db,table,rid)

    def casting(self, session_id, values, casting_id=None):
        with self.library.transaction() as db:
            session=self.row(db,'table_sessions',session_id);self.writable(db,session['campaign_id'])
            old=self.row(db,'session_castings',casting_id) if casting_id else None
            if old:
                if old['session_id']!=session_id:raise LibraryError(422,'Casting belongs to another table.')
                self.library._check(old,values['expected_version'])
            player=self.row(db,'campaign_players',old['player_id'] if old else values['player_id'])
            if player['campaign_id']!=session['campaign_id'] or player['archived']:raise LibraryError(422,'Choose an active player from this campaign.')
            pcid=str(values['player_character_id']) if values['player_character_id'] else None
            if pcid:
                pc=self.row(db,'player_characters',pcid)
                if pc['campaign_id']!=session['campaign_id'] or pc['archived']:raise LibraryError(422,'Choose an active player character from this campaign.')
            now=timestamp()
            if old:
                portrayal=old['portrayal_id'] if old['player_character_id']==pcid else identifier()
                db.execute('UPDATE session_castings SET player_character_id=?,portrayal_id=?,role=?,version=version+1,updated_at=? WHERE id=?',(pcid,portrayal,values['role'],now,casting_id))
            else:
                if db.execute('SELECT 1 FROM session_castings WHERE session_id=? AND player_id=?',(session_id,player['id'])).fetchone():raise LibraryError(409,'This player already has a casting in the table. Edit that casting.')
                casting_id=identifier()
                db.execute('INSERT INTO session_castings(id,session_id,player_id,player_character_id,portrayal_id,role,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',(casting_id,session_id,player['id'],pcid,identifier(),values['role'],now,now))
            return self.row(db,'session_castings',casting_id)

    def resolve(self, db, npc_id, selection, accepted=False,count=True):
        """Only this method may convert private casting into model-visible context."""
        if selection is None:return None
        values=selection_values(selection)
        npc=self.library._row(db,npc_id)
        session=self.row(db,'table_sessions',values['table_session_id'])
        if session['campaign_id']!=npc['campaign_id']:raise LibraryError(422,'The table and NPC must belong to the same campaign.')
        if not session['enabled']:raise LibraryError(409,'Enable table mode for this session first.')
        if values.get('anonymous_id') or values.get('unidentified_id'):return self._anonymous(db,npc,session,values,accepted,count)
        casting=self.row(db,'session_castings',values['casting_id'])
        if casting['session_id']!=session['id']:raise LibraryError(422,'Casting belongs to another table.')
        self.library._check(casting,values['expected_casting_version'])
        player=self.row(db,'campaign_players',casting['player_id'])
        if player['archived'] or player['campaign_id']!=npc['campaign_id']:raise LibraryError(409,'Choose an active player in this campaign.')
        pc=self.row(db,'player_characters',casting['player_character_id']) if casting['player_character_id'] else None
        if pc and (pc['archived'] or pc['campaign_id']!=npc['campaign_id']):raise LibraryError(409,'Choose an active player character in this campaign.')
        role=values.get('role') or casting['role']
        public={'role':role,'contact_ref':None,'familiarity':'not_applicable','name_known_to_npc':None}
        contact=None
        if role=='player_character':
            column,value=('player_character_id',pc['id']) if pc else ('guest_id',casting['portrayal_id'])
            from .acquaintance import AcquaintanceStore
            key=AcquaintanceStore(self.library).perception_key(db,npc_id,npc['campaign_id'],session['id'],value)
            contact=db.execute(f'SELECT * FROM npc_contacts WHERE npc_id=? AND {column}=? AND perception_key=?',(npc_id,value,key)).fetchone()
            if not contact and accepted:
                cid,public_ref=identifier(),identifier()
                db.execute(f'INSERT INTO npc_contacts(id,campaign_id,npc_id,{column},public_ref,created_at,perception_key) VALUES (?,?,?,?,?,?,?)',(cid,npc['campaign_id'],npc_id,value,public_ref,timestamp(),key))
                contact=db.execute('SELECT * FROM npc_contacts WHERE id=?',(cid,)).fetchone()
            if contact:
                from .acquaintance import AcquaintanceStore
                public=AcquaintanceStore(self.library).project(db,dict(contact))
            if contact and accepted and count:db.execute('UPDATE npc_contacts SET accepted_count=accepted_count+1 WHERE id=?',(contact['id'],))
        return {'version':1,'method':'manual','selection':values,
                'private':{'player_id':player['id'],'player_label':player['label'],'player_character_id':pc['id'] if pc else None,'character_name':pc['name'] if pc else None,'casting_id':casting['id'],'casting_version':casting['version'],'session_id':session['id'],'contact_id':contact['id'] if contact else None},
                'public':public}

    def _anonymous(self, db, npc, session, values, accepted,count=True):
        manual=values.get('unidentified_id')
        if manual:
            # An explicit GM choice for this source only. Never invent a voice
            # vector or merge uncertain people into a persistent acoustic match.
            source=db.execute('SELECT a.character_id,s.table_session_id FROM recordings r JOIN activations a ON a.id=r.activation_id JOIN recording_speakers s ON s.recording_id=r.id WHERE r.id=?',(manual,)).fetchone()
            if not source or source['character_id']!=npc['id'] or source['table_session_id']!=session['id']:raise LibraryError(422,'Choose an unidentified recording from this NPC and campaign.')
            cluster={'id':manual}
            if values.get('unidentified_span_id'):
                import json
                reviewed=values.get('unidentified_source')
                if reviewed:
                    analysis=db.execute('SELECT transcript_json FROM recording_analyses WHERE id=? AND recording_id=?',(reviewed['analysis_id'],manual)).fetchone()
                    ids=reviewed['word_ids']
                    if not analysis or not ids or ids!=list(range(ids[0],ids[-1]+1)) or ids[0]<0 or ids[-1]>=len(json.loads(analysis['transcript_json'])['words']):raise LibraryError(422,'Choose unidentified words from this original recording.')
                else:
                    analyses=db.execute('SELECT draft_json FROM recording_analyses WHERE recording_id=?',(manual,)).fetchall()
                    if not any(span['id']==values['unidentified_span_id'] for row in analyses for span in json.loads(row[0])['utterances']):raise LibraryError(422,'Choose an unidentified span from this original recording.')
                cluster={'id':values['unidentified_span_id']}
        else:
            cluster=db.execute('SELECT * FROM speaker_clusters WHERE id=? AND session_id=?',(values['anonymous_id'],session['id'])).fetchone()
            if not cluster:raise LibraryError(409,'Anonymous speaker is no longer available. Review or select a manual casting.')
        role=values.get('role') or 'player_character'
        public={'role':role,'contact_ref':None,'familiarity':'not_applicable','name_known_to_npc':None}
        contact=None
        if role=='player_character':
            from .acquaintance import AcquaintanceStore
            key=AcquaintanceStore(self.library).perception_key(db,npc['id'],npc['campaign_id'],session['id'],cluster['id'])
            contact=db.execute('SELECT * FROM npc_contacts WHERE npc_id=? AND guest_id=? AND perception_key=?',(npc['id'],cluster['id'],key)).fetchone()
            if not contact and accepted:
                rid=identifier();db.execute('INSERT INTO npc_contacts(id,campaign_id,npc_id,guest_id,public_ref,created_at,perception_key) VALUES (?,?,?,?,?,?,?)',(rid,npc['campaign_id'],npc['id'],cluster['id'],identifier(),timestamp(),key))
                contact=db.execute('SELECT * FROM npc_contacts WHERE id=?',(rid,)).fetchone()
            if contact:
                from .acquaintance import AcquaintanceStore
                public=AcquaintanceStore(self.library).project(db,dict(contact))
            if contact and accepted and count:db.execute('UPDATE npc_contacts SET accepted_count=accepted_count+1 WHERE id=?',(contact['id'],))
        return {'version':1,'method':'manual_unidentified' if manual else 'anonymous_review','selection':values,
                'private':{'player_id':None,'player_label':'Unidentified participant' if manual else 'Anonymous participant','player_character_id':None,'character_name':None,'casting_id':None,'casting_version':None,('unidentified_id' if manual else 'anonymous_id'):cluster['id'],'session_id':session['id'],'contact_id':contact['id'] if contact else None},'public':public}

    def preview(self,npc_id,selection):
        with self.library.db.connect() as db:return self.resolve(db,npc_id,selection)

    def contacts(self,npc_id):
        with self.library.db.connect() as db:
            self.library._row(db,npc_id)
            return [dict(r) for r in db.execute('SELECT * FROM npc_contacts WHERE npc_id=? AND accepted_count>0 ORDER BY created_at,id',(npc_id,))]
