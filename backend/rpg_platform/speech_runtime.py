"""Standalone Chatterbox process; launched with a separately configured GPU interpreter.

The only IPC commands are prepare and synthesize. No application code, arbitrary
Python, shell command, or unvalidated client path is executed by this worker.
"""
import argparse
from collections import OrderedDict
import copy
from contextlib import nullcontext
from dataclasses import fields, is_dataclass
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from uuid import UUID
if __package__:
    from .speech_acceleration import multilingual_generation
else:
    from speech_acceleration import multilingual_generation

OUTPUT = sys.stdout

def engine_for_language(language):
    if language not in {'en', 'pt-BR'}: raise ValueError('Unsupported conversation language.')
    return 'chatterbox-multilingual' if language == 'pt-BR' else 'chatterbox-turbo'

def emit(**values):
    values.setdefault("pid", os.getpid())
    print("RPG_SPEECH:" + json.dumps(values), file=OUTPUT, flush=True)


def tensor_bytes(value, torch):
    if torch.is_tensor(value): return value.numel() * value.element_size()
    if isinstance(value, dict): return sum(tensor_bytes(v, torch) for v in value.values())
    if isinstance(value, (list, tuple)): return sum(tensor_bytes(v, torch) for v in value)
    if hasattr(value, "__dict__"): return tensor_bytes(vars(value), torch)
    return 0


