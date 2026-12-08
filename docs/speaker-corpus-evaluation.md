# Private speaker corpus evaluation

This local CLI prepares private recordings, compares the two pinned CPU speaker models and reports held-out results. It does not change application profiles, settings, conversations, casting or NPC acquaintance. It never calls LM Studio, ASR or TTS. Actual player/guest recordings remain deferred; the tool is ready to evaluate them later.

Run the following commands in PowerShell from `D:\Code\tabletale`, using the application's `.venv`. Install the optional CPU runtime and both pinned candidates first with `./setup-speaker.ps1 -CompareModels`. Evaluation launches one owned CPU worker at a time; it does not switch the application's selected model or unload GPU models.

## Prepare a private corpus

Export the campaign with **Include private player recordings and voiceprints** explicitly checked. The selected table needs at least two active, confirmed player profiles and their current enrollment samples. The default redacted export cannot supply a corpus. Inspect the package to find the table UUID:

```powershell
.venv\Scripts\python.exe -m rpg_platform.speaker_corpus_cli inspect C:\Private\campaign.rpgcampaign
.venv\Scripts\python.exe -m rpg_platform.speaker_corpus_cli prepare C:\Private\campaign.rpgcampaign --session TABLE_UUID --output D:\Private\table-corpus
```

The destination must be new. Preparation fully validates the package using disposable databases, then copies only current enrollment samples and that table's saved calibration/held-out probe audio. It excludes dialogue, NPC voice assets, unrelated people and settings. `corpus.json` uses opaque physical-person IDs; `private-speaker-labels.json` maps relevant IDs to private GM labels. Neither file belongs in an NPC prompt. With one table in the package, `--session` can be omitted. Without `--output`, a unique ignored `work/speaker-corpus-*` directory is created.

**Saved package probes already passed the application's upload quality filter.** Previously rejected/unsaved attempts are absent. An all-input rate calculated from that package describes only the supplied recordings. Retain raw rejected/noisy trials separately and add them below; disclose attempts that were not retained.

## Annotate before evaluation

Edit `corpus.json` privately. Preserve IDs, filenames and hashes. For every recording, supply:

| Field | Meaning |
|---|---|
| `split` | `enrollment`, `calibration` or `held_out`. Keep original recording groups within one split. |
| `truth_kind` | `known`, `guest`, `mixed` or `npc_playback`. Calibration supports known single speakers and actual guests only. |
| `expected_speaker_id` | Enrolled physical-person ID for a known trial; `null` for negatives. Never a player-character ID. |
| `physical_speaker_id` | Same physical ID for known trials. Optional distinct unenrolled guest ID allows guest novelty/speaker slices. Leave `null` for mixed/NPC recordings. |
| `annotations.language` | `en`, `pt-BR`, `mixed` or `unknown`. |
| `annotations.style` | `natural`, `acting`, `stress` or `unknown`. Enrollment must retain its confirmed natural/acting tag. |
| `annotations.condition` | Short lowercase token such as `quiet_near`, `far_seat` or `npc_loudspeaker`; `unknown` is reported explicitly. |
| `annotations.sitting` | Nonempty session/sitting token. Prefer new sittings for held-out testing. |
| `annotations.source_group` | Nonempty original-recording token. All crops/re-encodings from one source share this token. |

Example annotations:

```json
{
  "language": "pt-BR",
  "style": "acting",
  "condition": "far_seat",
  "sitting": "room-day-2",
  "source_group": "original-take-031"
}
```

Set `corpus_kind` to `actual_room` only for actual people recorded in the intended setup; generated fixtures must use `synthetic_software_fixture`. After reviewing consent and source independence, set `consent_confirmed` and `source_split_confirmed` to `true`. These are explicit GM declarations, not automatic authenticity checks.

Each profile needs 3–20 distinct original enrollment recordings totaling at least 20 eligible voiced seconds. Calibration needs at least two eligible independent original groups per enrolled speaker and two guest groups. Do not count several crops of one recording as independent calibration clips. Reserve fresh recordings for held-out testing. Hash checks reject exact original/normalized duplicates, scoped-path escapes and declared group leakage; they cannot discover every crop or re-encoding. Confirm the original provenance yourself.

Unknown language/style/condition annotations remain visible in reports. They do not prove that the required English, Brazilian Portuguese or room conditions were covered. An unidentified guest is not an enrolled person with the wrong expected label. Simultaneous speech and NPC playback are explicit held-out negatives, not single-speaker enrollment or calibration data.

