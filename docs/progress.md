# Progress tracker

## Multiple model providers — MP-01–06 implemented and deployed (2026-12-04)

The [provider plan](features/model-providers/README.md) adds OpenAI, Anthropic Claude and Ollama local/cloud alongside LM Studio. MP-01/02 supply shared context, routing, secure credentials and versioned frozen selections on schema 27. MP-03 adds native Ollama local and MP-04 the cloud adapters. MP-05 implements the [approved configuration screens](model-configuration-ui.md), model-only acknowledged application, current-choice retry audit and history provenance. MP-06 completes the neutral measurement tools, integrated verification, hashed release archive, verified backup/restore/compatible rollback and matching PC/phone deployment. All 73 tables and migration records remain unchanged on schema 27. See MP-06 evidence (private local verification), [release/setup/recovery](model-provider-release.md) and [implementation milestones](features/model-providers/implementation-plan.md). Actual remote generation remains pending configured accounts/explicit billable scope. Speaker acoustic qualification remains separate below.

Planning documents created on 2026-11-30. Milestones 00–07 are complete. Version 0.7.0 adds approved private/common campaign knowledge, timeline gates, immutable corrections, per-turn reference snapshots, managed startup/shutdown, settings, diagnostics, portable packages and verified full backup/restore to the reliable multi-character local voice workspace.

| Milestone | Status | Evidence |
|---|---|---|
| 00 Foundation | Complete | Verification and baseline (private local verification) |
| 01 Character library | Complete | Verification and browser checks (private local verification) |
| 02 Independent voices | Complete | Verification, real synthesis and browser playback (private local verification) |
| 03 Character switching | Complete | Verification, real local turns and switching checks (private local verification) |
| 04 Conversation workspace | Complete | Requirement audit, sustained local speech, browser capture/playback and restore checks (private local verification) |
| 05 Campaign memory | Complete | Privacy, timeline, source/correction and local model verification (private local verification) |
| 06 Packaging and release | Complete | Fresh setup, portability, sustained voice/browser and release audit (private local verification) |
| 07 Speaker identity foundations | Complete | Manual attribution, prompt privacy, migration and local voice evidence (private local verification) |
| 08 Local speaker enrollment | In progress — software available; actual-room validation pending | [CPU worker, model comparison and calibration](milestones/08-local-speaker-enrollment.md) |
| 09 Shared-microphone attribution | In progress — live preview, audited correction and outbox available; room/release gates pending | [Automatic speaker context and live input routing](milestones/09-shared-microphone-attribution.md) |
| 10 NPC acquaintance | Complete — schema 14 adds audited minimal deletion receipts; room qualification remains separate | [Introductions, aliases and per-NPC personal memory](milestones/10-npc-acquaintance.md) |
| 11 Multi-speaker turns | In progress — schema 22 adds whole failed-capture recovery with durable ordered review; real-room/release gates remain | [Segmentation, ordered contributions and overlap recovery](milestones/11-multi-speaker-turns.md) |
| 12 Speaker feature release | In progress — schema 22 deploys whole-capture recovery alongside recorder handoff; real-table/release gates remain | Recovery evidence (private local verification), [release gates](milestones/12-speaker-feature-release.md) |

## Approved application redesign

Schema 23 implements the approved campaign workspace: header campaign selector and persistent Pause/Resume; hover Play beside NPC names; NPC cards and a combined profile/voice editor; campaign-owned players with guided enrollment and voice checks; simple private-by-default notes; progressive settings and retained advanced recovery/history tools. Existing player identities, profiles, voices and conversations are preserved. See the [application guide](application-guide.md) and verification report (private local verification). Actual-player/room qualification gates below remain open.

## Voice first conversation

The approved Voice first screen replaces the dense talk page. Automatic campaign speaker recognition, immediate activity feedback, per-utterance unknown-speaker dropdown, audited Correct, optional typing/transcript and separate history/options/recovery dialogs are implemented. No new database migration is needed. See the [implementation plan](milestones/voice-first-implementation-plan.md), [guide](application-guide.md) and verification (private local verification). Actual-player/room qualification remains separate.

## NPC speaker quick-start

The approved Quick-start buttons design adds campaign player and GM buttons that skip recognition, active-speaker feedback, and independent single/multiple recognition checkboxes. General Start returns to automatic mode; captured speech retains its original choice when switching. Preferences are saved per campaign in the browser. Schema 26 remains unchanged. See the [implementation steps](milestones/npc-speaker-quick-start.md) and verification (private local verification).

## How to execute the plan

1. Read the product requirements and architecture.
2. Implement milestone 00, then follow the numbered milestone files.
3. Keep the old prototype intact.
4. Update milestone checkboxes with evidence as work is completed.
5. Mark a milestone complete only after its acceptance criteria pass.
6. Record material design changes in decisions-and-risks.md.
7. Keep useful intermediate releases usable; milestone 04 is the first multi-character release target.

## Suggested next action

The readiness checkpoint (private local verification) confirms the main app is ready, independent software evidence is available and the actual library still has no player enrollment/calibration corpus. Next decision-changing work needs the deferred actual participants/shared microphone, physical phone checks and real-table session. Historical implementation plans now identify completed schema-19–22 work correctly. Do not manufacture substitute accuracy or repeat already passing synthetic checks to close those gates.

The [private held-out corpus comparison/reporting tool](speaker-corpus-evaluation.md) is implemented: opted-in package preparation, raw unfiltered trial addition, frozen CPU candidates and exact metrics/uncertainty slices. 339 backend tests and local-CPU/package evidence (private local verification) pass with their stated scope. Actual players/guests remain deferred. Use the SC-01–20 requirement audit (private local verification) to track the remaining real-room/phone/sustained-session gates; do not generate substitute accuracy or ask repeatedly for deferred recordings. Complete local capture/queue/actual worker recovery (private local verification), 24 concurrent resource probes (private local verification), local-only Python inference (private local verification) and preview/fresh setup (private local verification) pass with their stated limitations. Calibration fits the live window-consistency gate; protocol verification (private local verification) includes old-protocol invalidation and fresh-package proof. Whole failed-capture recovery (private local verification) is deployed on **schema 22**. Existing profiles, voices and conversations are preserved. Keep migrations 01–22 unchanged.

Milestones 08/09 remain in progress because the actual-room gates are unmeasured. The GM chose **“Later; continue implementing”** for actual player/guest recordings. Finish independent software work without repeatedly requesting them. The default live attribution preview remains one speaker per recording; the new opt-in multi-speaker mode always requires review and does not qualify automatic room recognition. Milestone 11 must finish all capture/interruption requirements before the complete feature can be claimed. Milestone 12 must measure the held-out corpus, room echo, engine contention, phone behavior and the sustained table session. Keep all SC-01–20 requirements and the prototype intact.


## 2026-12-03 — automatic multi-speaker software

Schema 26 implements automatic clean grouped intake, compact per-line correction, local two-voice overlap recovery, simultaneous contribution semantics and track portability/deletion. This supersedes the one-speaker/opt-in defaults described in earlier checkpoint entries. See the [implementation plan](milestones/automatic-multi-speaker-conversations.md) and verification (private local verification). Real-room quality gates remain open; the deferred distinct-player/guest recordings are still needed, and overlapping Portuguese transcripts require review.
