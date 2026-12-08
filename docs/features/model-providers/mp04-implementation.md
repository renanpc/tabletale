# MP-04 execution plan

2026-12-04. Implement OpenAI Responses, native Anthropic Messages and direct Ollama Cloud behind the schema-27 provider contract. The approved visual design is recorded in [configuration-design.md](configuration-design.md); its production screens remain MP-05.

1. Add shared bounded cloud transport, official-origin validation, credential resolution, safe typed errors and explicit cancellation/total/idle deadlines. Never retry generation automatically or follow authentication redirects.
2. Implement text-only Responses SSE with `store:false`, native Messages SSE with a pinned documented API version, and hosted Ollama NDJSON. Require terminal completion, reject tools/refusal/truncation, preserve Portuguese question punctuation, and retain available usage/request evidence on failed attempts.
3. Discover account-visible OpenAI/Claude models and Ollama's hosted catalogue independently of localhost. Bound pagination, cache by connection revision, omit unverified tuning parameters, and conservatively validate mandatory context before submission.
4. Add metadata-only connection checks and a separate explicit neutral Test reply API. The latter requires an acknowledgement of possible API charges, uses fixed sample text, and never reads campaign/profile/history/audio.
5. Test exact hosts and authentication, fragmented UTF-8/framing, malformed/oversized/stalled streams, errors, incomplete output, cancellation, private-field canaries, frozen attempts, key handling, and local TTS integration in isolated libraries.
6. Run backend/frontend regressions and build. Document real cloud generation as pending unless configured accounts and explicitly authorized billable smoke scope are available. No campaign/model defaults are changed by implementation.

Completion evidence belongs in MP-04 verification (private local verification). No schema migration is expected.
