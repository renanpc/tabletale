# Voice first implementation

Approved design: `npc-talk-redesign.html`, Voice first, including player → character feedback and per-recording unknown-speaker confirmation. This plan covers implementation, not a second design round.

1. **One conversation control.** Central Talk/Pause and the existing menu/header controls share the same running intent. Show preparation, microphone permission, receiving speech, analysis, response and paused states. Keep typed narration and transcript optional. History and advanced/recovery tools open separate dialogs without suspending listening merely to view history. Selecting another conversation does pause it.
2. **Automatic speaker identification.** Use the campaign's canonical player context automatically. Activity immediately clears the previous speaker; display an identity only after the actual analyzer returns it. Auto-submit only current, clear, single-speaker matches with eligible source frames and compatible calibration. Never use private roster names as NPC knowledge. Missing enrollment/calibration remains visible and permits explicit manual confirmation.
3. **Per-utterance confirmation and correction.** Unknown/uncertain speech is retained and blocks further simple-mode capture until a dropdown choice is confirmed. Choices are campaign players, GM narration or an explicitly unidentified participant. Bind operation, transcript, identity and delivery to the original recording; retries reuse the exact command. Preserve complex/multi-speaker/source recovery tools. Correcting an accepted speaker creates an audited revision, preserves heard output and never silently regenerates it.
4. **Lifecycle and accessibility.** Recover from disconnect, microphone failure and supersession with an honest paused/retryable control. Preserve in-flight PCM prefixes on pause. Use accessible dialogs, visible errors, level feedback and 320 px layouts. Keep English/Brazilian Portuguese inference and character preferences.
5. **Verification and deployment.** Add meaningful component, protocol, import/privacy and real browser media tests for known/unknown/corrected speakers, loss of acknowledgment, pause/start races and navigation. Verify with isolated fixture data; do not claim acoustic/room accuracy. Back up the real library, deploy a uniquely built frontend, restart only the owned application, check data preservation and authenticated phone HTTPS, then document operation and limits.

Progress and evidence are recorded in `docs/reports/voice-first-verification.md` when each check completes. The deferred real-person calibration/room qualification gates remain open.

## Completed

All five implementation steps are complete. Backend 347 tests, frontend 88 tests, TypeScript, isolated browser media/speaker confirmation, actual local-engine smoke, backed-up deployment and live-library preservation checks passed. Exact artifact paths and remaining real-room qualification limits are in the verification report.
