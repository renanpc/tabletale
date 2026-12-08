# Milestone 07 — Player, character and NPC identity foundations

**Status:** Complete — verified 2026-12-01  
**Depends on:** Existing milestones 00–06 and current language support  
**Goal:** establish correct identity/knowledge behavior before introducing probabilistic voice matching.  
**Relative size:** Medium.

## Read first

- [Feature overview and requirements](../features/speaker-aware-conversations/README.md)
- [Identity and knowledge contract](../features/speaker-aware-conversations/identity-and-knowledge.md)
- [Architecture and persistence](../features/speaker-aware-conversations/architecture.md)

## Implementation steps

- [x] Append migrations for private players, PCs, table sessions/casting, NPC contacts and attribution/input snapshots. Back up the current populated library first.
- [x] Keep NPC `characters` separate from player-character records; enforce campaign scope on every association.
- [x] Add private roster/casting APIs and **Players & characters** UI with explicit GM, PC-dialogue and OOC roles.
- [x] Add manual speaker/character attribution to typed and reviewed audio input. Leave legacy conversations as GM narration.
- [x] Implement a server-owned NPC-visible contact projection that omits roster names, sheets and physical-player metadata.
- [x] Extend generation/history/recaps/retry snapshots to preserve attributed inputs without leaking private labels.
- [x] Repair the investigated interrupted/fragmented-history behavior as a prerequisite to adding more speaker examples; retain played evidence without assuming unplayed output was heard.
- [x] Add current-speaker/addressee metadata and an interface preview of **what this NPC knows**.
- [x] Add foundational package/deletion dependency handling for the new records; do not defer integrity until the final milestone.
- [x] Ship behind a table-mode flag, with the existing single-GM flow retained.

## Acceptance criteria

- [x] Two manually selected, unnamed PCs remain distinct to the same NPC without exposing their private names.
- [x] Changing NPCs never transfers acquaintance implicitly.
- [x] GM narration, player speech and OOC material use the correct routing rules.
- [x] Same-human/different-PC and different-human/same-PC casting changes work without automatic relationship transfer.
- [x] Exact prompt/history/summary payload tests contain no forbidden private IDs/names/sheets.
- [x] Retried and interrupted turns retain speaker snapshots and complete accepted input.
- [x] Legacy data migration, feature-off use, typed input, current English/pt-BR voice flows and archive/delete safeguards pass.

## Evidence and handoff

Record migration/prompt-boundary/browser/regression evidence. Map coverage to SC-03–05, SC-10–12 and SC-17–19. The next milestone consumes the manual/domain contracts; this milestone does not claim automatic voice recognition.

Verification: milestone-07 evidence and limits (private local verification).
