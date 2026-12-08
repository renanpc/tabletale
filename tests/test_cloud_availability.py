import json
import pytest
import httpx
from test_model_settings import configured,connection,pc
from test_conversations import ctx,uid
from test_cloud_models import install,Server,SECRET,MODELS
from test_table import checked


def setup(ctx,provider='ollama'):
    c=connection(ctx,provider,'cloud');return checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':c['version'],'key':SECRET}))


def access(ctx,c,model='fixture-hosted'):
    return checked(ctx[0].get(f"/api/model-connections/{c['id']}/availability",params={'expected_version':c['version'],'model':model}))


def save(ctx,c,model='fixture-hosted',path='/api/model-selections/application'):
    version=checked(ctx[0].get(path))['version']
    return ctx[0].put(path,json={'expected_version':version,'connection_id':c['id'] if c else None,'model':model if c else None,'options':{}})


@pytest.mark.parametrize('balance,available',[
 ({'included':{'balance_usd':1.5},'purchased':{'balance_usd':0}},True),
 ({'included':{'balance_usd':0},'purchased':{'balance_usd':2}},True),
 ({'included':{'balance_usd':0},'purchased':{'balance_usd':0}},False),
 ({'included':{'session':{'remaining_percent':20},'weekly':{'remaining_percent':0}},'purchased':{'balance_usd':0}},False),
 ({'included':{'session':{'remaining_percent':20},'weekly':{'remaining_percent':30}},'purchased':{'balance_usd':0}},True),
 ({'totals':{'request_count':0}},False),
 ({'included':{'balance_usd':True},'purchased':{'balance_usd':0}},False),
 ({'included':{'balance_usd':float('nan')},'purchased':{'balance_usd':0}},False),
])
def test_ollama_balance_gates_save_without_generation(configured,balance,available):
    ctx,_=configured;c=setup(ctx);requests=[]
    def server(req):
        assert req.method=='GET' and req.url.host=='ollama.com'
        if req.url.path=='/api/tags':return httpx.Response(200,json={'models':[{'name':'fixture-hosted'}]})
        requests.append(req);assert req.url.path=='/api/balance' and not req.url.query
        assert req.headers['authorization']=='Bearer '+SECRET
        return httpx.Response(200,content=json.dumps(balance))
    http=install(ctx,server)
    try:
        before=checked(ctx[0].get('/api/model-selections/application'));assert save(ctx,c).status_code==409
        value=access(ctx,c);assert value['can_select']==available and SECRET not in json.dumps(value)
        assert save(ctx,c).status_code==(200 if available else 409)
        assert access(ctx,c)['can_select']==available and len(requests)==1
        if not available:assert checked(ctx[0].get('/api/model-selections/application'))==before
    finally:ctx[0].portal.call(http.aclose)


@pytest.mark.parametrize('provider',['openai','anthropic'])
def test_unknown_credit_requires_explicit_neutral_test_and_exact_model(configured,provider):
    ctx,_=configured;c=setup(ctx,provider);server=Server(provider);http=install(ctx,server);model=MODELS[provider]
    try:
        assert access(ctx,c,model)['state']=='unknown' and not server.requests
        assert save(ctx,c,model).status_code==409
        body={'expected_version':c['version'],'model':model,'language':'pt-BR'};url=f"/api/model-connections/{c['id']}/test-reply"
        assert ctx[0].post(url,json=body).status_code==422 and not server.payloads()
        assert checked(ctx[0].post(url,json={**body,'allow_billable':True}))['state']=='ready'
        assert access(ctx,c,model)['can_select'] and save(ctx,c,model).status_code==200
        assert not access(ctx,c,'another-model')['can_select'] and save(ctx,c,'another-model').status_code==409
        fresh=checked(pc(ctx,f"/api/model-credentials/{c['id']}",{'expected_version':c['version'],'key':SECRET+'2'}))
        assert not access(ctx,fresh,model)['can_select']
    finally:ctx[0].portal.call(http.aclose)


@pytest.mark.parametrize('provider,code,status',[('openai','credit_balance_exhausted',429),('openai','api_key_spend_limit_exceeded',429),('anthropic','invalid_request_error',400),('ollama','insufficient_quota',402)])
def test_billing_failure_blocks_old_verification_and_never_looks_like_rate_limit(configured,provider,code,status):
    ctx,_=configured;c=setup(ctx,provider);server=Server(provider);server.status=status;server.error={'error':{'code':code,'message':'Your credit balance is too low '+SECRET}};http=install(ctx,server);model=MODELS[provider]
    try:
        with ctx[1].state.db.connect() as db:row=ctx[1].state.models.connection_row(db,c['id'])
        choice={'connection_id':c['id'],'connection_revision_id':row['active_revision_id'],'provider':provider,'mode':'cloud','endpoint':c['endpoint'],'model':model};ctx[1].state.models.availability.record_test(choice)
        result=checked(ctx[0].post(f"/api/model-connections/{c['id']}/test-reply",json={'expected_version':c['version'],'model':model,'allow_billable':True}))
        assert result['code']=='quota' and SECRET not in json.dumps(result)
        assert save(ctx,c,model).status_code==409 and len(server.payloads())==1
    finally:ctx[0].portal.call(http.aclose)


def test_inherited_cloud_cannot_bypass_expired_verification(configured):
    ctx,_=configured;c=setup(ctx,'openai');server=Server('openai');http=install(ctx,server)
    try:
        model=MODELS['openai'];checked(ctx[0].post(f"/api/model-connections/{c['id']}/test-reply",json={'expected_version':c['version'],'model':model,'allow_billable':True}));checked(save(ctx,c,model))
        # Expire proof without waiting or making another paid request.
        cache=ctx[1].state.models.availability.cache
        for key,(expiry,value) in list(cache.items()):cache[key]=(0,value)
        path=f"/api/characters/{ctx[2][0]['id']}/model-selection"
        assert save(ctx,None,path=path).status_code==409
        local=connection(ctx);assert save(ctx,local,'local-model',path=path).status_code==200
    finally:ctx[0].portal.call(http.aclose)
