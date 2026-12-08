"""Fresh-process, cached-weight measurement. Run only in the reference venv.

Reads prototype code/assets without modifying its files or running server.
Whisper and TTS run in separate processes so their temporary VRAM is released.
"""
import argparse
import importlib.metadata as metadata
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter


def gpu():
    result = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, check=True)
    used, total, utilization = (int(x.strip()) for x in result.stdout.strip().splitlines()[0].split(","))
    return {"used_mib": used, "total_mib": total, "utilization_percent": utilization}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["whisper", "speech", "inventory"])
    parser.add_argument("--prototype", type=Path, default=Path("D:/Code/gundren-qwen-voice-npc"))
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    started = perf_counter()
    result = {"mode": args.mode, "python": sys.version, "gpu_before": gpu()}
    if args.mode == "inventory":
        result["packages"] = {d.metadata["Name"]: d.version for d in metadata.distributions()}
        import torch
        result.update(torch_cuda=torch.version.cuda, cuda_available=torch.cuda.is_available(), device=torch.cuda.get_device_name(0))
    else:
        # Keep the user's active model stack intact; skip if free VRAM is too low.
        if result["gpu_before"]["total_mib"] - result["gpu_before"]["used_mib"] < 3500:
            raise RuntimeError("Insufficient free VRAM for an isolated component measurement.")
        sys.path.insert(0, str(args.prototype))
        from app.services import LocalWhisper, ChatterboxVoice
        reference = args.prototype / "voices" / "gundren.wav"
        if args.mode == "whisper":
            service = LocalWhisper("distil-large-v3")
            load = perf_counter()
            service._load()
            result["cold_model_load_seconds"] = perf_counter() - load
            audio = reference.read_bytes()
            measurements = []
            for _ in range(2):
                call = perf_counter()
                transcript = service.transcribe_blocking(audio)
                measurements.append({"seconds": perf_counter() - call, "transcript_characters": len(transcript)})
            result["requests"] = measurements
        else:
            import soundfile as sf
            import numpy as np
            service = ChatterboxVoice(reference, "cuda")
            load = perf_counter()
            service.prepare_blocking()
            result["cold_model_load_seconds"] = perf_counter() - load
            measurements = []
            for _ in range(2):
                call = perf_counter()
                audio = service.synthesize_blocking("Aye, the wagon needs steady hands. Meet me in Phandalin.")
                elapsed = perf_counter() - call
                samples, rate = sf.read(io.BytesIO(audio))
                measurements.append({"seconds": elapsed, "audio_seconds": len(samples)/rate, "bytes": len(audio), "rms": float(np.sqrt(np.mean(samples**2)))})
            result["requests"] = measurements
    result["gpu_after"] = gpu()
    result["process_seconds"] = perf_counter() - started
    print("BASELINE_JSON:" + json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
