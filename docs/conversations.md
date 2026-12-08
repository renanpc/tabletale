# Conversations and safe character switching

For the current automatic listening, push-to-talk, transcript review, interruption and retry controls, see the [milestone-04 voice workspace guide](voice-workspace.md). This page describes the shared activation/history boundary.

Open a character's **Conversation** tab. Give a new conversation a title, then choose **New conversation** and **Resume conversation**. A saved conversation is selected without activating it; the active banner must identify the NPC and conversation before input is enabled. Activation itself generates no dialogue.

Type a scene or dialogue and choose **Send message**, use **Start listening** for automatic detection, hold **Hold to speak**, or choose **Record speech** and then **Send speech**. Recordings stop after 59 seconds. Choose **English** or **Português (Brasil)** in **Character profile → Conversation language**, save, then resume/reapply the conversation. The selected language controls recognition, NPC replies and speech, and is frozen for the activation. A character without an assigned voice works in text; configure its voice in **Character voice** to hear replies. Browsers may require pressing Play when autoplay is blocked.

Brazilian Portuguese uses cached multilingual Whisper Turbo recognition when the configured recognizer is English-only, and Chatterbox Multilingual (`language_id=pt`) for speech. Run `setup-portuguese.ps1` once to download public weights; inference is offline. Use a Brazilian Portuguese voice reference and Portuguese preview text for the accent. Existing profiles can remain in English; the NPC is instructed to answer in Brazilian Portuguese. Proper names stay intact. Voice presets remain independent of conversation language; one shared speech worker switches models and releases the previous model before loading another. Top-k applies only to English Turbo. Language can also be inherited from **Global response defaults**. This feature changes conversation language; interface labels retain their existing English text.

Selecting another NPC, leaving the Conversation tab, changing conversations, suspending or archiving stops playback and recording. An unfinished local recording is discarded when switching; it cannot be submitted to the new NPC. Saved dialogue, GM drafts and playback receipts remain with the previous conversation. Choose **Resume conversation** for the new NPC when ready. The roster stays available beside the workspace.

**Archive conversation** preserves history and disables input; select it and choose **Restore conversation** to use it again. **New conversation** gives an NPC a separate history without resetting its profile or voice. **Replay reply** explicitly plays an earlier clip within the currently acknowledged conversation. Earlier replies never autoplay merely because you resume or reconnect.

To remove old test chats, choose a **Saved conversation**, click **Delete conversation**, and confirm its title. Deletion permanently removes that conversation's transcript, drafts, attempts, recaps, recordings and unshared generated audio. Character profiles, voice presets, other chats, and existing exports/backups are kept. Deleting your active chat suspends its microphone and playback first. If a local worker is still processing it, wait and retry. A chat active in another tab must be suspended there. Conversations cited by campaign knowledge must be archived instead, so their immutable evidence stays available. Locked audio files are reported separately if disk cleanup cannot finish.

## Applying configuration

An activation freezes the current **published** profile revision, assigned voice revision, supported voice settings, response preferences and configured LM Studio model ID. Draft profiles do not apply implicitly. Use **Reapply saved configuration** or suspend/resume to capture newly published profile/voice settings at a safe boundary. Every earlier turn retains its own configuration. Shared voice edits do not mutate queued jobs.

The acknowledgement means the selection/configuration is accepted, not that all models are already warm. Whisper and TTS load lazily; the workspace shows the actual operation separately. LM Studio must already have the configured model loaded. The platform never creates or loads a separate language model per NPC, nor silently substitutes a different model.

## Cancellation and worker availability

The server maintains one authoritative activation generation. Each browser tab uses a stable client ID and increasing selection sequence; outdated requests cannot replace a newer selection. Switching invalidates the old activation before acknowledging the new one, even when the requested new configuration fails. Input and audio URLs are checked against current server ownership, character and conversation.

Language-model HTTP generation can be cancelled on switch. Already-running Whisper/CUDA operations remain occupied until the underlying operation actually finishes. Old results are discarded; cancelling an asyncio task is not treated as proof that a GPU became idle. The speech queue is bounded, and active speech precedes queued previews. At capacity, an active job can replace a queued preview. Running jobs are not preempted unsafely. Conversation and speech limits are configurable from 1–16 pending jobs; defaults are four each. Capacity excludes the executing job.

The workspace keeps generated text separate from browser-reported playback progress. A clip being generated or downloaded does not mark it heard. Interrupted playback records the furthest reported time; it is only marked complete after an end receipt near the clip duration. This is playback evidence, not confirmation that a physical speaker was audible or that an NPC's intended action happened.

## Connection loss and recovery

