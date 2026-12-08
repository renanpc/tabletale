"""Explicit one-time download of pinned local overlap-recovery weights."""
import hashlib,json
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parents[1]
REVISION='21a5b500c6f52fddc387c5d9e5fb13ffd6f039c5'
FILES={
 'README.md':'5ed6424bf51523df4c10341b060812926982c5e0b5139ed3088e7cd2a83dc58a',
 'hyperparams.yaml':'eeef8d1450e1e06417eda07aa87ded71c6d9f3394852a92805e6aaf5229a50c6',
 'encoder.ckpt':'31d23d395a408b887b8f6ac01e477f00bcba27f95785426359fb52d52f1dc6ed',
 'decoder.ckpt':'2d959cb46de5b15f008bf5476cf7c19bc680b310c7e10883e3eddfdbde533cb8',
 'masknet.ckpt':'e5fb8c690668e5d1bbbc9a8256974577093a09cd08e845e9f30024fdd33472ce',
}
def main():
 folder=ROOT/'models/sepformer-whamr16k';folder.mkdir(parents=True,exist_ok=True)
 with httpx.Client(timeout=120,follow_redirects=True) as client:
  for name,expected in FILES.items():
   target=folder/name
   if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest()==expected:continue
   temporary=target.with_suffix('.download');digest=hashlib.sha256()
   try:
    with client.stream('GET',f'https://huggingface.co/speechbrain/sepformer-whamr16k/resolve/{REVISION}/{name}') as response:
     response.raise_for_status()
     with temporary.open('wb') as stream:
      for block in response.iter_bytes(1024*1024):digest.update(block);stream.write(block)
    if digest.hexdigest()!=expected:raise RuntimeError('Separation model checksum mismatch: '+name)
    temporary.replace(target)
   finally:temporary.unlink(missing_ok=True)
 (folder/'verified.json').write_text(json.dumps({'repo':'speechbrain/sepformer-whamr16k','revision':REVISION,'hashes':FILES},indent=2),encoding='utf-8')
 print('Local two-voice recovery model verified. Inference stays offline.')
if __name__=='__main__':main()
