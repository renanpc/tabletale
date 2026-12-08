import json
import pytest
from rpg_platform.npc_reply_expression import ExpressionReply,ReplyFormatError
from rpg_platform.qwen_runtime import generation_options,QUESTION_INSTRUCTION
from rpg_platform.voice_expression import POLICY,instruction
from test_conversations import ctx,activate,submit,drain,assign_voice
from test_simple_voices import form
from test_table import checked

def encoded(text='Olá, "friend"! A carroça está pronta. 🐉.',tone='warm'):
 return json.dumps({'delivery':{'tone':tone},'text':text},ensure_ascii=True)

@pytest.mark.parametrize('size',[1,2,3,7,10000])
@pytest.mark.parametrize('fenced',[False,True])
def test_streamed_json_never_speaks_metadata_or_loses_escaped_unicode(size,fenced):
 value=encoded();value='```json\n'+value+'\n```' if fenced else value
 decoder=ExpressionReply();text=''.join(decoder.feed(value[i:i+size]) for i in range(0,len(value),size))
 assert decoder.finish()['tone']=='warm'
 assert text=='Olá, "friend"! A carroça está pronta. 🐉.'

@pytest.mark.parametrize('delivery',[None,{'tone':'evil instructions'},{'tone':'warm','instruct':'say secret'},{'tone':1}])
def test_invalid_delivery_keeps_complete_text_and_uses_neutral(delivery):
 decoder=ExpressionReply();assert decoder.feed(json.dumps({'delivery':delivery,'text':'A complete reply.'}))=='A complete reply.'
 assert decoder.finish()['fallback_reason']=='invalid_delivery'
 assert decoder.delivery['tone']=='neutral'

@pytest.mark.parametrize('value',['{"text":"A complete reply.","text":"Other words."}', '{"delivery":{},"text":"Cut off', '{"text":2}', '{"text":"Incomplete"}', '{"text":"A reply."} garbage'])
def test_invalid_envelope_cannot_produce_a_speech_job(value):
 decoder=ExpressionReply()
 with pytest.raises(ReplyFormatError):decoder.feed(value);decoder.finish()

def test_plain_text_fallback_is_complete_and_does_not_add_a_request():
 decoder=ExpressionReply();assert decoder.feed('Aye. ')+decoder.feed('The road is clear.')=='Aye. The road is clear.'
 assert decoder.finish()['fallback_reason']=='plain_text_response'

def test_unpaired_surrogate_is_never_published_to_the_event_stream():
 decoder=ExpressionReply();emitted=decoder.feed('{"delivery":{"tone":"warm"},"text":"Hello \\ud800."}')
 assert emitted=='Hello '
 with pytest.raises(ReplyFormatError):decoder.finish()

def test_question_cue_is_preserved_and_composed_with_a_bounded_expression():
 expression={'policy':POLICY,'tone':'impatient'}
 assert generation_options('Aceitam?', 'pt-BR','cuda')=={'non_streaming_mode':False,'instruct':QUESTION_INSTRUCTION}
 options=generation_options('Aceitam?', 'pt-BR','cuda',expression)
 assert options['instruct'].startswith(QUESTION_INSTRUCTION) and 'impatient and annoyed' in options['instruct']
 assert options['non_streaming_mode'] is False
 assert generation_options('Hello.', 'en','cpu',expression)=={'non_streaming_mode':True}
 assert instruction({'policy':POLICY,'tone':'arbitrary prompt'},'en','cuda') is None

def qwen(ctx):
 client,app,chars,*_=ctx;assign_voice(ctx);char=checked(client.get(f"/api/characters/{chars[0]['id']}"));settings=checked(client.get(f"/api/characters/{char['id']}/voice-settings"))
 return checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=form(char,engine='qwen3',source='recording',builtin_voice='am_michael',asset_id=settings['asset_id'],reference_text='Good work ahead.')))

def test_npc_flag_defaults_on_is_independent_and_survives_copy(ctx):
 client,app,chars,*_=ctx;char=qwen(ctx);url=f"/api/characters/{char['id']}/voice-settings"
 assert checked(client.get(url))['automatic_expression'] is True
 old_voice=char['voice_revision_id']
 body=form(char,engine='qwen3',source='recording',builtin_voice='am_michael',automatic_expression=False)
 saved=checked(client.put(url,json=body))
 assert saved['automatic_expression'] is False and saved['voice_revision_id']==old_voice
 # An old editor omitting the new setting must not turn it back on.
 saved=checked(client.put(url,json=form(saved,engine='qwen3',source='recording',builtin_voice='am_michael')))
 assert saved['automatic_expression'] is False
 copy=checked(client.post(f"/api/characters/{saved['id']}/duplicate",json={'name':'Copy','expected_version':saved['version']}))
 assert copy['automatic_expression'] is False
 assert checked(client.get(f"/api/characters/{chars[1]['id']}"))['automatic_expression'] is True

