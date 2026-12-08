# Model provider implementation milestones

Status: MP-01–06 implemented and deployed, 2026-12-04. Configuration design approved and implemented. Release verification (private local verification), [feature and UI](README.md), [technical contract](architecture.md). Actual cloud-account generation remains pending configured accounts and explicit billable-test scope.

## MP-01 — Shared NPC request and provider contract

Implemented. Verification and deployment evidence (private local verification).

Tasks:

1. Capture current LM Studio payload/completion behavior in focused characterization tests, including Brazilian Portuguese, private identity canaries, corrected history and multiple accepted contributions.
2. Extract prompt/context construction from `turn_engines.py` into `npc_request.py` without changing the semantic projection or history window.
3. Add `model_providers/` contracts, normalized stream events, typed errors and capability policy. Adapt LM Studio behind the router.
4. Keep compatibility for existing `LocalLanguageModel` callers/test injection until the coordinator migration is complete. Restrict `/no_think` and local template fields to this adapter.
5. Add explicit terminal-result handling at the current full-answer boundary. Keep audio chunking/continuous Qwen behavior unchanged.

Acceptance:

- Existing text/voice flows work with LM Studio; no new network destination is used.
- Privacy projections, profile goals, question punctuation, corrections, carried input and grouped speaker questions survive extraction.
- Fake streams prove completion is required and reasoning/tool blocks never become dialogue.
- Old `model`-only snapshots and command retries remain valid.

## MP-02 — Configuration, credentials and migration

Implemented. [Execution plan](mp02-implementation.md), [configuration API guide](../../model-provider-configuration.md) and verification (private local verification).

Tasks:

1. Implement versioned model connections and application/campaign/NPC selection resolution, using the additive data design.
2. Seed current LM Studio settings and preserve existing campaigns. Allocate the next schema version at implementation time; do not edit migrations 01–26.
3. Add Windows OS-backed credential storage and environment override resolution. Keep keys outside normal data and reject insecure persistence fallback.
4. Add sanitized connection/selection APIs, model catalogue cache and optimistic concurrency. Define PC-only secret routes and deny them in the LAN bridge.
5. Freeze resolved connection revision, model and effective options at activation/attempt boundaries. Record usage/result evidence separately from keys.
6. Generalize selected-provider readiness/diagnostics. Provider edits apply without a full server restart at the next acknowledged activation; retain the runtime-setting workflow for unrelated process settings.
7. Extend campaign deletion, export/import, full backup/restore and schema staging checks. Packages carry nonsecret configuration requirements; imported cloud connections remain disabled pending local binding.

Acceptance:

- Existing database migrates with prior table contents and migration checksums preserved apart from intended additive data.
- No cloud provider is enabled by migration. Editing a campaign default affects only inheriting NPCs.
- Queued/running attempts retain their connection/model after configuration changes.
- Key round-trip tests show presence status only; exports, snapshots, HTTP errors and diagnostics contain no secrets.
- A phone cannot mutate/read keys; provider/model selection works through the authenticated bridge.
- Missing credentials on restore produce **Connect provider**, not silent fallback.

## MP-03 — Ollama local

Implemented. [Execution plan](mp03-implementation.md), [local setup](../../ollama-local.md) and verification (private local verification).

Tasks:

1. Add native chat NDJSON handling, installed model discovery and supported detail/capability lookup.
2. Map canonical NPC input and supported options; suppress/ignore thinking output using only model-supported controls.
3. Validate terminal `done`, stop reason, output length and meaningful text. Capture model/load/evaluation metrics.
4. Keep server availability separate from model-loaded state. Offer installed models without automatic pulling or unloading.
5. Detect known cloud-routed models, reject them in local-only selection and mark unverified provenance honestly. Do not alter the user's Ollama server configuration automatically.

Acceptance:

- Typed/recorded inputs produce attributed NPC replies with local TTS and campaign language.
- Fragmented/malformed NDJSON, error objects, missing final records, token exhaustion and cancellation never synthesize incomplete output.
- An offline LM Studio server does not block Ollama.
- Local-only tests contact no cloud host. Actual installed Ollama availability is reported separately from fixture results.

## MP-04 — OpenAI, Claude and Ollama cloud

Execution plan: [MP-04](mp04-implementation.md). The [configuration designs](configuration-design.md) were approved on 2026-12-04; final UI implementation remains MP-05.

Implemented; see verification and live-test limits (private local verification). Real billable generation is pending configured accounts and explicit live-test scope; deterministic checks do not claim remote authorization or measured cloud latency.

Tasks:

1. Implement OpenAI Responses streaming, model discovery, capability-aware parameters, explicit completion/incomplete/refusal handling and `store:false`.
2. Implement native Anthropic Messages with a pinned tested API version, authentication, catalogue pagination, text-block streaming, usage and terminal stop handling.
3. Implement direct Ollama cloud with its own API key, host and hosted-model selection. Verify live discovery support; use explicit IDs and neutral Test reply if it lacks a suitable catalogue. Don't assume local `/api/tags` describes hosted availability.
4. Normalize status/errors and redact provider responses safely. Bound every request phase, including idle streams, and propagate cancellation.
5. Separate metadata checks from explicit neutral generation tests. Never call a cloud model with campaign data merely to check a connection.
6. Record available request/model/usage metadata, including failed/ambiguous attempts. No automatic retry of possibly accepted generation.

