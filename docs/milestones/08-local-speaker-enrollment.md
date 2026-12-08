# Milestone 08 — Local speaker enrollment and calibration

**Status:** In progress — enrollment/matching software implemented; real-table model selection and acceptance pending  
**Depends on:** 07  
**Goal:** select and validate a local CPU speaker model with the actual room microphone.  
**Relative size:** Medium; model/data quality can change the work required.

## Implementation steps

- [ ] Benchmark the [documented model candidates](../features/speaker-aware-conversations/models-and-decisions.md) on separated enrollment/calibration/held-out recordings in English and pt-BR.
- [x] Choose an exact model artifact/runtime, verify its license and Windows support, record hashes and pin dependencies in a dedicated speaker environment.
- [x] Implement one supervised CPU speaker worker and adapter, with explicit model preparation/download tooling and no runtime network dependency.
- [x] Add multi-clip enrollment, audio validation, usable-speech quality feedback and a GM confirmation step before binding a sample to a player.
- [x] Store revisioned model-specific embeddings, reference assets and calibration configuration.
- [x] Implement threshold/margin-based open-set matching and stable provisional anonymous clusters. Never force a guest into an enrolled identity.
- [x] Provide natural/acting-voice sample support, re-enrollment and a preview of confusing speakers or insufficient evidence.
- [x] Prevent self-training from automatic predictions and prevent generated NPC audio being used for enrollment.
- [x] Implement voice-profile deletion, diagnostics and restore/export behavior for biometric assets.
- [x] Measure finite CPU/RAM/startup costs alongside the existing local LM/STT/TTS pipeline and complete capture path. Component/resource audit (private local verification), capture/queue/recovery evidence (private local verification). Actual-player scoring/performance and the sustained room session remain separate gates.

## Acceptance criteria

- [ ] At least two enrolled people and an unenrolled guest produce matched/unknown results under calibrated thresholds; final release evaluation uses the larger [validation corpus](../features/speaker-aware-conversations/validation.md).
- [x] Enrollment never creates an NPC introduction or reveals the player's/PC's private name.
- [x] Low-quality/short/close-match samples can abstain with an actionable explanation.
- [x] Several samples per player are supported, and changed model versions cannot reuse incompatible vectors silently.
- [x] The worker is CPU-based by default, bounded and independently stopped/recovered.
- [x] Offline inference and manual fallback work when weights are present/missing respectively.
- [ ] Exact artifact/license hashes and calibration results justify the selected candidate; model-card accuracy is not reused as a room-quality claim.

## Evidence and handoff

Save the comparison/calibration report and operational checks. Own SC-01–02, SC-09, SC-14–16 and parts of SC-18–20. Matching is still a diagnostic/enrollment capability until milestone 09 connects it to live utterances.

Implementation and honest pending gates: verification report (private local verification). User-facing setup and recording collection: [speaker enrollment](../speaker-enrollment.md). Runtime smoke measurements do not satisfy the real-player benchmark or final artifact-selection gate.
