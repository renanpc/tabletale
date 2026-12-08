# MP-05 execution plan

Implement the [approved configuration screens](configuration-design.md). Keep the warm application theme and the voice-first talking screen. Schema remains 27: existing immutable attempt snapshots and scoped activation commands provide model-change audit evidence.

1. Add typed frontend model APIs and compact Settings → AI models connections. Expand one provider at a time; keep credentials write-only/PC-only, support local/cloud Ollama, version conflicts, explicit metadata checks and separately acknowledged neutral Test reply.
2. Add reusable campaign/NPC selection forms with live model discovery, exact-ID entry, unavailable saved IDs, inheritance, supported advanced tuning and contextual cloud text disclosure. Preserve profile/voice/language ownership and unsaved edits.
3. Add model-only acknowledged activation changes with expected-selection checks. Preserve frozen profile/voice and conversation, invalidate old output, retain saved sources, and never generate a greeting.
4. Add audited Retry with current model alongside ordinary frozen-model Retry. Reuse immutable attempt snapshots for intent evidence, check attempt/choice versions atomically and retain command idempotency across lost acknowledgements. No migration or destructive history rewrite.
5. Show the effective model quietly in conversation options and execution provenance in history. Keep direct GM/player starts, independent recognition options, automatic intake, source recovery and local TTS intact.
6. Verify backend lifecycle/portability/privacy, frontend save/conflict/secret flows, and real desktop/mobile browser configuration with deterministic provider fixtures. Run regressions, typecheck/build and record evidence. Production deployment/account measurements remain MP-06; do not mutate actual campaigns for tests.
