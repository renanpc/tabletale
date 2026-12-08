# Model configuration — MP-05

MP-05 implements the [approved screen designs](features/model-providers/configuration-design.md). The matching interface/backend are deployed as of 2026-12-04. See MP-06 verification (private local verification) and [release/setup/recovery](model-provider-release.md).

## Settings → AI models

Open **Settings → AI models**. Each provider has one compact row with its mode, configuration status and Configure button. Only one form opens at a time.

- **LM Studio / llama.cpp / Basalt / Ollama on this PC:** enter the PC's loopback server address and Save connection. This does not start a server or download a model. llama.cpp defaults to `http://127.0.0.1:8080`; enter the root address without `/v1`. See [llama.cpp setup](llama-cpp.md) and [Basalt setup](basalt.md). Basalt also defaults to the root address `http://127.0.0.1:8080`.
- **OpenAI / Claude / Ollama Cloud:** save the API key on the PC. Saved keys are write-only; Replace key and Remove saved key never retrieve the old value. An environment override takes precedence and is identified explicitly.
- **Ollama:** choose On this PC or Ollama Cloud. They use separate saved connections and credentials; the interface never silently converts one into the other.
- **Test connection:** metadata only, without campaign content or generation. A public Ollama hosted catalogue does not establish authentication or account access.
- **Test a reply:** collapsed by default. Choose an exact model ID and explicitly acknowledge possible cloud charges. The fixed neutral sample contains no NPC, campaign, history, roster or audio. A click makes one request with no automatic generation retry.

On a phone, the backend reports that key editing is unavailable. The screen says **Manage API keys on your PC** and omits the key input and cloud save action. Status, metadata checks and campaign/NPC selection remain available. No key is placed in browser storage, API responses, exports or normal settings.

## Campaigns → AI model

Use **AI model** on the campaign card. Select Provider and Model, then Save campaign. Model discovery is metadata-only. Refresh models updates the catalogue; Enter model ID supports new or account-specific IDs. Unavailable saved IDs remain visible rather than being replaced automatically.

Cloud choices show a [usage check](cloud-usage-availability.md) before Save. Exhausted or unverified access blocks saving. Ollama checks remaining balance without generation; OpenAI/Claude require an explicitly acknowledged small access test when no valid proof exists. No paid request is made just by choosing a provider/model. NPC inheritance is checked too.

Advanced contains the optional output limit and temperature only when the adapter supports it. Empty fields retain NPC/provider defaults. A cloud choice explains which permitted NPC text leaves the PC. Transcription, speaker recognition, reference audio and TTS remain local. The campaign language remains the only language setting.

## Edit NPC → AI model

Use **AI model** in the NPC editor. **Use campaign model** is checked for an inheriting NPC and shows the effective campaign model. Uncheck it to choose an override for this NPC. Save NPC updates only the model selection, not profile, voice, campaign language or other NPCs. Checking inheritance again removes the override.

Archived campaigns/NPCs show their choices but cannot save changes. Version conflicts retain the draft and offer Reload saved choice; changes are not silently overwritten. A missing connection opens its configuration and returns to the same draft.

## During conversation

The voice-first screen keeps the existing Start/Pause, GM/player shortcuts and independent speaker-recognition options. **Options** shows the frozen provider/model quietly and offers Configure model.

When a saved choice differs, **Pause and apply model** performs an acknowledged, version-checked model-only activation change. It keeps the same conversation and frozen profile/voice, stops stale playback, and preserves accepted words and recordings. It does not generate a greeting or replay input automatically. Normal Resume also checks the latest saved choice before reopening the microphone. A lost application acknowledgement is recovered from the exact retained command and server activation.

**History → Models used in this conversation → Model details** shows each recorded attempt's actual model/API mode, available usage and elapsed generation time. Missing values are labeled unknown. Legacy replies with no execution evidence are identified as such.

**Retry reply** keeps the original provider/model/options. **Retry with current model** displays the latest model/cloud disclosure for explicit confirmation and creates a separately audited attempt using the same saved input. Its old configuration and retry intent remain in the immutable attempt snapshot. Stale choices or attempts return a conflict before input/configuration changes, and duplicate command acknowledgements do not create extra attempts.

See [backend API semantics](model-provider-configuration.md), [cloud setup and limits](cloud-models.md), MP-05 evidence (private local verification) and completed release checks (private local verification).
