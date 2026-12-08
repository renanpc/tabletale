# Development and operation — release 0.7.0

## Campaign workspace (schema 23)

The main UI is `frontend/src/CampaignApp.tsx`, re-exported by App. ConversationWorkspace retains the durable capture/recovery protocol and exposes imperative pause/reset controls. NpcEditor, PlayersWorkspace and CampaignNotes implement the simplified forms. `campaign_players.py` owns idempotent campaign-group adoption and atomic player/current-character edits. Migration 23 adds only the canonical campaign workspace flag; earlier migrations remain immutable.

Run `npm test` and `npm exec --no -- tsc --noEmit` in frontend. `npm run test:browser` (also test:design) starts an isolated temporary HTTP/SQLite host and builds into work, exercising the new application with deterministic model/media fixtures. It never writes to the actual library. `npm run test:design:live` is a read-only smoke using the current deployment report. Backend verification is `.venv\Scripts\python.exe -m pytest -q` from the project root.

The older e2e scripts retain their schema-22 navigation for historical fixture/release reproduction; test:browser:legacy runs the original workspace scenario and requires its separate fixture host. They have not been claimed as passing against the new navigation. Current design browser evidence covers the replacement navigation and voice/player/notes flow; backend/component suites retain protocol regression coverage.

## Requirements

Tested on Windows with Python 3.12.10, Node 24.14.0, and npm 11.9.0. Version hints are in .python-version and .node-version. Initial dependency installation requires internet access. Built application assets and the foundation runtime do not use CDNs or remote fonts.

## Setup and run

In PowerShell, from this project directory:

```powershell
.\setup.ps1
.\run.ps1
```

The application opens at http://127.0.0.1:3002. Use `run.ps1 -NoBrowser` to start without opening a browser. The original Gundren application remains on port 3001, and LM Studio remains on port 1234.

`setup.ps1` creates this project's virtual environment, installs exact backend versions from requirements.lock, installs frontend packages with npm ci, builds frontend assets, and creates settings.toml only when absent. It does not install CUDA, download model weights, load GPU engines, or modify the prototype.

Stop this application with Ctrl+C in its server terminal or:

```powershell
.\stop.ps1
```

The managed launcher waits for health before opening the browser, reuses its own ready instance, and refuses foreign occupied ports. Stop requests graceful shutdown and waits for the recorded Windows process identity; a bounded fallback targets only that owned tree. See [ownership and recovery](portability-and-recovery.md).

## Configuration

Edit settings.toml (copied from settings.example.toml). Relative data paths resolve against the project root, independently of the caller's working directory.

Environment overrides: RPG_DATA_DIR, RPG_HOST, RPG_PORT, RPG_LM_STUDIO_URL, RPG_LM_STUDIO_MODEL, RPG_SPEECH_PYTHON, RPG_SPEECH_DEVICE. Loopback addresses only are accepted in this milestone. No secrets are required. See the [voice guide](voices.md) for optional dedicated speech setup and `[speech]` settings.

The local data root contains platform.sqlite3, logs/platform.log, assets/portraits, assets/voice-references, assets/generated-audio, backups, and exports. Do not commit private runtime data.

## Frontend development

Run the backend in one terminal and, in another:

```powershell
cd frontend
npm run dev
```

Vite runs on http://127.0.0.1:5173 and proxies /api requests to port 3002. If changing the backend port, update the development proxy in vite.config.ts. Production uses one origin; build with npm run build and restart the backend after changes to static asset names.

The roster uses persisted UUID records. Save draft stores working edits, Publish revision records immutable profile history, and the editor guards unsaved navigation. See the [library guide](library.md). The Character voice tab stores references, versioned presets and assignments, and supports real local synthesis/replay. Leaving it stops playback and cancels pending preview output. The separate sound-check tone is generated locally.

## Backend layout

