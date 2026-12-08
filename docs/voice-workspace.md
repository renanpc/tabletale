# Local voice conversation workspace — milestone 04

This is the first usable multi-character voice release. Profiles, voices, original/corrected speech transcripts, conversations, reply attempts, speech clips and playback progress stay on this computer. Approved campaign knowledge and explicit memory review are available in [Campaign knowledge & memory](campaign-knowledge.md); portability and recovery are described in the [release guide](portability-and-recovery.md).

## Start a session

1. Open the platform at http://127.0.0.1:3002. Select/create a campaign and character. Configure its profile and a voice in the two editor tabs.
2. Open **Conversation** and click **Start conversation** in the Voice input section. It starts the selected saved scene, or creates one if none exists. You can also create/select a named scene and choose **Resume conversation**. Wait for the active banner to show the NPC and prepared engines. The first activation loads the cached local models; later NPCs share them. Nothing greets or speaks automatically.
3. Establish the scene by typing or choose a voice input mode. Microphone access starts only when you request it.

| Input | Operation |
|---|---|
| Automatic voice detection | Choose the mode and press **Start listening**. Speak every sentence, then pause for the configured time. **Send speech** finishes the utterance explicitly. Listening continues after processing the turn. |
| Push to talk | Choose the mode and hold **Hold to speak**, using the pointer or Space/Enter on the focused button. Release to send the entire recording. |
| Manual recording | Press **Record speech**, finish every sentence, then **Send speech**. |
| Typed | Enter a scene/dialogue and press **Send message**. This also interrupts pending NPC output when needed. |

Maximum utterance length is 59 seconds. Incoming audio accepts at most 8 MiB/60 seconds. **Character profile → Conversation language** selects English or **Português (Brasil)** for recognition, NPC replies and speech. Save and resume/reapply after changing it. Run `setup-portuguese.ps1` once to cache multilingual weights. Automatic capture uses mono 24 kHz PCM through a local AudioWorklet; manual/push-to-talk use the browser's MediaRecorder. Unsupported or denied microphone access reports an error and leaves typed input available.

Use headphones for barge-in. **Allow speaking to interrupt the NPC** stops playback at detected speech onset and invalidates pending old output. The new recording continues through sentence pauses; the whole transcript is submitted together. With interruption disabled, automatic capture pauses while the NPC is generating/playing. You can still stop playback explicitly.

**Sentence pause** defaults to 1.8 seconds (configurable 0.6–3.5). Increase it if you pause between sentences. The speech threshold controls sensitivity; lower values detect quieter speech but may react to room noise. Automatic detection retains 400 ms of pre-roll and requires a sustained onset, helping preserve the beginning of your utterance. Input mode, threshold, pause, interruption and review preferences are saved in this browser. Listening itself never resumes automatically after startup/navigation.

**Stop microphone** releases capture tracks and keeps NPC playback independent. **Stop playback** interrupts pending speech output and leaves the generated text in history. Changing NPC, conversation or editor tab stops both recording and playback and suspends the old activation.

## Review and correct speech

Enable **Review and correct transcripts before sending** before recording. Recognition creates a durable recording draft, with the original recognized text shown separately. Edit **Corrected transcript**, then choose **Send transcript**. Without review, the complete recognized transcript is submitted automatically after transcription.

The original recognition and accepted correction are retained independently. Recordings are identified by stable UUIDs, and acceptance uses the recording itself as the server idempotency key. A lost response or repeated Submit cannot create another user turn. Corrected drafts and command IDs survive a browser refresh in session storage, while accepted turns and original recordings are stored in SQLite/files. A saved review draft can be resumed within the same character/conversation after reactivation. **Discard recording** preserves conversation history and removes that draft from the active review queue.

An interrupted recording due to navigation is discarded before submission. Hardware/capture failure stops the microphone and reports recovery; it does not silently submit a broken partial recording.

## Replies, continuation and playback

Text streams into the history while the language model works. The model must finish a meaningful reply with a valid completion reason: punctuation-only, empty, truncated and token-limited streams are errors. Partial text remains visible on failure.

After valid generation, speech is split at sentence/word boundaries into contiguous spans of at most 280 characters. Chunks are generated in sequence and become playable as each finishes. The browser queues every continuation and starts the next one automatically; it does not replace currently playing audio when later chunks arrive. Each envelope records the NPC, conversation, activation, turn, attempt, chunk ID, sequence and original-text range.

For lower first-audio latency, complete sentences are sent to speech separately rather than grouping the entire short reply into one clip. Very short interjections stay with the next sentence, and common titles/initials are not treated as sentence endings. All original text spans and completion/playback checks remain intact.

Generated text is separate from browser playback receipts. A reply is marked fully played only when every chunk has an actual end receipt. Stopping or interrupting midway keeps partial progress; unplayed text is not labelled heard. NPC utterances and intentions are never treated as GM-resolved action outcomes. Playback receipts describe browser activity, not proof that a physical speaker was audible.

