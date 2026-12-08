"""Versioned provider configuration, inheritance and frozen execution evidence."""
from dataclasses import asdict
import json
import re
from urllib.parse import urlparse
from pydantic import Field,model_validator
from typing import Annotated,Literal
from uuid import UUID
from ..library import LibraryError,identifier,timestamp
from ..library_models import Input,Name
from .credentials import Credentials

PROVIDERS={'lm_studio':('local','http://127.0.0.1:1234'),'llama_cpp':('local','http://127.0.0.1:8080'),'basalt':('local','http://127.0.0.1:8080'),'ollama':('local','http://127.0.0.1:11434'),'openai':('cloud','https://api.openai.com'),'anthropic':('cloud','https://api.anthropic.com')}


def endpoint_for(provider,mode,endpoint=None):
    if provider not in PROVIDERS or mode not in {'local','cloud'} or provider in {'lm_studio','llama_cpp','basalt'} and mode!='local' or provider in {'openai','anthropic'} and mode!='cloud':raise LibraryError(422,'Choose a supported provider and connection mode.')
    expected='https://ollama.com' if provider=='ollama' and mode=='cloud' else PROVIDERS[provider][1]
    value=(endpoint or expected).rstrip('/')
    try:
        url=urlparse(value);port=url.port
        if url.username or url.password or url.query or url.fragment or url.path:raise ValueError()
        if mode=='cloud':
            if value!=expected:raise ValueError()
        elif url.scheme!='http' or url.hostname not in {'127.0.0.1','localhost','::1'} or port is not None and not 1<=port<=65535:raise ValueError()
    except ValueError:raise LibraryError(422,'Use a loopback HTTP address for local models or the official HTTPS provider address. No credentials, paths or query strings are allowed.') from None
    return value


class Options(Input):
    max_output_tokens:Annotated[int,Field(ge=128,le=3072)]|None=None
    temperature:Annotated[float,Field(ge=0,le=2)]|None=None


class ConnectionCreate(Input):
    provider:Literal['lm_studio','llama_cpp','basalt','ollama','openai','anthropic']
    mode:Literal['local','cloud']
    name:Name
    endpoint:Annotated[str,Field(max_length=250)]|None=None
    enabled:bool=False


class ConnectionUpdate(Input):
    expected_version:Annotated[int,Field(ge=1)]
    name:Name
    endpoint:Annotated[str,Field(max_length=250)]
    enabled:bool


class SelectionSave(Input):
    expected_version:Annotated[int,Field(ge=0)]
    connection_id:UUID|None=None
    model:Annotated[str,Field(min_length=1,max_length=200)]|None=None
    options:Options=Field(default_factory=Options)

    @model_validator(mode='after')
    def complete(self):
        if (self.connection_id is None)!=(self.model is None) or self.model is not None and not self.model.strip():raise ValueError('Choose a connection and model together, or inherit the default.')
        if self.connection_id is None and self.options.model_dump(exclude_none=True):raise ValueError('Inherited selections use the default generation options.')
        return self


class ExpectedSelection(Input):
    connection_id:UUID
    connection_revision_id:UUID
    provider:Literal['lm_studio','llama_cpp','basalt','ollama','openai','anthropic']
    mode:Literal['local','cloud']
    endpoint:Annotated[str,Field(max_length=250)]
    model:Annotated[str,Field(min_length=1,max_length=200)]
    options:Options=Field(default_factory=Options)
    selection_id:UUID
    selection_version:Annotated[int,Field(ge=1)]
    source:Literal['application','campaign','npc']

    def snapshot(self):
        value=self.model_dump(mode='json');value['options']=self.options.model_dump(exclude_none=True);return value


