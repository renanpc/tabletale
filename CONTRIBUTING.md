# Contributing to TableTale

Start with setup and development in [README](README.md). Windows/Python 3.12 and Node 24 are the current tested environment. Run `verify.ps1` before proposing application changes; current isolated browser scenarios are listed in the README.

Use synthetic campaigns, player identities, transcripts and generated test tones. Never commit actual settings, keys, recordings, voiceprints, databases, campaign exports, certificates, model weights or local diagnostics. `.gitignore` protects common paths, but review staged content before pushing. Machine-specific reports stay under ignored `docs/reports`.

Preserve immutable migrations, revisions, accepted inputs and playback provenance. Changes must maintain NPC isolation, permitted-knowledge boundaries and cancellation of obsolete output. Keep ordinary GM controls simple and diagnostic/recovery tools outside the main speaking flow.

Describe the concrete problem, resulting behavior and validation in pull requests. Distinguish real model/room observations from synthetic tests. Billable generation, model downloads and private biometric evaluation are not prerequisites for ordinary unit tests.

TableTale's original source code and documentation use the [Apache License 2.0](LICENSE). Unless explicitly stated otherwise or covered by a separate agreement, contributions intentionally submitted for inclusion are offered under that license. Preserve existing copyright, license and third-party attribution notices, and submit only material you are entitled to contribute. See [NOTICE](NOTICE) for project attribution.
