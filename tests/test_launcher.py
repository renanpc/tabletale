from dataclasses import replace
import json
import os
from unittest.mock import patch
import httpx
import pytest
from rpg_platform.config import Settings
from rpg_platform import launcher

def test_windows_process_identity_is_stable_for_current_process():
    assert launcher.process_identity(os.getpid())==launcher.process_identity(os.getpid())
    assert launcher.process_identity(os.getpid()) is not None
    assert launcher.process_identity(4294967000) is None

def test_unrelated_http_service_is_never_started_over_or_stopped(tmp_path):
    settings=Settings(data_dir=tmp_path,port=3099)
    with patch.object(launcher,'ROOT',tmp_path),patch.object(launcher,'health',return_value={'application':'other','state':'ready'}),patch.object(launcher.subprocess,'Popen') as popen:
        with pytest.raises(RuntimeError,match='existing service'):launcher.start(settings,False)
        popen.assert_not_called()
        with pytest.raises(RuntimeError,match='No managed'):launcher.stop(settings)

def test_stop_finds_owned_old_port_after_settings_port_changes(tmp_path):
    settings=Settings(data_dir=tmp_path/'data',port=3100);work=tmp_path/'work';work.mkdir();record=work/'launcher-3099.json'
    value={'pid':123,'process_identity':'created','instance_id':'instance','url':'http://127.0.0.1:3099','token':'local-secret','data_dir':str(settings.data_dir)};record.write_text(json.dumps(value));stopped=False;requests=[]
    status={'instance_id':'instance','process_id':123,'state':'ready'}
    def transport(request):
        nonlocal stopped;requests.append(request);stopped=True;return httpx.Response(200,json={'stopping':True})
    http=httpx.Client(transport=httpx.MockTransport(transport))
    with patch.object(launcher,'ROOT',tmp_path),patch.object(launcher,'health',return_value=status),patch.object(launcher,'process_identity',side_effect=lambda pid:None if stopped else 'created'),patch.object(launcher.httpx,'Client',return_value=http):
        assert launcher.stop(settings)
    assert not record.exists() and requests[0].headers['X-RPG-Shutdown-Token']=='local-secret'

def test_port_change_does_not_start_a_second_server_for_the_same_library(tmp_path):
    settings=Settings(data_dir=tmp_path,port=3100)
    with patch.object(launcher,'health',return_value=None),patch.object(launcher,'owned_records',return_value=[(tmp_path/'record',{'url':'http://127.0.0.1:3099','data_dir':str(tmp_path)}, {})]),patch.object(launcher.subprocess,'Popen') as popen:
        with pytest.raises(RuntimeError,match='already running'):launcher.start(settings,False)
        popen.assert_not_called()
