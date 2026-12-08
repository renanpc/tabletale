import asyncio,hashlib,json
from dataclasses import replace
import pytest
from rpg_platform.library import LibraryError
from rpg_platform.speaker_catalog import MODELS,model_identity
from rpg_platform.speaker_switch import switch,settings_content
from rpg_platform.speaker_matching import enrollment_operating_point
from test_conversations import ctx
from test_speakers import speakers,enroll


class Target:
    state='ready';detail='test';metadata={}
    def __init__(self,settings,fail=None):self.key=settings.speaker_model;self.identity=model_identity(self.key);self.stopped=False;self.fail=fail;self.calls=0
    async def prepare(self):
        if self.fail=='prepare':raise RuntimeError('test')
    async def stop(self):self.stopped=True
    async def embed(self,path,**options):
        self.calls+=1;v=[1.]+[0.]*(MODELS[self.key]['dimension']-1)
        return {'eligible':self.fail!='quality','embedding':v,'quality':{'voiced_seconds':3 if self.fail=='insufficient_total' else 8},'metadata':{'model_id':self.identity}}


def local_settings(service,tmp_path):
    path=tmp_path/'switch-settings.toml';path.write_text('[speech]\nqwen_backend = "fast"\nqwen_streaming = false\n[speaker]\nmodel = "resnet34"\nthreads = 2\n',encoding='utf-8')
    service.settings=replace(service.settings,settings_path=path);return path


def test_round_trip_reencodes_confirmed_audio_and_reuses_original_revision(speakers,tmp_path):
    _,service,person,_=speakers;ids,profile=enroll(speakers,person);path=local_settings(service,tmp_path);original=path.read_bytes();files={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (service.settings.data_dir/'assets/speaker-enrollment').iterdir()};created=[]
    def factory(settings):target=Target(settings);created.append(target);return target
    first=asyncio.run(switch(service,'ecapa',service.identity,engine_factory=factory))
    assert first['converted_profiles']==1 and service.dimension==192 and created[0].calls==3
    with service.library.db.connect() as db:
        assert db.execute('SELECT count(*) FROM speaker_enrollments').fetchone()[0]==6
        assert db.execute('SELECT count(*) FROM speaker_profile_revisions').fetchone()[0]==2
        for rid in ids:assert db.execute('SELECT state FROM speaker_enrollments WHERE id=?',(rid,)).fetchone()[0]=='confirmed'
    asyncio.run(switch(service,'resnet34',service.identity,engine_factory=factory))
    with service.library.db.connect() as db:
        current=db.execute('SELECT active_revision_id,version FROM speaker_profiles WHERE id=?',(profile['id'],)).fetchone();assert current['active_revision_id']==profile['active_revision_id'] and current['version']==3
        assert db.execute('SELECT count(*) FROM speaker_profile_revisions').fetchone()[0]==2
    assert created[1].calls==0 and created[0].stopped
    assert {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (service.settings.data_dir/'assets/speaker-enrollment').iterdir()}==files
    assert path.read_bytes()==original


@pytest.mark.parametrize('fail',['prepare','quality','insufficient_total','missing_audio','stale','busy'])
def test_failed_model_change_keeps_current_profiles_and_settings(speakers,tmp_path,fail):
    _,service,person,_=speakers;ids,profile=enroll(speakers,person);path=local_settings(service,tmp_path);raw=path.read_bytes();old=service.engine;identity=service.identity;created=[]
    if fail=='missing_audio':
        with service.library.db.connect() as db:source=db.execute('SELECT normalized_path FROM speaker_enrollments WHERE id=?',(ids[0],)).fetchone()[0]
        service._path(source).unlink()
    if fail=='busy':service.pending=1
    def factory(settings):target=Target(settings,fail);created.append(target);return target
    with pytest.raises(LibraryError):asyncio.run(switch(service,'ecapa','stale' if fail=='stale' else identity,engine_factory=factory))
    assert service.identity==identity and service.engine is old and path.read_bytes()==raw and not service.switching
    with service.library.db.connect() as db:
        assert db.execute('SELECT active_revision_id FROM speaker_profiles WHERE id=?',(profile['id'],)).fetchone()[0]==profile['active_revision_id']
        assert db.execute('SELECT count(*) FROM speaker_enrollments').fetchone()[0]==3
    assert not created or created[0].stopped
    service.pending=0


def test_settings_edit_preserves_unrelated_speech_parameters():
    original=b'[speech]\nqwen_backend = "fast"\n[speaker]\nthreads = 2\n[retention]\ngenerated_audio_days = 30\n'
    result=settings_content(original,'ecapa');assert b'qwen_backend = "fast"' in result and b'generated_audio_days = 30' in result and b'model = "ecapa"' in result


def test_enrollment_separation_has_no_test_label_input_and_fails_ambiguous_profiles():
    profiles=[{'id':str(i),'player_id':str(i),'revision_id':'fixture','samples':[{'tag':'natural','embedding':[1.,0.] if i==0 else [0.,1.]} for _ in range(3)]} for i in range(2)]
    point=enrollment_operating_point(profiles);assert point['strategy']=='enrollment-only-loo-v1' and not point['room_calibrated']
    profiles[1]['samples']=profiles[0]['samples'];assert enrollment_operating_point(profiles) is None
