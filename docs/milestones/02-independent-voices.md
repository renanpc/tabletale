# Milestone 02 — Independent voices

**Status:** Complete — 2026-11-30; see verification and acceptance audit (private local verification).  
**Depends on:** 01  
**Goal:** configure and preview a reliable voice for every character.

## Implementation steps

- [x] Add voice presets, revisions, asset storage, and per-character assignments.
- [x] Upload, validate, normalize, preview, replace, and trim reference recordings.
- [x] Retain original assets and attach metadata/hashes to normalized copies.
- [x] Build the voice editor with preview sentence, Test voice, volume, speed, and supported generation settings.
- [x] Add pronunciation guidance without falsely promising unsupported engine controls.
- [x] Make shared-preset edits explicit; support copying for independent changes.
- [x] Introduce the shared speech worker and immutable job configuration.
- [x] Add visible model preparation, job status, and actionable synthesis errors.
- [x] Bound reference/conditioning caches where supported.

## Acceptance criteria

- Three NPCs consistently use their own reference voices.
- Testing a voice does not start the microphone or a conversation.
- Replacing one character's reference does not affect another's voice.
- Invalid audio receives a useful validation message.
- A generated sample contains non-silent audio and is playable/replayable.
- Idle characters do not create separate speech-model instances.

## Handoff

Use these immutable voice assignments in safe character activation and switching.

