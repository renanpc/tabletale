"""Verify native secure storage with a temporary synthetic credential only."""
import json,secrets
from pathlib import Path
from uuid import uuid4
from rpg_platform.model_providers.credentials import Credentials,CredentialUnavailable

def run(root):
    credentials=Credentials(root/'work'/('credential-probe-'+uuid4().hex),environ={})
    connection={'id':str(uuid4()),'provider':'openai','mode':'cloud'}
    value='SYNTHETIC_'+secrets.token_urlsafe(32);target=credentials.target(connection);written=False
    result={'backend':'Windows Credential Manager','scope':'Temporary synthetic key only; no provider credentials used.','plaintext_fallback':False}
    try:
        credentials.backend.set(target,value);written=True
        assert credentials.backend.get(target)==value
        credentials.backend.delete(target);written=False
        assert credentials.backend.get(target) is None
        result.update(passed=True,roundtrip=True,deleted=True)
    except CredentialUnavailable as exc:result.update(passed=False,available=False,detail=str(exc))
    finally:
        if written:credentials.backend.delete(target)
    destination=root/'work/mp02-native-vault-report.json';destination.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('NATIVE_CREDENTIAL_PROBE', 'PASSED' if result.get('passed') else 'UNAVAILABLE', '; temporary key removed; no secret printed.')
    return result

if __name__=='__main__':run(Path(__file__).resolve().parents[1])
