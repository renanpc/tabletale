import io,json,zipfile
from uuid import uuid4
from test_conversations import ctx
from test_table import checked
from rpg_platform.portability import Portability,unpack,pack

def workspace(ctx):
    client=ctx[0];campaign=ctx[2][0]['campaign_id'];return campaign,checked(client.post(f'/api/campaigns/{campaign}/player-workspace'))

def add(ctx,campaign,name='Ana',character='Mira',command=None):
    body={'command_id':command or str(uuid4()),'name':name,'character_name':character};return checked(ctx[0].post(f'/api/campaigns/{campaign}/player-workspace/players',json=body)),body

def edit_body(p,**values):return {'name':p['name'],'character_name':p['character_name'],'expected_version':p['version'],'expected_character_version':p['character_version'],'expected_casting_version':p['casting_version'],**values}

def test_campaign_players_initialize_once_create_atomically_and_replay_lost_ack(ctx):
    campaign,initial=workspace(ctx);assert initial['players']==[] and not initial['voice_check_ready']
    assert checked(ctx[0].post(f'/api/campaigns/{campaign}/player-workspace'))['context_id']==initial['context_id']
    data,body=add(ctx,campaign);p=data['players'][0];assert p['name']=='Ana' and p['character_name']=='Mira' and p['casting_id'] and not p['voice_saved']
    replay=checked(ctx[0].post(f'/api/campaigns/{campaign}/player-workspace/players',json=body));assert replay==data
    assert ctx[0].post(f'/api/campaigns/{campaign}/player-workspace/players',json={**body,'name':'Other'}).status_code==409
    with ctx[1].state.db.connect() as db:
        assert db.execute('SELECT count(*) FROM table_sessions WHERE campaign_id=?',(campaign,)).fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM player_characters WHERE campaign_id=?',(campaign,)).fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM npc_contacts').fetchone()[0]==0

def test_campaign_player_edits_keep_character_identity_and_do_not_change_voice_scope_for_labels(ctx):
    campaign,_=workspace(ctx);data,_=add(ctx,campaign);p=data['players'][0]
    changed=checked(ctx[0].put(f"/api/campaigns/{campaign}/player-workspace/players/{p['id']}",json=edit_body(p,name='Ana updated',character_name='Mira renamed')))['players'][0]
    assert changed['character_id']==p['character_id'] and changed['casting_version']==p['casting_version'] and changed['portrayal_id']==p['portrayal_id'] and changed['character_version']==p['character_version']+1
    assert ctx[0].put(f"/api/campaigns/{campaign}/player-workspace/players/{p['id']}",json=edit_body(p,character_name='Must roll back')).status_code==409
    current=checked(ctx[0].get(f'/api/campaigns/{campaign}/player-workspace'))['players'][0];assert current==changed
    cleared=checked(ctx[0].put(f"/api/campaigns/{campaign}/player-workspace/players/{p['id']}",json=edit_body(changed,character_name='')))['players'][0]
    assert cleared['character_id'] is None and cleared['casting_version']==changed['casting_version']+1 and cleared['portrayal_id']!=p['portrayal_id']

def test_existing_groups_are_adopted_without_rewriting_original_scopes_and_import_stays_campaign_owned(ctx):
    client,app=ctx[:2];campaign=ctx[2][0]['campaign_id'];old=checked(client.post(f'/api/campaigns/{campaign}/table-sessions',json={'title':'Existing group'}));person=checked(client.post(f'/api/campaigns/{campaign}/players',json={'label':'Existing player'}));cast=checked(client.post(f"/api/table-sessions/{old['id']}/castings",json={'player_id':person['id']}))
    data=checked(client.post(f'/api/campaigns/{campaign}/player-workspace'));assert data['context_id']==old['id'] and data['players'][0]['casting_id']==cast['id'] and data['players'][0]['portrayal_id']==cast['portrayal_id']
    service=Portability(app.state.library,app.state.settings.data_dir);raw=service.export(campaign);manifest,files,rows=service.validate_import(raw);assert rows['table_sessions'][0]['campaign_workspace']==1
    result=service.apply_import(raw,__import__('hashlib').sha256(raw).hexdigest());newcampaign=result.get('campaign_id') or result.get('id');assert newcampaign,result
    restored=checked(client.post(f'/api/campaigns/{newcampaign}/player-workspace'));assert restored['context_id']!=old['id'] and restored['players'][0]['name']=='Existing player'

def test_legacy_schema22_packages_gain_workspace_defaults_without_accepting_forged_flags(ctx):
    campaign,_=workspace(ctx);service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir);manifest,files=unpack(service.export(campaign));rows=json.loads(files['records.json'])
    from legacy_model_packages import without_model_configuration
    without_model_configuration(rows)
    rows.pop('recording_voice_tracks')
    for row in rows['table_sessions']:row.pop('campaign_workspace')
    for row in rows['campaigns']:row.pop('language')
    files['records.json']=json.dumps(rows).encode();modern=pack(manifest,files);out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(modern)) as source,zipfile.ZipFile(out,'w') as dest:
        for name in source.namelist():
            raw=source.read(name)
            if name=='manifest.json':value=json.loads(raw);value['schema_version']=22;raw=json.dumps(value).encode()
            dest.writestr(name,raw)
    _,_,converted=service.validate_import(out.getvalue());assert converted['table_sessions'][0]['campaign_workspace']==0

def test_archived_campaign_remains_read_only_and_foreign_player_edits_roll_back(ctx):
    campaign,_=workspace(ctx);data,_=add(ctx,campaign);p=data['players'][0];other=checked(ctx[0].post('/api/campaigns',json={'name':'Other'}));checked(ctx[0].post(f"/api/campaigns/{other['id']}/player-workspace"))
    assert ctx[0].put(f"/api/campaigns/{other['id']}/player-workspace/players/{p['id']}",json=edit_body(p,name='Foreign')).status_code==404
    original=checked(ctx[0].get('/api/campaigns'))[0];original=next(c for c in checked(ctx[0].get('/api/campaigns')) if c['id']==campaign)
    checked(ctx[0].put(f'/api/campaigns/{campaign}',json={'name':original['name'],'description':original['description'],'archived':True,'expected_version':original['version']}))
    assert ctx[0].post(f'/api/campaigns/{campaign}/player-workspace').status_code==409
    assert checked(ctx[0].get(f'/api/campaigns/{campaign}/player-workspace'))['players'][0]['name']=='Ana'