def clone_conditions(value, device, torch):
    # Conditioning tensors can be non-leaf outputs of the encoder. Detach each
    # tensor explicitly rather than using torch's unsupported generic deepcopy.
    if torch.is_tensor(value): return value.detach().to(device=device).clone()
    if is_dataclass(value): return type(value)(**{field.name: clone_conditions(getattr(value, field.name), device, torch) for field in fields(value)})
    if isinstance(value, dict): return {k: clone_conditions(v, device, torch) for k, v in value.items()}
    if isinstance(value, list): return [clone_conditions(v, device, torch) for v in value]
    if isinstance(value, tuple): return tuple(clone_conditions(v, device, torch) for v in value)
    return copy.deepcopy(value)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    parser.add_argument("--cache-entries", type=int, default=4)
    args = parser.parse_args()
    root = args.root.resolve()
    sys.stdout = sys.stderr  # library diagnostics never corrupt protocol output
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    model = None
    loaded_engine = None
    cache = OrderedDict()
    hits = misses = 0

    def prepare(language):
        nonlocal model, loaded_engine
        selected_engine = engine_for_language(language)
        if model is not None and loaded_engine == selected_engine: return
        if importlib.metadata.version("chatterbox-tts") != "0.1.7":
            raise RuntimeError("Use the tested chatterbox-tts 0.1.7 runtime. Run setup-speech.ps1.")
        import torch
        if model is not None:
            model = None; loaded_engine = None; cache.clear()
            import gc
            gc.collect()
            if args.device == 'cuda': torch.cuda.empty_cache()
        emit(phase="loading", detail=f"Loading local {selected_engine} weights for {language}…")
        if args.device == "cuda":
            if not torch.cuda.is_available(): raise RuntimeError("CUDA is unavailable in the speech interpreter. Configure a CUDA runtime or device=cpu.")
            free, _ = torch.cuda.mem_get_info()
            if free < 3500 * 1024**2: raise RuntimeError("Less than 3500 MiB of free VRAM. Release unused GPU models and retry.")
        if selected_engine == 'chatterbox-multilingual':
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
            model = ChatterboxMultilingualTTS.from_pretrained(device=args.device)
        else:
            from chatterbox.tts_turbo import ChatterboxTurboTTS
            model = ChatterboxTurboTTS.from_pretrained(device=args.device)
        loaded_engine = selected_engine
        # Never retain the library's bundled voice as a fallback.
        model.conds = None

    def stats():
        return {"cache_entries": len(cache), "cache_bytes": sum(v[1] for v in cache.values()), "cache_hits": hits, "cache_misses": misses, "max_cache_entries": args.cache_entries, "max_cache_bytes": 64*1024**2}

    for line in sys.stdin:
        try:
            command = json.loads(line)
            language = command.get('snapshot', {}).get('language', command.get('language', 'en'))
            prepare(language)
            if command["op"] == "prepare":
                emit(done=True, detail=f"{loaded_engine} is prepared for {language}.", metadata={"engine": loaded_engine, "language": language, "engine_version": "0.1.7", "pid": os.getpid(), **stats()})
                continue
            if command["op"] != "synthesize": raise ValueError("Unknown speech command.")
            snapshot = command["snapshot"]
            job_id = str(UUID(snapshot["job_id"]))
            reference = Path(snapshot["reference_path"]).resolve()
            if not reference.is_relative_to(root / "assets" / "voice-references") or not reference.is_file():
                raise ValueError("The normalized reference file is unavailable.")
            sha = hashlib.sha256(reference.read_bytes()).hexdigest()
            if sha != snapshot["reference_sha256"]: raise ValueError("Reference integrity check failed. Re-upload it.")
            settings = snapshot["settings"]
            # The voice conditions depend on normalized audio and preprocessing,
            # not the selected character or preview text.
            exaggeration = settings.get('multilingual_exaggeration', 0.5) if loaded_engine == 'chatterbox-multilingual' else 0.0
            key = (loaded_engine + '-0.1.7', sha, exaggeration, True)
            import torch
            emit(phase="preparing", detail="Preparing this reference voice…")
            if key in cache:
                hits += 1; cache.move_to_end(key)
                model.conds = clone_conditions(cache[key][0], args.device, torch)
            else:
                misses += 1
                if loaded_engine == 'chatterbox-multilingual':
                    model.prepare_conditionals(str(reference), exaggeration=exaggeration)
                else:
                    model.prepare_conditionals(str(reference), exaggeration=0.0, norm_loudness=True)
                cpu_conditions = clone_conditions(model.conds, "cpu", torch)
                size = tensor_bytes(cpu_conditions, torch)
                if size <= 64*1024**2:
                    cache[key] = (cpu_conditions, size)
                    while len(cache) > args.cache_entries or sum(v[1] for v in cache.values()) > 64*1024**2:
                        cache.popitem(last=False)
            emit(phase="synthesizing", detail="Generating local speech…")
            try:
                generation = dict(audio_prompt_path=None, temperature=settings['temperature'],
                                  top_p=settings['top_p'], repetition_penalty=settings['repetition_penalty'])
                if loaded_engine == 'chatterbox-multilingual':
                    generation.update(language_id='pt', exaggeration=exaggeration,
                                      cfg_weight=settings.get('multilingual_cfg_weight',0.5),
                                      repetition_penalty=settings.get('multilingual_repetition_penalty',2.0))
                else:
                    generation['top_k'] = settings['top_k']
                context = multilingual_generation(model) if loaded_engine == 'chatterbox-multilingual' else nullcontext()
                with context:
                    wav = model.generate(snapshot["spoken_text"], **generation)
                import numpy as np
                import soundfile as sf
                samples = wav.detach().float().cpu().numpy().squeeze()
                if samples.ndim != 1 or not len(samples) or not np.isfinite(samples).all():
                    raise RuntimeError("The speech engine returned invalid audio.")
                rms = float(np.sqrt(np.mean(samples**2)))
                duration = len(samples) / model.sr
                if rms < 0.00001 or duration > 90:
                    raise RuntimeError("The speech engine returned silent or excessively long audio. Retry a shorter sentence.")
                destination = root / "assets" / "generated-audio" / (job_id + ".wav")
                destination.parent.mkdir(parents=True, exist_ok=True)
                sf.write(destination, np.clip(samples, -1, 1), model.sr, subtype="PCM_16", format="WAV")
                emit(done=True, artifact=destination.relative_to(root).as_posix(), detail=f"{loaded_engine} generated {language} speech.",
                     metadata={"duration_seconds": duration, "sample_rate": model.sr, "rms": rms, "engine": loaded_engine, "language": language, "engine_version": "0.1.7",
                               "reference_sha256": sha, "voice_revision_id": snapshot["voice_revision_id"], "pid": os.getpid(), **stats()})
            finally:
                model.conds = None
        except Exception as exc:
            if model is not None: model.conds = None
            emit(error=f"{type(exc).__name__}: {exc}. Check the local speech runtime, cached model weights, and reference recording.")


if __name__ == "__main__":
    main()

