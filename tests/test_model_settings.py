import asyncio
import copy
import io
import json
import sqlite3
import zipfile
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from fastapi.testclient import TestClient
from rpg_platform.database import Database,MIGRATIONS
from rpg_platform.library import LibraryError,SQLiteLibrary
from rpg_platform.config import Settings
from rpg_platform.model_providers.credentials import Credentials,CredentialUnavailable
from rpg_platform.model_providers.settings import ModelSettings,SelectionSave,ConnectionUpdate
from rpg_platform.model_providers.router import LanguageModelRouter
from rpg_platform.model_providers.readiness import SelectedModelProbe,CatalogueCache
from rpg_platform.model_providers.contracts import ModelCatalogue,ModelInfo,ModelCompleted,TextDelta,ProviderError
from rpg_platform.domain import EngineStatus
from rpg_platform.portability import Portability,unpack,pack,digest
from rpg_platform.model_providers.packages import TABLES as MODEL_TABLES
from test_conversations import ctx,activate,submit,drain,uid
from test_conversation_delete import suspend
from test_table import checked


class Vault:
    def __init__(self):self.values={}
    def get(self,key):return self.values.get(key)
    def set(self,key,value):self.values[key]=value
    def delete(self,key):self.values.pop(key,None)


@pytest.fixture
def configured(ctx):
    vault=Vault();ctx[1].state.models.credentials=Credentials(ctx[1].state.settings.data_dir,vault,{})
    return ctx,vault


def connection(ctx,provider='lm_studio',mode='local',**extra):
    return checked(ctx[0].post('/api/model-connections',json={'provider':provider,'mode':mode,'name':'Fixture connection','enabled':True,**extra}))


def selection(ctx,path,cid,model='fixture-model',**options):
    # Existing routing/portability scenarios assume a verified synthetic account.
    # Availability-specific tests exercise the unverified save path directly.
    if cid:
        with ctx[1].state.db.connect() as db:row=ctx[1].state.models.connection_row(db,cid)
        if row['mode']=='cloud':ctx[1].state.models.availability.record_test({'connection_id':cid,'connection_revision_id':row['active_revision_id'],'provider':row['provider'],'mode':row['mode'],'endpoint':row['endpoint'],'model':model})
    old=checked(ctx[0].get(path));return checked(ctx[0].put(path,json={'expected_version':old['version'],'connection_id':cid,'model':model if cid else None,'options':options}))


def pc(ctx,path,body,method='PUT',**extra):
    async def request():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=ctx[1],client=extra.pop('peer',('127.0.0.1',50001))),base_url='http://127.0.0.1:3002') as client:return await client.request(method,path,json=body,**extra)
    return ctx[0].portal.call(request)


def test_schema26_upgrade_preserves_prior_rows_migrations_and_seeds_once(tmp_path):
    settings=Settings(data_dir=tmp_path,lm_studio_model='original-model');db=Database(tmp_path/'platform.sqlite3');db.migrate(MIGRATIONS[:26]);library=SQLiteLibrary(db);campaign=library.create_campaign('Preserve')
    with db.connect() as c:before=[tuple(r) for r in c.execute('SELECT * FROM schema_migrations')];old_campaign=dict(c.execute('SELECT * FROM campaigns').fetchone())
    db.migrate();models=ModelSettings(library,settings,Credentials(tmp_path,Vault(),{}));models.bootstrap();first=models.selection('application');models.bootstrap()
    assert first==models.selection('application') and first['model']=='original-model'
    with db.connect() as c:
        assert [tuple(r) for r in c.execute('SELECT * FROM schema_migrations WHERE version<=26')]==before
        assert dict(c.execute('SELECT * FROM campaigns').fetchone())==old_campaign and not c.execute('PRAGMA foreign_key_check').fetchall()
    changed=replace(settings,lm_studio_model='restart-model',lm_studio_url='http://localhost:1240');ModelSettings(library,changed).bootstrap()
    assert models.selection('campaign',campaign['id'])['effective']['model']=='restart-model'
    models.save_selection('application',None,SelectionSave(expected_version=models.selection('application')['version'],connection_id=first['connection_id'],model='explicit-model'))
    ModelSettings(library,replace(settings,lm_studio_model='ignored-runtime-value')).bootstrap()
    assert models.selection('application')['model']=='explicit-model'