class ModelSettings:
    def __init__(self,library,settings,credentials=None):
        self.library,self.settings=library,settings
        self.credentials=credentials if credentials is not None else Credentials(settings.data_dir)
        from .availability import CloudAvailability
        self.availability=CloudAvailability(self)

    @staticmethod
    def connection_row(db,cid):
        row=db.execute('SELECT c.*,r.endpoint,r.revision FROM model_connections c JOIN model_connection_revisions r ON r.id=c.active_revision_id WHERE c.id=?',(cid,)).fetchone()
        if not row:raise LibraryError(404,'Model connection not found.')
        return dict(row)

    def describe(self,row):
        return {k:row[k] for k in ('id','provider','mode','name','active_revision_id','version','enabled','endpoint','revision')}|{'credential':self.credentials.status(row)}

    def list(self):
        with self.library.db.connect() as db:rows=[self.connection_row(db,r[0]) for r in db.execute('SELECT id FROM model_connections ORDER BY created_at,id')]
        return [self.describe(row) for row in rows]

    def create(self,body):
        endpoint=endpoint_for(body.provider,body.mode,body.endpoint)
        with self.library.transaction() as db:
            cid=self._create(db,body.provider,body.mode,body.name,endpoint,body.enabled)
            row=self.connection_row(db,cid)
        return self.describe(row)

    def _create(self,db,provider,mode,name,endpoint,enabled,managed=0):
        cid,rid,now=identifier(),identifier(),timestamp()
        db.execute('INSERT INTO model_connections VALUES (?,?,?,?,?,?,?,?,?,?)',(cid,provider,mode,name,rid,1,int(enabled),managed,now,now))
        db.execute('INSERT INTO model_connection_revisions VALUES (?,?,?,?,?)',(rid,cid,1,endpoint,now));return cid

    def _update(self,db,row,name,endpoint,enabled,managed=0):
        rid,now=identifier(),timestamp();version=row['version']+1
        db.execute('INSERT INTO model_connection_revisions VALUES (?,?,?,?,?)',(rid,row['id'],version,endpoint,now))
        db.execute('UPDATE model_connections SET name=?,active_revision_id=?,version=?,enabled=?,managed=?,updated_at=? WHERE id=?',(name,rid,version,int(enabled),managed,now,row['id']))

    @staticmethod
    def cas(row,expected):
        if row['version']!=expected:raise LibraryError(409,'Model configuration changed. Reload before saving.',row['version'])

    def update(self,cid,body):
        with self.library.transaction() as db:
            row=self.connection_row(db,cid);self.cas(row,body.expected_version)
            self._update(db,row,body.name,endpoint_for(row['provider'],row['mode'],body.endpoint),body.enabled)
            result=self.connection_row(db,cid)
        return self.describe(result)

    def change_key(self,cid,expected,value=None):
        # Serializing CAS and OS writes prevents two editors from publishing
        # competing keys. No secret is written to the transaction or audit.
        with self.library.transaction() as db:
            row=self.connection_row(db,cid);self.cas(row,expected);self.credentials.change(row,value)
            db.execute('UPDATE model_connections SET version=version+1,updated_at=? WHERE id=?',(timestamp(),cid));result=self.connection_row(db,cid)
        return self.describe(result)

    @staticmethod
    def choice(db,scope,owner=None):
        column={'application':None,'campaign':'campaign_id','npc':'character_id'}[scope]
        row=db.execute('SELECT * FROM model_selections WHERE scope=?'+(' AND '+column+'=?' if column else ''),(scope,owner) if column else (scope,)).fetchone()
        return dict(row) if row else None

    def scope(self,db,scope,owner):
        if scope=='campaign':self.library._campaign(db,owner)
        elif scope=='npc':self.library._row(db,owner)

    def _save(self,db,scope,owner,connection,model,options,old=None,managed=0):
        now=timestamp()
        if old:db.execute('UPDATE model_selections SET connection_id=?,model=?,options_json=?,version=version+1,managed=?,updated_at=? WHERE id=?',(connection,model,json.dumps(options),managed,now,old['id']))
        else:db.execute('INSERT INTO model_selections VALUES (?,?,?,?,?,?,?,?,?,?,?)',(identifier(),scope,owner if scope=='campaign' else None,owner if scope=='npc' else None,connection,model,json.dumps(options),1,managed,now,now))

    def bootstrap(self):
        with self.library.transaction() as db:
            app=self.choice(db,'application')
            if app is None:
                cid=self._create(db,'lm_studio','local','LM Studio',self.settings.lm_studio_url,True,managed=1)
                self._save(db,'application',None,cid,self.settings.lm_studio_model,{},managed=1);return
            row=self.connection_row(db,app['connection_id'])
            # Keep the existing runtime settings restart workflow until the GM
            # explicitly customizes this seeded connection/default via this API.
            if row['managed'] and row['endpoint']!=self.settings.lm_studio_url:self._update(db,row,row['name'],self.settings.lm_studio_url,row['enabled'],managed=1)
            if app['managed'] and app['model']!=self.settings.lm_studio_model:self._save(db,'application',None,app['connection_id'],self.settings.lm_studio_model,{},app,managed=1)

    def resolved(self,db,character_id=None,campaign_id=None):
        choices=[]
        if character_id:
            char=self.library._row(db,character_id);campaign_id=char['campaign_id'];choices.append(self.choice(db,'npc',character_id))
        if campaign_id:choices.append(self.choice(db,'campaign',campaign_id))
        choices.append(self.choice(db,'application'))
        selected=next((r for r in choices if r and r['connection_id']),None)
        if not selected:raise LibraryError(409,'Choose an application model first.')
        row=self.connection_row(db,selected['connection_id'])
        return {'connection_id':row['id'],'connection_revision_id':row['active_revision_id'],'provider':row['provider'],'mode':row['mode'],'endpoint':row['endpoint'],
                'model':selected['model'],'options':json.loads(selected['options_json']),'selection_id':selected['id'],'selection_version':selected['version'],'source':selected['scope']}

    def selection(self,scope,owner=None):
        with self.library.db.connect() as db:
            self.scope(db,scope,owner);row=self.choice(db,scope,owner)
            effective=self.resolved(db,character_id=owner if scope=='npc' else None,campaign_id=owner if scope=='campaign' else None)
        return {'scope':scope,'version':row['version'] if row else 0,'connection_id':row['connection_id'] if row else None,'model':row['model'] if row else None,'options':json.loads(row['options_json']) if row else {},'effective':effective}

    def save_selection(self,scope,owner,body):
        with self.library.transaction() as db:
            self.scope(db,scope,owner);old=self.choice(db,scope,owner)
            if scope!='application':
                char=self.library._row(db,owner) if scope=='npc' else None
                campaign=self.library._campaign(db,char['campaign_id'] if char else owner)
                if campaign['archived'] or char and char['archived']:raise LibraryError(409,'Restore this campaign and NPC before changing its model.')
            if (old['version'] if old else 0)!=body.expected_version:raise LibraryError(409,'Model selection changed. Reload before saving.')
            if scope=='application' and body.connection_id is None:raise LibraryError(422,'The application needs a default connection and model.')
            cid=str(body.connection_id) if body.connection_id else None
            if cid:
                row=self.connection_row(db,cid)
                target={'connection_id':cid,'connection_revision_id':row['active_revision_id'],'provider':row['provider'],'mode':row['mode'],'endpoint':row['endpoint'],'model':body.model.strip()}
            else:
                target=self.resolved(db,campaign_id=self.library._row(db,owner)['campaign_id'] if scope=='npc' else None)
            self.availability.require(target)
            self._save(db,scope,owner,cid,body.model.strip() if body.model else None,body.options.model_dump(exclude_none=True),old)
        return self.selection(scope,owner)

    def check_frozen(self,snapshot):
        with self.library.db.connect() as db:
            row=self.connection_row(db,snapshot['connection_id'])
            revision=db.execute('SELECT * FROM model_connection_revisions WHERE id=? AND connection_id=?',(snapshot['connection_revision_id'],row['id'])).fetchone()
        if not revision or any(snapshot[k]!=row[k] for k in ('provider','mode')) or snapshot['endpoint']!=revision['endpoint']:raise LibraryError(409,'Saved model connection evidence is invalid. Reapply the model explicitly.')
        endpoint_for(row['provider'],row['mode'],revision['endpoint'])
        if not row['enabled']:raise LibraryError(409,'Connect provider: this model connection is disabled. Enable it explicitly before resuming.')
        status=self.credentials.status(row)
        if status['required'] and not status['present']:raise LibraryError(409,'Connect provider: add its API key on the PC or configure its server environment credential.')
        return row

    def readiness_config(self):
        with self.library.db.connect() as db:
            active=db.execute("SELECT a.config_json FROM coordinator_state s JOIN activations a ON a.id=s.active_id WHERE s.id=1 AND a.state='ready'").fetchone()
            if active:return json.loads(active[0])
            snapshot=self.resolved(db)
        return {'model':snapshot['model'],'model_selection':snapshot}

    def begin_execution(self,turn,config):
        snapshot=config.get('model_selection') or {'provider':'lm_studio','model':config['model'],'endpoint':self.settings.lm_studio_url,'mode':'local','options':{}}
        with self.library.transaction() as db:
            existing=db.execute('SELECT id FROM model_executions WHERE turn_id=? AND attempt=?',(turn['id'],turn['attempt'])).fetchone()
            if existing:return existing[0]
            eid=identifier();db.execute('INSERT INTO model_executions VALUES (?,?,?,?,?,?)',(eid,turn['id'],turn['attempt'],snapshot.get('connection_revision_id'),json.dumps(snapshot),timestamp()));return eid

    def finish_execution(self,eid,state,completion=None,error_code=None,retry_after=None):
        data={}
        if completion:
            data={k:v for k,v in asdict(completion).items() if v is not None}
            if data.get('request_id'):data['request_id']=data['request_id'][:200]
        if error_code:data['error_code']=error_code if re.fullmatch('[a-z_]{1,60}',error_code) else 'generation_failed'
        if type(retry_after) is int and 0<=retry_after<=86400:data['retry_after_seconds']=retry_after
        with self.library.transaction() as db:
            if not db.execute('SELECT 1 FROM model_execution_results WHERE execution_id=?',(eid,)).fetchone():db.execute('INSERT INTO model_execution_results VALUES (?,?,?,?,?)',(identifier(),eid,state,json.dumps(data),timestamp()))

    def recover_executions(self):
        with self.library.db.connect() as db:ids=[r[0] for r in db.execute('SELECT e.id FROM model_executions e LEFT JOIN model_execution_results r ON r.execution_id=e.id WHERE r.id IS NULL')]
        for eid in ids:self.finish_execution(eid,'failed',error_code='process_stopped')
