# TableTale

**Bring your campaign's characters into the conversation.**

**License:** [Apache License 2.0](LICENSE).

TableTale is a local-first tabletop RPG companion for game masters. Create campaigns, give each NPC a personality, history, intentions and voice, then talk to them as the GM or as a player character. Switch between NPCs while keeping their profiles, knowledge and conversation histories separate.

The current application focuses on campaign organization and voice-enabled NPC roleplay. It runs on your Windows PC with a browser interface. Text generation can use your own local model or a supported cloud provider; transcription, NPC speech and player voice recognition run locally.

> **Status:** actively developed, Windows-first software. Current application version: **0.7.0**; database schema: **28**. Voice recognition and expressive speech are experimental and depend on recordings, room conditions and hardware. This is not yet a hosted multiplayer virtual tabletop.

![TableTale campaign workspace](docs/assets/tabletale-workspace.png)

*Demonstration workspace with synthetic data. No personal campaigns or recordings are distributed.*

## Contents

- [Features](#features)
- [How conversations work](#how-conversations-work)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Your first campaign](#your-first-campaign)
- [Writing an NPC profile](#writing-an-npc-profile)
- [Text models and providers](#text-models-and-providers)
- [NPC voices](#npc-voices)
- [Player identification](#player-identification)
- [Languages](#languages)
- [Privacy, storage and backups](#privacy-storage-and-backups)
- [Phone and local-network access](#phone-and-local-network-access)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Development and verification](#development-and-verification)
- [Architecture](#architecture)
- [Roadmap](#roadmap)
- [Documentation](#documentation)
- [Name and compatibility](#name-and-compatibility)
- [Licensing and acknowledgments](#licensing-and-acknowledgments)

## Features

| Area | Available today |
| --- | --- |
| Campaigns | Create, edit, archive, export and delete campaigns; choose one campaign language and a default text model. |
| NPCs | Independent personality, history, intentions, portraits, profile revisions, voices and conversations. Duplicate characters without coupling their subsequent edits. |
| Voice conversation | Start from an NPC card or the Play control beside its name; pause/resume from the conversation or header. NPCs start silently and wait for your scene or dialogue. |
| Speaker shortcuts | Click **GM** or a campaign player's name to skip recognition and explicitly choose who is speaking. |
| Automatic recognition | Identify enrolled people from a shared room microphone, with separate single-speaker and multiple-speaker options. Review uncertain results. |
| Multiple speakers | Attribute consecutive speakers in a recording and review detected overlap. Ambiguous or overlapping speech can require correction before submission. |
| Knowledge and memory | Separate GM-only facts from NPC-accessible knowledge; approve facts, control recipients/timeline and preserve correction sources. |
| Fictional acquaintance | Keep the private player-to-character mapping separate from the names each NPC has actually learned through introductions. |
| Text models | LM Studio, llama.cpp, Basalt, Ollama local/cloud, OpenAI and Anthropic Claude; campaign defaults and NPC overrides. |
| Local speech | Ready-made Kokoro voices, Qwen3-TTS cloning and Chatterbox; independent per-NPC preview and configuration. |
| Expression | A single default-on **Automatic voice expression** checkbox per NPC enables experimental Qwen delivery directions. |
| Recovery | Retain captured speech, accepted inputs, reply attempts, playback receipts and interrupted output for review, retry or continuation. |
| Portability | Campaign/character packages, complete backups, restoration into a separate directory and previewed generated-audio cleanup. |

Many NPCs can be configured at once. One NPC conversation is actively controlled at a time; shared inference workers avoid loading a separate speech model for every character. Switching NPCs cancels obsolete output and preserves the previous character's history.

## How conversations work

```mermaid
flowchart TD
    A[GM or player speaks] --> B[Browser records microphone audio]
    B --> C[Local Whisper transcription]
    B --> D[Optional local speaker recognition]
    C --> E[Attributed input or compact review]
    D --> E
    E --> F[NPC profile, permitted knowledge and history]
    F --> G[Selected local or cloud text model]
    G --> H[Clean reply text and optional delivery metadata]
    H --> I[Local text-to-speech]
    I --> J[Buffered browser playback]
    J --> K[Saved history and playback receipts]
```

The GM establishes the scene and resolves outcomes. NPCs describe their own speech and intended actions; they should not control other characters or decide whether their own attempts succeed.

Selecting an NPC does not generate an automatic greeting. Describe the scene, speak in character or use **Type instead**. Feedback shows listening, identifying, thinking and speaking states. **Pause** retains the conversation; opening another NPC switches the active character.

Shared-room capture pauses while the NPC speaks to reduce echo. This is not unrestricted full-duplex room diarization or simultaneous conversation among several AI NPCs.

## Requirements

| Component | Requirement / guidance |
| --- | --- |
| Operating system | Windows 10/11 is the development target. Linux/macOS setup has not been qualified. |
| Python | Python **3.12**; `.python-version` records the tested patch version. |
| Node.js | Node **24** and npm; `.node-version` records the tested version. |
| Browser | Microphone and Web Audio support. Development browser tests use Chrome. |
| Text generation | Running supported local model server, or supported cloud account/API key. Models are not bundled. |
| Voice | Microphone, headphones/speakers and optional local speech/transcription runtimes. Headphones reduce echo. |
| GPU | NVIDIA CUDA is the tested path for optimized Qwen cloning and Chatterbox. Kokoro uses CPU inference. Typed conversations do not require optional speech runtimes. |
| Storage/memory | Space for separate Python environments, weights, recordings and backups. RAM/VRAM requirements depend on the selected models; no universal minimum is established. |
| Internet | Initial dependency/model downloads and selected cloud services. Prepared local inference can operate offline. |

Text generation, transcription and synthesis compete for resources if placed on the same GPU. Default transcription runs on CPU to leave GPU memory available. Cold model loading is slower than warm turns.

## Quick start

### Install and run

Open PowerShell with Git, Python 3.12 and Node.js available:

```powershell
git clone https://github.com/renanpc/tabletale.git
cd tabletale
py -3.12 -m venv .venv
.\setup.ps1
.\run.ps1
```

Open [http://127.0.0.1:3002](http://127.0.0.1:3002).

`setup.ps1` installs pinned application dependencies, installs/builds the frontend and copies the example settings only if `settings.toml` is absent. It does **not** install GPU speech models or provide a text-generation model. You can connect a text provider and use typed conversations before installing voice components.

If PowerShell blocks a local script, review its contents and use a process-scoped policy for the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### Connect a text model

1. Start the local server and load a model, or obtain your cloud provider's API key.
2. Open **Settings → AI models** and configure the provider.
3. Test the connection and choose an available model. A model list alone does not establish usable account quota or credit.
4. Choose the campaign default through **Campaigns → AI model**. An NPC inherits it or uses an explicit override under **Edit NPC → AI model**.

TableTale does not start, download, replace or unload models managed by external servers. Enter the server root address where requested rather than appending a guessed chat endpoint. See [provider configuration](docs/model-provider-configuration.md).

### Add local voice components

Install the tested CUDA-oriented speech/transcription environment and cache its models:

```powershell
.\setup-speech.ps1 -DownloadModels
```

This includes local Faster-Whisper. Install additional synthesis/recognition components as needed:

```powershell
.\setup-fast-portuguese.ps1  # Kokoro ready-made voices
.\setup-qwen-tts.ps1        # Optimized Qwen3-TTS 0.6B Base cloning
.\setup-speaker.ps1         # Default ResNet34 speaker recognition
.\setup-ecapa.ps1           # Optional SpeechBrain ECAPA alternative
```

Qwen can also be installed from its **Set up model** button. `setup-portuguese.ps1` caches Chatterbox multilingual weights. Optional segmentation uses `setup-speaker.ps1 -Segmentation`; separation models use `setup-separation.ps1`. See [multi-speaker setup](docs/multi-speaker-conversations.md).

These scripts download third-party dependencies and weights and may take time and disk space. Models load when requested, not once per NPC. See [voice setup](docs/voices.md) for missing-model errors and runtime details.

### Stop or restart

```powershell
.\stop.ps1
.\run.ps1 -NoBrowser
```

The managed launcher checks readiness, reuses its own ready instance and refuses unrelated occupied ports. Shutdown targets its owned workers and leaves external model servers running.

## Your first campaign

1. Create a campaign and choose **English** or **Português brasileiro**.
2. Add an NPC with a name, personality, history, knowledge and immediate intentions.
3. Choose the campaign's text model and optionally override it for this NPC.
4. Open compact voice configuration, select an engine and voice/sample, then **Preview voice → Save voice**.
5. Optionally add campaign players and enroll their actual voices under **Players**.
6. Click the NPC card or hover its menu name and press Play.
7. Use **Start conversation** for automatic identification, or a **GM/player** shortcut for explicit attribution.
8. Allow microphone access and describe the scene or begin the dialogue. **Pause/Resume** controls the same conversation.

The speaker card shows which player/character was identified. A compact correction flow appears when attribution is uncertain. **Show conversation** reveals the transcript; named histories and conversation management are under **History**.

Profile, voice and model choices are frozen for accepted work. Resume/reapply after editing them to activate the new configuration. Saved replies retain their original provenance.

## Writing an NPC profile

The profile is one editable text field. Optional headings help distinguish long-term facts from immediate intentions:

```text
IDENTITY AND PERSONALITY
Mira Ashbrook, a practical river trader. Friendly, observant and slow to trust.
Speaks naturally, with dry humor and a preference for concrete answers.

HISTORY AND RELATIONSHIPS
Has worked the river route for ten years. Owes the ferrymaster a favor.

KNOWLEDGE AND SECRETS
Knows which crossings are damaged. Does not know who attacked the convoy.
Conceals that one shipment belongs to her estranged brother.

CURRENT INTENTIONS
Hire reliable escorts for tomorrow's crossing. Explain the job and negotiate
fairly, but respond to visitors instead of repeating the offer every turn.

CURRENT SITUATION
The GM will establish the scene and who is present.

ROLEPLAYING AND RESPONSE STYLE
Remain silent until addressed or the GM prompts an action.
Use concise, varied replies with enough detail to feel like a person.
Describe your own intentions; let the GM resolve outcomes and other people.
```

Separate secrets, suspicions and established facts. State goals and boundaries clearly. A goal guides the character without forcing every reply back to the same sales pitch. The [knowledge guide](docs/campaign-knowledge.md) explains approved facts, recipients and timeline controls.

## Text models and providers

| Provider | Mode | What you supply |
| --- | --- | --- |
| LM Studio | Local | Loaded model and local HTTP server. |
| llama.cpp | Local | Running `llama-server`, model and endpoint. |
| Basalt | Local | Running Basalt server and available model. |
| Ollama | Local | Local instance and installed model. |
| Ollama | Cloud | Supported hosted model and account credential. |
| OpenAI | Cloud | API key, model access and usable account quota. |
| Anthropic Claude | Cloud | API key, model access and usable account quota. |

Application defaults, campaign selection and NPC overrides are supported. Changes apply at a new conversation configuration boundary. Failed replies retain their original selection unless explicitly retried with the current model. No silent provider substitution occurs.

Cloud generation can incur charges. Connection status cannot guarantee future credit or rate-limit availability. Keys are entered on the PC and stored in Windows Credential Manager, or supplied through documented server environment variables. They are not ordinary SQLite/settings values or editable through the phone bridge.

**Qwen text models and Qwen3-TTS are separate.** A Qwen text model in Basalt or LM Studio writes the response. Qwen3-TTS 0.6B Base, if selected for that NPC, reads the dialogue locally.

Guides: [provider configuration](docs/model-provider-configuration.md), [cloud models](docs/cloud-models.md), [llama.cpp](docs/llama-cpp.md), [Basalt](docs/basalt.md), [Ollama local](docs/ollama-local.md), [usage checks](docs/cloud-usage-availability.md).

## NPC voices

| Engine | Source | Notes |
| --- | --- | --- |
| Kokoro | Ready-made voices | Fast local CPU synthesis. Brazilian Portuguese: Santa, Alex and Dora; English choices are also available. |
| Qwen3-TTS 0.6B Base | Recording and matching transcript | Cloned voice, optimized CUDA inference and continuous buffered conversation playback. |
| Chatterbox | Recording | English Turbo and Portuguese multilingual paths, with different latency/voice characteristics. |

Use a clean 10–30 second recording of one speaker for cloning. Qwen's **Words in the sample** is filled by local transcription; correct it to match the recording. Preview before saving. Changing engines retains the reference instead of substituting another character's voice. Volume and speaking speed are under **More options**.

**Automatic voice expression** is one NPC checkbox, enabled by default. On the supported fast CUDA Qwen path, the existing text-generation request chooses neutral, warm, curious, impatient, worried or whispered delivery. The app maps it to a bounded synthesis instruction; labels and JSON are not spoken. Other engines retain normal delivery. One tone is kept throughout a reply's continuous stream.

Expression on the Base cloning model remains experimental. Directions can be subtle or vary with the reference/language; this is not a studio-acting guarantee. Neutral adds no extra direction, and the Brazilian Portuguese question cue is preserved. No other model is downloaded or silently selected.

Speech jobs retain immutable voice/reference snapshots, and playback records what was heard. Buffered streaming preserves generated audio through the final tail. Performance depends on resources, reference and reply length. See [voices](docs/voices.md).

## Player identification

Players belong to the campaign. Add each real player and fictional character, then collect separate enrollment samples with consent. Use the actual people and microphone setup: different accents or character voices performed by one person do not create reliably distinct physical speakers.

- **GM/player buttons:** skip recognition and explicitly attribute subsequent speech.
- **General Start conversation:** uses automatic mode and this campaign/browser's recognition preferences.
- **Single speaker / Multiple speakers:** independently enable automatic recognition for those cases. Uncertain speech still needs review.
- **Try recognition / room checks:** inspect saved voices and room performance; success does not establish reliable matching for every short reply.

The default recognizer is ResNet34 through a local runtime. CAM++ and SpeechBrain ECAPA-TDNN are alternatives with separate artifacts/runtime requirements. Duration-aware checks use the complete turn and shorter windows to help reject contradictory speakers. Very short, noisy, overlapping or similar voices can remain uncertain; explicit shortcuts remain available.

Private attribution is separate from fictional knowledge. The GM can see **Alex → Rowan**, while the NPC may know only an unnamed traveler until Rowan introduces themself. Identifying a physical speaker does not automatically teach every NPC the player's or character's name.

See [enrollment](docs/speaker-enrollment.md), [recognizer models](docs/speaker-recognition-models.md), [short answers](docs/short-answers.md), [multi-speaker review](docs/multi-speaker-conversations.md) and [acquaintance](docs/npc-acquaintance.md).

## Languages

English and Brazilian Portuguese are configured **per campaign**. Listening, replies, NPC speech and guided voice setup inherit the choice. There is no separate per-NPC voice language selector. Change campaign language, then resume; saved history keeps its original configuration.

The text model and speech runtime must support the campaign language. Voices differ in accent, intelligibility and question delivery; a recording alone does not guarantee a particular accent.

## Privacy, storage and backups

| Data | Handling |
| --- | --- |
| Campaigns, profiles, knowledge, histories and job records | SQLite under the configured local data directory. |
| References, captures, voiceprints and generated speech | Local assets/records; biometric samples are not public fixtures. |
| Browser recovery | Local browser storage retains pending captures/preferences where applicable. |
| Cloud requests | Permitted NPC text context goes to the selected cloud provider. |
| Keys | Windows Credential Manager or server environment overrides. |
| Backups/exports | Local packages, potentially containing private text/audio and explicitly included biometric data. |

**Local-first does not make every configuration offline.** Cloud text generation sends its request context to that service. This pipeline does not upload microphone recordings, reference audio or voiceprints to the text provider. Transcription, recognition and synthesis remain local. Provider policies still apply to submitted text.

Use complete backups: a database alone omits its referenced audio/images. Restore into a separate directory and verify before changing the data directory. Preview generated-audio cleanup. Full campaign deletion is available; read its impact and confirmation before deleting.

The source repository excludes actual settings, credentials, data, recordings, biometric artifacts, weights, certificates, logs, local release bundles and machine-specific reports. Public demos/tests use synthetic fixtures. See [portability](docs/portability-and-recovery.md).

## Phone and local-network access

The backend binds to loopback by default. Desktop microphone capture works on localhost. A phone requires trusted **HTTPS**; opening a plain HTTP LAN address does not provide equivalent microphone access.

The development bridge in `tools/lan_phone.py` expects a locally generated session/certificate under ignored `work/lan-phone`. It uses a private setup link/cookie and restricts forwarded requests. Certificates, session tokens and firewall configuration are deliberately not distributed. This is a development facility, not one-click hosting or production internet authentication.

Use a trusted local network and keep the setup link private. A new clone needs its own certificate/session setup and cannot reuse the developer's connection details. Remote multiplayer accounts, video calling and internet hosting are future work.

## Configuration

`setup.ps1` copies [settings.example.toml](settings.example.toml) to ignored `settings.toml`. Relative data paths resolve against the project root.

```toml
[app]
host = "127.0.0.1"
port = 3002
data_dir = "data"

[speech]
device = "cuda"
qwen_backend = "fast"
qwen_streaming = true

[conversation]
transcription_model = "distil-large-v3"
transcription_device = "cpu"

[speaker]
model = "resnet34"
```

This is a partial example; retain the remaining template settings. Configure provider connections/defaults in the interface rather than assuming legacy LM Studio fields select every provider.

Environment overrides retain `RPG_` for compatibility: examples include `RPG_DATA_DIR`, `RPG_PORT`, `RPG_SPEECH_PYTHON`, `RPG_SPEECH_DEVICE`, `RPG_QWEN_BACKEND` and `RPG_SPEAKER_PYTHON`. Cloud keys may use `RPG_OPENAI_API_KEY`, `RPG_ANTHROPIC_API_KEY` and `RPG_OLLAMA_API_KEY`. Never commit keys or include them in issue reports.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| NPC cannot answer | Configure a reachable text provider, load the local model externally and select its exact available identifier. Inspect the displayed provider error. |
| Failed turn after a model change | Resume/apply the new configuration; explicitly use **Retry with current model** to move an old failed input. |
| Text but no voice | Save a voice assignment; install its runtime/weights; check preparation, volume and autoplay permission. Use Play/Resume if needed. |
| No microphone | Grant permission, check input device and another tab's ownership; use localhost or trusted HTTPS. |
| Wrong/unknown player | Enroll each actual person, check room/microphone consistency and review uncertain audio. Use a named shortcut when needed. |
| Too many small speech fragments | Check current version, endpointing and complete-turn recognition; do not enroll one person's imitations as distinct people. |
| Slow voice | Distinguish cold loading, full generation and first audio; check contention with the text model. Kokoro offers ready-made voices without cloning. |
| GPU memory failure | Free resources or choose a lighter setup, then explicitly retry. No hidden model fallback occurs. |
| Phone cannot connect/capture | Check trusted HTTPS, private setup session, network reachability and firewall. |
| Port occupied | Launcher will not stop an unrelated process; use owned shutdown or another valid port. |
| Schema mismatch | Back up before updates. Do not open a newer database with an older app; restore a matching backup separately. |

Issue reports should include version, language, provider/model, voice engine and concise reproduction steps. Remove secrets, real recordings, voiceprints and private campaign text.

## Development and verification

```powershell
.\verify.ps1
```

This runs backend tests, frontend tests, TypeScript checks and a production build. Core tests use temporary databases and model/transport fixtures; no private campaigns, loaded GPU model or billable cloud requests are required.

Frontend development, with the backend running separately:

```powershell
cd frontend
npm.cmd run dev
```

Vite serves `127.0.0.1:5173` and proxies API requests to the development backend port. Production serves `frontend/dist` through FastAPI.

Optional isolated browser checks:

```powershell
cd frontend
npm.cmd run test:browser
npm.cmd run test:quick-start
```

These use Playwright and local Chrome. Historical end-to-end/benchmark scripts may target older layouts or require private local fixtures; they are not interchangeable with the current suite. Native inference, emotion perception, real-room recognition, echo and physical-phone audio require separate validation. Synthetic tests do not establish recognition accuracy.

The last expression-feature verification passed 843 distinct backend tests and 152 frontend tests plus isolated browser/native checks. These are dated development results, not a substitute for testing the current tree. Machine-specific reports remain local and are intentionally excluded from public source.

See [contribution guidance](CONTRIBUTING.md) before sharing code or diagnostics.

## Architecture

| Layer | Responsibility |
| --- | --- |
| React / TypeScript / Vite | Campaign workspace, NPC editing, voice configuration, speaker feedback and recovery. |
| Browser audio | PCM capture, endpointing, durable outbox, continuous buffered playback and receipts. |
| FastAPI / Pydantic | Local API, validated commands, lifecycle and readiness. |
| SQLite / assets | Immutable revisions, attribution, histories, source evidence and content-addressed references. |
| Coordinator | Bounded queues, cancellation, switching, attempt provenance and safe publication of results. |
| Provider adapters | Local/cloud model protocols and completion validation without hidden substitutions. |
| Local workers | Whisper, speaker analysis and selected speech engine, isolated from the app environment. |

```text
backend/rpg_platform/   API, storage, providers, coordination and runtimes
frontend/src/          Campaign UI, forms, capture and playback
frontend/e2e/          Isolated browser scenarios
models/                Downloaded weights (ignored)
data/                  Private library and assets (ignored)
docs/                  User guides, architecture and historical plans
tests/                 Backend regressions
tools/                 Setup, fixtures, benchmarks and utilities
setup*.ps1             Optional runtime installation
run.ps1 / stop.ps1     Managed lifecycle
verify.ps1             Core verification
```

The internal Python module remains `rpg_platform`; direct development startup uses `python -m rpg_platform`. The public product/package is TableTale. See [development](docs/development.md) and [architecture](docs/architecture.md).

## Roadmap

Current roleplay is largely system-agnostic: profiles, intentions and knowledge are editable text. There is not yet a configurable rules engine, validated system-specific character-sheet schema or automatic rules adjudication.

Future platform direction includes:

- Configurable RPG systems and system-specific character data.
- Player-owned character management with GM visibility and access controls.
- Online campaigns, accounts and invitations.
- Video/audio calls with participant-based attribution.
- Maps, scene/location reveal and fog of war.
- Broader GM assistance grounded in permitted campaign/character information.
- Potential Discord integration after the online architecture is established.

These are planning directions, not features available by running today's source. Historical milestone documents contain proposals and open qualification gates; current feature descriptions above take precedence over outdated plans.

## Documentation

- [Application guide](docs/application-guide.md)
- [Character library](docs/library.md)
- [Voices](docs/voices.md)
- [Conversations and recovery](docs/conversations.md)
- [Campaign knowledge](docs/campaign-knowledge.md)
- [Player enrollment](docs/speaker-enrollment.md)
- [Speaker models](docs/speaker-recognition-models.md)
- [Multi-speaker conversations](docs/multi-speaker-conversations.md)
- [Provider configuration](docs/model-provider-configuration.md)
- [Cloud models](docs/cloud-models.md)
- [Portability](docs/portability-and-recovery.md)
- [Development](docs/development.md)
- [Architecture](docs/architecture.md)

## Name and compatibility

TableTale was developed under the working name **RPG Platform**. Internal module names, environment variables, API/application identifiers, browser storage keys, credential namespaces and package formats retain older names to preserve installations. Visible application branding and the public repository use TableTale. No campaign or biometric migration is needed just to adopt the name.

Existing users should retain their data directory/private settings, back up before updating, and use managed shutdown/start. Independently moving an installed directory can require rebuilding virtual environments and changing absolute paths; adopting the branding does not require that move.

## Licensing and acknowledgments

TableTale's original source code and documentation are licensed under the **[Apache License, Version 2.0](LICENSE)**. Copyright 2026 renanpc and TableTale contributors. See [NOTICE](NOTICE) for project attribution.

Commercial use, modification and redistribution are permitted subject to the license's conditions, including preserving required notices. The software is provided without warranties as described in the license.

Third-party dependencies, model weights, voice assets and published RPG material retain their own terms. They are not relicensed by TableTale's Apache 2.0 license. Model weights are downloaded separately; personal campaign data and uploaded recordings are not part of this source distribution.

TableTale builds on React, Vite, FastAPI, Pydantic, SQLite, Faster-Whisper, Sherpa-ONNX speaker tooling, SpeechBrain, Kokoro, Qwen3-TTS and Chatterbox, alongside supported model providers. Consult pinned dependency files and upstream projects for exact components and terms.

Starter examples may refer to published settings, including a Gundren Rockseeker template. Those settings/names belong to their owners; TableTale is not affiliated with or endorsed by their publishers. Supply campaign material and recordings you are entitled to use and share. Personal libraries and recordings are not part of this source repository.