**Replay reply** explicitly queues all saved chunks for the acknowledged conversation. Resuming, reconnecting or reloading never auto-replays historical audio. If the browser blocks playback, use the native Play button or **Retry playback**. If an audio file has disappeared, the turn becomes recoverable and **Retry reply** can regenerate it.

## Recovery and applying profiles

- **Retry reply** reuses the same user turn with an incremented attempt. Earlier generated text, errors, configuration and clips remain recorded; it does not duplicate your utterance. The retry uses that turn's saved profile/voice settings.
- **Retry pending message**, **Retry recording submission** and **Send transcript** reuse stable IDs after uncertain network results. Original accepted turns are returned instead of duplicated.
- **Prepare / recover engines** checks the configured loaded LM Studio model, prepares local Whisper and the shared speech model, and reports the actual loading/failure stages. If a worker exits, its readiness becomes failed rather than remaining falsely ready. Preparation retains the occupied operation and only the newest waiting selection.
- Local worker operations time out; the supervised process is terminated on timeout and can be prepared again. Language generation also has a bounded timeout. Missing assets, silent/invalid recordings, connection loss and incomplete streams produce terminal errors and relevant retry controls.
- Connection loss stops microphone/playback and disables submission until a current snapshot is acknowledged. A server restart preserves histories/drafts/revisions, marks unfinished work failed and starts inactive. Resume explicitly.
- Publishing/editing a profile does not mutate earlier turns or a running activation. **Reapply saved configuration** creates a new activation from published settings. If a character has a saved profile draft, **Publish and apply profile draft** publishes it, interrupts old output and applies it at a new safe activation; earlier turn revisions remain unchanged.

LM Studio must already have the configured local model loaded. Recovery never changes your loaded model or creates a different language model per NPC. Whisper defaults to CPU int8 to preserve VRAM for LM Studio and Chatterbox. The original Gundren prototype remains a separate application.

CUDA recognition now uses `int8_float16` to reduce its GPU footprint. On this PC, `settings.toml` selects CUDA after testing complete transcription and synthesis together. The default for an unconfigured installation remains CPU. Automatic listening still waits for the configured sentence pause; push-to-talk or Send speech skips that endpointing wait.

## Long histories and context

All original turns and recognized/corrected transcripts remain durable. Model context uses up to eight recent exchanges / 8,000 history characters. Older context becomes a bounded extractive recap (under 4,000 characters), with source turn IDs, selected early anchors and recent older excerpts. Excerpts may be truncated; they are not an invented complete account or approved campaign canon. Use **Show context recaps** to inspect them and the full history to see originals.

Only fully confirmed speech chunks from earlier voiced replies are included as NPC dialogue; partial/unheard audio is excluded from the spoken context. Text-only replies remain generated NPC intentions. State/outcome instructions are kept in the one initial system message rather than appended to NPC speech examples. The installed Qwen template requires that single initial system message. Profile/current-input limits plus history/recap bounds constrain context size; originals are not deleted when context is summarized.

## Verification and limitations

Run `.\verify.ps1` for model-free backend/UI checks, strict TypeScript checks and a production build. Live acceptance uses cached local engines and isolated temporary libraries:

```powershell
.\.venv\Scripts\python.exe tools\verify_workspace_live.py
.\.venv\Scripts\python.exe tools\verify_restored_workspace.py
```

The fixtures expect the local reference files recorded in the verification report. Browser checks use an isolated host and synthetic local speech stream, not the room microphone:

```powershell
# Terminal 1, project directory
.\.venv\Scripts\python.exe -m tools.serve_workspace_browser_check
# Terminal 2
cd frontend
npm run test:browser
node e2e/continuation.mjs
```

These launch a separate headless installed Chrome, leaving the user's browser profile untouched. Set `RPG_TEST_CHROME` if Chrome is installed elsewhere. The synthetic microphone fixture exists only on the test host (port 3004); it is never mounted in production. Real Web Audio/MediaRecorder, transcription, LM Studio and synthesis still run. Physical microphone acoustics and speaker audibility depend on your actual devices and were not independently measured.

See the milestone verification and release audit (private local verification). Initial dependency/model installation can need the internet; the built app uses no CDN and core model inference remains local/offline once weights are cached. Automatic memory approval remains intentionally disabled. Versioned exports, full backups and manual derived-speech retention are available in Settings, diagnostics & portability. Backups must include the database and assets together.


## Automatic multi-speaker capture (schema 26)

The normal Voice first path now detects multiple voices in one recording. Complete clean matched groups send together automatically; unresolved lines have compact speaker/text correction. Simultaneous speech is recovered locally into two reviewable tracks where possible, and always requires confirmation. This supersedes the earlier one-speaker default and opt-in-only multi-speaker workflow. See [usage and limits](multi-speaker-conversations.md).
