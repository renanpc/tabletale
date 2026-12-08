# Product requirements

## Planned extension: player-to-NPC speaker awareness

The 2026-12-01 [speaker-aware conversation plan](features/speaker-aware-conversations/README.md) adds requirements SC-01–20 and milestones 07–12. The primary setup is one shared room microphone. Automatic physical-speaker identification, private player-character casting and NPC-specific acquaintance are separate concepts. NPCs may distinguish recurring anonymous speakers but acquire names only from permitted in-world introductions or explicit GM-established prior acquaintance. The extension includes English/pt-BR support, abstention/manual correction, role controls, source-preserving personal memory and measured local/offline operation. Its scope and acceptance criteria are planned, not existing behavior.

## Users and initial scope

The primary user is a single GM running a tabletop campaign on a Windows PC with an NVIDIA GPU. They may maintain many NPCs and conversations, but only one NPC receives the microphone and speaks at a time in the first release.

A character being available does not imply a dedicated model instance or a background conversation. Simultaneous autonomous NPC conversations are deferred.

## Main workflow

1. Open or create a campaign.
2. Find an NPC in its roster, or create/duplicate one.
3. Edit the character profile and choose a voice.
4. Preview the voice independently of the microphone.
5. Activate the NPC and open a new or saved conversation.
6. Describe the scene as GM or speak as an in-world character.
7. Converse by microphone or typed input.
8. Switch to another NPC, preserving the previous conversation.
9. Resume later, including after an application restart.

## Screens

| Screen | Requirements |
|---|---|
| Campaign library | Create/open campaigns, recent campaigns, archive, import/export |
| Character roster | Search, tags, portraits, favorites, readiness, active-character indication |
| Character editor | Full profile, revision history, voice assignment, response preferences |
| Conversation workspace | Active NPC identity, transcript, microphone, playback, interruption, replay |
| Campaign notes | Shared setting facts, GM-only notes, selectively assigned events and memories |
| Settings and diagnostics | LM Studio connection, engine readiness, audio devices, GPU usage, logs |

Keep the roster accessible beside the conversation. The active character must be unmistakable before microphone submission.

## Character configuration

Persist a stable character ID, name, description, optional portrait, campaign association, tags, favorite/archive state, profile revisions, voice assignment, response preferences, conversations, and approved memories.

The profile editor is one freeform field. Offer this optional template:

```text
IDENTITY AND PERSONALITY
Temperament, values, flaws, mannerisms, and speaking style.

HISTORY AND RELATIONSHIPS
Established past events and people the character knows.

KNOWLEDGE AND SECRETS
Known facts, suspicions, private information, and disclosure boundaries.

CURRENT INTENTIONS
Immediate goals, motives, priorities, and likely actions.

CURRENT SITUATION
Scene facts already established by the GM.

ROLEPLAYING AND RESPONSE STYLE
How to respond to GM direction, action questions, and in-world dialogue.
```

Save profiles to the local database, not solely browser storage. Preserve previous revisions. Editing an active profile creates a draft; an explicit Apply operation uses it at a safe turn boundary. Earlier turns retain their original profile revision. Stop/start may be the initial safe application mechanism.

Provide duplication, archive/restore, and per-character reset-to-template. Do not silently overwrite edited profiles when bundled templates change.

## GM interaction

- Start silently and wait for the GM's first scene or dialogue.
- Treat scene descriptions as direction rather than assuming all input is speech addressed to the NPC.
- Respond to action questions with the NPC's intended action, controlling only that NPC.
- Let the GM resolve success, outcomes, and other characters' reactions.
- Respect the character's knowledge, intentions, and established facts.
- Avoid forcing every answer into a question or recurring quest pitch.
- Account for all distinct points in a multi-sentence utterance.

## Gundren template

Provide a starting template for Lost Mine of Phandelver, before the journey:
- Gundren is a dwarven prospector, related to Tharden and Nundro.
- His family has rediscovered Wave Echo Cave; he is excited but guarded.
- His current intention is to hire trustworthy cargo escorts.
- The starting offer is 10 gp per adventurer for safe delivery to Barthen's Provisions in Phandalin.
- Gundren and Sildar Hallwinter plan to ride ahead; the party brings the wagon.
- He does not foresee future ambushes, kidnappings, or hidden villains.
- The GM still establishes the actual meeting scene and may change the situation.

Distinguish documented campaign setup from optional temperament interpretation. Preserve source notes alongside templates and avoid copying full adventure chapters. The prototype cross-checked its opening setup against this [Goblin Arrows reproduction](https://www.scabard.com/pbs/campaign/3951866/adventure/4228401). Official chapter access may require an entitled D&D Beyond session.

## Voices

Per character: reference audio, optional reusable voice preset, supported generation settings, output gain, playback speed, pronunciation guidance, and preview sentence.

Support upload, playback, replacement, trimming, validation, and Test voice. Identify unreadable audio, excessive silence, clipping, and unusable duration. Normalize accepted inputs to the engine's required format while retaining the original asset.

Separate model controls from playback adjustments; do not advertise unsupported pitch/emotion controls. Reusing or editing a shared preset must be explicit. Offer copying a preset for independent changes.

## Conversations and memory

Allow multiple named conversations per NPC, with new/resume/archive/export actions. Persist transcripts and generated replies across refreshes and restarts. Provide transcript correction before submission, retry, and speech replay.

Separate profile facts, conversation context, and lasting approved memories. Suggested memories require GM approval. An improvised reply must not silently become campaign canon.

Record generated text separately from audio playback progress. An interrupted reply must not imply that its entire text was heard or its intended actions happened.

## Voice interaction

Support automatic voice detection, push-to-talk, and typed input. Include Send speech, Stop playback, test voice, and replay.

Show loading, listening, recording, transcribing, generating, preparing speech, playing, and recovery states separately. Prepare engines before indicating readiness. An empty or prematurely closed model stream is an error, not a successful empty response.

For barge-in: stop playback, record the complete new utterance through sentence pauses, then answer that transcript. Keep an explicit endpointing control for noisy rooms.

## Later scope

After the reliable first release: directed alternating NPC turns, NPC-to-NPC scenes, additional engines, advanced memory suggestions, and optional remote access. No autonomous multi-speaker conversations, LAN service, cloud accounts, or cloud inference in the initial scope.

