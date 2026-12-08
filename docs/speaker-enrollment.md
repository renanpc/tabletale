# Local player voice enrollment

Current behavior (2026-12-03): saved compatible voices can match without room calibration, including a single enrolled player. Calibration below is optional; unknown and ambiguous voices still require confirmation. See [the application guide](application-guide.md).

Use **Players** in the campaign menu. Add each player and their current character in one form, then choose **Set up voice**. No separate group setup is needed. **Check voices** guides the actual group calibration. In a conversation choose **Who is speaking? → Recognize players automatically** after a compatible check succeeds. Review remains the default; optional automatic sending and multi-speaker review are under Conversation options. Enrollment never introduces a character to an NPC. See the [application guide](application-guide.md).

## Setup

From `D:\Code\tabletale`, run `./setup-speaker.ps1`. To install both CPU comparison models, use `./setup-speaker.ps1 -CompareModels`. This explicit setup downloads pinned public weights and dependencies into `models/speaker` and `.speaker-venv`; inference itself uses local files. LM Studio, Whisper and TTS retain their existing runtimes.

The current baseline is `resnet34`. Change **Settings → Runtime settings → CPU speaker model** to `campp`, save and restart to compare the second model. Existing profiles are model-specific: record/confirm a new compatible profile and recalibrate when changing models. Never compare vectors from different models. Both model artifacts are installed on this PC.

## Enroll real players

1. Stop conversation listening and NPC playback. Use the actual shared microphone, room and seating positions. Each person should agree to the local recordings and voiceprint storage.
2. Open **Players**, choose **Add player**, and save their name and optional character name. These private roster labels are for the GM.
3. Choose **Set up voice** on that player. The CPU model prepares automatically. Follow the prompts and record 8–12 seconds of one person speaking, then finish the sample. You can also upload WAV, FLAC, Ogg or MP3. Clips must be 1.5–30 seconds and below 8 MiB. Browser capture produces PCM WAV and stops at 29 seconds.
4. Record at least three independent clips totaling 20 seconds of detected speech. Use different sentences. Add both natural and acting voice samples when relevant. Pauses within a recording are preserved; the analysis copy uses VAD to remove silence. Very short, clipped or quiet recordings are rejected with feedback.
5. Confirm the clips contain only the selected consenting player, and choose **Save voice**. A new publication freezes a revision and replaces the active sample set. It never trains from automatic predictions.

English and Brazilian Portuguese can be recorded in the same profile. Cross-language and acting-voice recognition still require actual-table evaluation; choosing a language does not prove continuity. Known NPC references and generated speech artifacts are rejected. This safeguard cannot establish the authenticity of arbitrary uploaded audio: GM confirmation and clean recording conditions remain essential.

## Calibrate the actual group

Save each player and their character under **Players** in the current campaign, including the GM if their voice should be recognized. At least two enrolled players are required. The campaign owns this recurring group automatically.

Choose **Check voices** and follow the guide: two fresh clips for each enrolled person, then two clips from a genuinely unenrolled guest. Expected-speaker labels are assigned automatically by the step you are recording. These labels only evaluate/tune the matcher; they never select the result or reach an NPC.

Calibration selects a cosine acceptance threshold and a best/runner-up margin with no false matches on those calibration clips, while retaining some known-speaker coverage. If no useful safe operating point exists, it fails with a manual-mode explanation. This is an operating point for those clips, not a probability or a validated accuracy claim. Changing enrollment, model or character assignment invalidates the operating point.

Calibration now uses the same window-agreement gate as live identification (**open-set-windows-v2**). Older calibration records remain saved but must be recalibrated; existing compatible voice profiles can be reused. A pending suggestion from the older protocol must be reviewed manually or replaced by fresh analysis. Correction and verification (private local verification).

Do not reuse enrollment clips for calibration. Exact normalized duplicates are rejected, but crops or differently encoded copies can evade that check. Use independently recorded sentences and sittings, and keep source recordings within one split.

## Test without tuning on the answers

Choose **Try recognition** under Players and collect new recordings after thresholds are frozen. Select the actual speaker (or someone new), record, and read the recognition result. The result is `matched`, `unknown`, `uncertain` or `needs_calibration`. Similar candidate scores or disagreeing speaker windows abstain. A provisional anonymous cluster may recur within the table; it is a private acoustic identifier, not an NPC introduction or permanent identity claim.

Do not change thresholds using held-out results and then report the same clips as an independent evaluation. New evaluation data is needed after tuning. The full [validation protocol](features/speaker-aware-conversations/validation.md) calls for English/pt-BR, natural/acting voices, several regular people, guests, changed seating/noise, 300 eligible known trials and 300 negative trials, and a sustained real-table session. No such recognition accuracy has yet been measured for this group.

For private cross-model comparison and exact confusion/coverage/uncertainty reports, use the [corpus preparation and evaluation CLI](speaker-corpus-evaluation.md). It reads an explicitly opted-in campaign export, keeps held-out answers out of matching and can add retained raw rejected/stress trials without prefiltering. It never publishes profiles or changes NPC knowledge. The tool is available; actual-room recognition results are still unmeasured.

## Privacy, deletion and portability

Physical identities, embeddings, sample paths, expected test labels and raw scores remain in private local storage. Neither enrollment nor identification creates NPC acquaintance. The public NPC context remains the existing anonymous-contact projection.

**Delete player voice data** removes that player's local profile revisions, enrollment clips and known validation clips, then clears campaign calibration and anonymous clusters. It preserves player/PC records, conversations and fictional acquaintance. Unlabelled guest validation recordings are not assigned to a player by guesswork; delete their separate copies when removing a person's recordings. Previously created backups, exports and manual copies are separate files and must be removed separately. Voice recordings are never removed by generated-speech retention cleanup.

Campaign exports and manual backups **exclude biometrics by default**. The explicit **Include private player recordings and voiceprints** checkbox includes them in trusted campaign exports/backups. NPC-only exports always exclude them. Full automatic pre-migration safety backups preserve the existing library, including any biometrics. Packages contain private campaign/history material even without biometrics; they are GM transfer files.

Restoring/importing an opted-in package preserves compatible enrollment/revisions and remaps internal IDs. Restoring a redacted backup requires re-enrollment. Imported copies can share immutable assets; deleting one profile does not delete assets still referenced by another imported campaign.

Missing weights/interpreter, a full queue or a worker failure leaves manual attribution available. Run setup/prepare again to recover. The single CPU worker is lazy, thread/queue bounded and stopped with the owned app process; no extra GPU speaker model is loaded.

See milestone-08 evidence (private local verification) for what has actually been measured and what remains open.


## Recognition model alternatives

Use **Players → Recognition model → Use model** to select WeSpeaker ResNet34, CAM++ or SpeechBrain ECAPA-TDNN. Saved confirmed audio is reused, and earlier voiceprint revisions are retained. See [model selection, complete-turn matching and comparison](speaker-recognition-models.md).
