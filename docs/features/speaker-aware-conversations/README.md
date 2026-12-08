# Speaker-aware NPC conversations

**Status:** In progress. Milestone 07 is complete; milestone 08 enrollment/matching diagnostics are available with real-table validation pending. Milestone 09 has an opt-in live preview; its remaining gates are outstanding. Schema 21 adds explicit cross-device recorder handoff to linked word-level repetition, queued corrections, accepted boundaries, history replay, NPC acquaintance, ordered groups, source-chain recovery, reply timing/carry-forward and frame reuse review. Schema 22 adds whole failed-capture recovery (private local verification), with complete saved review and explicit ordered commitment. Real-table/release gates remain outstanding.  
**Prepared:** 2026-12-01.  
**Primary setup:** One shared room microphone, confirmed by the GM.  
**Languages:** English and Brazilian Portuguese.  
**Runtime:** Local recognition, transcription, NPC reasoning and speech.

NPC acquaintance: implementation evidence and limits (private local verification).

Release status: SC-01–20 requirement audit and remaining gates (private local verification).

Reviewed ordered contributions: [usage and limits](../../ordered-contributions.md), partial milestone-11 evidence (private local verification).

Recorder handoff/release work: partial milestone-12 evidence (private local verification).

Live preview: implementation evidence and remaining gates (private local verification).

Enrollment diagnostics: [setup and real-player recording collection](../../speaker-enrollment.md), partial milestone-08 evidence (private local verification).

Manual foundation now available: [usage](../../table-speakers.md), verification (private local verification).

## The feature

Players speak directly to the selected NPC. The application distinguishes speakers and associates each accepted utterance with the appropriate participant. The NPC can follow the conversation with different people before learning their names, and remembers an introduction when it actually hears one.

Recognizing a voice must never grant the NPC access to the private player roster or character sheet.

For example, the GM privately registers Alex as the player of Alaric. When Alex first speaks, Gundren receives an anonymous participant reference, not either name. If that participant says “Meu nome é Alaric”, Gundren can subsequently address him as Alaric. Sildar does not acquire that introduction unless he was present and listening or learns it through a later established event.

```mermaid
flowchart LR
    A[Room microphone] --> B[Recognized voice or unknown speaker]
    B --> C[Private GM mapping: player and current character]
    C --> D[NPC-specific contact and what this NPC has learned]
    D --> E[Speaker context plus spoken words]
    E --> F[Local NPC reply]
```

The private mapping is an internal routing mechanism. Only the NPC-specific view reaches the language model.

## Product rules

| ID | Requirement |
|---|---|
| SC-01 | Distinguish recurring speakers through one shared microphone, with enrollment available for better identification. |
| SC-02 | Preserve a stable anonymous speaker/contact identity before an in-world introduction. |
| SC-03 | Keep real player identity, character casting and NPC acquaintance separate. |
| SC-04 | Pass a scoped speaker flag with every accepted player utterance, history entry and reply target. |
| SC-05 | Never expose a private roster name, character sheet, voiceprint or hidden character identity merely because a voice matched. |
| SC-06 | Learn direct introductions automatically when speaker attribution and transcript evidence are sufficiently reliable. |
| SC-07 | Store introduced names as what the NPC was told; a false name does not become a canonical campaign fact. |
| SC-08 | Keep acquaintance and identity claims specific to the NPC and campaign timeline. |
| SC-09 | Support confidence-based abstention, guest speakers and GM correction without silently choosing the nearest player. |
| SC-10 | Separate player dialogue, GM narration and out-of-character conversation. |
| SC-11 | Handle the same human playing different characters through explicit casting/mode controls. |
| SC-12 | Preserve complete utterances, speaker order and every accepted player's point through interruptions and retries. |
| SC-13 | Split sequential speakers within a capture in the complete feature; detect or defer ambiguous overlap. |
| SC-14 | Prevent NPC loudspeaker playback from becoming a new player identity, message or introduction. |
| SC-15 | Continue supporting English and pt-BR, including names, aliases and character voices. |
| SC-16 | Keep operation local, share models, bound queues and retain actual worker occupancy during cancellation. |
| SC-17 | Make attribution, corrections, NPC-visible knowledge and the reply's addressee inspectable in the interface. |
| SC-18 | Persist across restarts and support backup, export, restore, deletion and model upgrades deliberately. |
| SC-19 | Maintain manual speaker selection and typed conversation when automatic recognition is unavailable. |
| SC-20 | Use conservative, tested defaults and measurable release gates rather than promising perfect voice recognition. |

## Recommended experience

### Campaign setup