- backend/rpg_platform/config.py — validated settings and local data root.
- domain.py — frozen UUID-based entities, revisions, jobs, turn context, event/audio envelopes.
- ports.py — repository, inference, speech worker, queue, and coordinator protocols.
- library.py / library_api.py — transactional character/campaign repository and REST routes.
- library_models.py / templates.py — validated edit inputs, preference inheritance, and versioned starter templates.
- voice_assets.py / voice_store.py / voice_models.py / voice_api.py — validation, retained source/reference assets, revisioned presets, assignments, immutable jobs and REST routes.
- speech.py / speech_runtime.py — lazy serialized subprocess, bounded queue/conditioning cache, progress, cancellation and release.
- conversation_store.py / conversation_models.py / conversation_api.py — schema-5 histories, activations, idempotent commands, scoped ordered events and playback receipts.
- coordinator.py / turn_engines.py / transcription_runtime.py — cancellation-safe turn coordination, local LM Studio streaming and the serialized local Whisper process.
- workspace_store.py — reviewed recordings, immutable retry attempts, source-linked context recaps and individual speech-chunk receipts.
- frontend/src/audioCapture.ts / pcm.worklet.js — mono PCM capture, pre-roll and complete-utterance endpointing; workspace microphone settings/controls are in ConversationWorkspace.
- database.py — transactional consecutive migrations with checksums and rollback.
- engines.py — read-only LM Studio probe and observable readiness.
- app.py — lifecycle, API, static UI, request IDs, timings, and recovery.
- logging_config.py — bounded rotating logs without profile/transcript logging.
- tools/ — repeatable baseline collection outside the application runtime.
- tests/ and frontend/src/*.test.tsx — foundation, library and voice verification without GPU models.

## API

| Endpoint | Meaning |
|---|---|
| GET /api/health | Application/database liveness; 503 when database initialization or integrity fails |
| GET /api/readiness | Current engine states; speech loads lazily, transcription is not connected yet |
| POST /api/readiness/refresh | Start one deduplicated local discovery request; returns 202 and loading state |
| GET /api/contracts | Versioned domain JSON Schemas |
| GET /api/foundation | Actual feature availability and scope |
| GET /openapi.json | Local HTTP API schema |

Readiness states are unavailable, loading, ready, and failed. Speech/transcription load lazily; conversation_enabled reports whether the configured language model is available for typed turns. Activation acknowledgement and actual operation status remain distinct. The LM Studio probe lists actual loaded instances, does not load/unload models, and never substitutes a different model for a requested identifier. See the [conversation guide](conversations.md) for its API, queue and recovery contracts.

Swagger/ReDoc CDN pages are disabled so the built runtime has no external UI dependency.

## Database and dependencies

Migrations are applied in one BEGIN IMMEDIATE transaction. Consecutive versions, applied checksums, newer databases, failed SQL, and concurrent initialization are checked. Migration 3 adds the persistent library, 4 adds independent voices/previews, and 5 adds durable conversations/coordinator state without changing earlier migrations. See [library details](library.md), [voice storage](voices.md) and [conversations](conversations.md).

Use rollback journaling (DELETE) on the bundled SQLite 3.49.1. Do not enable WAL until a runtime with the upstream WAL-reset fix is verified. This records a deliberate deviation from the proposed architecture, not a silent dependency upgrade. [SQLite release notice](https://sqlite.org/news.html), [upstream WAL documentation](https://www.sqlite.org/wal.html).

requirements.lock pins the platform Python environment (including CPU audio validation); pyproject.toml declares application dependencies; frontend/package-lock.json locks the frontend tree. GPU packages remain separate. requirements-speech.lock and setup-speech.ps1 record the tested speech interpreter combination. See [speech runtime limitations](voices.md).

## Verify

```powershell
.\verify.ps1
```

This runs backend tests, frontend interaction/endpointing tests, strict TypeScript checks, and a production build. API tests use temporary data and mocked engines/transport failures. No GPU or running LM Studio is required for this suite. Optional real sustained sessions, restored-library speech and headless browser checks are described in the [workspace guide](voice-workspace.md). Playwright 1.65.1 is pinned as a development-only dependency; browser checks use installed Chrome without touching the user's normal profile.

Schema 6 adds reviewed recordings, original/corrected transcripts, immutable reply attempts, speech chunks/receipts and immutable source-linked recaps. Existing migrations remain unchanged. The initial Qwen-compatible context uses one initial system message, eight recent exchanges/8,000 history characters, and older extractive excerpts under 4,000 characters; original records remain intact. The app can publish/apply profile drafts explicitly at a new activation boundary.

## Repeat the reference baseline

```powershell
.\.venv\Scripts\python.exe tools\collect_baseline.py --components --output docs\reports\prototype-baseline.json
```

The optional component measurements use the prototype's existing virtual environment and cached weights in separate short-lived processes, one component at a time. The tool reads prototype code/reference audio, does not restart its server, and refuses component measurements with less than 3500 MiB free VRAM. LM Studio requests use the already-loaded model. This threshold is a guard, not a guarantee of future GPU availability.

Use a quiet machine. Review the method and sample count before comparing results. Cold means fresh-process model initialization with cached weights; it does not mean a reboot, cleared OS cache, model download, or cold LM Studio load.


## Campaign knowledge and release operations

Schema 7 adds campaign scene cursors and immutable knowledge revisions; schema 8 adds atomic package-import receipts. KnowledgeStore filters approval, timeline and recipients in the accepted turn transaction. Portability validates records/assets and remaps structured identities, including audio envelopes, before inserting an independent campaign. Backups use reserved writes and SQLite backup with asset capture. New maintenance routes expose runtime settings, diagnostics, package preview/apply, backup/restore and derived-audio cleanup. See [knowledge](campaign-knowledge.md), [portability/recovery](portability-and-recovery.md) and the release audit (private local verification).

New real checks: `python -m tools.verify_campaign_release_live`, `python -m tools.measure_release_engines`, `node frontend/e2e/campaign-release.mjs` against the isolated browser host, and `node frontend/e2e/release-production.mjs` for read-only production smoke. `python -m tools.build_release` creates the local source/UI bundle and dependency/model/source manifest. These use local fixtures described in the reports; model-free checks remain `verify.ps1`.