def test_selection_inheritance_override_clear_and_version_conflict(configured):
    ctx,_=configured;cid=connection(ctx)['id'];campaign=ctx[2][0]['campaign_id'];npc=ctx[2][0]['id'];cp=f'/api/campaigns/{campaign}/model-selection';np=f'/api/characters/{npc}/model-selection'
    original=checked(ctx[0].get(np));assert original['version']==0 and original['effective']['source']=='application'
    selection(ctx,cp,cid,'campaign-model',temperature=.4)
    assert checked(ctx[0].get(np))['effective']['model']=='campaign-model'
    override=selection(ctx,np,cid,'npc-model');selection(ctx,cp,cid,'changed-campaign')
    assert checked(ctx[0].get(np))['effective']['model']=='npc-model'
    assert ctx[0].put(np,json={'expected_version':override['version']-1,'connection_id':cid,'model':'stale'}).status_code==409
    selection(ctx,np,None);assert checked(ctx[0].get(np))['effective']['model']=='changed-campaign'
    assert checked(ctx[0].get(f"/api/characters/{ctx[2][1]['id']}/model-selection"))['effective']['source']=='campaign'
    app=checked(ctx[0].get('/api/model-selections/application'))
    assert ctx[0].put('/api/model-selections/application',json={'expected_version':app['version']}).status_code==422


@pytest.mark.parametrize('provider,mode,url',[('openai','cloud','https://evil.example'),('lm_studio','local','http://192.168.1.4:1234'),('ollama','local','http://user:password@localhost:11434'),('anthropic','local',None),('openai','cloud','https://api.openai.com/v1'),('ollama','cloud','http://ollama.com')])
def test_model_endpoints_reject_arbitrary_network_and_credentials(ctx,provider,mode,url):
    assert ctx[0].post('/api/model-connections',json={'provider':provider,'mode':mode,'name':'Invalid','endpoint':url}).status_code==422


def test_secret_routes_are_pc_only_sanitized_and_never_serialize_keys(configured):
    ctx,vault=configured;c=connection(ctx,'openai','cloud');path=f"/api/model-credentials/{c['id']}";secret='SYNTHETIC_SECRET_MUST_NOT_LEAK'
    assert ctx[0].put(path,json={'expected_version':1,'key':secret}).status_code==403
    assert pc(ctx,path,{'expected_version':1,'key':secret},peer=('192.168.1.7',5000)).status_code==403
    assert pc(ctx,path,{'expected_version':1,'key':secret},headers={'x-rpg-remote-client':'1'}).status_code==403
    assert pc(ctx,path,{'expected_version':1,'key':secret},headers={'origin':'https://evil.example'}).status_code==403
    saved=checked(pc(ctx,path,{'expected_version':1,'key':secret}));assert saved['credential']['present'] and saved['version']==2
    assert secret in vault.values.values()
    for data in ({'expected_version':2,'key':[secret]},{'expected_version':secret,'key':secret}):
        response=pc(ctx,path,data);assert response.status_code==422 and secret not in response.text
    assert pc(ctx,path,{'expected_version':1,'key':'losing-version'}).status_code==409
    public=json.dumps(checked(ctx[0].get('/api/model-connections')))+json.dumps(checked(ctx[0].get('/api/settings/runtime')))
    assert secret not in public and ctx[0].get(path).status_code==405
    with ctx[1].state.db.connect() as db:assert secret not in '\n'.join(db.iterdump())
    raw=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir).backup();_,files=unpack(raw);assert all(secret.encode() not in data for data in files.values())
    removed=checked(pc(ctx,path,{'expected_version':2},method='DELETE'));assert not removed['credential']['present'] and not vault.values


@pytest.mark.parametrize('bad',['synthetic bad-token','line\nbreak','nonascii-ç'])
def test_provider_keys_reject_header_unsafe_characters_without_echo(configured,bad):
    ctx,_=configured;c=connection(ctx,'openai','cloud');response=pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':bad})
    assert response.status_code==422 and bad not in response.text