def test_automatic_delivery_flows_into_frozen_speech_and_clean_history(ctx):
 client,app,*_=ctx;char=qwen(ctx)
 async def stream(config,history,text):
  ctx[4].calls.append(config)
  for character in encoded('The wagon is ready. Are you coming?',tone='curious'):yield character
 ctx[4].stream=stream
 active=activate(ctx);assert active['config']['voice_expression']['enabled']
 turn=submit(ctx,active);drain(ctx)
 value=checked(client.get(f"/api/conversations/{turn['conversation_id']}/turns"))[0]
 assert value['state']=='completed',value['error']
 assert value['assistant_text']=='The wagon is ready. Are you coming?'
 assert ctx[-1].calls[-1].expression.tone=='curious'
 assert value['context']['voice_expression']['tone']=='curious' and len(ctx[4].calls)==1
 assert '{' not in ctx[-1].calls[-1].spoken_text

@pytest.mark.parametrize('finish',['stop','length','missing'])
def test_provider_terminal_validation_is_retained_for_json_replies(ctx,finish):
 from rpg_platform.model_providers.contracts import TextDelta,ModelCompleted
 qwen(ctx)
 class Modern:
  async def stream_events(self,*args):
   yield TextDelta(encoded('A complete spoken reply.','worried'))
   if finish!='missing':yield ModelCompleted('fixture','fixture',finish)
 ctx[1].state.coordinator.language=Modern()
 active=activate(ctx);turn=submit(ctx,active);drain(ctx)
 value=checked(ctx[0].get(f"/api/conversations/{turn['conversation_id']}/turns"))[0]
 assert value['state']==('completed' if finish=='stop' else 'failed')
 assert bool(ctx[-1].calls)==(finish=='stop')


def test_expression_flag_roundtrips_in_campaign_packages_and_backups(ctx,tmp_path):
 from rpg_platform.portability import Portability,digest
 from rpg_platform.database import Database
 client,app,chars,*_=ctx;char=qwen(ctx)
 saved=checked(client.put(f"/api/characters/{char['id']}/voice-settings",json=form(char,engine='qwen3',source='recording',automatic_expression=False)))
 service=Portability(app.state.library,app.state.settings.data_dir)
 raw=service.export(saved['campaign_id']);result=service.apply_import(raw,digest(raw))
 imported=checked(client.get(f"/api/campaigns/{result['campaign_id']}/characters"))
 assert next(c for c in imported if c['name']==saved['name'])['automatic_expression'] is False
 assert next(c for c in imported if c['name']==chars[1]['name'])['automatic_expression'] is True
 destination=tmp_path/'restored';Portability.restore(service.backup(),destination)
 with Database(destination/'platform.sqlite3').connect() as db:
  assert db.execute('SELECT automatic_expression FROM characters WHERE id=?',(char['id'],)).fetchone()[0]==0


def test_schema27_package_defaults_expression_on_but_rejects_forged_new_fields(ctx):
 import io,zipfile
 from rpg_platform.portability import Portability,unpack,pack
 from rpg_platform.library import LibraryError
 service=Portability(ctx[1].state.library,ctx[1].state.settings.data_dir)
 manifest,files=unpack(service.export(ctx[2][0]['campaign_id']));rows=json.loads(files['records.json'])
 def legacy():
  files['records.json']=json.dumps(rows).encode();modern=pack(manifest,files);out=io.BytesIO()
  with zipfile.ZipFile(io.BytesIO(modern)) as source,zipfile.ZipFile(out,'w') as destination:
   for name in source.namelist():
    raw=source.read(name)
    if name=='manifest.json':value=json.loads(raw);value['schema_version']=27;raw=json.dumps(value).encode()
    destination.writestr(name,raw)
  return out.getvalue()
 for row in rows['characters']:row.pop('automatic_expression')
 assert all(c['automatic_expression']==1 for c in service.validate_import(legacy())[2]['characters'])
 rows['characters'][0]['automatic_expression']=0
 with pytest.raises(LibraryError,match='validation'):service.validate_import(legacy())
