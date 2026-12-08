# Milestone 03 implementation plan

Status: complete. All six steps passed the requirement-by-requirement audit (private local verification). The implementation includes the complete activation/switching boundary and a minimal real turn workspace so recording, transcription, language generation, synthesis and playback can be verified end to end. Milestone 04 still owns automatic endpointing, richer transcript review, interruption and sustained-session refinement.

1. Add schema 5 for named/archived conversations, durable activation generations, idempotent turns, ordered scoped events and playback receipts. Preserve previous data and migrations.
2. Implement the single server-authoritative coordinator. Freeze profile/voice/model settings at activation; validate ownership and sequence; invalidate previous work before acknowledging a switch, including failures.
3. Connect a real typed/manual-recording turn pipeline to the existing LM Studio model, one local transcription worker and the shared speech worker. Bound queues; prioritize active speech over previews; preserve actual worker occupancy after cancellation.
4. Add the conversation workspace, explicit new/resume/archive controls and active identity. Gate submission/recording on acknowledgement, stop media immediately on navigation, reject stale envelopes and recover with command IDs after reconnect.
5. Verify three independent histories, edits/revisions, every switching stage, rapid/out-of-order activation, late results, backpressure, worker occupancy, failures, reconnect/restart and real local inference/browser behavior.
6. Audit every milestone requirement against evidence; update guides, decisions, progress and verification notes. Leave the prototype and LM Studio running untouched.
