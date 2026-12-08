# Simple NPC voices and one campaign language

Approved 2026-12-03. Each campaign uses one language, shared by speech recognition, NPC responses, generated voice previews and spoken replies. There is no NPC language override. The application default only seeds newly created campaigns.

The normal NPC voice flow is **Choose a voice → Preview voice → Save voice**. Named local voices do not require a reference recording. **Use a recording** reveals an upload and a single sample player; normalization uses the existing local asset pipeline automatically. Speaking speed and volume are under **More options**. Advanced library/revision tools remain accessible there. Saving a shared voice automatically creates an independent preset for the edited NPC; other NPCs keep their existing assignment. Technical model, queue and revision controls are absent from normal setup.

## Storage and behavior

Schema 24 adds the campaign language and makes reference assets optional for built-in voice revisions. Draft previews have no voice revision and do not assign or create a preset. They still use the existing bounded serialized speech queue, persisted jobs, cancellation and scoped generated WAV artifacts. Explicit Save checks both NPC version and voice revision, then publishes/assigns atomically. Cloned voices still require a campaign-owned reference. Built-in language-compatible voice choices are validated server-side.

Existing campaign language is inferred from the most recently maintained active NPC with an explicit language, falling back to the application default and English. Existing per-NPC language data remains preserved for legacy history, but no longer overrides the campaign. All existing voice rows, references, jobs, transcripts, enrollment and identity evidence remain unchanged by migration. Earlier migration checksums remain immutable. Table rebuilding occurs transactionally with a complete foreign-key check before commit; regular connections always enforce foreign keys.

Changing a campaign language invalidates its active conversation, requiring Resume in the new language. Accepted historical audio and recovery recordings retain their original snapshots. Built-in voices use the corresponding compatible slot when the language changes; the new effective voice is shown explicitly in setup. English offers Michael, Adam and Heart; Brazilian Portuguese offers Santa, Alex and Dora. Both use the same verified local Kokoro weights/runtime; recording-based voices retain Chatterbox.

## Verification

- Backend: campaign-wide language precedence, immutable historical language, invalidated active conversations, reference-free preview/save, independent shared-voice editing, stale version rejection, compatible options, portable imports/exports with nullable references, and a schema-23 upgrade preserving existing rows.
- UI: silent loading, campaign language shown without an NPC selector, preview without saving, reference-free Save, conditional recording upload, preview cancellation and retained unsaved choice.
- Browser: isolated real HTTP/SQLite and headless Chrome exercise complete basic preview/play/save, automatic recording upload, campaign language changes, filtered choices, per-NPC isolation, speed control and 320/390px layouts. The existing full voice-first browser suite also passes.
- Actual local speech: reference-free previews and saves in Portuguese and English; non-silent finite PCM audio, correct language/voice metadata, no reference assets created, no assignment before Save, and one shared worker. These checks do not qualify real-room speaker recognition.

Evidence: `work/simple-voice-new-tests.log`, `simple-voice-legacy-tests.log`, `simple-voice-full-tests-final.log`, `simple-voice-ui-final.log`, `simple-voice-tsc.log`, `simple-voice-browser.log`, `simple-voice-specific-browser.log`, and `simple-voice-live.log`. Real runtime report: `work/simple-voice-live-b_ibb0eh/report.json`.

Final results: all 360 backend tests and 101 UI tests passed, with TypeScript and the production build passing. The basic voice browser report is `work/simple-voice-browser-89680e28-0a26-4e94-9176-4091eb445028/report.json`; the broader voice-first regression report is `work/application-design-bc4e7f69-7a8c-4582-8e47-87d3aa97b55c/report.json`. A verified full backup precedes deployment. Schema 24 was applied while preserving original contents of all 65 tables (comparing existing columns), all earlier migration records and the currently assigned Gundren voice revision. Actual campaign language is `pt-BR`. Deployment evidence and read-only desktop/phone HTTPS screenshots are in `work/simple-voice-deployment-059619007e914b93a62a194b4e3d913e/`. The owned app remains running on port 3002; LM Studio and the authenticated LAN bridge remain available.
