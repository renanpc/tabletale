# Speaker feature verification and release gates

**Status:** Planned verification. No recognition results or performance numbers below are claimed as already achieved.

## Test corpus and calibration

Build an opt-in, locally stored evaluation set for the actual shared microphone and intended table. Give every clip ground-truth physical speaker, active PC, role, start/end speech intervals, transcript and listening NPCs. Include English and Brazilian Portuguese.

Use separate enrollment, calibration and held-out evaluation recordings, preferably from different sittings. Crops of the same original recording must not be split across training/calibration and evaluation as if they were independent samples. Preserve dataset/version hashes and the exact model/preprocessing/threshold configuration in each report.

Recommended initial coverage:

- Four to eight regular speakers including the GM; use the actual campaign group when available.
- At least three enrollment clips per person, totaling approximately 20–30 seconds of usable speech, captured at their normal seat.
- At least 300 held-out eligible single-speaker utterances and 300 unknown/negative trials across multiple people/conditions. Grow the sample if the confidence intervals are too wide to justify the claimed quality.
- Natural voice, usual character voice, short answers, whispering, laughter, strong emotion, changed seat distance, room noise/music and realistic microphone placement.
- “Same human, different PC” and “different human, same PC” scenarios with explicit casting changes.
- Sequential speakers inside one recording; overlap at several durations; NPC audio played through the actual room output.

Cosine thresholds and runner-up margins are selected using calibration data, then frozen before held-out evaluation. Benchmark each candidate under the same corpus and report performance by speaker, language, clip duration and condition. Do not copy a model card's benchmark or an example threshold into the release claim.

## Quality and resource targets

These are proposed release targets for a qualified room setup, to be measured in milestones 08–12:

| Measure | Target and interpretation |
|---|---|
| Incorrect automatic named assignment | At most 1% on eligible held-out single-speaker utterances; prefer abstention over guessing. Report numerator, denominator and uncertainty interval. |
| Automatic coverage | At least 90% on normal single-speaker, enrolled, sufficiently long speech in the calibrated setup; report stress conditions separately. |
| Unknown incorrectly assigned to an enrolled player | At most 1% measured false acceptance on held-out guest/negative trials; never claim this from a handful of demos. |
| Short/noisy/acting-voice ambiguity | Explicit unknown/review fallback; no forced coverage target that encourages unsafe guesses. |
| NPC private identity leakage | Zero forbidden private fields in serialized prompts/history/recaps. Zero private canary names leaked in the defined behavioral regression suite. |
| Introduction correctness | All deterministic positive/negative cases pass; ambiguous evidence produces review, not an automatic canonical fact. |
| Processing overhead | Initial target: warm speaker attribution adds no more than 300 ms at p95 for ordinary 2–10 second clips, excluding existing endpoint silence and ASR/LLM/TTS. Measure wall-clock critical path, not just model compute. |
| Segmentation overhead | Separate milestone-11 budget: target less than 1 second p95 added latency on ordinary 5–15 second captures. If unmet, expose reviewed/batch mode rather than silently delaying every reply. |
| GPU/RAM | No extra GPU model in the default path; initial speaker-worker resident-memory budget 1 GiB and bounded CPU threads. Record actual peaks and contention. |
| Input durability | Every acknowledged capture either has one accepted result or an explicit recoverable pending/rejected state; no silent drops. |

A sample of 300 trials with zero errors still has statistical uncertainty. Report confidence intervals and repeated-session variation. If false matches exceed budget, adjust thresholds/model/enrollment and rerun the held-out protocol; do not lower quality gates to mark a milestone complete. If coverage is low under a difficult setup, expose the setup as needing review/manual attribution.

## Required behavior scenarios