## Add raw evaluation recordings

This command normalizes a retained raw trial without the speaker-quality prefilter. Quiet, clipped or insufficient-speech trials therefore remain available to be counted as rejections:

```powershell
.venv\Scripts\python.exe -m rpg_platform.speaker_corpus_cli add D:\Private\table-corpus\corpus.json D:\Private\guest.wav --negative guest --physical-speaker guest-02 --language pt-BR --style natural --condition far_seat --sitting room-day-2 --source-group original-guest-02
.venv\Scripts\python.exe -m rpg_platform.speaker_corpus_cli add D:\Private\table-corpus\corpus.json D:\Private\known-quiet.wav --known PHYSICAL_PERSON_UUID --language en --style stress --condition quiet_far --sitting room-day-2 --source-group original-known-quiet
```

The default split is `held_out`; use `--split calibration` only for independently selected calibration sources. Use `--negative mixed` or `--negative npc_playback` for those held-out conditions. Raw files must decode to 0.2–60 seconds of mono/stereo audio at 8–96 kHz and be at most 8 MiB. The stored analysis copy is 16 kHz mono PCM16 WAV; original and normalized hashes are recorded. The raw original is not copied, so retain it separately if needed for your audit.

Each successful add resets both confirmation flags. Review the new labels and confirm again before evaluation. Duplicate additions fail without changing the manifest. Concurrent writers use a private `corpus.json.lock`; if a process crashes, confirm that its recorded PID has stopped before removing a stale lock. Do not edit the manifest during an add.

## Validate and compare

```powershell
.venv\Scripts\python.exe -m rpg_platform.speaker_corpus_cli check D:\Private\table-corpus\corpus.json
.venv\Scripts\python.exe -m rpg_platform.speaker_corpus_cli run D:\Private\table-corpus\corpus.json --threads 2 --output D:\Private\evaluation-001
```

Omit `--output` to create a unique ignored `work/speaker-evaluation-*` directory. Output must be new and outside live application data. Both models run sequentially by default; `--model resnet34` or `--model campp` selects one. Each candidate gets the same hash-verified private input snapshot. The report records model/VAD/software hashes, runtime identity, thread count, extraction outcomes and frozen calibration settings. Embeddings and window vectors remain in worker/process memory and are excluded from reports.

Profiles are built only from enrollment. Threshold and runner-up margin use calibration only, including the live `open-set-windows-v2` window-consistency gate. The frozen matcher receives no held-out expected labels. Missing/failed enrollment or calibration yields `no_operating_point`, not a guessed threshold or accuracy score. A worker/integrity failure is reported separately. Candidate comparison is exploratory: choosing/tuning a model after seeing held-out answers requires new independent held-out data before a final claim.

`report.json` contains private per-trial audit and complete slices. `report.md` shows readable summaries. Both retain exact numerators/denominators, eligible/all-input known errors and coverage, guest and combined-negative false accepts, abstention, quality rejections, processing failures, confusion counts and English/pt-BR/style/condition/duration/sitting/speaker slices. Duration buckets use the verified complete source length: under 2 seconds, 2–under 5, 5–under 10, 10–under 30 and 30–60. This includes silence; voiced duration is reported separately. Empty denominators are insufficient/null. Confidence intervals are nominal two-sided 95% Wilson intervals at the trial level; repeated speakers and sittings are correlated, and these intervals do not model that clustering. Source-group counts, reused sittings and guest novelty are disclosed.

Exit code `0` means at least one candidate produced scores; it does not mean release targets passed. Exit code `2` means invalid input, no operating point, or failure; inspect the structured error and candidate statuses. All reports keep `full_feature_qualified: false`. Numerical target checks cannot qualify room echo, acting/overlap, physical phone behavior or the uninterrupted 30-minute real-table session. Follow the [full validation protocol](features/speaker-aware-conversations/validation.md).

## Private storage and cleanup

Campaign exports, corpus audio, labels, frozen evaluation copies and source/physical-person IDs are sensitive local files. They are not encrypted by this tool. Keep them outside version control and sharing channels. App profile deletion cannot delete separately exported packages, raw files, prepared corpora or evaluation snapshots; remove those copies separately when withdrawing recordings. Evaluation changes no NPC contacts, introductions, casting, conversation history or live database. No evaluation result is automatically published as a live profile, calibration or model choice.

See software and local-engine verification (private local verification) for the measured scope and remaining actual-player gates.