1. Open a new **Players & characters** panel.
2. Add private player labels and their player characters. These are separate from the existing NPC library.
3. Optionally enroll each speaker using several short recordings through the actual room microphone. Enrollment is a private setup action, not an NPC introduction.
4. Assign the character each player currently portrays. A player may have multiple saved characters, but the active portrayal must be explicit.
5. Add the GM's voice profile and set the GM's default role to narration. Give the GM a quick control for speaking as a character.
6. Calibrate matching using held-out speech from the actual table, including an unenrolled guest and the room's NPC playback.

Enrollment is recommended for the regular group. An unenrolled guest can still become “Speaker A” and later “the same speaker as before”. Unknown clustering is session-scoped until the GM deliberately links it to a saved participant.

### During play

1. Select the NPC and scene, then start table listening.
2. Each player speaks normally. The app displays attribution beside their complete transcript.
3. A confident match to a player with one active character can be submitted automatically. Uncertain attribution is held for review or submitted anonymously according to the GM's selected policy.
4. The NPC addresses the speaker using only the name or description it has actually learned. Otherwise it uses ordinary anonymous address: “friend”, “traveler”, “you”, or an established description.
5. The GM can correct the speaker, current character, spoken name, input role or whether the NPC could hear the line.

The private interface might show **Alex → Alaric** while the NPC-visible panel shows **Unknown traveler; heard this voice earlier**. These are intentionally different views.

### An introduction

The participant says “Meu nome é Alaric” / “My name is Alaric”. If the line is accepted as in-character speech, attribution is resolved, and the name has clear transcript evidence, the backend records **Gundren was told this participant's name is Alaric**. The first reply can use the name immediately. This creates a personal belief/contact event, not an approved global identity fact.

If the participant instead says “Pode me chamar de Corvo” / “Call me Raven”, that alias is what Gundren learns. The private roster's actual name remains hidden.

## Delivery order

| Milestone | Outcome | Depends on |
|---|---|---|
| [07 — Identity foundations](../../milestones/07-speaker-identity-foundations.md) | Player/PC/contact model, manual attribution and the NPC knowledge boundary | Existing 00–06 and current language support |
| [08 — Local voice enrollment](../../milestones/08-local-speaker-enrollment.md) | CPU embedding worker, enrollment, calibration and anonymous matching | 07 |
| [09 — Shared-microphone attribution](../../milestones/09-shared-microphone-attribution.md) | Automatic speaker flags on complete single-speaker utterances | 08 |
| [10 — Introductions and acquaintance](../../milestones/10-npc-acquaintance.md) | Automatic introduction learning, aliases and per-NPC continuity | 09 |
| [11 — Speaker changes and turn groups](../../milestones/11-multi-speaker-turns.md) | Multiple sequential speakers in a capture, grouped replies and overlap recovery | 09–10 |
| [12 — Verification and release](../../milestones/12-speaker-feature-release.md) | Real-table quality, privacy, performance, portability and recovery verification | 07–11 |

Milestones 07–10 deliver the first end-to-end automatic version for orderly turn taking. Milestones 11–12 complete and harden the planned shared-room feature. Do not mark the feature complete after manual attribution or an embedding demo alone.

## Scope and limits

- The first automatic version expects one person speaking at a time. Full separation of simultaneous voices is not promised; overlap may require repetition or manual assignment.
- Voice matching identifies an acoustic speaker, not the fictional character they intend to portray. Acting voices, disguises and changes of character require explicit controls and additional samples.
- Individual phones/microphones can later provide an additional attribution hint, but they are not required for this plan.
- Matching is a conversational aid, not authentication or automatic permission to reveal an NPC's secrets.
- Interface labels, player enrollment phrases and public examples need English and pt-BR coverage. A complete translation of every application screen is a separate task.

## Supporting documents

- [Identity and NPC knowledge rules](identity-and-knowledge.md)
- [Architecture, persistence and API changes](architecture.md)
- [Verification scenarios and release gates](validation.md)
- [Model candidates, sources and decisions](models-and-decisions.md)
- [Private corpus preparation, frozen model comparison and statistical reporting](../../speaker-corpus-evaluation.md)

## Decisions already made

Use the shared room microphone as the primary path. Keep the existing LM Studio, Whisper and TTS services. Add a dedicated local CPU speaker worker behind an adapter. Prefer uncertain/anonymous attribution over confidently assigning the wrong player. Keep automatic personal introduction learning separate from the existing GM-approved campaign facts. Preserve the existing NPC/profile/voice behavior when table mode is disabled.

The exact embedding artifact, segmentation model and similarity thresholds are implementation choices to settle with the milestone-08 benchmark; they are not assumptions of proven accuracy.
