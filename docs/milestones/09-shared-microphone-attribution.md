# Milestone 09 — Automatic attribution through the room microphone

**Status:** In progress — live attribution, audited corrections and outbox implemented; actual-room/release gates remain  
**Depends on:** 08  
**Goal:** automatically attach a reliable speaker context to complete single-speaker input.  
**Relative size:** Large.

## Implementation steps

- [x] Add table-session/capture sequence metadata to automatic, manual and push-to-talk recording paths.
- [x] Run local transcription and speaker analysis concurrently where possible; join results before auto-submission.
- [x] Resolve speaker → current portrayal/role → NPC contact using the milestone-07 boundary.
- [x] Add matched/anonymous/uncertain/excluded review states, a strict default confidence policy and one-click correction.
- [x] Preserve every complete player utterance while attribution/recognition is busy using bounded durable queues and visible backpressure.
- [x] Display the private speaker/PC chip separately from the NPC-visible name/anonymous contact.
- [x] Add role/casting overrides and explicitly handle a recognized player with several possible characters.
- [ ] Use actual NPC playback timing/reference data for conservative echo handling; calibrate room-speaker interruption before enabling automatic barge-in.
- [x] Keep accepted attribution immutable; reject late results from obsolete activations and preserve idempotency on reconnect/retry.
- [x] Provide manual and typed fallbacks without requiring re-enrollment or restarting the campaign.

## Acceptance criteria

- [ ] Several players take turns through one microphone and the NPC's replies carry the correct internal addressee/contact context.
- [ ] A returning anonymous speaker remains distinguishable from another speaker without acquiring a private roster name.
- [ ] Guest, short/noisy speech and close matches trigger the configured anonymous/review path rather than a confident wrong identity.
- [ ] NPC playback cannot create an automatic player turn or new voice profile in the calibrated supported setup.
- [ ] Player B's accepted input survives while A's recognition or the NPC's reply is in progress.
- [ ] Switching NPC, language or browser connection cannot misroute a late utterance or identity event.
- [ ] p50/p95 attribution overhead, queue behavior and resource contention are reported on the target PC.

## Scope and handoff

This milestone supports one speaker per accepted utterance. Mixed/overlapping captures are held for review until milestone 11. It owns SC-01–05, SC-09–12, SC-14–17 and SC-19–20. Durable automatic introduction learning follows in milestone 10; do not mark the full feature complete here.

See live-preview evidence and remaining gates (private local verification). One-click review, audited post-generation correction and browser outbox recovery are implemented. A person has one explicitly saved active portrayal; the GM must switch it deliberately rather than rely on acoustic intent detection. See [recovery/correction usage](../input-corrections-and-recovery.md). Actual-room accuracy/echo/resource tests and remaining release recovery cases are open. Real-player recordings are deferred at the GM’s request, with independent software work continuing.