def test_secure_storage_unavailable_has_no_plaintext_fallback_and_environment_is_explicit(configured):
    ctx,_=configured
    class Unavailable:
        def get(self,*a):raise CredentialUnavailable('Secure storage unavailable.')
        def set(self,*a):raise CredentialUnavailable('Secure storage unavailable.')
        def delete(self,*a):raise CredentialUnavailable('Secure storage unavailable.')
    env={};ctx[1].state.models.credentials=Credentials(ctx[1].state.settings.data_dir,Unavailable(),env)
    c=connection(ctx,'anthropic','cloud');assert not c['credential']['storage_available']
    response=pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':'SECRET_UNAVAILABLE'});assert response.status_code==503 and 'SECRET_UNAVAILABLE' not in response.text
    env['RPG_ANTHROPIC_API_KEY']='ENV_SECRET'
    listed=checked(ctx[0].get('/api/model-connections'))['connections'][-1];assert listed['credential']['source']=='environment' and 'ENV_SECRET' not in json.dumps(listed)
    assert ctx[1].state.models.credentials.get(listed)=='ENV_SECRET'


def test_credential_cas_allows_only_one_concurrent_replacement(configured):
    ctx,vault=configured;c=connection(ctx,'openai','cloud');models=ctx[1].state.models
    def save(n):
        try:models.change_key(c['id'],1,'key-'+str(n));return True
        except LibraryError as exc:assert exc.status==409;return False
    with ThreadPoolExecutor(max_workers=4) as pool:out=list(pool.map(save,range(4)))
    assert sum(out)==1 and len(vault.values)==1


def test_validation_never_echoes_a_key_pasted_into_options(ctx):
    path=f"/api/campaigns/{ctx[2][0]['campaign_id']}/model-selection"
    r=ctx[0].put(path,json={'expected_version':0,'options':{'api_key':'SECRET_OPTIONS'}})
    assert r.status_code==422 and 'SECRET_OPTIONS' not in r.text


def test_frozen_endpoint_model_options_and_attempt_result_survive_edits_and_retry(configured):
    ctx,_=configured;app=ctx[1];c=connection(ctx,endpoint='http://localhost:1240');selection(ctx,'/api/model-selections/application',c['id'],'frozen-model',temperature=.3,max_output_tokens=256);sent=[]
    def respond(request):
        if request.method=='GET':return httpx.Response(200,json={'models':[{'type':'llm','loaded_instances':[{'id':'frozen-model'}]}]})
        sent.append((str(request.url),json.loads(request.content)))
        if len(sent)==1:return httpx.Response(503)
        return httpx.Response(200,text='data: {"model":"resolved-model","choices":[{"delta":{"content":"Quanto você oferece?"},"finish_reason":"stop"}],"usage":{"prompt_tokens":12,"completion_tokens":4}}\n\ndata: [DONE]\n')
    async def install():
        client=httpx.AsyncClient(transport=httpx.MockTransport(respond));app.state.coordinator.language=LanguageModelRouter(app.state.settings,client,models=app.state.models);return client
    http=ctx[0].portal.call(install)
    try:
        active=activate(ctx);turn=submit(ctx,active);drain(ctx)
        changed=checked(ctx[0].put(f"/api/model-connections/{c['id']}",json={'expected_version':c['version'],'name':'Edited','endpoint':'http://localhost:1241','enabled':True}))
        selection(ctx,'/api/model-selections/application',c['id'],'changed-model',temperature=1.5,max_output_tokens=512)
        response=ctx[0].post(f"/api/activations/{active['id']}/turns/{turn['id']}/retry",json={'client_id':active['client_id'],'command_id':uid(),'expected_attempt':1});assert response.status_code==202,response.text;drain(ctx)
        assert all(url=='http://localhost:1240/v1/chat/completions' and p['model']=='frozen-model' and p['temperature']==.3 and p['max_tokens']==256 for url,p in sent)
        records=checked(ctx[0].get(f"/api/turns/{turn['id']}/model-executions"));assert [r['state'] for r in records]==['failed','completed']
        assert records[-1]['result']['usage']['input_tokens']==12 and records[-1]['result']['model']=='resolved-model'
        assert records[-1]['selection']['endpoint']=='http://localhost:1240'
        with app.state.db.connect() as db:
            with pytest.raises(sqlite3.IntegrityError,match='immutable'):db.execute("UPDATE model_connection_revisions SET endpoint='http://localhost:9999'")
            with pytest.raises(sqlite3.IntegrityError,match='immutable'):db.execute("UPDATE model_execution_results SET metadata_json='{}'")
    finally:ctx[0].portal.call(http.aclose)


