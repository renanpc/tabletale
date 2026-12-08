# Model candidates and design decisions

**Researched:** 2026-12-01. These are implementation candidates, not claims that a model has been tested on this campaign.

## Recommended approach

Use a small local speaker-embedding model on CPU, independent of Whisper and TTS. Begin by benchmarking a WeSpeaker VoxCeleb ResNet34 ONNX model through a `sherpa-onnx` adapter. Keep the adapter replaceable until the actual room/pt-BR benchmark passes. Sherpa provides embedding extraction, enrollment/matching examples and thresholded identification; its examples support multiple enrollment utterances. [Official identification documentation](https://k2-fsa.github.io/sherpa/onnx/speaker-identification/), [official example](https://github.com/k2-fsa/sherpa-onnx/blob/master/python-api-examples/speaker-identification.py).

WeSpeaker publishes ONNX runtime models and 16 kHz inference examples. Its model documentation separates model licenses from the surrounding code license; record the exact artifact, source license and hash when selecting a checkpoint. Do not assume every Sherpa-distributed artifact shares the runtime's license. [WeSpeaker pretrained models](https://github.com/wenet-e2e/wespeaker/blob/master/docs/pretrained.md), [Sherpa model release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models).

| Candidate | Proposed use | Why consider it | Required evaluation |
|---|---|---|---|
| Sherpa + WeSpeaker ONNX | Preferred first embedding runtime | Fits a separate CPU process and deployment without adding another GPU model | Windows package/artifact compatibility, room recordings, pt-BR, acting voices, artifact license |
| SpeechBrain ECAPA-TDNN VoxCeleb | Comparison/fallback embedding model | Published speaker verification/embedding model using cosine comparison | Runtime dependency cost, CPU latency, actual-table rejection and confusion rates |
| Sherpa speaker segmentation + embedding | Preferred segmentation experiment for milestone 11 | A local path that can reuse the selected embedding service | Exact segmentation checkpoint/license, overlap behavior, word alignment and latency |
| Pyannote Community-1 | Optional full diarization comparison | Timestamped diarization and an offline execution path | Extra runtime/resources, download-access conditions and actual table quality |

SpeechBrain's ECAPA model card documents its VoxCeleb training, speaker verification and cosine comparison, and lists an Apache-2.0 license. Its published benchmark is not a forecast of room-microphone accuracy for this group. [Model card](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb).

Sherpa documents separate segmentation and speaker-embedding models for diarization. Select a segmentation artifact only after validating its distribution and license; do not bundle a converted checkpoint on the assumption that conversion removes upstream conditions. [Official diarization documentation](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/index.html).

Pyannote Community-1 supports local/offline use and exclusive diarization for aligning results with transcription, but obtaining its weights requires accepting repository conditions. It is an optional comparison, not a mandatory account dependency for the initial feature. [Model card and setup](https://huggingface.co/pyannote/speaker-diarization-community-1).

## Why these are separate models/tasks

Whisper supplies words. Speaker embeddings supply evidence about recurring voices. Diarization supplies speaker/time segmentation. The NPC model decides what to say using a carefully filtered identity context. A player's first-person introduction supplies the name the NPC is allowed to learn.

None of the model candidates by itself establishes who a character is in the fictional world. Likewise, a single embedding over a recording containing two sequential speakers is not adequate diarization. Model selection must preserve those boundaries.

## Decisions

| ID | Decision | Reason and consequence |
|---|---|---|
| SD-01 | Shared room microphone is the primary workflow | Do not depend on per-player devices or browser sessions for identity. |
| SD-02 | CPU speaker inference by default | Keep GPU memory available for LM Studio, Whisper and the language-selected TTS model. |
| SD-03 | Separate player, PC and NPC contact identities | Acoustic matching must not give NPCs private names or transfer relationships between characters. |
| SD-04 | Open-set matching with an explicit unknown state | A guest is not whichever enrolled speaker has the highest score. |
| SD-05 | Multiple samples and calibrated score margins | A single clean demo or universal similarity constant is insufficient. |
| SD-06 | NPC-specific introduction events are personal beliefs | Honor automatic acquaintance without bypassing GM approval for campaign facts. |
| SD-07 | Only independently confirmed samples update profiles | Avoid a mistaken match contaminating future matches. |
| SD-08 | Explicit portrayal/OOC/GM controls | Voice does not reliably encode roleplaying intent. |
| SD-09 | Preserve source and correction history | Wrong attribution must be repairable without inventing rewritten events. |
| SD-10 | Conservative echo/overlap behavior | Avoid an NPC talking to its own playback or assigning two people to one identity. |
| SD-11 | No implementation/model downloads during this planning task | Research and documents prepare a reviewable implementation sequence; the current app stays usable. |

## Questions to resolve with measurements

- Which embedding artifact best separates the actual players in natural and acting voices?
- What usable speech duration and best/runner-up margin meet the false-match budget?
- Can the chosen CPU segmentation model handle sequential speakers within the latency budget?
- What room configuration supports dependable automatic barge-in, if any?
- How much does device movement/background music change the calibrated thresholds?

These are benchmark tasks, not reasons to stall the initial manual/domain foundation. Do not promise perfect recognition, simultaneous-voice separation or a fixed response latency before those measurements exist.

## Milestone 11 investigation — 2026-12-01

The implementation goal supersedes the original planning-only restriction in SD-11. The running application is now schema 13; segmentation remains development work and is not enabled by these checks.

The first segmentation candidate is Sherpa's public Pyannote 3.0 ONNX archive. The official documentation provides both FP32 and INT8 artifacts and a Python diarization API that combines segmentation, embeddings and clustering. [Official models](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html), [official Python example](https://github.com/k2-fsa/sherpa-onnx/blob/master/python-api-examples/offline-speaker-diarization.py).

| Candidate | Decision so far |
|---|---|
| Pyannote 3.0 ONNX through installed Sherpa 2.0.3 | Evaluate FP32 versus INT8 on CPU, reusing the existing embedding model. Public release archive inspected locally; its model license is MIT, Copyright 2022 CNRS. |
| Sherpa Reverb v1 | Not the default candidate: the official documentation identifies a non-commercial license. No artifact was installed. |
| Current Silero VAD plus one whole-recording embedding | Keep as the single-speaker baseline; it cannot satisfy sequential-speaker segmentation or reliable overlap detection. |
| Full Pyannote Community-1 pipeline | Optional later comparison as described above; do not make an account/gated download mandatory when a suitable public local adapter is available. |

The upstream segmentation card describes ten-second, three-local-speaker powerset outputs including pairwise overlap. That does not establish full-recording identity or validated room behavior; the adapter must preserve uncertainty and validate overlap/word alignment explicitly. [Upstream model card and access conditions](https://huggingface.co/pyannote/segmentation-3.0).

`work/segmentation-candidate/manifest.json` records the downloaded official archive and extracted artifact hashes:

- Archive: 6,958,444 bytes, SHA-256 `24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488`.
- FP32: SHA-256 `220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079`.
- INT8: SHA-256 `d582f4b4c6b48205de7e0643c57df0df5615a3c176189be3fc461e9d18827b5d`.
- Bundled MIT license: SHA-256 `14d7016ad68e7394d6e6b78d96cc2ae431c905287b89674cfdf021e79e62b8ba`.

The GitHub release API returned no published asset digest; the archive was fetched from the official release over verified Windows TLS, hashed locally, and extracted only through an allowlist. The pinned hashes protect subsequent setup from silently changed content. The original gated PyTorch checkpoint was not downloaded and no account conditions were accepted for the user.

The existing isolated speaker interpreter successfully initialized INT8 segmentation plus the existing ResNet34 extractor on CPU with two threads. `work/segmentation-candidate/smoke.json` records 16 kHz, about 0.165 seconds initialization and 0.042 seconds processing of three seconds of silence, yielding no segments. **This is an API/load/no-speech smoke only**, not a latency benchmark, a speaker-count result or evidence about overlap accuracy. The candidate is in ignored work storage, not the application model catalog. Complete the comparison, overlap contract and reproducible setup before selecting a default.

The runtime adapters, pinned setup and reviewed multi-speaker UI have since been deployed through schema 22. See partial milestone-11 evidence (private local verification): INT8/FP32 were exercised on synthetic clips, both missed the initial one-second p95 target in that comparison and merged two sequential SAPI voices. Neither result qualifies automatic segmentation. Later finite concurrent engine probes and installed-artifact audit (private local verification) record shorter-clip component timings and CPU/RAM/global VRAM; they do not overturn the quality result or establish actual-room recognition. The replaceable CPU adapters and reviewed/manual defaults remain pending real-player model selection/calibration.
