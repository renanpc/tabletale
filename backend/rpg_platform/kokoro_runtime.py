"""Offline Brazilian Portuguese preset voices in an isolated CPU worker.

Shares the speech job protocol, immutable snapshots and cancellation lifecycle;
does not download anything, use CUDA, or send text/audio outside this PC.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from uuid import UUID

if __package__:
    from .speech_runtime import emit
    from .voice_catalog import builtin_voice,speech_engine
else:
    from speech_runtime import emit
    from voice_catalog import builtin_voice,speech_engine

MODEL_FILES = {
    'kokoro-v1.0.onnx': 'beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a',
    'voices-v1.0.bin': 'bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d',
}
VOICES = {'pm_santa', 'pm_alex', 'pf_dora'}


def validate_snapshot(snapshot, root):
    language=snapshot.get('language')
    if language not in {'en','pt-BR'} or speech_engine(snapshot['settings'],language)!='kokoro':
        raise ValueError('This worker only supports a selected local preset voice in the campaign language.')
    voice=builtin_voice(snapshot['settings'],language)
    if snapshot.get('asset_id') is None and not snapshot.get('reference_path') and not snapshot.get('reference_sha256'):
        return voice
    # Retain integrity guarantees for the saved preset, although this engine
    # speaks with its named preset and never clones the reference.
    reference = Path(snapshot['reference_path']).resolve()
    if not reference.is_relative_to(root / 'assets/voice-references') or not reference.is_file():
        raise ValueError('The saved voice reference is unavailable.')
    if hashlib.sha256(reference.read_bytes()).hexdigest() != snapshot['reference_sha256']:
        raise ValueError('Reference integrity check failed. Re-upload it.')
    return voice


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    models = Path(__file__).resolve().parents[2] / 'models/kokoro'
    sys.stdout = sys.stderr
    model = None
    for line in sys.stdin:
        try:
            command = json.loads(line)
            if command.get('op') not in {'prepare', 'synthesize'}: raise ValueError('Unknown speech command.')
            snapshot = command['snapshot']
            voice = validate_snapshot(snapshot, root)
            if model is None:
                emit(phase='loading', detail='Preparing local preset voices…')
                if importlib.metadata.version('kokoro-onnx') != '0.6.1':
                    raise RuntimeError('Run setup-fast-portuguese.ps1 for the tested speech runtime.')
                for name, sha in MODEL_FILES.items():
                    path = models / name
                    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                        raise RuntimeError('Local Kokoro weights are missing or changed. Run setup-fast-portuguese.ps1.')
                import onnxruntime as rt
                from kokoro_onnx import Kokoro
                options = rt.SessionOptions()
                options.intra_op_num_threads = 8
                options.inter_op_num_threads = 1
                session = rt.InferenceSession(str(models / 'kokoro-v1.0.onnx'), sess_options=options, providers=['CPUExecutionProvider'])
                model = Kokoro.from_session(session, str(models / 'voices-v1.0.bin'))
            metadata = {'engine': 'kokoro', 'engine_version': '0.6.1', 'model_version': '82M-v1.0-fp32',
                        'language': snapshot['language'], 'voice': voice, 'device': 'cpu', 'pid': os.getpid(), 'reference_used': False,
                        'reference_sha256': snapshot['reference_sha256'], 'voice_revision_id': snapshot['voice_revision_id']}
            if command['op'] == 'prepare':
                # Initialize phonemization during preparation; no speech or greeting.
                model.tokenizer.phonemize('Olá.' if snapshot['language']=='pt-BR' else 'Hello.', 'pt-br' if snapshot['language']=='pt-BR' else 'en-us')
                emit(done=True, detail=f'Local voice {voice} is prepared.', metadata=metadata)
                continue
            job_id = str(UUID(snapshot['job_id']))
            text = snapshot['spoken_text']
            if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                raise ValueError('Enter a nonempty, bounded speech request.')
            emit(phase='synthesizing', detail='Generating local speech…')
            samples, rate = model.create(text, voice=voice, lang='pt-br' if snapshot['language']=='pt-BR' else 'en-us', speed=1.0)
            import numpy as np
            import soundfile as sf
            samples = np.asarray(samples).squeeze()
            if samples.ndim != 1 or not len(samples) or not np.isfinite(samples).all():
                raise RuntimeError('Speech generation returned invalid audio.')
            rms = float(np.sqrt(np.mean(samples**2)))
            duration = len(samples) / rate
            if rms < 0.00001 or duration > 90: raise RuntimeError('Speech generation returned silent or excessively long audio.')
            path = root / 'assets/generated-audio' / (job_id + '.wav')
            path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(path, np.clip(samples, -1, 1), rate, subtype='PCM_16', format='WAV')
            emit(done=True, artifact=path.relative_to(root).as_posix(), detail=f'Local voice {voice} generated speech.',
                 metadata={**metadata, 'duration_seconds': duration, 'sample_rate': rate, 'rms': rms})
        except Exception as exc:
            emit(error=f'{type(exc).__name__}: {exc}')


if __name__ == '__main__': main()