- Connection loss stops recording/playback and disables submission until a current server snapshot is received. Recovery does not autoplay historical clips.
- Every submitted utterance has a UUID command ID. If the response is lost, **Retry pending message** or **Retry recording submission** reuses that ID; the server returns the original turn instead of creating a second one. Reusing an ID with different content is rejected.
- Unconfirmed typed commands and local draft text survive a workspace/page reload in session storage. Their authoritative accepted turn is in SQLite. Reloaded retries retain the command ID, including after a new activation. The server does not automatically rerun incomplete turns.
- Pending recording bytes are retained only in the current browser workspace while retrying. Reloading discards that local retry buffer; any already-accepted recording/turn remains in server history. A new recording is a new explicit command, never an automatic resend.
- Page exit uses a keepalive suspension request and draft save. Normal edits are saved to SQLite after 400 ms; a local draft copy protects text if the connection disappears before that save.
- App restart preserves histories/configuration references/drafts, marks unfinished operations failed with a retry message, and starts inactive. Explicitly resume before speaking again.

For failed activation, correct the saved profile/voice/reference or restore an archived item and resume again. Empty, punctuation-only, truncated and token-limited LM Studio streams are errors with retained partial text. A failed synthesis leaves generated text visible. No automatic retry invents a second user turn.

## Local runtime and settings

LM Studio uses `/v1/chat/completions` with local conversation context; no native previous-response IDs are used. Only this character/conversation's turns enter the prompt. The current context is bounded to eight recent exchanges/8,000 history characters plus source-linked older excerpts under 4,000 characters. For voiced replies, only complete chunks confirmed played are included as NPC dialogue; unplayed text is not assumed heard. Original transcripts remain durable.

One local Faster-Whisper process handles recordings; one shared Chatterbox process handles all character speech and previews. On this machine the existing sibling Gundren Python environment and cached weights work unchanged. Whisper defaults to **CPU int8** to leave VRAM for the existing LM Studio model and TTS. The first recorded turn may take noticeably longer while loading the model. `[conversation]` settings are `transcription_model` (default `distil-large-v3`), `transcription_device` (`cpu`/`cuda`) and `queue_limit` (default 4). The existing `[speech]` timeout bounds worker operations; HTTP generation has a 120-second timeout.

`setup-speech.ps1` also installs the extra exact packages in requirements-transcription.lock. `-DownloadModels` explicitly caches both TTS and Whisper weights. Inference itself is offline for these models. The optional clean installer was syntax-checked; real verification used the existing tested environment. Raw accepted recordings remain under `data/assets/input-audio`; exports and derived-speech retention are available in the [portability panel](portability-and-recovery.md); input recording evidence remains retained. Stop only this app with `stop.ps1`, which verifies ownership and terminates its process tree; the prototype and LM Studio are separate services.

## API and handoff

The exact validated request bodies are in `/openapi.json`.

| Route | Purpose |
|---|---|
| `/api/characters/{id}/conversations` | List or create named conversations |
| `/api/conversations/{id}` | Version-checked rename/archive/restore (PUT) or permanent deletion (DELETE with `expected_version`) |
| `/api/conversations/{id}/turns` | Durable independent history |
| `/api/coordinator/activate` | Idempotent selection command and acknowledgement |
| `/api/coordinator/state?client_id=…&after=…` | Current owner snapshot, cursor, ordered events and actual worker state |
| `/api/activations/{id}/deactivate` | Guarded suspension and final draft save |
| `/api/activations/{id}/draft` | Save working GM text |
| `/api/activations/{id}/turns` | Idempotent typed submission |
| `/api/activations/{id}/audio-turns` | Idempotent raw recording, maximum 8 MiB / 60 seconds |
| `/api/activations/{id}/turns/{turn}/replay` | Explicitly re-envelope historical audio for this activation |
| `/api/activations/{id}/turns/{turn}/audio` | Current-scope audio access |
| `/api/activations/{id}/turns/{turn}/playback` | Monotonic per-chunk playback receipt |

Configuration, status, text and audio events carry activation, character, conversation and optional turn IDs plus globally increasing sequence numbers. Audio additionally carries a chunk ID, per-turn sequence, text association, duration and playback settings. The state snapshot is read in one SQLite transaction with its cursor. Event batches are capped at 200 with an explicit truncation flag; the complete snapshot remains authoritative, so reconnect does not depend on receiving every delta. Browser responses are rejected when they predate a newer local operation; audio must match every scope ID before playback.

Milestone 03 supplies the activation/history boundary; milestone 04 extends it with the complete voice workspace, reviewed recordings, same-activation interruption, immutable attempts, chunk continuation and source-linked context recaps. See the switching evidence (private local verification) and current workspace release audit (private local verification).
