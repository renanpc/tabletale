# Local player recognition models

Open **Players → Recognition model**, choose **WeSpeaker ResNet34**, **WeSpeaker CAM++** or **SpeechBrain ECAPA-TDNN**, then **Use model**. This changes recognition for all campaigns on the PC. Pause conversation and wait for processing to finish first. Transcription, NPC voice synthesis and the text-model provider are independent.

The app prepares the selected CPU model and re-encodes each player's already-confirmed enrollment audio. It validates the checkpoint, source checksums, embedding dimensions and speech quality before publishing the change. Failed changes retain the previous model and profiles. Original audio and previous voiceprint revisions remain saved. Switching back reuses a compatible previous revision; new enrollment is unnecessary unless the saved audio is missing or no longer sufficient. Room voice checks remain specific to each model and roster.

On a fresh installation, run `setup-speaker.ps1 -Segmentation` for WeSpeaker, Silero VAD and speaker boundaries, followed by `setup-ecapa.ps1` for the alternative. ECAPA has its own pinned CPU environment and checksum-pinned public checkpoint. Recognition runs offline and makes no GPU allocation. Setup downloads public software/model weights; it does not upload player recordings.

## Complete-turn recognition

Recognition evaluates the full audio turn before falling back to individual boundary spans. Punctuation and zero-length word timestamps do not themselves split identity matching. Detected speaker changes remain separate turns; overlap stays in review. Independent sentence, clean-region and acoustic-window checks prevent a dominant voice from automatically naming another speaker's short contribution.

The complete turn must meet its model's score/margin and quality gates. Short replies can additionally use the [short-answer recognition path](short-answers.md), which compares the current audio against short excerpts from multiple original enrollment recordings. Sentence checks must independently agree; a diarization label or previous speaker never grants identity. Weak Whisper words can keep the transcript in review while the matched player is prefilled once. Uncertain timestamps alone need not block confident words when current audio supports their alignment. Every source word and its original boundary evidence is retained.

## Thresholds and model comparison

ResNet34 retains its existing default score/margin gates (0.80/0.10) unless a compatible room check is available. ECAPA's cosine scores have a different distribution. With at least two separable enrolled players and three clips each, it derives a provisional operating point using only leave-one-recording-out enrollment comparisons. Held-out and conversation labels never tune it. Insufficient/ambiguous enrollment falls back to conservative defaults. A completed room check takes precedence.

Enrollment-only separation is not guest calibration or a claim of room accuracy. Use independent guest recordings in the optional room voice check and independent tests before relying on relaxed matching in a larger group. Similarity scores are not probabilities.

To reproduce the private comparison without changing live voices or conversations:

```powershell
.venv\Scripts\python.exe -m tools.compare_saved_speakers --output work\my-new-private-speaker-comparison
.venv\Scripts\python.exe -m tools.replay_saved_turns --comparison work\my-new-private-speaker-comparison --output work\my-new-private-chat-replay
```

Use new output directories. They contain private recordings, embeddings and labels and are excluded from release archives. The first command compares acoustic ranking and matching against saved labels; the second replays the chat path using stored ASR/segmentation and real local encoders. It does not rerun ASR or overlap separation, send campaign dialogue, or generate NPC speech.

See this installation's comparison (private local verification).
