# NPC voices

Open the NPC voice setup and choose **Voice model**. Each NPC keeps its own voice; the compact editor manages its saved preset automatically. Creating or selecting a character stays silent; testing a voice starts neither a microphone nor a conversation.

**Campaign language:** choose English or Português brasileiro in Campaigns → Edit campaign. Every NPC uses that language. The compact voice screen shows it and filters compatible voices; there is no NPC override.

**Simple setup:** Select the NPC, choose **Voice model**, configure its voice, then **Preview voice → Save voice**. Previewing a draft does not publish or assign a voice. Saving affects only this NPC, creating an independent preset when necessary. Volume and speaking speed are under More options; Advanced voice tools opens the library controls described below.

- **Kokoro** offers ready-made campaign-language voices. Brazilian Portuguese: Santa, Alex and Dora. No recording or transcript is required. CPU synthesis stays local. On this PC, verified complete warm speech requests took about 1.3 seconds for 4.7 seconds of audio; cold process/model loading is additional. Install once with `setup-fast-portuguese.ps1`.
- **Qwen3-TTS 0.6B Base** clones a reference recording. Reuse the saved sample or upload a clean 10–30 second recording. **Words in the sample** is filled by local multilingual Whisper; correct errors before previewing. You can cancel/retry transcription or type the words manually. The sample language is detected; replies use the campaign language. This is the Base model, so it uses recorded voices rather than named CustomVoice presets or a voice-design prompt. Install once with **Set up model** or `setup-qwen-tts.ps1`. Setup obtains public packages and weights; synthesis and reference transcription run offline. The optimized CUDA backend keeps Qwen warm across NPCs. Normal CUDA replies are synthesized once and delivered as a continuous PCM stream. The browser prefetches pieces, buffers a short prefix and schedules them on one audio clock, so playback can start while the rest is generated. The decoder retains future context at each boundary and flushes the complete final tail. Voice previews remain full clips. First preparation can still take 30–40 seconds. Timing varies by reference, text and load.
- **Chatterbox** clones the assigned reference without requiring a sample transcript. Portuguese uses Chatterbox Multilingual; a Brazilian Portuguese reference helps the accent. `setup-portuguese.ps1` caches its additional weights; inference stays offline. English uses Turbo. Sampling controls in Advanced voice tools apply to Chatterbox.

The model is saved per NPC; language is saved per campaign. Sample recordings and corrected transcripts survive model switching. Replacing a sample clears its old transcript so it cannot silently condition a different recording. Qwen references and transcripts are frozen in immutable voice revisions, retained in queued/historical speech snapshots and carried in campaign exports.

Pause/resume an active conversation to use a new voice revision. Already accepted turns keep their original snapshot. One speech process runs at a time; switching models releases the previous worker. Qwen uses a separate `.qwen-fast-venv`, with weights in `models/qwen3-tts-0.6b-base`, and does not change the LLM or the existing speech environments. It uses CUDA by default and the application's speech device setting; CPU operation is possible but has not been performance-tested. A GPU memory error is recoverable: free VRAM or choose Kokoro, then retry. There is no silent model/voice fallback.


## Advanced preset tools

1. Choose **New voice preset**. Upload a clean recording of one speaker (WAV, FLAC, Ogg or MP3, up to 25 MiB and 120 seconds).
2. Choose a 5.1–30 second window using the trim fields. A clean 10–20 seconds is a good starting point. Without an end time the first 30 seconds are used, or the entire shorter recording.
3. Choose **Upload and normalize**. The original is retained unchanged; the selected window becomes a 24 kHz mono PCM WAV. Listen to either using the two reference players.
4. Enter a preset name, preview sentence, settings and optional pronunciation replacements. Choose **Create and assign voice**.
5. Choose **Test voice**. Preparation and generation status appear below. On completion the generated player tries to play automatically. If the browser blocks playback, press Play. The same player supports replay.

**Prepare voice model** loads the one shared speech model ahead of a test. **Release voice model** frees its process/GPU allocation when preparation and jobs are finished. Browsing characters never loads one model per NPC.

## Change or share voices

Upload a replacement or select another normalized reference, then **Save new voice revision**. Reference files and revisions are immutable. **Trim saved original into new reference** always reopens the retained original and creates a new asset; it does not progressively re-encode the existing reference.

