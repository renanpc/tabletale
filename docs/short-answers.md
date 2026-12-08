# Automatic recognition of short answers

Use the general **Start conversation** button with **Automatic recognition → Single speaker** enabled. Players can give short replies without a routine name confirmation. Existing named-player/GM buttons still bypass recognition, and the multiple-speaker option still controls group recognition.

The app compares short audio with short voice examples derived from the players' already-confirmed enrollment clips. It compares all enrolled players each time; it does not assume the previous speaker is still talking. No new enrollment or interface step is required for the saved group on this PC.

## Matching

The normal whole-turn recognizer remains the first path. For roughly 0.35–2.8 seconds of clear speech, the app can also use short-answer reference banks. It derives 0.55-, 1- and 1.8-second examples locally from up to four independent original recordings per player, covering both saved natural/acting styles where available. Held-out probes and live conversation labels never train the bank.

Each query-duration category is evaluated against several reference durations. Leave-one-original-recording-out comparisons establish genuine and other-player score distributions; available guest clips from the current room calibration add negative evidence. Poorly separated categories are disabled. Absolute gates leave space above the observed negative scores. Current audio must independently match examples from at least two original clips (three for the tiniest category), and every qualified reference duration must rank the same player.

Actual sentence changes still receive separate voice checks. A short single answer is not repeatedly cut into unstable fragments. Weak ASR words, voice disagreement, overlap, stale enrollment/calibration or insufficient audio remain held. Confident words with uncertain/zero timestamps can be supported by current VAD speech; high-confidence words get at most an 80ms VAD boundary allowance. Words in silence are not silently accepted.

The banks contain private derived embeddings in memory only. They are reused between turns and rebuilt after restart/model/profile/room-check changes. Explicit speaker preparation can warm them before use; otherwise the first short answer may need a one-time preparation period. Deleting a saved voice or campaign and switching models purge the cache. Original recordings and existing voiceprints are unchanged.

## Limits

No model can guarantee the identity of every isolated syllable. Less than about 0.35 seconds of detected speech is held, and a category with overlapping enrollment distributions remains disabled. Independent guest recordings are needed to measure unknown-speaker false acceptance. More voice variation than the enrollment examples cover may still need help.

This PC's development replay now automatically accepts both previously failing short recordings with ResNet34 and ECAPA. See the verification report (private local verification). These saved regressions are development evidence, not an independent room-accuracy claim.
