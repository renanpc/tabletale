# Milestone 04 implementation plan

Status: complete. Delivered the first sustained multi-character local voice workspace, preserving the existing prototype and loaded LM Studio model. See the requirement audit and verification (private local verification).

1. Add schema 6 for durable reviewed recordings, retry attempts, individual speech chunks/playback receipts and source-linked bounded context summaries. Preserve prior migrations and original transcripts.
2. Add idempotent same-activation interruption and turn retry; reject late output by both activation and current turn/attempt. Track actual local worker occupancy after interruption.
3. Prepare and expose engine readiness before enabling microphone input. Validate empty/truncated model streams, missing assets and operation timeouts; provide visible recovery/retry controls.
4. Add ordered sentence-sized speech chunks with continuous playback, stop/replay and independent receipts. Preserve generated text and original attempts; never label unplayed text heard or actions resolved.
5. Build automatic voice detection with pre-roll, adjustable silence/sensitivity and configurable barge-in; push-to-talk and typed input; explicit Send speech; transcript review/correction and safe published-profile application.
6. Verify multi-sentence utterances, interruptions during each operation, retries/reconnect/restart, bounded context/summaries, real local sustained sessions across several independently voiced NPCs, browser recording/playback and backup restoration. Audit each milestone requirement and record release limits.
