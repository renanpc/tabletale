# Milestone 10 — Introductions, aliases and NPC acquaintance

**Status:** Complete — software/domain, browser, local-model and preservation gates verified 2026-12-01  
**Depends on:** 09  
**Goal:** NPCs automatically learn who a participant says they are, without learning hidden roster identities.  
**Relative size:** Large.

## Implementation steps

- [x] Add append-only NPC identity events, per-contact projections and evidence receipts scoped by campaign, NPC and scene position.
- [x] Implement conservative English/pt-BR first-person introduction/alias extraction from accepted transcripts.
- [x] Apply automatic learning only to resolved, in-character, audible input with direct evidence; keep ambiguous subjects/names as reviewable suggestions.
- [x] Make a valid introduction available for the immediate reply and subsequent turns, including across conversation restarts.
- [x] Preserve false names and titles as reported beliefs instead of canonical campaign facts.
- [x] Handle clear third-party introductions with resolved subjects; otherwise require GM review.
- [x] Add explicit prior-acquaintance, recognition suppression/disguise and listening-NPC controls.
- [x] Implement name spelling corrections, changed aliases, contact merge/split previews and retcons with supersession history.
- [x] Add **NPC acquaintance** UI with source utterance/evidence and the difference between private identity and known name.
- [x] Extend deletion, packages, backups and scene rewind behavior without bypassing existing approved-knowledge safeguards.

## Acceptance criteria

- [x] An unnamed speaker can introduce themselves as Alaric/Corvo; Gundren learns that claim and addresses the same contact accordingly.
- [x] A different/absent NPC still lacks that name unless it heard or was explicitly told the introduction.
- [x] Private canonical names never replace a player's spoken alias in prompts, history or replies.
- [x] “I'm a wizard”, “Alaric sent us” and OOC descriptions never become self-introductions.
- [x] An interrupted NPC reply does not erase the accepted player's introduction; discarded/rejected input does not create one.
- [x] Duplicate acceptance/retry creates one event, and later corrections remain traceable.
- [x] Scene rewind, disguises and changes of character respect the perception/casting rules.
- [x] No global campaign fact is auto-approved by the personal acquaintance workflow.

## Evidence and handoff

Cover SC-02–08, SC-10–11, SC-15 and SC-17–18 plus the introduction/privacy cases in [validation](../features/speaker-aware-conversations/validation.md). This completes the first end-to-end automatic version for orderly turn taking; continue with multi-speaker captures and release verification.

See verification, deployment evidence and scope limits (private local verification) and [usage](../npc-acquaintance.md). Schema 13 is running locally. Actual shared-room recognition/echo/performance qualification remains with milestones 08/09/12; multi-speaker captures remain milestone 11.
