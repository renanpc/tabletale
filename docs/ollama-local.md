# Ollama local models (MP-03)

Ollama local is now a generation adapter alongside LM Studio. It uses the existing model-configuration APIs and campaign/NPC inheritance. The compact settings screen remains MP-05; Ollama cloud generation remains MP-04.

## Configure

Start Ollama yourself and use a model already installed there. The platform never starts the server, pulls weights, creates an alias or unloads another model. The default local address is `http://127.0.0.1:11434`.

Create a connection with `POST /api/model-connections`:

```json
{
  "provider": "ollama",
  "mode": "local",
  "name": "Ollama on this PC",
  "endpoint": "http://127.0.0.1:11434",
  "enabled": true
}
```

Use the returned connection ID with `GET /api/model-connections/{id}/catalogue?refresh=true`. Each model reports installed identity, loaded state when known, usable status, reported provenance, capabilities, context limit and supported thinking control. A model can be installed and ready to use while not loaded into memory; the first real reply may take longer.

Choose a usable exact model ID through the [application/campaign/NPC selection APIs](model-provider-configuration.md). Example campaign selection, using that campaign selection's current version and your returned connection UUID:

```json
{
  "expected_version": 0,
  "connection_id": "<connection UUID>",
  "model": "qwen3.5:9b",
  "options": {"temperature": 0.65, "max_output_tokens": 512}
}
```

This example does not install that model. Select an ID actually present in your catalogue. Resume/reapply to freeze the selection into a new activation. Ordinary retries retain their original selection. English/Brazilian Portuguese remains controlled by the campaign; voices, transcription and player recognition stay local and independent of the language-model provider.

## Local provenance and capabilities

The adapter checks installed tags and model details without generating a response. Known cloud tags/remote host or remote model metadata are rejected for local generation, including renamed cloud aliases. Missing/unverifiable weights or architecture/capability information and non-text models are shown as unusable. Update Ollama or choose another verified local model rather than bypassing those checks.

Metadata is rechecked immediately before each generation; a cached catalogue cannot authorize a model that has since become a cloud alias. Responses reporting a remote host/model or a different model are also rejected. These checks trust the local daemon's metadata and cannot prevent a dishonest proxy or external retagging in the interval between inspection and generation.

For a hard server-side local-only boundary, Ollama documents `OLLAMA_NO_CLOUD=1` or `disable_ollama_cloud` in its server configuration, followed by restarting Ollama. The platform does not edit your externally managed server configuration. [Ollama local FAQ](https://docs.ollama.com/faq).

Thinking is disabled only where the model supports it. Models with named reasoning levels use the lowest suitable reported value instead. Thinking blocks never become dialogue, and visible reasoning markup is rejected. Only the canonical NPC text/context and supported native options are sent; LM Studio template fields are absent.

## Context, completion and diagnostics

Native generation maps the saved output limit to `num_predict` and temperature to the native options. A conservative UTF-8 byte estimate reserves response space and template overhead; an explicit local context window is bounded by the reported model/server limit and a 32K ceiling. This can reject input that a tokenizer might fit. It avoids silently dropping critical NPC instructions or current contributions. Shorten references/profile/conversation when the estimate cannot fit. This first adapter does not expose a larger memory/context override.

NDJSON is decoded across arbitrary byte chunks with a bounded record size. Speech begins only after a normal terminal `done:true` / `done_reason:stop` and complete meaningful dialogue. Errors, truncation, missing completion, tools, oversized/malformed output and late data do not become spoken replies. Interrupted/failed inputs retain existing review/retry behavior; there is no automatic provider fallback or generation retry.

History execution details include available prompt/output/cached tokens, model digest/reported provenance, first-text/client duration and Ollama's load/prompt-evaluation/output-evaluation durations. Missing measurements remain unknown. These nonsecret fields survive export/import on schema 27; no new database migration is needed.

Discovery/readiness do not warm the model. In the actual cold probe, an installed `qwen2.5-coder:1.5b` answered one neutral Portuguese question in approximately 63 seconds, including roughly 32 seconds of loading and 29 seconds of prompt evaluation. This is one cold integration measurement, not a roleplay-quality recommendation or warm-conversation latency result. The application default was not changed.
