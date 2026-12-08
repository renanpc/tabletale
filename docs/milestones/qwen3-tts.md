# Qwen3-TTS per-NPC voices

Approved design: a single Voice model selector in the compact NPC voice card. Language belongs to the campaign. Model selection and voice configuration belong to each NPC.

## 1. Local runtime and setup

- Default isolated `.qwen-fast-venv`, Python 3.12, pinned dependencies in `requirements-qwen-fast.lock`; original upstream environment and lock retained for explicit fallback.
- Qwen3-TTS 12Hz 0.6B **Base**, Faster Qwen3-TTS 0.5.4; model commit `5d83992436eae1d760afd27aff78a71d676296fc`.
- One-time `setup-qwen-tts.ps1` or **Set up model** in the UI. Fixed installer command, background status, cancellation, retry, owned process cleanup on shutdown.
- Weights, including the speech tokenizer, live under `models/qwen3-tts-0.6b-base`. Pinned download, size/hash verification and atomic replacement. No inference-time download.
- Existing serialized speech worker switches between Qwen, Kokoro and Chatterbox, releasing the previous owned process. LM Studio is untouched.

## 2. Recording and transcript

- Reuse the saved sample or upload/normalize a replacement through the existing campaign asset store.
- Selecting Qwen transcribes a sample locally with multilingual Whisper. Sample language is detected automatically; generated replies still follow the campaign language.
- **Words in the sample** remains editable. A failed/cancelled transcription can be retried or replaced by manual text.
- Save binds the transcript to the normalized audio hash in an immutable voice revision. Changing the recording invalidates the old transcript. Queued and historical replies retain their original settings.
- Preview neither saves nor assigns a voice. Shared presets fork when edited through the compact NPC screen. Export/import retains and validates the recording/transcript pairing.

## 3. Compact interface

- **Voice model:** Qwen3-TTS 0.6B Base / Kokoro / Chatterbox.
- Kokoro: compatible named voices, no required recording or transcript.
- Qwen: recording, sample player, local editable transcript, preview and save.
- Chatterbox: recording and preview, no required transcript.
- Speed and volume stay under More options. Advanced tools preserve Qwen settings and hide irrelevant Chatterbox controls.
- Existing assigned voices and campaign settings are preserved. Qwen is an explicit choice, never an automatic replacement.

## 4. Verification and deployment

- Backend coverage: reference validation, legacy serialization, frozen activation/job settings, shared-preset isolation, campaign asset boundaries, local transcription, installer retry/status, portable export/import.
- Frontend coverage: conditional fields, setup action, cancellation, retained transcript corrections, preview without saving and explicit per-NPC save.
- Headless Chrome: real isolated HTTP/SQLite and audio playback, desktop and 320/390 px layouts, campaign language compatibility, Qwen sample transcription and corrections.
- Real local speech verification: Portuguese reference transcription, cold/warm Qwen synthesis, conditioning-cache reuse, non-silent WAV validation and the conversation audio delivery path. Test library is disposable; the live Gundren assignment is unchanged.
- Measure performance honestly. Qwen Base provides reference cloning and voice variety; the tested Windows Hugging Face runtime is substantially slower than Kokoro here. No streaming-latency claim is made for this integration.

Official model/API: <https://github.com/QwenLM/Qwen3-TTS>.


## Follow-up: fast inference and streaming — completed

- Separate pinned `.qwen-fast-venv` and setup readiness marker; reuse local weights and preserve the original runtime as an explicit configuration fallback.
- Prepare CUDA graphs silently and reuse the model; bounded CPU reference conditioning cache.
- Publish immutable job-scoped audio pieces in order, while preserving a complete clip for job playback.
- Cooperative job cancellation keeps the model warm. Windows pipe polling avoids a verified SciPy import deadlock; a subprocess regression test covers imports with a live command reader and subsequent cancellation.
- Confirm a sentence only after all of its pieces were played, including out-of-order receipts. Preserve unanswered player input, historical playback, NPC scope, retry and portable exports.
- Verify real Portuguese/English speech, real cancellation without worker restart, early browser playback, continuation and pause/resume, then deploy after a verified backup and data-preservation check.

Verified deployment and measurements: implementation report (private local verification).

## Follow-up: continuous replies — completed

Normal Qwen replies now use one synthesis pass and one playback clip, with full-utterance decoding and cooperative cancellation. Fragment delivery is opt-in. See continuity verification (private local verification).
