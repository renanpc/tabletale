# Model-provider release — schema 27

Released locally on 2026-12-04. MP-01–06 are implemented. The compact settings, campaign default and optional NPC override follow the [approved designs](features/model-providers/configuration-design.md). Verification and account limits (private local verification).

## Use on this PC

Open http://127.0.0.1:3002. Refresh an already open tab to load the updated interface.

1. **Settings → AI models → Configure** connects LM Studio, Ollama on this PC, Ollama Cloud, OpenAI or Claude. Add cloud API keys on the PC; phones show status without key editing.
2. **Test connection** checks metadata without generating dialogue. For an optional paid generation check, expand **Test a reply**, choose an exact model and acknowledge possible charges. Metadata availability alone does not establish account access.
3. **Campaigns → AI model** chooses the default. **Edit NPC → AI model → Use campaign model** inherits it; uncheck to override that NPC. Campaign language still controls listening, replies and speech.
4. Click the NPC's card/Play button. Use automatic **Start conversation** or a GM/player shortcut, then **Pause/Resume**. A changed model applies on the next acknowledged Resume or **Options → Pause and apply model**. It preserves conversation, profile, voice and accepted inputs.

Ordinary Retry keeps the failed attempt's model. **Retry with current model** explicitly confirms a new choice and retains the old attempt as evidence. Nothing falls back silently to a different provider. Start/download/load externally managed local models yourself when needed. The saved LM Studio choice at release was `qwen4-35b-a3b`; it was not loaded during verification. Local Whisper and voice workers load when requested.

The provider-switch recovery fix (private local verification) supports retries after another tab resumes the conversation. Refresh and Resume after an update; use **Retry with current model** to move an old failed input to the newly selected provider.

Only permitted NPC text goes to a selected cloud provider. Audio, reference recordings, voiceprints, local transcription and synthesis stay on the PC. Provider data policies still apply to submitted text. Keys remain write-only in Windows Credential Manager or a server environment override. [Connection details](model-provider-configuration.md), [cloud protocols and limits](cloud-models.md).

## Phone

The existing local phone origin is `https://YOUR_PC_LAN_IP:3443`. Enter through the private setup link supplied by the PC to establish its cookie; the bare origin requires an existing authenticated session. Keep the private link and `work/lan-phone/session.json` local. The certificate must be trusted on the physical phone. This release retains the existing host, certificate, cookie and bridge, with updated setup help. A new network address or expired test certificate needs the normal phone setup procedure.

Browser automation verified authenticated LAN access, responsive screens, secure-context microphone availability and PC-only key handling. It did not open the actual microphone, play campaign dialogue or qualify a physical phone.

## Optional live measurements

The release made no real cloud generation requests. Configure your account first. The helper accepts connection IDs rather than keys; find them with `GET /api/model-connections` on the PC. Replace quoted placeholders before running:

```powershell
# Metadata only: no generation or campaign content.
.\.venv\Scripts\python.exe -m tools.provider_live_probe --connection "CONNECTION_UUID" --model "EXACT_MODEL_ID" --report work\provider-metadata.json

# Explicitly authorize one neutral roleplay request; may incur charges.
.\.venv\Scripts\python.exe -m tools.provider_live_probe --connection "CONNECTION_UUID" --model "EXACT_MODEL_ID" --allow-billable --language pt-BR --report work\provider-generation.json

# Optional local voice preview and headless browser playback measurement.
.\.venv\Scripts\python.exe -m tools.provider_live_probe --connection "CONNECTION_UUID" --model "EXACT_MODEL_ID" --allow-billable --language pt-BR --speech-character "NPC_UUID" --measure-playback --report work\provider-voice.json
```

Generation uses the same fixed fictional quartermaster prompt for every provider. It does not submit a saved NPC's profile, history, roster or audio. `--speech-character` uses only the locally assigned voice and adds a preview job, not conversation dialogue. A reply longer than the 400-character preview limit is left intact and speech is reported unmeasured. There is no automatic generation retry.

Reports record requested/resolved model, API mode, available usage, first-text and complete-generation latency, optional local TTS and first browser playback. Unavailable phases remain null. First playback includes probe/browser startup and uses its media `playing` event; it is not a physical acoustic measurement or the normal conversation's latency benchmark. Local TTS includes any lazy preparation. Listening/GM judgment is required for voice quality, question intonation and roleplay quality. Chrome and frontend Playwright dependencies are needed for the explicit playback option.

## Install or update from the archive

`releases/model-providers-current.json` identifies the verified ZIP and its SHA-256. It contains source, tests, built UI, pinned dependency/setup files and Markdown documentation. Every member is hashed in `release-manifest.json`. Runtime settings, libraries, biometric/audio files, keys, phone certificates, model weights, environments and work artifacts are excluded. Historical JSON reports/screenshots referenced by older Markdown remain local evidence rather than portable source assets. Existing archived releases are retained.

The fresh packaged-source check used the tested existing Python environment and an isolated library; it was not a new Windows installation or a fresh model download. On another machine use Python 3.12 and Node/npm, extract into a new project directory, run `setup.ps1`, configure/cache local speech runtimes as needed and run `run.ps1`. Keys must be configured on that PC. For an existing installation, back up and stop it first; retain `settings.toml`, `data` and existing speech environments rather than replacing them with release contents. [General portability](portability-and-recovery.md).

## Backup and rollback

The deployment record is identified by `work/mp06-provider-deployment-current.txt`. Its directory retains:

- `pre-deployment.rpgbackup`: SHA-256/CRC verified database/assets backup, including enrolled biometrics. Treat it as private. It was restored into a separate directory and validated.
- `previous-frontend`: the actually served previous UI. `rollback-backend`: hash-verified MP-04 source compatible with schema 27, smoke-tested with that UI. This is a compatible fallback, not an exact copy of the running MP-03 process.
- `release-backend`, `candidate.zip`, pre/post database table hashes, migration history, integrity/foreign-key checks and deployment report. These remain local/private, not distributed in the release.

For UI/backend rollback, stop only this platform with `stop.ps1`; retain a current backup and source copy. Restore `rollback-backend/rpg_platform` to `backend/rpg_platform` and `previous-frontend` to `frontend/dist` as a matching pair, then run `run.ps1 -NoBrowser`. Verify `/api/health` reports ready/schema 27. The existing speech configuration and library remain in place. The fallback lacks the new configuration screens.

For data recovery, restore the verified backup to a **new** directory rather than replacing the running library:

```powershell
.\.venv\Scripts\python.exe -m rpg_platform.portable restore "PATH_TO_PRE_DEPLOYMENT.rpgbackup" --destination "D:\Code\tabletale-restored"
```

Inspect the restored library, select its data directory in runtime settings, and restart deliberately. Restores invalidate machine-managed provider bindings; confirm the choices and reconnect keys. Never start the archived schema-8 release against the schema-27 database. Do not copy a SQLite file while the platform is running. Restore into staging through the matching/current recovery tools and retain the original backup.
