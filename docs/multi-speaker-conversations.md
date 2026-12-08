# Several players in one recording

Use the existing campaign and its saved player voices. Click Play beside the NPC, wait for the microphone, and talk normally. No separate mode or group setup is required.

When a recording contains several voices, the app transcribes each detected contribution and matches its voice independently. A clear, current match for every line sends the exchange automatically. All contributions reach the NPC together and produce one reply. The NPC still learns fictional names through introductions, rather than receiving private roster names.

If speech needs help, **Review speech** shows complete speaker turns together, in spoken order:

1. Recognized names are already filled in. Use **Who said this?** only for an unclear turn: choose a player, Game master narration, or Unidentified guest.
2. Use **Edit** only if a name or the words need correcting, then **Done**.
3. Click **Send to [NPC]** once for the whole recording. Nothing reaches the NPC until all turns are ready; one reply addresses the complete exchange.

Inside **Edit**, **Another speaker in this turn?** opens word buttons. Click the first word said by the other person. Both resulting turns require speaker selection. **Join with previous** combines adjacent turns and asks who said the combined turn. **Undo split or join** restores the previous text and assignments, including edits. Splitting uses the original recorded words; a warning appears if this would replace edited wording.

**Listen** plays the original source. Recovered overlapping voices have their own playback controls. Replay pauses listening/NPC output; sending stops source playback before the reply. **Keep for later** minimizes the review while retaining the draft. **Continue review** reopens it. Drafts retain text and speaker choices through reload; an unacknowledged submit remains frozen and retries the same command.

After acceptance, the speaker card lists the participants. **Show what each person said** opens the labelled transcript. Existing Pause/Resume and NPC switching remain available. **Options → Always review detected voices before sending** also holds otherwise clear matches for your confirmation. The older source/repair audit tools remain under Options; the normal review no longer opens the dense boundary editor.

Sentence boundaries still receive independent recognition checks. They no longer force separate confirmation cards: compatible adjacent fragments are presented as a complete turn, preserving every source word and its order. Independently conflicting identities, different physical voice labels and parallel recovered tracks remain separate. Combining uncertain fragments for review does not grant automatic attribution. Untouched old drafts can be grouped for presentation; edited drafts, frozen submissions and accepted history are preserved.

## Consistent recognition in chat and Try recognition

Chat first checks phrases independently. If word boundaries or crop-level windows make an otherwise consistent recording uncertain, it can also verify the complete recording using the same profile, score, margin, duration and window gates as Try recognition. It then verifies every complete phrase against that saved player. Recovery is allowed only if all phrases agree, there is no overlap/internal voice change, and each phrase has enough clear speech and word support. The original boundary analysis is retained alongside the evidence.

This never selects the only enrolled player by default, copies a nearby person's name, tunes thresholds from chat, or uses the evaluation label supplied in Try recognition. The complete recording still needs 1.5 seconds of clear speech. Verified phrases within that qualified recording need at least one second each; very brief standalone questions may still require confirmation. Unknown guests and conflicting phrases stay in review. Uncertain text also remains held even when the voice is known.

A short uncertain gap inside one otherwise well-aligned sentence can also be recovered by independently matching the complete recording and every clean region to the same player. This requires strong word timing/confidence, bounded gaps, enough clean speech and unchanged player assignments. Overlap, conflicting voice matches, sentence-to-sentence changes and missing word timings cannot qualify. Original boundary evidence is retained. The recognition thresholds are unchanged.

## Speaking at the same time

Detected overlap uses a local two-voice separation model. The review card shows separate editable lines marked **Speaking together**, with playback for each recovered voice and the original mix. The NPC is told that the contributions were simultaneous; the displayed line order does not imply one person answered the other.

Overlapping speech always requires review. Portuguese recovery can substitute words, and short/acting voices can be difficult to identify. If recovery fails, the original recording and recognized words remain available with an explanation. Listen and edit the text, use the advanced review tools, or **Repeat recording** to replace the complete message with one person at a time. This uses the existing replacement review and retains the original recording; it is not a partial replacement of selected words. Three or more simultaneous voices and long/dense overlap are outside the two-voice recovery guarantee; never assume that every voice in such a mix was recovered.

## Local setup

The overlap runtime is already installed on this PC. On a fresh installation run `setup-speaker.ps1 -Segmentation` for segmentation and `setup-separation.ps1` for the CPU separator. The latter creates `.separation-venv`, installs `requirements-separation.lock`, and downloads checksum-pinned `speechbrain/sepformer-whamr16k` weights. Initial installation needs internet; inference uses local files only. It adds no GPU allocation to LM Studio or TTS.

Overlap recovery takes additional processing time. It is bounded to four regions per recording, each at most 12 seconds including context. This is separate from the faster normal path for non-overlapping voices. Missing models or failed recovery hold the recording for review rather than silently discarding another speaker.

Original audio, normalized audio, recovered tracks and their model/source provenance stay with the conversation. Campaign export/import carries these tracks; deleting the conversation or campaign removes its unshared files. Existing backups and exports remain independent copies.

Each actual person should enroll their own voice. Several profiles recorded by the same person with changed intonation do not establish reliable separation between physical players. Real-room accuracy remains to be measured with the deferred actual-player recordings.
