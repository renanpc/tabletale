# Verification and release

## Functional acceptance

- Create at least three distinct characters with different profiles and reference voices.
- Save, restart, and recover their profiles, voice assignments, conversations, and drafts.
- Confirm the selected profile and voice revisions reach the intended jobs.
- Start and switch silently without an unsolicited greeting.
- Resume the right character's saved conversation.
- Start a fresh conversation without deleting the profile or approved memory.
- Reset dialogue without resetting voice/profile configuration.
- Preview a voice without recording microphone input.
- Correct a transcript and submit the corrected content exactly once.
- Import/export and restore a campaign with intact asset references.

## Isolation and switching

Switch while recording, transcribing, generating, synthesizing, and playing. Old audio and text must never be attributed to or played for the new character.

Exercise rapid repeated switching, duplicate events, late binary frames, reconnects, profile edits, voice changes, and worker completion after cancellation.

Verify that idle characters remain available without additional language-model or TTS instances.

## Voice and turn-taking

Test automatic detection, push-to-talk, typed input, Send speech, Stop playback, and replay.

Use multi-sentence utterances with short pauses. Interrupt an NPC, finish the new utterance, and confirm the next answer addresses the full transcript. Record generated versus played audio separately.

Verify audible non-silent WAV output, browser playback state, reference selection, ordering, volume, and end-of-playback transitions. Browser playback-state checks do not prove that the user's physical output device is audible; provide visible device/test controls.

## Failures and recovery

Test LM Studio unavailable, model unloaded/reloaded, malformed/empty/truncated streams, missing or corrupt voice assets, microphone denial, playback failure, browser disconnect, out-of-memory, queue saturation, worker timeout, and application restart.

Failures must identify the affected operation, retain recoverable work, and offer a relevant retry or reconnection. No indefinite loading or successful empty reply.

## Knowledge and behavior

Test private versus shared campaign facts, GM-only notes, per-character secrets, event visibility, approved versus suggested memories, GM scene corrections, and action attempts versus resolved outcomes.

For the Gundren template, check the cargo-hiring motive, 10 gp per adventurer, Barthen's destination, advance travel with Sildar, and no knowledge of future ambushes. Evaluate model outputs as behavioral checks, not guarantees.

## Performance measurements

Capture cold startup, warm startup, character activation, speech endpointing, transcription time, first text, first audio, total turn time, cancellation/recovery time, GPU memory, queue depth, and disk usage.

Use the current PC and working prototype as the baseline. Set numerical release budgets only after measuring the new architecture. Separate model preparation from warm-turn latency.

## Release gates

1. Relevant automated unit/integration checks pass.
2. Browser checks cover editing, activation, recording, playback, and replay.
3. A sustained session uses several characters and repeatedly switches during work.
4. Browser/app/LM Studio restarts recover cleanly.
5. No cross-character profile, knowledge, transcript, or audio leakage is observed.
6. A backup restores successfully into a separate clean data directory.
7. Offline runtime works after initial dependencies and weights are installed.
8. Setup/update documentation matches the shipped behavior.

Record measured results and remaining limitations in the release notes.

