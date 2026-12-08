# Multiple model providers

Status: MP-01–06 implemented and deployed, 2026-12-04. The approved configuration screens are live. See MP-06 release verification (private local verification), [release and recovery guide](../../model-provider-release.md), [screen usage](../../model-configuration-ui.md), [cloud setup and limits](../../cloud-models.md) and [configuration APIs](../../model-provider-configuration.md). Real cloud generation checks remain pending configured accounts and explicit billable-test scope.

Add OpenAI, Anthropic Claude, and Ollama as conversation model providers alongside the existing LM Studio connection. The GM configures connections once, chooses a campaign default, and can optionally give an NPC a different model.

## Scope and defaults

| Choice in the interface | Where NPC replies are generated | Setup |
|---|---|---|
| LM Studio | Existing local server | Existing URL and loaded model |
| Ollama · local | Ollama on this PC, using a local model | Server URL and installed model |
| Ollama · cloud | Ollama hosted API | API key and hosted model |
| OpenAI | OpenAI API | API key and available text model |
| Claude | Anthropic API | API key and available Claude model |

Ollama supports local inference and direct cloud access. Treat them as explicit connection modes so a localhost URL is not mistaken for proof that a model runs locally. The first release connects directly to Ollama cloud rather than depending on a daemon's cloud sign-in. [Ollama authentication](https://docs.ollama.com/api/authentication), [Ollama cloud](https://docs.ollama.com/cloud).

Only NPC text generation changes provider. Microphone capture, transcription, single/multiple speaker recognition, voice enrollment, speech synthesis and playback keep their current local engines and settings. The existing Brazilian Portuguese campaign language applies to every provider. This feature does not add cloud voices or upload microphone/reference audio.

LM Studio remains the default for existing campaigns. Cloud use is an explicit choice; connection discovery and application startup must never submit campaign content. No automatic provider fallback is enabled. Selecting a model does not download one, create an account or start an externally managed model server.

## Approved simple interface

The [three visual configuration screens](configuration-design.md) were approved on 2026-12-04 and implemented in MP-05. The details below describe supporting behavior within that approved layout, not extra main-screen panels.

### Settings → AI models

Show four compact provider cards: LM Studio, Ollama, OpenAI and Claude. Each card shows connection status and **Configure**. Ollama configuration has **Local / Cloud**; the other providers do not add another mode selector.

For OpenAI/Claude/Ollama cloud, Configure shows:

```text
OpenAI                                      Connected

API key       [ Saved on this PC · Replace ]
              [ Test connection ] [ Remove key ]

No campaign content is sent by Test connection.
```

Test connection checks authentication and discovery where supported. It must not be presented as a guarantee that every listed model is usable. If a cloud catalogue is unavailable, show an actionable discovery state and allow an exact model ID; a separate **Test reply** verifies generation and clearly says it makes a small billable request using neutral sample text.

For local providers, Configure shows the local server address, connection status and **Refresh models**. Keep supported temperature/output-limit tuning under **Advanced**; do not offer unsupported context or timeout controls. Do not expose HTTP headers, API payloads, API version strings or reasoning parameters on the main form.

### Campaign → AI model

```text
AI model
Provider      [ OpenAI                  ▾ ]
Model         [ Choose a model          ▾ ]

Replies use OpenAI. Transcription and voices stay local.
NPC-visible profile, references and conversation text are sent.

[ Save ]
```

Provider selection filters the model field. Use the provider's actual model IDs rather than a fixed shortlist that becomes obsolete. Show saved models even when temporarily unavailable, with their status. A collapsed **Enter model ID** supports new or account-specific models; generation compatibility still needs validation. No “fastest model” badge without measurements on this setup.

### NPC editor → AI model (optional)

Default: **Use campaign model**. An **Override for this NPC** switch reveals the same provider/model fields. The NPC's voice selection remains separate. Changing the campaign default affects inheriting NPCs only.

### Conversation screen

Add one quiet line, such as **OpenAI · selected model** or **Ollama · local · selected model**, in the conversation options/status area. Keep the approved Start/Pause, GM/player shortcuts and recognition checkboxes intact. Do not add a provider form to the talking screen.

Changes apply on the next resume/reapply. While an NPC is active, show **Pause and apply model**; the backend performs the acknowledged activation change. Keep the same conversation and NPC memory. Do not regenerate old replies or resubmit saved audio automatically. Show the model that actually produced each reply in history details.

## Required behavior

- One shared prompt/context builder preserves NPC personality, intentions, approved facts, GM direction, acquaintance and every accepted speaker contribution.
- Private roster fields, voiceprints, calibration, unrelated NPC secrets and GM-only notes are excluded from outbound model payloads. Spoken introductions and text intentionally directed to the NPC remain conversation content.
- Each activation/attempt freezes its resolved provider, model and effective generation settings. Later edits cannot redirect an existing queued or running request.
- Provider streaming delivers text to the existing coordinator. TTS receives only a validated complete reply, preserving continuous Qwen playback and question punctuation.
- Pause, interruption, character switching and browser reconnection retain current source/audio ownership and prevent stale output from playing.
- Failure shows a useful action: fix a key, select another model, wait for a rate limit, start the local server, or explicitly retry. No silent local-to-cloud or cloud-to-cloud switch.
- Cloud API keys stay on the PC backend, outside SQLite, logs, browser storage and exported packages. Phone browsers use the PC backend; they never receive provider keys.
- Record latency, finish status and available token usage. Display unavailable metrics honestly; prices and remote spending limits are not inferred from token counts.

## Delivery order

| Milestone | Outcome | Depends on |
|---|---|---|
| MP-01 — implemented | Shared context and provider contract, with LM Studio behavior preserved | Current app |
| MP-02 — implemented | Versioned connections, safe credentials, campaign/NPC selection and migration | MP-01 |
| MP-03 — implemented | Ollama local adapter and discovery | MP-01–02 |
| MP-04 — implemented | OpenAI, Claude and Ollama cloud adapters | MP-01–02 |
| MP-05 — implemented | Simple settings/selection UI and activation integration | MP-02–04 |
| MP-06 — implemented | End-to-end verification, portability, opt-in measurement tools and deployment | All previous |

Each milestone has tasks and acceptance checks in [the implementation plan](implementation-plan.md). [Architecture and API decisions](architecture.md) define the server boundaries, credentials, snapshots and provider-specific protocol handling.

## Completion criteria

The GM can configure each requested provider, select a campaign model, override one NPC, and use the same voice conversation workflow from PC or phone. The correct model answers all accepted speakers in the campaign language; incomplete or obsolete output cannot reach speech. Existing LM Studio campaigns and saved history still work. Secret handling, migration, import/export and failure recovery are verified before deployment.

Actual cloud-model access and billable smoke tests require the user's configured API accounts. They are separate from deterministic automated tests and must be reported as pending if unavailable. Planning this feature does not make any cloud calls with the user's campaign or credentials.
