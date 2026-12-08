# Portability, settings and recovery

## Managed startup and shutdown

Run `setup.ps1` once with Python 3.12 and Node/npm installed, then `run.ps1`. The launcher validates configuration and the built frontend, starts its own server, waits for database health, and opens the browser only after readiness. `run.ps1 -NoBrowser` skips opening a tab. Models remain lazy. `stop.ps1` requests graceful shutdown, waits for the actual owned server process to exit, and uses a bounded fallback only for the same recorded process identity. LM Studio and the prototype are not stopped.

Ownership uses a random instance ID, a private shutdown token and Windows process creation identity. Launcher records under `work/launcher-PORT.json` contain the token: keep them local. An occupied foreign port is refused. Re-running the launcher for the same ready instance opens/reuses it. If you change the configured port, stop the old instance before starting the new one; shutdown can find the sole owned old port. With several managed ports, set `RPG_PORT` to the intended one.

## Settings and diagnostics

Expand **Settings, diagnostics & portability**. Runtime settings cover the local LM Studio connection/model, data directory, port, recognition/speech device, interpreter, timeouts, queues, conditioning-cache entries and generated-audio retention days. Save writes `settings.toml` atomically and retains `settings.toml.bak`. The current process stays on its existing configuration until restart. Environment overrides take precedence. A changed data directory selects another library; restore/import first when transferring data.

For this PC the CUDA recognition check was much faster (0.136 s warm versus 11.89 s CPU on the same fixture), but left only about 755 MiB after the tested synthesis. CPU remains the default. To try the faster option, set Recognition device to cuda, save and restart; return to cpu if memory is insufficient. See measured limits in the [release notes](release-notes-0.7.0.md).

**Audio devices** saves browser-specific microphone/output choices. Device labels may require **Enable device names**, which briefly requests permission then releases the tracks. Restart listening after changing input. Playback selection uses `setSinkId` when supported; otherwise the browser/system default applies. **Test output tone** and the existing reference/voice previews help check the physical output. Permission denial/disconnected devices remain visible errors; typed input remains available.

**Diagnostics** includes database health, engine state, occupied/queued work, conditioning cache, NVIDIA memory/utilization, disk groups/free space, recent failures, playback totals, recent operation logs and turn timings. GPU memory includes other applications. Timing fields are seconds from the accepted turn or current retry start; they distinguish generation/first text/synthesis/first audio/completion. Diagnostics may contain local paths and error messages; review them before sharing. Profiles/transcript bodies are not written to routine HTTP logs.

## Export and import

Export the selected campaign or character and download the versioned ZIP package. Voice originals/references are always included; generated/input audio can be excluded. Exported character response defaults are resolved to preserve behavior on another library. A campaign package includes its full GM library, including private/GM notes. A character package excludes other characters and GM-only knowledge; shared voice presets and approved/private knowledge assigned to that character are retained. Out-of-scope conversation evidence is detached with a provenance notice. Exports contain saved drafts, immutable revisions, conversations, attempts, chunk associations and playback receipts.

Choose a package to validate it and inspect **Import preview**. No records are inserted until **Import as new campaign**. The importer remaps all structured identities, including historical audio envelopes, resolves collisions and creates an independent campaign. It does not merge into or overwrite an existing campaign. Repeating the same apply command returns its atomic database receipt. Imported activations start inactive; unfinished jobs become recoverable failures. Resume explicitly. Use the campaign selector to find the imported copy.

Format version 1 requires the current schema (8); mismatched schemas receive an explicit error. Open an older package with its matching release and export a current package after upgrading. Package validation checks member paths, duplicate members, expanded size, hashes, known tables/columns, UUIDs, voice hashes/normalized format, knowledge recipients, constraints and foreign keys in a disposable database. Models, settings credentials and machine-specific reference paths are excluded. The current package/backup limit is **512 MiB expanded**. Exclude derived audio or export individual characters for larger libraries. Packages are local archives, not encrypted files.

**Export conversation** downloads a readable JSON transcript with configuration/context references, originals/corrections and playback metadata. Starting a new named conversation resets dialogue without changing a profile, voice or approved knowledge; archive the earlier scene to keep its evidence.

## Full backups and restore

**Create full backup** consistently captures the whole SQLite database and assets. It reserves database writes, uses SQLite's backup API on a separate read connection, then copies immutable assets before releasing the reservation. The short pause can delay writes; an in-flight generation can continue after capture. Backups include unfinished state as evidence. They omit settings, logs and model weights.

Download a backup, or select **Existing full backup**, and restore to a **new directory**. Validation and migration happen in staging before the directory is published. Existing directories are refused; the running library is never overwritten. Inspect the restored library, set its Data directory and restart to use it. On first startup unfinished operations become failed/retryable and activations are inactive.

Offline recovery without the UI:

```powershell
.\.venv\Scripts\python.exe -m rpg_platform.portable backup --output D:\Backups\rpg-library.rpgbackup
.\.venv\Scripts\python.exe -m rpg_platform.portable restore D:\Backups\rpg-library.rpgbackup --destination D:\Code\rpg-restored
.\.venv\Scripts\python.exe -m rpg_platform.portable export --campaign CAMPAIGN_UUID --output D:\Backups\campaign.rpgcampaign
.\.venv\Scripts\python.exe -m rpg_platform.portable preview D:\Backups\campaign.rpgcampaign
# Use the exact SHA-256 shown by preview:
.\.venv\Scripts\python.exe -m rpg_platform.portable import D:\Backups\campaign.rpgcampaign --expected-sha256 SHA256_FROM_PREVIEW
```

Before applying pending migrations, startup writes a complete `data/backups/pre-schema-OLD-to-NEW-UUID.rpgbackup`. If migration fails, the transaction rolls back and health reports the failure; the backup remains available. Restore it into a new directory using the current release to recover and upgrade there. Never run an older binary against an upgraded database. For a deliberate binary rollback, extract the pre-update ZIP's `platform.sqlite3` and `assets/` into a new directory without running the newer migrator, then use the matching old release. Preserve the original backup.

For an update: stop the owned application, retain settings/data and a full backup, replace source/built files with the new release, run `setup.ps1`, and launch. Do not copy the release over the prototype. The release ZIP excludes live data, settings, environments and weights. `tools/build_release.py` regenerates it and a dependency/model/source-hash manifest in `releases/`.

## Retention and offline operation

Disk groups appear in diagnostics. **Preview generated audio cleanup** lists expired derived WAVs and reclaimable bytes. **Delete previewed generated audio** revalidates the exact candidates and requires inactive conversation/idle workers. It never deletes voice originals/references, recognition evidence, profile/memory revisions, transcripts, receipts or backups. A cleaned clip may require **Retry reply** or another voice preview. Input recordings and archives are retained until manually managed; there is no hidden automatic deletion schedule.

Setup/model downloads may require internet. Afterwards the built UI uses local assets, Whisper uses `local_files_only`, speech sets Hugging Face/Transformers offline mode, and model requests stay on loopback. LM Studio must already have the configured model loaded. A new machine needs the documented speech interpreter and cached model weights; those are not bundled. The Windows speech installer is optional on this machine because the existing local interpreter was reused.