Acceptance:

- HTTP fixtures verify exact destination/auth placement and absence of unsupported local template options in cloud payloads.
- SSE/NDJSON tests cover keepalives, fragmented Unicode, split frames, mid-stream errors, empty output, non-text blocks, rate limits, quota errors and incomplete connections.
- Payload canaries prove private roster/biometric/GM-only fields never leave the backend for any provider.
- Automated tests need no credentials; mock completion is not claimed as a successful real API integration.
- Small real smoke tests run only with configured accounts and explicit billable-test scope; record each provider as verified or pending.

## MP-05 — Simple UI and conversation integration

Implemented. [Execution plan](mp05-implementation.md), [screen usage](../../model-configuration-ui.md) and verification/release status (private local verification). The matching build/backend were deployed and checked in MP-06 (private local verification).

Tasks:

1. Design checkpoint completed: implement the [approved visual design](configuration-design.md) for compact provider connections, campaign default and optional NPC override. Keep secondary/recovery controls contextual.
2. Add **Settings → AI models**, conditional key/local address configuration, model refresh/status and separate **Test connection / Test reply** actions.
3. Add campaign default and **Use campaign model** / optional NPC override. Keep advanced generation tuning collapsed.
4. Show effective provider/model quietly in conversation options and actual execution details in history. Do not add a provider form to the main voice interaction.
5. Wire **Pause and apply model** through server acknowledgement with optimistic versions. Maintain conversation, profile, voice, accepted sources, pending review and playback evidence.
6. Preserve direct GM/player buttons, independent recognition checkboxes and automatic speaker intake. Keep language inherited from campaign, with no second language selector.
7. Add explicit retry/error actions and audited **Retry with current model** for deliberate recovery with another provider. Ordinary Retry must not switch models incidentally.
8. Adjust local-only wording to show the selected processing mode. API key editing remains PC-only; phone configuration/status explains this plainly.

Acceptance:

- An NPC inherits a cloud campaign model while another uses a local override, without voice/profile changes.
- Changes do not create a greeting, new conversation or duplicated speaker input.
- Missing/unavailable model choices remain visible and actionable.
- 390px mobile layout, keyboard focus and status feedback work; the talking screen stays simple.
- Switching NPC/model during generation/speech suppresses stale results, and pending source recovery remains usable.

## MP-06 — Verification, documentation and release

Implemented and deployed on 2026-12-04. [Execution plan](mp06-implementation.md), verification (private local verification) and [release/setup/recovery](../../model-provider-release.md). All model-provider implementation milestones are complete. Actual account generation/latency remains explicitly pending configured accounts and billable-test scope.

Automated matrix:

| Area | Required coverage |
|---|---|
| Shared prompt | Profile/goals; public acquaintance; permitted references; pt-BR; GM narration; all ordered/simultaneous questions; heard-only history; corrected input |
| Providers | Stream parsing; parameter differences; terminal states; text-only output; missing model/auth; quota/rate limits; stalls; cancellation; unknown model IDs |
| Configuration | Inheritance; conflicts; immutable attempts; current-model retry audit; inactive-provider failures; cached discovery refresh |
| Credentials/network | No secret retrieval/storage/logging/export; PC-only mutation; correct key/host pairing; no cloud requests in local mode; imported endpoints disabled |
| Data | Schema upgrade, legacy request hashes/snapshots, character/campaign portability, restore without keys, campaign deletion with shared connections retained |
| Voice conversation | Quick-start player/GM and automatic single/multiple speakers; full response to each point; unchanged local TTS and punctuation; no incomplete/stale playback |
| Browser/recovery | Desktop and 390px; authenticated phone; lost acknowledgment; reconnect; saved source review; model-switch race and explicit retry |

Run relevant backend/frontend suites, typecheck/build, then isolated real-browser microphone/provider fixture tests. No test dialogue in actual campaigns. Test failures/cancellation with deterministic HTTP transports first.

Create an opt-in neutral live probe for each configured provider. Record exact requested/resolved model, API mode, first-text latency, complete-reply latency, available token usage, local TTS time and first playback. Use the same short pt-BR roleplay prompt and mark missing measurements as pending. Subjective roleplay/intonation quality needs listening/GM evaluation; transport tests cannot prove it.

Release steps:

1. Document setup, outbound text, credentials, local/hosted Ollama distinctions, inheritance, API charges and recovery actions.
2. Report automated results separately from actual credentialed API results; leave unmeasured quality/latency claims open.
3. Build a reviewable release, create/verify a library backup, drain owned workers, and apply the additive migration using existing launcher procedures.
4. Audit prior data/migration checksums, SQLite integrity and foreign keys; verify local HTTP, authenticated phone HTTPS, unchanged local engines and configured-provider readiness.
5. Keep previous frontend/build and verified backup for rollback. Never run an older backend against a newer incompatible database; restore into staging through the existing recovery procedure.

Completion requires the provider/configuration/voice paths to pass their checks and actual smoke status to be stated truthfully. Don't mark the feature live merely because mock adapters pass.

## Suggested first implementation increment

Implement MP-01, then MP-02. They preserve the working LM Studio experience and establish safe selection/snapshots before introducing new generation requests. MP-03 is the first additional usable provider; MP-04 adds cloud choices behind the same contract. Complete the UI/design checkpoint and release checks before replacing the running application.
