"""Explicit public checkpoint installation; runtime inference never downloads."""
import hashlib
from pathlib import Path
import httpx
from rpg_platform.config import ROOT
from rpg_platform.speaker_catalog import MODELS


def main():
    model=MODELS['ecapa'];target=ROOT/'models/speaker'/model['filename']
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest()==model['sha256']:
        print('Pinned ECAPA checkpoint already verified.');return
    temporary=target.with_suffix('.download');digest=hashlib.sha256()
    try:
        with httpx.Client(timeout=120,follow_redirects=True) as client:
            url=f"https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb/resolve/{model['revision']}/embedding_model.ckpt"
            with client.stream('GET',url) as response:
                response.raise_for_status()
                with temporary.open('wb') as stream:
                    for block in response.iter_bytes(1024*1024):digest.update(block);stream.write(block)
        if digest.hexdigest()!=model['sha256']:raise RuntimeError('ECAPA checksum mismatch; checkpoint was not installed.')
        temporary.replace(target)
    finally:temporary.unlink(missing_ok=True)
    print('Pinned SpeechBrain ECAPA checkpoint verified. Inference stays offline.')


if __name__=='__main__':main()