To reuse a voice, select a saved preset and choose **Use this voice**. When multiple characters use a preset, its editor lists them and requires **I intend to update this shared preset** before saving/restoring. Updating that preset affects all linked characters. Choose **Make independent copy and assign** before making a change intended only for this character. Duplicating a character also copies its preset independently; immutable audio files can safely be shared.

Voice history restores an old configuration as a new revision. Unsaved changes are guarded on navigation. Conflicting edits from another tab return an error while preserving your form; refresh to obtain current versions.

## Supported settings

| Setting | Meaning |
|---|---|
| Playback volume, 0–1 | Browser playback gain; zero is deliberately silent |
| Playback speed, 0.5–2 | Browser playback rate with pitch preservation |
| Speech temperature, 0.05–1.5 | Chatterbox sampling temperature |
| Top-p, 0.1–1; top-k, 1–5000 | Supported sampling controls |
| Repetition penalty, 0.8–2 | Supported generation control |
| Preview sentence | Saved sentence, up to 400 characters |
| Pronunciation replacements | Up to 20 distinct `Name = spoken spelling` lines |

Pronunciation replacements match whole words/phrases, ignore case and are applied once; they do not cascade into other rules. These are text substitutions, not a phoneme/IPA system. Turbo ignores emotion/exaggeration/CFG controls, so these are not exposed. Generation settings follow the [installed engine's API](https://github.com/resemble-ai/chatterbox/blob/master/src/chatterbox/tts_turbo.py). Sampling can still vary between takes; the fixed reference and revision prevent accidental configuration mixing, not all model variability.

## Local runtime

On this computer the platform automatically uses the existing `D:\Code\gundren-qwen-voice-npc\.venv\Scripts\python.exe` when no dedicated speech environment exists. It starts a **separate owned process** using that interpreter; it does not send speech to or modify the prototype server. The main platform environment contains only CPU audio-processing packages.

To install a separate runtime on Windows/Python 3.12:

```powershell
.\setup-speech.ps1
# Only if the model weights are not already cached for this Windows user:
.\setup-speech.ps1 -DownloadModels
```

The script installs the pinned tested combination: Chatterbox 0.1.7, PyTorch/torchaudio 2.9.1+cu130 and requirements-speech.lock. It intentionally uses `--no-deps` to preserve the verified combination despite upstream metadata requiring older Torch/Transformers. Gradio's unused demonstration UI is excluded. This optional fresh installation was not executed as part of verification; the existing interpreter with the same package versions passed real synthesis and browser playback. CUDA requires a compatible NVIDIA driver. CPU can be configured but was not performance-tested here.

The runtime selects `.speech-venv` first, then the existing sibling prototype environment. Override with `RPG_SPEECH_PYTHON` or `[speech].python` in settings.toml. Other options: device (`cuda`/`cpu`, also `RPG_SPEECH_DEVICE`), timeout_seconds (30–600, default 240), cache_entries (1–8, default 4), queue_limit (1–16, default 4). Model weights are resolved from the normal Hugging Face cache. Inference forces offline mode; missing weights produce an actionable error instead of downloading silently.

## Jobs, storage and recovery

Every accepted test stores an immutable snapshot: character, preset/revision, reference ID/hash, settings, original and pronunciation-adjusted text. Later edits cannot change a queued job. Preview cancellation removes queued work immediately; running GPU work keeps its slot until it finishes and its obsolete result is discarded. Changing character/tab pauses preview players and cancels unfinished preview output. Closing the application terminates only its owned speech process tree. Pending durable jobs become failed with a retry message on restart.

One serialized speech process handles all NPCs. Its conditioning cache holds detached CPU tensors, keyed by engine version/reference hash/preprocessing; it evicts least recently used entries beyond the configured count or 64 MiB. No per-character GPU model or unbounded in-memory reference cache is kept. Model release clears this cache. Queue capacity excludes the currently executing job.

SQLite stores asset metadata, hashes, presets, append-only revisions, assignments and jobs. Files use relative content-addressed paths under `data/assets/voice-originals` and `voice-references`; derived previews use UUID filenames under `generated-audio`. Originals/revisions remain retained; milestone 06 adds portable exports and previewed manual retention for expired generated speech. Back up the database **and assets**, not just the SQLite file.

Invalid format/duration/windows, silence, very quiet selections, clipping, invalid samples, unsupported rates/channels and oversize uploads receive clear errors. Missing references or previews can be recreated by upload/testing. For no sound, check the generated player, browser output device and preset playback volume; reference preview alone is not synthesized speech.

## API and verification

See the local `/openapi.json` schema for exact request bodies. Voice collections are under `/api/campaigns/{id}/voice-assets` and `/voice-presets`; trimming/audio under `/api/voice-assets/{id}`; revision/save/copy operations under `/api/voice-presets/{id}`; assignment and tests under `/api/characters/{id}/voice` and `/voice-preview`. Worker controls are `/api/speech/status`, `/prepare`, `/release`; job status, cancellation and audio are `/api/speech/jobs/{id}`, `/{id}/cancel`, `/{id}/audio`.

Run `.\verify.ps1` for model-free automated checks. Real acceptance checks use three distinct references and an isolated temporary library:

```powershell
.\.venv\Scripts\python.exe tools\verify_voice_live.py reference1.wav reference2.wav reference3.wav
```

The helper generates six previews, checks non-silent audio and correct snapshots/hashes, verifies one worker process/cache hits/bounds, and releases the model. Review the verification report (private local verification) for measured evidence and limits.


## Faster Qwen and continuous delivery

The default Qwen backend is `faster-qwen3-tts==0.5.4`, with `qwen-tts-hf==0.1.1.post1` and Transformers 5.15.1 in `.qwen-fast-venv`. The full tested package set is `requirements-qwen-fast.lock`. It reuses the already downloaded Base weights. The previous `.qwen-tts-venv` and `requirements-qwen-tts.lock` are retained. For an explicit rollback, set `[speech].qwen_backend = "upstream"` in settings.toml, or `RPG_QWEN_BACKEND=upstream`, then restart. The default is `fast`; fallback never silently changes the NPC model or voice.

Previews remain complete clips. Normal fast CUDA replies at natural playback speed use continuous buffered delivery by default. Each reply is passed to the voice model together to preserve prosody across sentences. Cumulative waveform prefixes retain 320ms of future context; a short blend reconciles predictions of the same sample positions without dropping, repeating or stretching audio. After validated EOS, the final retained tail is delivered. Browser downloads run ahead, with a 750ms startup buffer and adjacent AudioBufferSource nodes scheduled on one AudioContext clock. Pause/resume freezes that clock instead of restarting files. Interrupting or changing NPC aborts pending downloads and cancels all scheduled old audio. Only actually completed pieces confirm delivery; accepted player input remains pending until the entire stream is heard. Very long replies are grouped at coherent boundaries within model limits; text is never silently discarded.

Brazilian Portuguese replies containing a question mark use the listener-preferred question delivery cue on the fast CUDA backend, with the same full reference voice. This changes text conditioning inside Qwen, while keeping continuous waveform decoding/playback. Statements and English retain their previous generation settings. The cue is a modest improvement from listening comparisons, not a guarantee of natural intonation for every question; Base-model delivery control remains limited. CPU and the explicit upstream fallback keep their previous behavior. Job metadata records `delivery_style` and `text_conditioning` so new generations can be distinguished from older recordings. Existing clips are not regenerated.

The default is `[speech].qwen_streaming = true`. For a full-clip fallback, set it to `false` and restart. CPU, explicit upstream Qwen and non-default speaking speeds retain complete-clip delivery; the latter preserves pitch through the existing media player. Buffered playback uses the selected output device when supported, otherwise an explicit device error asks you to choose the default output. Older streamed conversations remain readable and replayable. Existing recordings are not rewritten. A severe network/device stall can still require buffering; no latency guarantee applies to arbitrary outages.
Streaming artifacts, parent jobs, child clips and frozen voice settings use the existing schema 24 tables. Campaign exports retain and validate the piece grouping and complete-delivery evidence. No database migration or NPC voice reassignment is needed.

To verify Portuguese question delivery through the actual worker, using a disposable library and the existing Gundren reference, run `.venv/Scripts/python.exe tools/verify_continuous_qwen.py --questions`. This checks mixed replies, another question form, single-clip output, interruption, a following statement and English. Listening remains necessary to assess question intonation.


### Buffered streaming verification (2026-12-05)

The full backend suite passed 784 tests; the frontend suite passed 150. Deterministic playback tests cover ordered downloads, jitter, adjacent sample scheduling, short final tails, pause/resume, retries and cancellation. The isolated Chrome app test checks real AudioContext scheduling within one sample, final delivery receipts, pause/resume and cancelling an old NPC during playback. Desktop and authenticated HTTPS phone layouts passed read-only checks; this is not physical-phone speaker qualification.

With the real CUDA Qwen worker and the existing voice reference, matched seeded English and Portuguese samples produced first pieces in 0.45s and 0.46s. A simulated 750ms browser startup buffer could begin around 0.78s for both, excluding HTTP polling/device delay. Full-clip synthesis took 5.14s for 14.64s of English audio and 2.81s for 9.6s of Portuguese audio. Streaming took 5.76s and 3.39s total: it improves time to first speech rather than total GPU work. A 39.92-second reply completed generation in 16.02s without starving the simulated playback buffer. Concatenated PCM pieces exactly match the saved streamed artifact, including the final tail; correlations to matched full-clip waveforms exceed 0.9998. These checks do not replace listening to intonation and the actual phone output.

`python -m tools.verify_buffered_qwen` runs this private staged GPU verification, briefly releasing and then preparing the live speech worker. It refuses to start while conversation/speech work is occupied, never changes campaign/provider/voice choices, and keeps recordings and artifacts in `work/`. The source before this update is recorded by `work/continuous-stream-before-current.txt`; the private verified recovery backup and preservation audit are in the directory identified by `work/continuous-stream-deployment-current.txt`. The default change needs no database migration. Existing voice, campaign and provider choices are retained.


### English completion time (2026-12-06)

Fast CUDA English synthesis now reuses a 2048-position talker graph when the prepared prompt plus the original 1080-token output budget fits. Larger English requests retain the original 4096-position graph. Both are cached on the same worker/model; changing voice does not recapture them. Portuguese always uses the existing 4096-position graph and its existing question cue/conditioning. CPU and upstream behavior are unchanged. The additional English graph is prepared with an English voice and released on model recovery/worker shutdown; it reuses model weights rather than loading a second TTS model.

English codec batches contain 24 frames instead of 12. This reduces repeated cumulative waveform decoding and does not change generated codec tokens, the right-context guard, or final-tail flushing. Portuguese batches remain 12 frames. There is no change to voice profiles, reference transcripts, generation temperature, output limits, speaking speed or the browser player.

On this PC, the matched 13.36-second English test clip completed full-clip synthesis in an average 3.30s versus 4.25s before (three warm runs per path). Streamed completion took 3.89s versus 5.56s in the matched streaming trial. First pieces were ready at 0.63s versus 0.68s. These are isolated worker timings, excluding LLM, HTTP and playback delays; total GPU-load variation and cold preparation still apply.

All matched codec sequences were identical. Full English clips and Portuguese statement/question PCM were bit-for-bit unchanged. English streaming PCM had the same sample count and waveform correlation 0.999927 to the previous streaming path; the small difference comes from blending stable prefixes at the new batch boundaries. Concatenating the delivered pieces exactly reproduced the saved streamed artifact. The targeted speech/voice suite passed 62 tests. Private native verification is identified by `work/english-qwen-verified-current.txt`, and the verified recovery backup/preservation audit by `work/english-tts-deployment-current.txt`. The main application and frontend do not need restarting; only the owned speech worker is refreshed and prepared.

The reproducible native helper is `python -m tools.verify_english_qwen --baseline-runtime PATH_TO_RETAINED_WORKER`. Use a retained source-before worker inside this workspace. The helper uses staged audio and a fixed test seed, briefly releases/reprepares live speech, and never modifies campaign, model or voice choices. `--cancel-only` checks cancellation and a following English request separately. See the [upstream fixed-size cache implementation](https://github.com/andimarafioti/faster-qwen3-tts/blob/main/faster_qwen3_tts/talker_graph.py).
