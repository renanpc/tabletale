# Cloud conversation models — MP-04

OpenAI Responses, native Anthropic Messages and direct Ollama Cloud are implemented behind the model connection/selection APIs. The approved [configuration screens](model-configuration-ui.md) and matching backend are deployed. MP-06 release verification (private local verification) separates deterministic protocol/browser results from pending actual-account tests.

## Configure a connection

Create an enabled cloud connection using `POST /api/model-connections` with `provider` set to `openai`, `anthropic` or `ollama`, `mode:"cloud"` and a display name. Endpoints are fixed to the provider's official HTTPS origin; no arbitrary gateway is accepted. Save its API key using the [PC-only credential API](model-provider-configuration.md), or configure the documented server environment override. Keys are never returned by the API or stored in SQLite/export packages.

Use `GET /api/model-connections/{id}/catalogue` for model IDs and metadata. Refresh explicitly with `?refresh=true`. Saved unavailable IDs are retained. OpenAI/Claude readiness can inspect an exact model ID through their model metadata endpoint, so an account-specific ID does not have to appear in the listing. Metadata availability does not guarantee generation permission or adequate account credits.

Ollama Cloud discovery uses `https://ollama.com/api/tags`, independently of the local daemon. Its public catalogue was verified by an unauthenticated GET on 2026-12-04; that proves catalogue availability only. It does **not** verify the API key, account limits or generation access. Use hosted IDs returned there, rather than assuming a local daemon's `:cloud` alias is the direct API identifier. No model is downloaded or warmed by discovery. [Ollama cloud](https://docs.ollama.com/cloud), [hosted catalogue](https://ollama.com/api/tags).

Save a campaign default or NPC override using the existing [selection APIs](model-provider-configuration.md). Changes take effect at the next acknowledged activation/resume. Ordinary retry keeps the original frozen provider/model/options even if the campaign default has changed. Missing/revoked keys fail explicitly; there is no fallback to another account, provider or local model.

## Connection check versus Test reply

`POST /api/model-connections/{id}/check` accepts `expected_version` and optional exact `model`. It makes metadata requests only and returns `generation_verified:false`. Hosted Ollama also reports `authentication_verified:false` because its catalogue is public. Startup, discovery and readiness never submit campaign content to check a connection.

`POST /api/model-connections/{id}/test-reply` additionally requires an exact model, `allow_billable:true` and optional `language` (`pt-BR` or `en`) and `sample` (`connection` by default, or `roleplay` for the neutral comparison probe). It sends one fixed neutral sample, with a 512-token output limit. It does not read a campaign, NPC profile, conversation, roster, reference or audio. A success returns text and nonsecret usage/timing evidence; it does not change defaults or add test dialogue to a campaign. Failed/ambiguous requests are not retried automatically. This action may incur provider charges.

The opt-in PC helper accepts no provider key arguments:

```powershell
# Metadata only; replace the placeholder with a saved connection UUID.
.\.venv\Scripts\python.exe -m tools.test_model_connection --connection <connection-id>

# Explicitly authorize one small neutral generation request.
.\.venv\Scripts\python.exe -m tools.test_model_connection --connection <connection-id> --model <exact-model-id> --allow-billable --language pt-BR
```

The [release probe](model-provider-release.md#optional-live-measurements) adds a consistent generic roleplay sample, requested/resolved model/API/usage/timing, optional local voice preview and explicit browser playback measurements. Missing measurements remain null; real account access and subjective voice quality are not inferred.

## Transport and conversation behavior

- OpenAI uses Responses SSE with `store:false`, local conversation history and explicit completed/incomplete/refusal/error handling. No hosted conversation/thread ID is used. This storage flag does not promise zero provider retention. [Responses](https://developers.openai.com/api/reference/resources/responses/methods/create), [streaming](https://developers.openai.com/api/docs/guides/streaming-responses), [data controls](https://developers.openai.com/api/docs/guides/your-data).
- Claude uses native Messages SSE with pinned `anthropic-version:2026-10-21`. Sampling parameters are omitted: that API version removed them. Low effort is sent only when selected-model metadata explicitly declares support. [API migration](https://platform.claude.com/docs/en/api/migration-2026-10-21), [streaming](https://platform.claude.com/docs/en/build-with-claude/streaming), [effort](https://platform.claude.com/docs/en/build-with-claude/effort).
- OpenAI GPT-4.1 family requests support temperature. GPT-5.1/5.2 use documented `none` reasoning and o3/o4-mini use `low`; other exact families conservatively use provider defaults. Unsupported/unverified tuning is omitted, with actual sent settings recorded separately from saved preferences. [Reasoning](https://developers.openai.com/api/docs/guides/reasoning), [GPT-5.2 parameters](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-5.2).
- Ollama Cloud uses native NDJSON and `num_predict` output limits. It does not forward local context allocation, model-loading or template controls. [Chat protocol](https://docs.ollama.com/api/chat).

All three have fixed origins, no authentication redirects, bounded metadata bodies/stream frames, per-read idle and total deadlines, and no automatic generation retries. Rate-limit failures expose safe retry-delay evidence where available. Raw provider messages, transport errors and reflected credentials never enter user-facing errors or execution records.

The application applies a conservative UTF-8 byte upper estimate plus output reserve within a 32K safety budget. This is not a measured model context limit or tokenizer count. Mandatory current input/profile/references are never silently truncated; oversize requests fail before submission. The existing bounded heard-history projection remains unchanged.

Thinking/tool/refusal output cannot become dialogue. A complete valid reply is required before local speech synthesis. Portuguese punctuation reaches TTS unchanged. NPC switches/cancellation close the stream locally and suppress stale output; they cannot guarantee cancellation of remote processing or billing. Available usage, request IDs, resolved model, API mode and actual generation options are recorded for successful/failed attempts; unavailable usage stays unknown.

Microphone capture, transcription, speaker recognition, reference audio and speech synthesis/playback remain local. Only the canonical NPC-permitted text projection is submitted. The campaign language applies; this feature adds no second language setting and no cloud voice service.

## Verification limits

See MP-04 evidence (private local verification). Protocol/browser tests use deterministic HTTP fixtures and isolated libraries. Real OpenAI, Claude and Ollama Cloud generation, account authorization, billable usage and end-to-end remote latency remain pending until accounts and explicit live-test scope are available. No cloud accounts were configured in the inspected running library, and no real generation request was made for implementation checks.
