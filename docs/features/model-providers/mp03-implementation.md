# MP-03 execution plan

2026-12-04. Add the Ollama local adapter using existing schema-27 connections and selections. Cloud generation and the final provider UI remain later milestones.

1. Implement bounded NDJSON decoding and native Ollama metadata/chat transport with typed errors and explicit terminal completion.
2. Discover installed models through tags/show and loaded state through ps. Report local/cloud/unknown provenance, text capability, context limits and supported thinking controls. Reject cloud/unknown/non-text selections before sending NPC context.
3. Map shared NPC input to native chat, with output limits, temperature and supported thinking controls only. Bound context conservatively and preserve complete directed input; never pull or unload a model automatically.
4. Record native load/evaluation timings and token usage alongside existing attempt evidence. Keep old LM Studio evidence and packages compatible.
5. Test protocol failures, privacy, local-only routing, cancellation, frozen retries, persistence and existing voice/browser workflows. Probe the installed Ollama separately using an owned temporary local-only server and an already downloaded model if possible.
6. Document configuration and limitations, back up the library/source, deploy without changing the saved default model, and verify PC/phone behavior and data integrity.