def test_selected_cloud_stub_is_independent_of_offline_lmstudio_and_catalogue_cache(configured):
    ctx,_=configured;app=ctx[1];c=connection(ctx,'openai','cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':'synthetic'}));selection(ctx,'/api/model-selections/application',c['id'],'test-cloud')
    class Adapter:
        def __init__(self):self.discoveries=0
        async def check(self,s):assert s.endpoint=='https://api.openai.com';return EngineStatus(name='language_model',state='ready',detail='fixture')
        async def discover_models(self,s):self.discoveries+=1;return ModelCatalogue('openai',(ModelInfo('test-cloud',True),))
    adapter=Adapter();engine=LanguageModelRouter(app.state.settings,None,adapters={'openai':adapter},models=app.state.models);probe=SelectedModelProbe(app.state.models,engine);app.state.model_catalogue=CatalogueCache(app.state.models,engine)
    assert ctx[0].portal.call(probe.check).state=='ready'
    path=f"/api/model-connections/{c['id']}/catalogue";a=checked(ctx[0].get(path));b=checked(ctx[0].get(path));assert a['state']=='ready' and b['cached'] and adapter.discoveries==1
    checked(ctx[0].get(path+'?refresh=true'));assert adapter.discoveries==2


def test_export_import_disables_new_connection_and_preserves_campaign_default(configured):
    ctx,vault=configured;app=ctx[1];c=connection(ctx,'openai','cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':'PRIVATE_EXPORT_KEY'}));selection(ctx,'/api/model-selections/application',c['id'],'cloud-default')
    packages=Portability(app.state.library,app.state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id'],ctx[2][0]['id']);_,files=unpack(raw);assert b'PRIVATE_EXPORT_KEY' not in files['records.json']
    imported=packages.apply_import(raw,digest(raw));choice=app.state.models.selection('campaign',imported['campaign_id']);assert choice['effective']['model']=='cloud-default' and choice['connection_id']!=c['id']
    with app.state.db.connect() as db:row=app.state.models.connection_row(db,choice['connection_id'])
    assert not row['enabled'] and not app.state.models.credentials.status(row)['present']
    with pytest.raises(LibraryError,match='disabled'):app.state.models.check_frozen(choice['effective'])
    assert app.state.models.selection('application')['connection_id']==c['id']
    app.state.models.update(row['id'],ConnectionUpdate(expected_version=row['version'],name=row['name'],endpoint=row['endpoint'],enabled=True))
    with pytest.raises(LibraryError,match='API key'):app.state.models.check_frozen(choice['effective'])


def test_full_restore_preserves_model_default_but_does_not_restore_machine_keys(configured,tmp_path):
    ctx,vault=configured;app=ctx[1];c=connection(ctx,'openai','cloud');checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':1,'key':'BACKUP_SECRET'}));selection(ctx,'/api/model-selections/application',c['id'],'restore-cloud')
    raw=Portability(app.state.library,app.state.settings.data_dir).backup();dest=tmp_path/'restored';Portability.restore(raw,dest)
    models=ModelSettings(SQLiteLibrary(Database(dest/'platform.sqlite3')),Settings(data_dir=dest),Credentials(dest,vault,{}));models.bootstrap();choice=models.selection('application');assert choice['model']=='restore-cloud'
    with pytest.raises(LibraryError,match='API key'):models.check_frozen(choice['effective'])


def test_campaign_deletion_removes_model_evidence_and_scoped_selections_but_keeps_connections(configured):
    ctx,_=configured;campaign=ctx[2][0]['campaign_id'];c=connection(ctx);selection(ctx,f'/api/campaigns/{campaign}/model-selection',c['id']);selection(ctx,f"/api/characters/{ctx[2][0]['id']}/model-selection",c['id'])
    active=activate(ctx);submit(ctx,active);drain(ctx);suspend(ctx,active)
    preview=checked(ctx[0].get(f'/api/campaigns/{campaign}/deletion-preview'))
    checked(ctx[0].request('DELETE',f'/api/campaigns/{campaign}',json={'expected_version':preview['expected_version'],'expected_etag':preview['expected_etag'],'confirm_name':preview['name']}))
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM model_connections').fetchone()[0]==2
        assert db.execute("SELECT count(*) FROM model_selections WHERE scope!='application'").fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM model_executions').fetchone()[0]==0 and not db.execute('PRAGMA foreign_key_check').fetchall()


def test_malformed_provider_package_cannot_replace_app_defaults_or_use_remote_gateway(configured):
    ctx,_=configured;packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);raw=packages.export(ctx[2][0]['campaign_id']);manifest,files=unpack(raw)
    for kind in ('endpoint','application'):
        records=json.loads(files['records.json'])
        if kind=='endpoint':records['model_connection_revisions'][0]['endpoint']='https://evil.example'
        else:records['model_selections'][0].update(scope='application',campaign_id=None)
        changed={**files,'records.json':json.dumps(records).encode()}
        with pytest.raises(LibraryError):packages.validate_import(pack({'kind':'campaign','name':'Invalid model configuration'},changed))


