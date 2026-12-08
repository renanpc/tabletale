# Milestone 02 implementation plan

Status: complete. Scope: configure independent character voices and synthesize local previews; microphone conversations and active-character coordination remain later milestones. All six steps passed the requirement-by-requirement audit (private local verification).

1. Add schema 4 for retained source/reference assets, immutable preset revisions, character assignments, and durable preview jobs. Preserve previous migrations and data.
2. Validate/decode audio, retain original bytes with hashes, normalize/resample and trim references, expose original/normalized preview and re-trimming.
3. Add shared preset CRUD, explicit shared-update confirmation, copy-for-independence, version-checked character assignment, preview text and pronunciation rules.
4. Run one lazy, serialized Chatterbox process per platform with immutable jobs, bounded CPU conditioning cache, preparation/status/error reporting, cancellation/discard, and explicit model release.
5. Build the character voice editor, asset upload/trim/preview, settings, shared-preset actions, and queued speech test/replay without microphone activation.
6. Verify invalid inputs, persistence/upgrades, isolation, shared edits/copying, caching, cancellation, queue bounds, and real local synthesis for three separately configured NPCs. Inspect browser flows and update milestone evidence.

The platform can use the existing tested GPU interpreter without modifying the prototype, or a dedicated runtime installed through the supplied speech setup script. No GPU model loads merely from browsing idle characters. Core voice runtime uses cached local weights.
