# Milestone 12 — Shared-room feature verification and release

**Status:** In progress — recorder handoff and whole failed-capture recovery deployed; actual-room and full release gates remain open  
**Depends on:** 07–11  
**Goal:** ship a measured, recoverable local feature with a clear NPC knowledge boundary.  
**Relative size:** Medium, plus any fixes revealed by the acceptance tests.

## Implementation steps

- [ ] Run the full [validation plan](../features/speaker-aware-conversations/validation.md) on the held-out corpus and actual table setup.
- [ ] Report confusion, unknown false accepts, abstention/coverage, per-language behavior and confidence intervals with exact denominators.
- [x] Implement the private opted-in corpus preparation/raw-add/frozen CPU comparison and exact statistical reporting tool. [Usage](../speaker-corpus-evaluation.md), software/local-engine evidence (private local verification). Actual-player reports and release qualification above remain open.
- [x] Verify prompt/history/recap privacy using deterministic forbidden-field/canary checks and the defined finite local-model scenarios. SC-01–20 audit and evidence (private local verification). Actual physical-speaker accuracy remains separate.
- [ ] Complete an uninterrupted 30-minute multi-player session, NPC switching, English/pt-BR switching and playback/interrupt tests.
- [x] Measure finite attribution/segmentation path latency, CPU/RAM/GPU contention, cold preparation and real queue saturation. Reports below include target misses and reviewed fallback; actual-player calibrated scoring and sustained-table performance remain open.
- [x] Measure the finite complete local HTTP capture path with 24 paired EN/PT reviews/baselines and verify actual four-task saturation, busy ASR/CPU process death, retry/manual fallback and host restart/exact acceptance ACK. Evidence, target misses and limitations (private local verification). Actual-table calibrated scoring/performance still remains open.
- [x] Measure finite concurrent local worker load and verify the installed speaker artifacts/runtime: 24 synthetic EN/PT probes, CPU/RAM/VRAM, limitations and manifest (private local verification). This does not close full critical-path/queue or actual-table gates.
- [x] Exercise actual owned-worker crashes/same-source retry/manual fallback and host restart/exact acceptance ACK; browser lost-network/reload/handoff and domain tests cover obsolete results. Capture/recovery (private local verification), whole recovery (private local verification), recorder handoff (private local verification).
- [x] Add explicit cross-device recovery of PC-acknowledged pending recordings. Schema 21 preserves the original technical recorder session, immutable source/command scopes and exact lost-ACK replay; it does not transfer unuploaded browser audio or qualify actual phone hardware.
- [x] Add whole failed-capture recovery without original word analysis. Schema 22 saves complete reviewed repetitions durably, resolves only their original received dependency and requires actual source order before acceptance. Software/browser/local-engine/deployment evidence (private local verification).
- [x] Verify populated-library migration/preservation, older package import, backup/restore and model/profile/protocol invalidation in the automated/runtime scenarios. Requirement audit (private local verification), calibration protocol upgrade (private local verification).
- [x] Verify voice-profile deletion, opt-in biometric export/redacted backup and explicit conversation/acquaintance evidence policies. [Enrollment/privacy](../speaker-enrollment.md), audit (private local verification).
- [ ] Confirm desktop and phone interface behavior plus the actual shared microphone and room speaker configuration.
- [ ] Finish setup/calibration/help documentation, pinned download scripts, licenses/model hashes and feature diagnostics.
- [x] Verify a separate schema-22 preview package, fresh Python/npm/manual-fallback setup and fresh optional CPU setup; fix Windows PowerShell installer quoting/hash compatibility. Evidence and scope (private local verification), [setup/fallback guide](../speaker-preview.md). Final room-qualified release remains open.
- [x] Provide a separate unqualified preview behind opt-in table/session capture controls, with reviewed defaults and manual/legacy fallback. [Preview/setup/fallback](../speaker-preview.md). This is not a room-qualified final release.
- [ ] Publish a requirement-to-evidence report and update status only after all required gates pass.
- [x] Publish the partial SC-01–20 requirement audit (private local verification), explicitly distinguishing verified software from unmeasured actual-room/release gates. This is not the final passing release report.
- [x] Verify cached EN/PT ASR/CPU speaker/TTS plus local LM calls with non-loopback Python DNS/connect blocked only in isolated fixture processes. Network-boundary proof and limits (private local verification); no system network/LM Studio network change or physical air-gap claim.

## Acceptance criteria

- [ ] Every SC-01–20 requirement has implementation and passing evidence, or is explicitly identified as unsupported without claiming the feature complete.
- [ ] Wrong automatic attribution/unknown false accepts meet the proposed release targets under documented conditions; difficult conditions abstain clearly.
- [x] Tested contact/prompt/history/recap scenarios distinguish unnamed contacts and learn only permitted introductions, without private roster leakage. Automatic acoustic correctness still needs actual-room qualification.
- [x] Accepted-input protocol/storage scenarios preserve complete source-bound contributions and order through retries, interruptions and restart. Actual physical capture/ASR word-retention remains a room gate.
- [ ] Runtime works offline after model setup, and missing/failed recognition falls back to usable manual controls.
- [ ] Setup, correction, export/restore and cleanup work without modifying the original Gundren prototype or unrelated services.

## Release output

Provide a local build, a setup/calibration guide, exact model/license manifest, validation report, performance/limitation summary and rollback instructions. Report measured accuracy/latency for this room, not generic recognition guarantees.

See partial release/recovery evidence and remaining work (private local verification). This milestone remains open.
