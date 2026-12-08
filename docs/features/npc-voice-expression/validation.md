# Validation and limits

Updated 6 December 2026. Functional correctness does not establish that every requested emotion is reliably audible.

| Area | Acceptance / evidence |
| --- | --- |
| Configuration | One checkbox, default on, independent per NPC; preview does not save it. Desktop and 390px browser checks. |
| Persistence | Toggle-only save keeps voice revision; omitted field preserves choice; copying, campaign package and backup restore preserve values. Schema-27 packages gain default; forged new fields in legacy packages rejected. |
| Protocol | Arbitrary token boundaries, escaped strings, Unicode/surrogates, fences, invalid tone, duplicate fields, malformed and incomplete output tested. Only clean text reaches speech/history. |
| Provider completion | `stop` succeeds; token-limit or missing terminal event fails without speech. Existing provider regressions required. |
| Model round trips | Existing request selects both words and tone. Native local Basalt/Qwen4 samples selected warm/impatient in English and pt-BR. No live campaign turns or billable cloud calls. |
| Synthesis integrity | Original 56-sample corpus plus 24 stronger-impatient samples. Neutral PCM identical to old Off baseline; concatenated streamed PCM identical to full clip. Same model/reference and existing question behavior. |
| Intelligibility | Eight local ASR smoke samples (neutral/warm/impatient/whispered, English/pt-BR) reproduced all words. ASR does not assess emotion/identity. |
| Interruption | Latest native cancellation 0.49s, no final chunk, next neutral request successful. Browser exercises playback pause/resume and NPC switching. |
| Listening | User rejected original impatient cue as too subtle; approved firmer English sample as clearer. Other tone/language combinations not equivalently listener-qualified. |
| Unsupported runtime | Keep preference; skip automatic JSON/tone selection, use existing normal voice path. No silent model replacement. |
| Deployment | Verified recovery backup, schema 28 migration, persistent-data comparison, preserved settings/providers/voices and authenticated LAN HTTPS. See report. |

## Native reproduction

```powershell
.venv/Scripts/python.exe -m tools.verify_voice_expression --baseline-runtime <pre-change-qwen_runtime.py>
.venv/Scripts/python.exe -m tools.verify_voice_expression --baseline-runtime <pre-change-qwen_runtime.py> --tones neutral impatient
```

The verifier requires idle conversation workers, temporarily releases only the owned voice worker, writes private artifacts under `work`, and reprepares the assigned production voice afterward. Do not run during a live conversation. Fixed seeds apply only to its private wrapper, not production sampling.

Assess identity, naturalness, emotion, intelligibility and question delivery separately. Room/guest recognition, overlap, physical phone audio and biometric recordings were not requalified by this task.

## Recovery

Switch **Automatic voice expression** off and save; resume/reapply the conversation to refresh its frozen configuration. Previous activations/jobs and saved replies remain immutable. Do not start a schema-27 release against the schema-28 database. Full binary rollback requires stopping the owned platform and restoring its verified compatible predeployment backup without overwriting subsequent unbacked-up conversations.
