# Model provider architecture

Status: MP-01–06 implemented and deployed, 2026-12-04; approved UI and model-only transitions are live. Release verification (private local verification). Companion to [the feature plan](README.md).

## Current integration points

Before MP-01, `LocalLanguageModel` in `backend/rpg_platform/turn_engines.py` built NPC context and implemented LM Studio HTTP/SSE in one class. It is now a compatibility name for `LanguageModelRouter`. `npc_request.py` builds immutable, provider-neutral NPC input. `model_providers/lm_studio.py` implements the local payload and transport. `ConversationCoordinator` owns preparation, cancellation, stream consumption and the complete-answer-to-TTS boundary.

MP-01 implements typed events, shared NPC requests and strict completion validation. MP-02 adds versioned configuration, credentials, inherited selections, execution evidence and selected-provider readiness. MP-03 adds native local Ollama. MP-04 adds OpenAI Responses, native Anthropic Messages (API version 2026-10-21) and direct hosted Ollama, with bounded SSE/NDJSON, safe errors and failed-attempt usage evidence. The default router supports all four providers, with explicit local/cloud Ollama dispatch. Trusted legacy injected string engines retain their original validation responsibility; unknown providers fail without fallback. See [cloud setup and actual verification limits](../../cloud-models.md).

`ConversationStore.activate()` now freezes resolved model connection revisions/options alongside the legacy model field. `SelectedModelProbe` follows the active selection or application default, while the LM Studio adapter retains its native local probe. Schema 27 seeds the current LM Studio settings, introduces inherited model choices and stores nonsecret execution evidence. Windows key targets are derived per data-directory/connection identity outside SQLite; imported connections have fresh disabled identities. See [configuration semantics and API](../../model-provider-configuration.md).

The graph tool was attempted during planning but could not identify this checkout as a graph project. Integration points were verified from source. No repository initialization or graph build is required.

## Target flow

```mermaid
flowchart LR
  I[Accepted text and attributed speech] --> C[Conversation coordinator]
  C --> P[Shared NPC context builder]
  P --> R[Provider router: frozen selection]
  R --> L[LM Studio]
  R --> O[Ollama local or cloud]
  R --> A[OpenAI]
  R --> H[Anthropic Claude]
  L --> V[Completion validation]
  O --> V
  A --> V
  H --> V
  V --> T[Existing local TTS and playback]
```

The browser sends application commands to the PC, never direct provider requests. Connections are shared resources; NPCs store selections, not separate clients or loaded model instances. Preserve the authoritative coordinator and bounded queues in this release.

## Shared context and adapter contract

Extract `build_npc_request(config, history, text)` into a provider-neutral module. Preserve public identity projections, heard-only history, corrected-input evidence, approved references, carried input, simultaneous-speaker semantics and English/pt-BR instructions. Initially preserve the current history window to isolate the refactor; add provider-aware budget validation separately.

Canonical request fields: NPC instruction text, permitted context/history, directed contributions, language, reply-length goals, maximum output budget, optional temperature and latency preference. `/no_think`, `chat_template_kwargs`, and LM Studio reasoning settings belong exclusively in an adapter/capability policy, never in the shared prompt.

Proposed adapter interface:

```text
discover_models(connection) -> ModelCatalogue
check(selection) -> ConnectionStatus
stream(request, selection, cancel_scope) -> async ModelEvent stream
```

Normalized events: `text_delta`, `completed` (finish reason, resolved model, usage and timings), and typed failure. Completion must be explicit, not inferred from a closed socket. Reasoning/thinking blocks, tool calls and raw transport messages never become spoken text. Unexpected tool output is an unsupported-response failure: tools are outside this feature.

Use the existing async `httpx` transport, with separate SSE and newline-delimited JSON decoders. This avoids independent SDK retry policies and preserves cancellation behavior. Revisit SDK adoption only if verified provider features justify it; no dependency installation during planning.

`ModelCapabilities` is keyed by provider, exact model and API mode. Record known text support, parameter support, context/output limits, reasoning controls and available usage fields. Discovery results are hints: a model list does not establish every model's parameters. Unknown models require explicit validation and conservative settings. Omit unsupported temperature/reasoning parameters; never try successive paid requests silently to discover a valid parameter set.