def test_forged_incomplete_model_snapshot_in_package_is_rejected(ctx):
    active=activate(ctx);packages=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);_,files=unpack(packages.export(ctx[2][0]['campaign_id']));records=json.loads(files['records.json'])
    config=json.loads(records['activations'][0]['config_json']);config['model_selection']={'provider':'openai','endpoint':'https://evil.example'};records['activations'][0]['config_json']=json.dumps(config);files['records.json']=json.dumps(records).encode()
    with pytest.raises(LibraryError):packages.validate_import(pack({'kind':'campaign','name':'Incomplete selection'},files))


def test_unfinished_model_execution_gets_a_single_recovery_result(ctx):
    active=activate(ctx);turn=submit(ctx,active);drain(ctx);models=ctx[1].state.models
    with ctx[1].state.db.connect() as db:row=dict(db.execute('SELECT * FROM model_executions').fetchone())
    with ctx[1].state.library.transaction() as db:
        db.execute('DELETE FROM model_execution_results');db.execute('DELETE FROM model_executions')
    eid=models.begin_execution(ctx[1].state.conversations.turn(turn['id'],internal=True),{'model':active['config']['model']});models.recover_executions();models.recover_executions()
    with ctx[1].state.db.connect() as db:result=db.execute('SELECT * FROM model_execution_results').fetchall();assert len(result)==1 and json.loads(result[0]['metadata_json'])['error_code']=='process_stopped'


def test_phone_bridge_denies_secrets_and_always_marks_forwarded_requests():
    from tools.lan_phone import apps
    secure,_=apps('192.168.50.77','192.168.50.0/24','synthetic-session');seen=[]
    def upstream(request):seen.append(request);return httpx.Response(200,headers={'content-type':'application/json'},stream=httpx.ByteStream(b'{"ok":true}'))
    with TestClient(secure,base_url='https://192.168.50.77:3443',client=('192.168.50.10',5050)) as client:
        mock=httpx.AsyncClient(base_url='http://127.0.0.1:3002',transport=httpx.MockTransport(upstream));secure.state.upstream=mock
        for path in ('/api/model-credentials/'+uid(),'/api/model-credentials%2F'+uid()):assert client.put(path,cookies={'rpg_lan':'synthetic-session'},json={'key':'never-forward'}).status_code==403
        assert not seen
        assert client.get('/api/model-selections/application',cookies={'rpg_lan':'synthetic-session'},headers={'x-rpg-remote-client':'0'}).status_code==200
        assert seen[0].headers['x-rpg-remote-client']=='1'
        client.portal.call(mock.aclose)
