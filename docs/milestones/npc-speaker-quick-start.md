# NPC speaker quick-start

Approved design: Quick-start buttons, 2026-12-04.

## Behavior

- General Start / sidebar Play / header Resume enters automatic mode with campaign recognition preferences.
- GM and current campaign players are direct start buttons. No enrollment required. Selecting the active name pauses; selecting another name switches the next recording.
- Active manual feedback explicitly identifies the chosen speaker and says recognition is skipped. Use automatic returns to automatic intake.
- Single-speaker and multiple-speaker recognition have independent checkboxes, editable while paused. Both default on. Both off means timestamped transcription followed by manual attribution, without acoustic recognition.
- Preferences belong to the campaign in browser storage. Recordings freeze their own choice at speech onset. Existing source replay, review, ownership, queue ordering, corrections and retry remain available.
- Manual assignment does not teach the NPC a fictional name or train a speaker profile. GM input remains narration.

## Implementation steps

1. Add compact controls to the voice-first screen and freeze direct choices at speech onset.
2. Carry optional explicit choices and recognition modes in existing capture metadata, preserving legacy payload hashes and schema 26.
3. Skip speaker matching/segmentation for direct capture and both-off capture. Validate complete source words, original explicit identity, current casting, ownership and frame eligibility before accepting.
4. Apply recognition case controls to automatic drafts. Preserve clear matches to the same person even if coarse segmentation uses different labels. Hold unknown, disabled and overlapping cases for review.
5. Verify backend source guards, UI controls and real browser microphone intake in isolated databases. Back up the actual library before deploying and verify all existing tables/migrations after restart.

## Acceptance evidence

See verification (private local verification). Actual shared-room recognition accuracy remains outside this UI change; direct buttons offer an explicit alternative to automatic matching.