Before a request, reserve output space and validate the context budget. Remove only eligible oldest history through the shared policy. Never silently truncate current contributions, profile rules or required references. If mandatory input cannot fit, show a context-limit error before submission. Use documented counting where available, otherwise a conservative estimate with a margin and estimate label.

## Provider protocols

| Adapter | Generation and discovery | Important handling |
|---|---|---|
| LM Studio | Existing local discovery and `/v1/chat/completions` | Preserve compatibility behavior and model-specific thinking suppression; use the frozen selected model |
| OpenAI | `/v1/responses`, `/v1/models` | SSE text events and explicit completion/incomplete/refusal states; `store:false`; model-specific output and reasoning settings |
| Claude | Anthropic `/v1/messages`, `/v1/models` | Native system/instruction mapping, version/auth headers, typed content blocks and terminal message state; only text deltas reach dialogue |
| Ollama local | `/api/chat`, `/api/tags`, supported model-detail discovery | NDJSON, final `done` and completion reason, model options and load/evaluation timings; installed local text models |
| Ollama cloud | Direct `https://ollama.com/api/chat` | Cloud API key; separately classified cloud connection; hosted IDs from a supported catalogue or explicit model entry |

OpenAI documents Responses streaming and model discovery separately. Preserve local conversation state rather than relying on hosted thread IDs. `store:false` is a request-storage control, not a promise of zero provider retention. [Streaming](https://developers.openai.com/api/docs/guides/streaming-responses), [Responses fields](https://developers.openai.com/api/reference/resources/responses/methods/create), [Models](https://developers.openai.com/api/reference/resources/models/methods/list), [Data controls](https://developers.openai.com/api/docs/guides/your-data).

Claude's native Messages interface and events differ from LM Studio chunks. Pin a documented, tested API version at implementation time and verify authentication rather than copying the old local payload. [Messages](https://platform.claude.com/docs/en/api/messages/create), [Streaming](https://platform.claude.com/docs/en/build-with-claude/streaming), [Models](https://platform.claude.com/docs/en/api/models/list).

Ollama exposes chat streaming, installed models and timings. Its stream is NDJSON rather than SSE. Local requests generally need no key; hosted requests do. Validate thinking/option support instead of forwarding LM Studio parameters. [Chat](https://docs.ollama.com/api/chat), [Models](https://docs.ollama.com/api/tags), [Streaming](https://docs.ollama.com/api/streaming), [Authentication](https://docs.ollama.com/api/authentication).

Discovery never warms a model or generates a reply implicitly. An optional explicit local warm-up may be offered later. Do not automatically pull/unload models or alter server configuration. Local Ollama can proxy cloud models: inspect model provenance, block known cloud-routed models in local-only selection, and label unresolved provenance rather than claiming verified local execution. Direct cloud mode is explicit.

## Data and migration

Schema 27 implements the configuration foundation. The following architecture also describes later UI/adapter integration; concrete API and storage semantics are in [the configuration guide](../../model-provider-configuration.md).

- `model_connections`: stable ID, provider (`lm_studio`, `ollama`, `openai`, `anthropic`), mode, display name, active revision, enabled state and version. Credential-presence metadata is computed rather than stored. No secret values.
- Immutable connection revisions freeze endpoints; provider/mode stay fixed on each connection. Credential targets are derived outside SQLite, and queued attempts retain their revision. Rotation/removal can affect authentication availability but cannot redirect a request.
- Versioned selections for application default, campaign default and nullable NPC override. Resolve **NPC override → campaign → application default** and snapshot at activation.
- Attempt/provider execution records: attempt number, connection revision, requested/resolved model, sanitized effective parameters, request ID, terminal reason, available token usage, time to first text and total generation time. Link immutable execution evidence to existing turn/attempt IDs; keep nonsecret selection metadata in frozen activation/attempt config too.

Seed a local LM Studio connection/default from existing settings. Existing campaigns inherit it. Old snapshots with only `model` remain historical LM Studio attempts; don't rewrite prior config, text, evidence or request hashes. Omit unused new fields from legacy idempotency payloads.

Selection changes use compare-and-swap versions and do not modify personality/voice revisions. Readiness checks the effective provider: offline, unselected LM Studio must not block a cloud NPC. Cache connection/catalogue status independently.

Campaign deletion removes its selections/NPC overrides while retaining shared machine-level connections. Refuse shared connection deletion while referenced, or disable it explicitly after replacing references. Historical records retain nonsecret provenance. Imports create disabled/unbound connection requirements instead of activating imported remote endpoints.

## Credentials and outbound data

Use Windows credential storage through a verified OS-backed backend; support server environment variables for developer/headless operation. Store only opaque handles and presence flags in ordinary data. Fail closed if secure persistence is unavailable; never fall back to plaintext TOML/SQLite. Key replacement/removal changes future credential resolution; old attempts keep their provider/model/endpoint and may fail if the credential was revoked.

Key write/replace/remove routes are PC-only. Enforce that at the authenticated LAN bridge and backend; forwarded headers alone do not prove a trusted local request. Phone UI exposes selection/status, not secret mutation/retrieval. Reuse origin/session protections and test LAN mutation rejection. No browser storage, serialized errors, diagnostics, runtime settings or backups may contain keys.

Cloud endpoints are fixed official HTTPS origins with certificate verification, no cross-origin auth redirects and no arbitrary URL imported from a campaign package. Initial local endpoints remain loopback-only. LAN-hosted gateways are deferred. Keep credentials separated: a key must never attach to another provider's request.

Only the shared, NPC-permitted text projection leaves the PC. No voiceprints, input audio, reference files, private roster fields or unrelated campaign data. Audit every model-call path, including any summary, validation, preview or retry path introduced later. Show cloud processing and API charges in configuration without repeated confirmations during normal conversation.

## Completion, failures and switching

Accumulate a complete valid model answer before initiating normal voice synthesis, retaining the current coordinator boundary. Stream UI text through existing scoped events. Reject empty/punctuation-only output, unexpected tools, refusals without usable dialogue, token-limit truncation and incomplete streams as explicit outcomes. Preserve diagnostic partial text without adding it to heard history or synthesizing it as a complete reply. A bounded provider-aware completion policy can accept legitimate finished dialogue without relying on one exact punctuation character; preserve question marks for TTS.

Cancellation closes the local stream and suppresses further output by activation/turn/attempt IDs. Cloud processing/billing may continue; closing a connection is not proof of remote cancellation. Keep local worker/connection accounting truthful. Never play stale deltas/audio after switching NPC/model.

Typed errors cover invalid/revoked key, permissions/model unavailable, rate limiting, quota/billing, context limit, unsupported parameters, local server offline, overloaded provider, timeout and incomplete stream. Respect `Retry-After` where appropriate. Discovery GETs may retry safely. Generation attempts never retry automatically after possible acceptance, partial output or ambiguous disconnect: preserve source and offer explicit retry. Application command idempotency prevents duplicate local turns, not necessarily duplicate external billing.

Ordinary **Retry reply** uses the attempt's recorded provider/model. An explicit **Retry with current model** requires a separately audited attempt transition; don't silently change existing retry semantics. A failed cloud turn can deliberately be retried through that transition. Key edits do not create new attempts. Saved accepted input and pending source bindings stay recoverable across configuration changes.

## Usage and latency

Keep raw available input/output/cached/reasoning usage fields plus a normalized summary; report missing usage as unknown. Record failed/ambiguous attempts too. An optional view can aggregate tokens by campaign/provider. Monetary estimates require a dated price catalogue and clear labels; exact billing, spending caps and account quota remain with the provider and are not first-release dependencies.

Measure first-text, full-reply, synthesis and playback latency separately. Cloud offload may free VRAM, but do not claim a speed improvement without end-to-end measurements. Default to low supported reasoning effort for conversational latency; never speak thinking content or sacrifice complete multi-speaker responses for an unmeasured target.

## Deferred scope

Cloud ASR/TTS/realtime voice APIs, autonomous tools, web browsing/RAG services, hosted conversation storage, automatic provider failover, arbitrary compatible gateways, model downloads, extra simultaneous active NPC conversations, exact cost accounting and account management. Prompt caching may follow correctness and verified provider-specific privacy behavior.
