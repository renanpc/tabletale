"""GM-approved knowledge. Immutable evidence, explicit recipients and scene bounds."""
import json
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, field_validator, model_validator
from .library_models import Input, Version
from .library import LibraryError, identifier, timestamp


class KnowledgeInput(Input):
    title: Annotated[str, Field(min_length=1,max_length=160)]
    text: Annotated[str, Field(min_length=1,max_length=2000)]
    kind: Literal['note','event','memory'] = 'note'
    classification: Literal['fact','belief','intent','outcome'] = 'fact'
    visibility: Literal['gm','common','selected'] = 'gm'
    recipients: Annotated[list[UUID], Field(max_length=100)] = []
    status: Literal['suggested','approved','rejected','archived'] = 'suggested'
    position: Annotated[int, Field(ge=0,le=1000000)] = 0
    provenance: Annotated[str, Field(min_length=1,max_length=1000)] = 'GM authored'
    change_note: Annotated[str, Field(min_length=1,max_length=500)] = 'Initial entry'

    @field_validator('title','text','provenance','change_note')
    @classmethod
    def meaningful(cls,value):
        if not value.strip():raise ValueError('Enter meaningful text.')
        return value.strip()

    @model_validator(mode='after')
    def recipient_scope(self):
        self.recipients=list(dict.fromkeys(self.recipients))
        if self.visibility=='selected' and not self.recipients:raise ValueError('Choose at least one NPC.')
        if self.visibility!='selected' and self.recipients:raise ValueError('Recipients apply only to selected-NPC visibility.')
        return self

class KnowledgeUpdate(KnowledgeInput):
    expected_version: Version

class SceneInput(Input):
    position: Annotated[int, Field(ge=0,le=1000000)]
    label: Annotated[str, Field(min_length=1,max_length=160)]
    expected_version: Version

class SuggestInput(Input):
    turn_id: UUID
    source_role: Literal['gm','npc'] = 'gm'

