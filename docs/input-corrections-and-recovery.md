# Recover recordings and correct accepted input

## Audio not yet acknowledged by the PC

Completed recordings are saved to this browser's IndexedDB before upload. The saved item includes the original NPC, conversation, browser-session client, command ID, audio and capture metadata. Upload retry reuses that identity. It does not create another turn when the original response was lost.

**Pending recording uploads** lists audio awaiting acknowledgement. Resume the original conversation, then use **Retry saved upload**. If the original tab/session was closed, **Reopen original recorder session** suspends the current workspace and reopens the original NPC/conversation and recorder client. It does not send anything until you resume and retry.

The local queue allows four items per recorder client, with an overall eight-item/64 MiB bound. Server review queues are separately bounded. Capture pauses at the limit; send/discard reviewed captures or recover saved uploads before continuing. Table mode can retain another completed capture while an earlier upload/transcription is busy. If a queue fills during an active utterance, that utterance is allowed to finish and stays recoverable; new utterances pause. Non-table behavior remains available.

If browser storage fails, the app keeps the completed audio in memory, stops further capture and offers **Download unsaved recording**, retry or explicit discard. Keep that tab open until the recording has been saved or downloaded. A browser cannot guarantee durability if its storage refuses writes and the tab is closed.

Browser storage is specific to the origin and browser profile. PC `localhost`, the phone HTTPS address and another browser have separate outboxes. Clearing site data removes that browser's saved uploads. Recover/download pending uploads before clearing data, changing origins or moving computers. Server backups contain PC-acknowledged recordings; audio that has not reached the PC is still in the browser. Downloading/discarding saved browser audio does not alter an already accepted NPC conversation.

The server validates recovery against the original NPC, conversation and client. A late upload cannot silently reach a different selected NPC. Failed acknowledged recordings can be retried with **Retry saved recording** from their retained source audio. Table captures retain their original recognition language across recovery, even when the new activation uses another response language. Pending recordings owned by another device remain in that device's session; cross-device adoption is a remaining recovery/release-audit case.

## Before accepting a transcript

Review the suggested private speaker/portrayal and the separate NPC-visible contact. Use **Use detected speaker & send**, or select the correct **Speak as** entry and role in the private roster, then **Send with selected manual speaker**. Unknowns and playback overlap remain in review; a private casting does not teach the NPC a name.

## After input has been accepted

Each turn offers **Correct speaker / transcript**:

1. Keep the original assignment for a spelling/transcript correction, or select the intended player/portrayal in the private roster and use that manual selection. An assignment preview shows the private actor and the separate NPC-visible view. You can also correct the input role.
2. Edit the accepted transcript and record a reason. The original ASR text is retained.
3. Choose whether already-heard later replies remain for GM resolution or whether later replies should also be invalidated. Running or unplayed affected output stops in either case.
4. Confirm that you will resolve the earlier reply/affected dialogue as GM, then apply the correction.

The application appends an immutable correction record containing the original turn snapshot, new assignment/text, reason and affected later turn IDs. It changes the active projection to a new attribution revision and stops invalidated output. It does **not** retrain a voiceprint, approve a campaign fact or regenerate a response.

**Input correction history** shows the before/after speaker, transcript, original generated reply and heard-chunk/playback evidence. The correction-time snapshot remains unchanged; late playback receipts remain available separately. Use **Retry reply** only when you want a fresh response under the corrected assignment. Retrying an older input uses its earlier context and does not inject later conversation into that past question.

If the correction acknowledgement is lost, the form locks the saved request and offers **Retry unconfirmed correction**. The tab preserves its original command ID and exact request across rerenders/reload. An already-applied correction is confirmed rather than applied twice. Close the unconfirmed form to hide it; reopen the correction action to confirm the same pending request.

Changing a portrayal in the roster still affects future turns only. Explicit correction is the separate action for changing an earlier assignment. Corrections can mark a turn OOC, which suppresses its NPC reply/context; they do not automatically resolve fictional outcomes.

Correction history travels with trusted campaign/NPC packages and backups, with internal IDs remapped on import. Explicit conversation deletion removes its correction history and unshared recording/speech files; the browser also cleans locally saved uploads for that conversation when its storage is available.

Durable personal introductions/aliases and their evidence-retraction policy follow in milestone 10. Until that is implemented, a corrected utterance affects the ordinary conversation context rather than a separate name-belief event stream. Real-table recognition/echo/resource validation is still required; none of these recovery controls proves voice accuracy.
