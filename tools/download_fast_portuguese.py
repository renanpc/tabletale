"""Download pinned public Kokoro weights once; inference never downloads."""
import hashlib
from pathlib import Path
import httpx
from rpg_platform.config import ROOT
from rpg_platform.kokoro_runtime import MODEL_FILES


def main():
    folder = ROOT / 'models/kokoro'
    folder.mkdir(parents=True, exist_ok=True)
    for name, sha in MODEL_FILES.items():
        path = folder / name
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
            print('Already verified:', name, flush=True)
            continue
        temporary = folder / (name + '.download')
        try:
            url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/' + name
            print('Downloading:', name, flush=True)
            with httpx.stream('GET', url, follow_redirects=True, timeout=120) as response:
                response.raise_for_status()
                with temporary.open('wb') as output:
                    for block in response.iter_bytes(): output.write(block)
            if hashlib.sha256(temporary.read_bytes()).hexdigest() != sha:
                raise RuntimeError('Downloaded model hash differs from the tested model: ' + name)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    print('Fast Portuguese models verified. Speech runs locally with no network.', flush=True)


if __name__ == '__main__': main()
