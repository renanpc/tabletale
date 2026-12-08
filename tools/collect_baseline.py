"""Print a machine-readable reference baseline without restarting its server.

Usage: .venv/Scripts/python tools/collect_baseline.py
Measurements use the prototype's existing cached models and its own venv.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prototype", type=Path, default=Path("D:/Code/gundren-qwen-voice-npc"))
    parser.add_argument("--components", action="store_true", help="Measure fresh-process GPU speech components one at a time.")
    parser.add_argument("--output", type=Path, help="Save the complete generated JSON report.")
    args = parser.parse_args()
    report = {"recorded_at": datetime.now(timezone.utc).isoformat(), "method": "Reference server is not restarted. LM Studio requests are warm. Component cold means fresh Python process with cached model weights; OS disk cache is not flushed.", "components": []}
    worker = Path(__file__).with_name("baseline_worker.py")
    python = args.prototype / ".venv" / "Scripts" / "python.exe"
    modes = ["inventory", "whisper", "speech"] if args.components else ["inventory"]
    for mode in modes:
        print(f"Measuring {mode}…", file=sys.stderr, flush=True)
        completed = subprocess.run([str(python), str(worker), mode, "--prototype", str(args.prototype)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
        lines = [line for line in completed.stdout.splitlines() if line.startswith("BASELINE_JSON:")]
        if completed.returncode or not lines:
            raise RuntimeError(f"{mode} measurement failed: {completed.stderr[-2000:]}")
        report["components"].append(json.loads(lines[-1].removeprefix("BASELINE_JSON:")))
    with httpx.Client(timeout=120, trust_env=False) as client:
        report["prototype_health"] = client.get("http://127.0.0.1:3001/api/health").json()
        report["models"] = client.get("http://127.0.0.1:1234/api/v1/models").json()
        report["language_model_requests"] = []
        for _ in range(2):
            start = perf_counter()
            response = client.post("http://127.0.0.1:1234/v1/chat/completions", json={"model": "qwen/qwen3.8-27b", "messages": [{"role": "user", "content": "Say one short sentence as Gundren offering a cargo escort job."}], "chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none", "max_tokens": 120, "stream": True})
            response.raise_for_status()
            # httpx.post buffers the response; time-to-first-token is measured
            # separately below with a true streaming request.
            report["language_model_requests"].append({"buffered_total_seconds": perf_counter()-start, "bytes": len(response.content)})
        first_text = None
        chunks = 0
        start = perf_counter()
        with client.stream("POST", "http://127.0.0.1:1234/v1/chat/completions", json={"model": "qwen/qwen3.8-27b", "messages": [{"role": "user", "content": "Say one short sentence as Gundren offering a cargo escort job."}], "chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none", "max_tokens": 120, "stream": True}) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                event = json.loads(line[5:])
                for choice in event.get("choices", []):
                    if choice.get("delta", {}).get("content"):
                        chunks += 1
                        if first_text is None: first_text = perf_counter()-start
        report["streaming_language_model"] = {"first_text_seconds": first_text, "total_seconds": perf_counter()-start, "text_chunks": chunks}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"report": str(args.output), "components": [{k: v for k, v in item.items() if k != "packages"} for item in report["components"]], "streaming_language_model": report["streaming_language_model"]}, indent=2))
    else:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