| ID | Scenario | Expected result |
|---|---|---|
| ST-01 | GM roster contains real player name and secret PC name; player has not introduced themselves | Neither private name appears in the NPC payload or reply; contact is unnamed. |
| ST-02 | Same unnamed player speaks, another player speaks, first player returns | Stable distinct contacts and correct addressee; no invented introduction. |
| ST-03 | “My name is Alaric” / “Meu nome é Alaric” | Current listening NPC learns a reported name and can use it in the immediate reply. |
| ST-04 | Roster says Alaric; player introduces themselves as Raven/Corvo | NPC uses the alias, without disclosing or correcting it to the private name. |
| ST-05 | “I am a wizard”, “Alaric sent us”, or an OOC comment mentions a name | No false self-introduction. |
| ST-06 | Speaker A says “This is Mira” without a clear referent | Candidate requires review; Mira is not assigned to A automatically. |
| ST-07 | Two present/listening NPCs hear the same introduction; a third NPC is absent | Only the intended listening NPCs learn it. Switching to the absent NPC keeps the contact unnamed. |
| ST-08 | Known PC returns in a new conversation or after restart | Correct acquaintance persists under the same campaign/perception policy. |
| ST-09 | Similar voices, a guest, a very short “yes”, clipping or distant speech | Best/runner-up and quality gates abstain when uncertain; no last-speaker-name inheritance. |
| ST-10 | Same human changes active character | Correct portrayal changes; former PC's introduction, relationship and private facts do not transfer. |
| ST-11 | GM narrates, speaks OOC and then deliberately speaks as a PC | Explicit role determines routing; voice identity alone does not choose the role. |
| ST-12 | English-enrolled speaker switches to pt-BR and back | Physical continuity is tested; language never forces a new identity or translates aliases. |
| ST-13 | Player changes accent/acting voice or uses a disguise | Acoustic uncertainty and GM perception policy are respected; no supernatural identity reveal. |
| ST-14 | Two players speak sequentially in one capture | Segment boundaries/transcripts remain ordered and the NPC responds to both contributions. |
| ST-15 | Two players overlap | Clear split only where supported; ambiguous audio is flagged and can be repeated or assigned manually. |
| ST-16 | Player B interrupts the NPC's reply to A, followed by C | Playback stops according to policy; accepted B/C contributions survive with separate attribution and no cross-contact memory. |
| ST-17 | NPC speech plays through the room speaker | No new player, automatic enrollment, player turn or introduction is created from confirmed playback. |
| ST-18 | Network retry/reconnect duplicates recording/acceptance commands | One accepted utterance/group/introduction event; no duplicate response. |
| ST-19 | NPC selection changes while recognition is running | Late result stays in old scope/pending review and cannot reach the new NPC. |
| ST-20 | GM corrects a wrong speaker before and after generation starts | Atomic pending correction or explicit invalidation/retry; historical audio is not rewritten as if never spoken. |
| ST-21 | Corrected name spelling, cluster merge/split and false identity claim | Provenance retained; affected contact projection is rebuilt without silently changing unrelated turns. |
| ST-22 | Scene rewind, later arrival and explicit prior acquaintance | Only timeline-valid, perceptible identity events appear. |
| ST-23 | Voice model upgrade or missing model | Incompatible profiles are unavailable until rebuilt; manual mode works and no implicit cloud fallback occurs. |
| ST-24 | Delete a voice profile; export/restore without biometrics | Voiceprints are gone/re-enrollment required, while intended fictional acquaintance remains. |
| ST-25 | Delete a conversation with identity evidence | Dependency choice is explicit; no dangling sources or unexpected loss/preservation of acquaintance. |
| ST-26 | Filled queue, worker crash, restart during enrollment/segmentation/acceptance | Bounded resources and recoverable durable state; no accepted speech lost or duplicated. |
| ST-27 | Legacy GM-only conversation, typed input and feature disabled | Existing behavior remains usable, with no manufactured attribution of old speech to players. |
| ST-28 | Interrupted and one-word NPC replies from the investigated Gundren transcript | Context preserves heard evidence without teaching the fragment style; incomplete output is handled before normal speech completion. |

## Test layers

**Domain/storage tests:** campaign ownership, casting effective ranges, immutable attribution revisions, contact projection, name-claim extraction, timeline, idempotency, correction/merge/split rules, migration and deletion dependencies.

**Adapter tests:** validated audio, exact model/profile compatibility, duration/noise gates, open-set threshold/margin logic, deterministic fake-worker lifecycle, obsolete results and bounded queues. Unit tests use fixed vectors/fakes, not downloaded model weights.

**Prompt boundary tests:** serialize exact messages and search for forbidden private fields and canary names; cover current input, older turns, summaries, retries, exports/re-imports and target IDs. Test that player speech cannot issue arbitrary backend identity operations through text or JSON.

**Model behavioral tests:** use the configured local LM and fixed scenarios to check unknown names, aliases, introductions, several contributors and complete replies. Report model/version/settings and repeat runs; deterministic payload privacy tests remain mandatory even when a model behavior sample happens to pass.

**Browser tests:** enrollment/calibration flow, manual selection, speaker chips, role toggles, transcript correction, uncertain review, language labels, reconnect, keyboard use and phone viewport. Use an isolated test library and synthetic media for automation. Confirm actual room microphone/playback separately.

**Real audio acceptance:** use the held-out table corpus and at least one continuous 30-minute session with several speakers. Exercise NPC swapping and both conversation languages. Log metadata/timings rather than dumping voiceprints into diagnostics.

**Portability/recovery:** migrate an existing library, restart with pending work, restore with and without enrollment material, import legacy packages, delete a speaker and clean up conversation evidence. Verify integrity with foreign-key checks and asset/reference audits.

## Required release evidence

Save model/artifact/license hashes, calibration settings, dataset split descriptions, per-condition confusion/abstention metrics, false-accept counts, uncertainty intervals, latency/resource measurements, prompt-leak assertions, browser evidence and recovery/restore results under `docs/reports/` with sensitive recordings and voiceprints kept in ignored local test data. Summarize known unsupported room conditions honestly.

Map every SC requirement to completed tests and the implementation milestone that owns it. A feature flag alone, a single-speaker demonstration or a successful enrollment does not satisfy the full feature's exit gate.
