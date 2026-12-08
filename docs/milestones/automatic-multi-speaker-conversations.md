# Automatic multi-speaker conversations

Status: software implemented on 2026-12-03; final deployment verification is recorded separately. Real-room accuracy qualification remains open.

## Milestones

1. Reuse timestamped recording analyses, source frame ownership, campaign enrollment and grouped NPC input. Keep legacy reviewed recordings and single-speaker APIs compatible.
2. Detect multiple voices automatically during ordinary chat. Match coherent clean utterances independently with current calibration, retain unknown/short/ambiguous spans, and automatically submit only completely qualified groups.
3. Show a compact labelled transcript with per-line speaker/text correction, source replay and one Send action for unresolved groups. Preserve accessible Play/Pause, mobile layout, complete source order and lost-acknowledgment recovery.
4. Add isolated local two-voice separation for bounded overlap regions. Retain the mixed recording, separated tracks, timestamps and model provenance. Recovered overlaps require review until real-room quality is established. Unsupported/unintelligible overlap stays explicitly unresolved.
5. Preserve simultaneous-speech semantics in NPC input, private naming boundaries, original-word lineage, export/import, full campaign deletion, correction and interruption behavior.
6. Verify deterministic API/browser cases, real local engines, English/pt-BR, CPU/VRAM usage and deployment/data preservation. Distinct real people and an independent guest remain necessary to measure real-room recognition/separation accuracy; generated fixtures do not establish it.

## Acceptance

- Two or three alternating voices become correctly labelled contributions and one complete NPC reply.
- Clear qualified groups send without selecting a speaker; uncertainty blocks only the pending group and preserves later source order.
- Two simultaneous voices produce separate reviewable transcript lines when separation succeeds. Failed separation never fabricates missing words or silently sends just one voice.
- Original, normalized and separated audio remain replayable with durable provenance. Mixed and separated transcripts never become duplicate NPC input.
- Existing voices, personalities, accepted history, calibration headroom, source recovery, backup/import and campaign deletion continue working.
- No cloud inference or new table-session UI is introduced.

## Delivery order

Implement automatic grouped intake and the compact correction interface first, then connect local overlap separation and its persistence. Complete verification and deployment only after both paths have explicit success and recovery behavior. Record measured limitations in the accompanying verification report.

## Implementation

- [x] Automatic word-timed intake and independent participant matching in normal Voice first conversations.
- [x] Automatically send complete, current, clean matched groups; retain uncertain, stale and low-confidence speech for review.
- [x] Compact labelled lines, per-line speaker/text correction, source playback, one Send action and lost-acknowledgment recovery.
- [x] Local two-voice overlap recovery using an isolated CPU runtime, original mix retention and separated-track replay. Recovered overlaps always require review.
- [x] Preserve source lineage, simultaneous-speech semantics, private identity boundaries, export/import and campaign/conversation deletion.
- [x] API, browser/mobile-layout and actual local engine checks, including a copied real single-speaker recording regression.
- [ ] Measure distinct real players, an unenrolled guest, acting/echo and simultaneous speech using the actual shared microphone. The user deferred these recordings; synthetic fixtures cannot complete this gate.

See [usage](../multi-speaker-conversations.md) and verification (private local verification). This delivery supports two simultaneous voices per recovered region; it does not promise complete transcription of three or more voices speaking over one another.

## Approved review simplification follow-up

The user selected **One phrase at a time** and approved implementation. The follow-up replaces the normal boundary-editor link with guided inline review, word-click splitting, joining, Undo and draft recovery. Phrase-level matching also checks separate sentences under one coarse voice independently. See verification (private local verification). This adds no schema migration and does not change the existing accuracy gates.
