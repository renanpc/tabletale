"""Resumable pinned download; no network access is needed during inference."""
import hashlib
import json
import sys
import httpx
from rpg_platform.qwen_files import MODEL_DIR,REPOSITORY,REVISION,FILES

def sha256(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024*1024),b''):digest.update(block)
    return digest.hexdigest()

def main():
    MODEL_DIR.mkdir(parents=True,exist_ok=True)
    manifest=MODEL_DIR/'verified.json'
    if '--mark-ready' not in sys.argv:
        with httpx.Client(timeout=180,follow_redirects=True) as client:
            response=client.get(f'https://huggingface.co/api/models/{REPOSITORY}/tree/{REVISION}?recursive=true');response.raise_for_status()
            tree={f['path']:f for f in response.json() if f['type']=='file'}
            hashes={}
            for name in FILES:
                path=MODEL_DIR/name;path.parent.mkdir(parents=True,exist_ok=True)
                info=tree[name];expected=info.get('lfs',{}).get('oid')
                if path.is_file() and path.stat().st_size==info['size'] and (not expected or sha256(path)==expected):
                    print('Already present:',name,flush=True)
                else:
                    temporary=path.with_suffix(path.suffix+'.download')
                    print('Downloading:',name,flush=True)
                    with client.stream('GET',f'https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}') as download:
                        download.raise_for_status()
                        with temporary.open('wb') as output:
                            for block in download.iter_bytes(chunk_size=1024*1024):output.write(block)
                    if temporary.stat().st_size!=info['size'] or expected and sha256(temporary)!=expected:
                        raise RuntimeError('Model integrity check failed: '+name)
                    temporary.replace(path)
                hashes[name]=sha256(path)
        manifest.write_text(json.dumps({'revision':REVISION,'hashes':hashes}),encoding='utf-8')
    verified=json.loads(manifest.read_text('utf-8'))
    if verified['revision']!=REVISION or any(sha256(MODEL_DIR/name)!=verified['hashes'][name] for name in FILES):
        raise RuntimeError('Qwen model verification failed. Run setup again.')
    if '--mark-ready' in sys.argv:
        fast='--fast' in sys.argv
        (MODEL_DIR/('ready-fast.json' if fast else 'ready.json')).write_text(json.dumps({'revision':REVISION,'runtime':'faster-qwen3-tts-0.5.4' if fast else 'qwen-tts-0.1.1','sizes':{n:(MODEL_DIR/n).stat().st_size for n in FILES}}),encoding='utf-8')
    print('Qwen weights verified.',flush=True)

if __name__=='__main__':main()