class KnowledgeStore:
    def __init__(self,library):self.library=library

    def scene(self,campaign_id,db=None):
        if db is None:
            with self.library.db.connect() as conn:return self.scene(campaign_id,conn)
        self.library._campaign(db,campaign_id)
        row=db.execute('SELECT * FROM campaign_scenes WHERE campaign_id=?',(campaign_id,)).fetchone()
        return dict(row) if row else {'campaign_id':campaign_id,'position':0,'label':'Before the journey','version':1}

    def _writable(self,db,campaign_id):
        if self.library._campaign(db,campaign_id)['archived']:raise LibraryError(409,'Restore the campaign before editing knowledge.')

    def set_scene(self,campaign_id,values):
        with self.library.transaction() as db:
            self._writable(db,campaign_id);current=self.scene(campaign_id,db);self.library._check(current,values['expected_version'])
            if not values['label'].strip():raise LibraryError(422,'Enter a scene label.')
            db.execute('INSERT INTO campaign_scenes VALUES (?,?,?,?) ON CONFLICT(campaign_id) DO UPDATE SET position=excluded.position,label=excluded.label,version=excluded.version',(campaign_id,values['position'],values['label'].strip(),current['version']+1))
            return self.scene(campaign_id,db)

    def _entry(self,db,eid):
        row=db.execute('SELECT e.campaign_id,e.version,e.created_at AS entry_created_at,r.* FROM knowledge_entries e JOIN knowledge_revisions r ON r.id=e.active_revision_id WHERE e.id=?',(eid,)).fetchone()
        if not row:raise LibraryError(404,'Knowledge entry not found.')
        result=dict(row);result['revision_id']=result.pop('id');result['id']=eid
        result['recipients']=json.loads(result.pop('recipients_json'));return result

    def get(self,eid):
        with self.library.db.connect() as db:return self._entry(db,eid)

    def list(self,campaign_id):
        with self.library.db.connect() as db:
            self.library._campaign(db,campaign_id)
            return [self._entry(db,r[0]) for r in db.execute('SELECT id FROM knowledge_entries WHERE campaign_id=? ORDER BY created_at,id',(campaign_id,))]

    def revisions(self,eid):
        with self.library.db.connect() as db:
            self._entry(db,eid)
            rows=[]
            for row in db.execute('SELECT * FROM knowledge_revisions WHERE entry_id=? ORDER BY revision DESC',(eid,)):
                value=dict(row);value['recipients']=json.loads(value.pop('recipients_json'));rows.append(value)
            return rows

    def _validate(self,db,campaign_id,values):
        self._writable(db,campaign_id)
        for cid in values['recipients']:
            if self.library._row(db,str(cid))['campaign_id']!=campaign_id:raise LibraryError(422,'Every assigned NPC must belong to this campaign.')

    def _revision(self,db,eid,values,source=None):
        source=source or {};rid=identifier()
        revision=db.execute('SELECT COALESCE(max(revision),0)+1 FROM knowledge_revisions WHERE entry_id=?',(eid,)).fetchone()[0]
        db.execute('INSERT INTO knowledge_revisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(rid,eid,revision,values['title'],values['text'],values['kind'],values['classification'],values['visibility'],json.dumps([str(v) for v in values['recipients']]),values['status'],values['position'],source.get('source_turn_id'),source.get('source_role'),source.get('source_quote',''),values['provenance'],values['change_note'],timestamp()))
        db.execute('UPDATE knowledge_entries SET active_revision_id=? WHERE id=?',(rid,eid))

    def create(self,campaign_id,values,source=None):
        with self.library.transaction() as db:
            self._validate(db,campaign_id,values);eid=identifier()
            db.execute('INSERT INTO knowledge_entries VALUES (?,?,?,1,?)',(eid,campaign_id,identifier(),timestamp()))
            self._revision(db,eid,values,source);return self._entry(db,eid)

    def update(self,eid,values):
        with self.library.transaction() as db:
            current=self._entry(db,eid);self._validate(db,current['campaign_id'],values);self.library._check(current,values['expected_version'])
            # The evidence association and exact original quote cannot be edited.
            self._revision(db,eid,values,current)
            db.execute('UPDATE knowledge_entries SET version=version+1 WHERE id=?',(eid,));return self._entry(db,eid)

    def suggest(self,campaign_id,turn_id,role):
        with self.library.db.connect() as db:
            row=db.execute('SELECT t.*,c.campaign_id FROM conversation_turns t JOIN characters c ON c.id=t.character_id WHERE t.id=?',(turn_id,)).fetchone()
            if not row or row['campaign_id']!=campaign_id:raise LibraryError(422,'Choose conversation evidence from this campaign.')
            quote=row['user_text'] if role=='gm' else row['assistant_text']
            if not quote.strip():raise LibraryError(422,'This turn has no text for the chosen speaker.')
            values=KnowledgeInput(title='Review conversation excerpt',text=quote[:2000],kind='memory',classification='belief' if role=='gm' else 'intent',visibility='selected',recipients=[row['character_id']],provenance='Conversation excerpt; requires GM interpretation and approval',position=self.scene(campaign_id,db)['position']).model_dump(mode='json')
        return self.create(campaign_id,values,{'source_turn_id':turn_id,'source_role':role,'source_quote':quote})

    def snapshot(self,db,character_id):
        char=self.library._row(db,character_id);scene=self.scene(char['campaign_id'],db)
        rows=db.execute("SELECT e.id AS entry_id,r.* FROM knowledge_entries e JOIN knowledge_revisions r ON r.id=e.active_revision_id WHERE e.campaign_id=? AND r.status='approved' AND r.visibility!='gm' AND r.position<=? ORDER BY r.position DESC,r.revision DESC,e.id",(char['campaign_id'],scene['position']))
        selected=[];size=0;omitted=0
        for row in rows:
            if row['visibility']=='selected' and character_id not in json.loads(row['recipients_json']):continue
            value={k:row[k] for k in ('entry_id','id','revision','title','text','kind','classification','position','provenance')}
            cost=len(json.dumps(value,ensure_ascii=False))
            if size+cost>10000:omitted+=1;continue
            selected.append(value);size+=cost
        return {'campaign_id':char['campaign_id'],'scene_position':scene['position'],'scene_version':scene['version'],'entries':selected,'omitted_count':omitted}

    def preview(self,character_id):
        with self.library.db.connect() as db:return self.snapshot(db,character_id)
