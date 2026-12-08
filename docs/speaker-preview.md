# Speaker-aware preview — schema 26

**Schema-26 update:** [Automatic multi-speaker conversations](multi-speaker-conversations.md) now run during normal Voice first capture. Clean qualified groups can send automatically; simultaneous speech uses local two-voice recovery and always requires review. See the schema-26 verification (private local verification). The original checkpoint evidence below remains historical; real-room qualification is still open.

This local preview now detects clean multi-speaker groups in ordinary Voice first chat and holds recovered overlap for review. The speaker/group/acquaintance/recovery software is available; actual shared-room identification, overlap/echo, physical phone and sustained-table qualification remain open. See the SC-01–20 audit (private local verification). The archived version-0.7.0 schema-8 bundle remains separate; the application version string alone does not identify this preview's schema.

## Use the installed app

Run `./run.ps1` in the project folder and open `http://127.0.0.1:3002`. For phone microphone access, use the PC's authenticated HTTPS setup link and trusted local certificate as already configured. Do not copy its session token into public reports. The NPC starts silently; the GM establishes the scene.

Create private players/PCs and an enabled table session in **Players & characters**, then set their current castings. **Speak as** and typed input work without a speaker model. Physical identity, portrayal and NPC acquaintance remain separate. Use the [enrollment/calibration guide](speaker-enrollment.md) for real samples; enrollment is never an NPC introduction.

Choose **Identify speakers for this table** for the single-speaker path; keep review enabled while room quality is unmeasured. Use one speaker per recording there. For sequential voices in one recording, select **Multi-speaker recording review** and review all words, boundaries, speakers, roles and delivery before sending. Overlap is held/flagged, not magically separated. [Ordered contributions, interruption and recovery controls](ordered-contributions.md).

When a received recording failed, use **Recover this whole recording by repeating it**. A complete replacement review can be saved behind a full earlier backlog without teaching a name early. Explicitly commit it when its actual source position is ready. Original audio and every reviewed word remain available. Whole-capture evidence (private local verification).

## Install a separate preview copy

Use a `releases/rpg-platform-speaker-preview-schema22-*.zip` archive, whose adjacent JSON report identifies the exact hash/channel. Extract into a **new folder**, retain the manifest and open PowerShell there. Do not overwrite another installation's data or environments.

```powershell
.\setup.ps1
.\setup-speaker.ps1 -CompareModels -Segmentation
.\run.ps1
```

The first command requires the tested Python 3.12 and Node environment and installs the pinned app/npm dependencies. Optional speaker setup creates its own CPU environment and verifies downloaded model hashes. It supports Windows PowerShell through a file-based setup protocol and .NET SHA-256, avoiding inline Python quoting and optional hash-cmdlet dependencies. Setup may download dependencies/weights; inference then uses local files. The archive excludes settings, user databases, recordings/biometrics, environments, credentials and model weights.

LM Studio remains external: select the already downloaded local model and configure its local address in Settings. For local TTS/STT, configure an existing compatible runtime or follow the speech setup scripts and [voice guide](voices.md); `setup-portuguese.ps1` caches the multilingual models for pt-BR. A fresh copy's NPC needs an assigned voice preset for audible replies. Configure a different app port if another copy is running. Existing owned-launcher guards prevent two servers from writing the same library.

Use the app's package import/restore preview to transfer data deliberately. Campaign exports/manual backups exclude player biometrics by default; opt in only when those private recordings/voiceprints should transfer. Imported campaigns get remapped identifiers and compatible profiles; imported pending review requires explicit resume/commit. A redacted copy needs new enrollment/calibration. [Privacy and deletion details](speaker-enrollment.md).

## Conservative settings and fallback

The configured speaker model remains CPU ResNet34, two threads, with calibrated threshold/margin abstention and no self-training. The finite contention probes (private local verification) observed slower-than-target ResNet embedding and faster CAM++ components, but neither establishes actual-person quality or full critical-path latency. Do not change model/thresholds based only on these repeated synthetic clips. Model/profile/casting changes invalidate calibration.

Calibration now records **open-set-windows-v2** and fits the same window-consistency rule used at identification. Recalibrate older operating points; compatible enrolled profiles/audio remain reusable. Protocol correction (private local verification), complete capture/actual worker recovery (private local verification).

The [private corpus CLI](speaker-corpus-evaluation.md) prepares opted-in recordings and compares both CPU candidates with frozen held-out evaluation and exact confusion/uncertainty reports. It can retain raw rejected/noisy trials without prefiltering. It never changes live profiles, calibration, model choice or NPC knowledge. Actual-player recordings and room qualification remain pending.

Keep the current reviewed mode for uncertain, noisy, short, acting or overlapping speech. Default shared-room capture pauses during NPC output plus an echo tail. Use headphones for interruption experiments; hands-free loudspeaker echo/barge-in is unqualified. Reference playback stops listening and preserves an in-flight PCM prefix; restart listening afterward.

To back out of experimental capture, stop listening/recording and clear **Identify speakers for this table** and **Multi-speaker recording review**. Use **Speak as**, typed input or ordinary reviewed speech. The saved roster, NPC profiles/voices, acquaintance and histories remain. For legacy GM-only use, choose **Speak as → Legacy GM input · table attribution off**; **Enable table speaker attribution** is also a reversible table setting. A missing/failed CPU worker does not select a cloud service.

Before a migration or bulk cleanup, create a full backup. Restore only into a new data directory through the supported restore workflow; never copy an old schema over a running current library or open a schema-22 database with the archived schema-8 application. Older independent backups/exports remain separate files and retain their own private material until deliberately removed. A feature-flag/manual fallback is reversible; a database downgrade is not supplied.

## Evidence and outstanding release work

The current build has backend/frontend, two-browser/fake-device, actual-local-engine, populated-library migration and preserved deployment evidence. Exact reports and limitations are linked above. The requirement audit tracks real-player calibration/held-out metrics, physical microphone/echo/phone, full capture critical-path/queue checks and the 30-minute real-table session still required before full release. This preview does not mark the overall goal complete.
