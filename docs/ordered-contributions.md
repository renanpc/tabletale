# Reviewed ordered contributions

In a character's Conversation tab, resume the scene and open **Collect ordered contributions**. Add text in the order it was spoken. Select the speaker and role independently for each contribution, or use the current private **Speak as** selection. Unassigned input is GM narration; it does not invent an unknown player identity.

Use the per-contribution delivery controls for audibility, additional NPC listeners and the explicitly introduced participant in “This is Mira”. OOC and inaudible remarks are saved for the GM and excluded from NPC input, acquaintance, model history and recaps. The selected reply NPC produces one answer to all directed contributions; additional listeners do not automatically reply.

**Send contributions together** commits the entire group or rejects it without partial introductions. Consecutive contributions from the same frozen participant, role and delivery are joined before introduction extraction. The underlying contribution IDs remain inspectable. Different participants' fragments are never assembled into one self-introduction. Name knowledge in each header follows source order, including when history or a retry is rebuilt.

A group can have up to 32 contributions and 8000 characters in total. The reply budget scales within a bound for several directed contributions. This encourages the model to answer each question; it does not guarantee every possible model response is complete or correctly phrased.

## Recovery and corrections

Drafts and unconfirmed request bodies are saved in the current browser tab. If an acknowledgement is lost, **Retry unconfirmed group** reuses the exact command and original activation, including after reload/resume. Do not edit an unconfirmed request. A definite rejection unlocks its draft for correction. Browser-storage failure is reported; keep that panel open until confirmed.

History shows each accepted utterance with its private assignment and NPC-visible name. Use **Correct speaker / transcript** to open the group correction editor. Correct contributions in their original order, record a reason and confirm the correction policy. To exclude existing speech, mark it OOC or inaudible explicitly. Ordinary correction preserves contribution IDs; accepted acoustic boundary edits use the explicit mode described below.

The correction appends a group revision. Earlier members, text, reply, synthesized audio and playback receipts remain in the audit. Unstarted input keeps its queue position. Affected running/unplayed output stops; use **Retry reply** explicitly for a fresh response when output already exists. Text-only corrections retain the original frozen portrayal even if today's casting changed. An explicit new assignment must pass current roster validation.

Campaign/character packages preserve every group's participant references and revisions, including speakers other than the final addressee. Imported pending work requires explicit recovery. Deleting a conversation removes its groups and browser drafts; retained acquaintance receipts contain only name-clause evidence and hashes, rather than unrelated dialogue. Older backups and already exported copies remain independent artifacts.

## Reviewing a microphone recording

Enable table attribution in **Players & characters**, then resume the NPC conversation. Enable **Identify speakers for this table** and **Multi-speaker recording review**. Use **Record speech / Send speech**, push to talk, or automatic voice detection. The recording is retained and analyzed locally; the new mode never automatically sends a matched voice.

Stop the microphone to edit the resulting review. The source player replays the original normalized recording and stops microphone listening while it plays. Every draft span shows source-word numbers/times and analysis state; private analysis hints are available for inspection. Select each intended participant/role manually or explicitly use an analyzed-speaker hint, then check the per-contribution review confirmation. Unknown, short, boundary-uncertain and overlapping spans never inherit a neighboring identity.

Use **Split before word** to adjust a proposed boundary. Splitting restores the original words on each side, so apply text corrections afterward. **Merge with next** appears only for adjacent source spans with the same assignment, role and delivery; choose those explicitly before merging. These operations preserve every original word ID. Excluded speech must be marked OOC/inaudible, rather than dropped. **Send contributions together** atomically binds all source words to one reply; incomplete, duplicate, reordered or stale source ownership is rejected.

A missing segmentation model falls back to a complete unassigned transcript for manual review. Install the optional pinned model with `setup-speaker.ps1 -Segmentation` if needed. The tested adapter can miss voice changes and does not meet the one-second segmentation target; do not trust a coarse same-speaker label as proof of identity. Overlapping voices are not separated. Ask speakers to repeat separately when unclear and link the repetition explicitly as described below.

Unconfirmed source-group requests survive reload. If the PC accepted one but its response was lost, **Unconfirmed recording groups** provides the exact retry even after the recording has left the pending-capture list. Source drafts are scoped to this conversation and recorder session. Group/analysis records, audio and stable word references participate in package/backup/restore and conversation deletion.

## Delayed and missing recordings

New multi-speaker captures retain an original-activation chain and explicit predecessor reference in the browser outbox. If an earlier upload has not reached the PC, later words stay held, including when a middle packet arrives before its own predecessor. Use **Pending recording uploads** to recover the original audio, and **Pending recording** to choose which received capture to review. A failed earlier capture also stays unresolved until you recover or explicitly discard it.

**Source order and recovery** shows missing/late dependencies. If you have checked the saved uploads and choose to proceed despite a missing capture, supply a reason, confirm that decision and use **Acknowledge missing capture**. This records a gap; it does not pretend the NPC heard missing words. A later arrival at that position remains held.

For a late arrival, **Recover recording as current input** appends its reviewed words at the current conversation point, preserving earlier replies and heard audio. It does not insert an unspoken introduction into earlier NPC knowledge. Check the word/speaker review again after recovery. Other received unresolved captures still need resolution; a recovery does not silently skip them. Older recordings without a chain require **Confirm older capture order**. The private audit records these decisions and their reasons.

Lost recovery acknowledgements are saved in this tab. **Retry unconfirmed source decision** reuses the exact request and original activation after reload/resume. Group sending stays held until the decision is confirmed. Source drafts, recovery-command drafts and capture-chain tracking are cleaned up when their conversation is deleted; immutable server audit data is removed with that conversation's other source records. Existing independent exports/backups remain separate artifacts.

## Reply timing and unanswered input

**NPC reply timing** is saved per conversation. Immediate mode answers each accepted input. **Collect automatic input briefly** waits 0–2500 ms after the latest automatic acceptance; explicitly sending reviewed text closes that window immediately. Received recordings still being transcribed or reviewed hold automatic closure in a visible `waiting_input` state. Review/send/discard them, or explicitly choose **Answer pending input** to answer only the already accepted words. No timeout accepts, deletes or invents missing speech.

**Pause NPC replies** stops running/unplayed output and keeps accepted input. You can continue recording and reviewing contributions. Use **Answer pending input** when everyone has finished; it creates an output envelope without another player utterance or introduction. Pausing replies does not disable the microphone. The conservative shared-room playback/echo policy remains in effect.

If A's reply is interrupted by B/C, the next response receives all still-unanswered accepted A/B/C contributions in order, with their original public contacts. Previously confirmed complete speech chunks remain context. Generated or partially played speech alone does not resolve an input. Voice delivery requires complete contiguous reply text covered by fully confirmed chunks; completed text-only replies count as available text. Delivery is evidence that the reply was presented, not proof the model answered every question correctly.

The unanswered list is bounded to 16 accepted source turns, 32 directed members and 8000 characters. An acceptance or correction exceeding the budget is rejected atomically; earlier questions are never silently truncated. Pending raw recordings remain recoverable for review. In **Resolve or reopen input explicitly**, give a reason and confirm before dismissing intentionally abandoned input or reopening a delivered question the NPC missed. These decisions keep the original words, introduction events and heard speech. Reasons stay private to the GM. Reopening starts a new delivery epoch, so replaying an older reply cannot resolve it automatically.

Unconfirmed answer/resolution commands are saved before transmission. **Retry unconfirmed reply command** reuses the exact request and original activation after reload/resume, even if the answer already exists. Conversation deletion cleans these browser drafts and the server's reply-source, delivery, resolution and timing records. Packages/backup/restore preserve those records and remap their references. Older packages are supported conservatively; ambiguous old delivery is not invented.

## Original audio frames and reused pre-roll

New table recordings carry a microphone-stream ID and the original worklet sample rate/start/end frames, frozen with their browser outbox upload. A microphone restart creates a different stream. The server verifies the exact original mono PCM-16 WAV rate/count and compares overlapping samples. A false clock or different PCM in a claimed shared interval is rejected before creating a recording file. Matching sentences on different frames, or on a restarted stream, remain separate speech.

An earlier **accepted** capture owns its frames. Pending, failed or discarded captures do not silently own and erase later words; source-order recovery still applies independently. If a recording reuses accepted audio, **Review reused or interrupted audio** holds sending. Open **Compare earlier accepted sources**, check the earlier transcript and recording, and correct that earlier dialogue first if its ASR missed words. Supply a reason and confirm the frame review.

Fully covered source words with valid word timing are split into separate **inaudible** contributions. Their original text, word IDs and recordings remain in the audit; they do not produce another NPC introduction or reply. New words remain directed according to their reviewed role. Words crossing reused/new boundaries, or having uncertain timing, stay visible for manual correction; the app does not guess which part to delete. Splitting restores original word text, so apply text corrections after the split and recheck every contribution. The server rejects dropped words, a mixed reused/new span, or making proven reused words audible.

Rate conversion maps original frames to the analysis 16 kHz clock conservatively, with a resampling-filter guard around word edges. At 24, 44.1 or 48 kHz, a boundary word can therefore remain uncertain instead of being excluded. No equality of text, voice, or coarse speaker labels establishes frame reuse.

A single-speaker capture that develops an overlap also needs word review. Use **Analyze original source words** if it was initially transcribed without word timing. The original first ASR transcript remains saved alongside the detailed analysis. A microphone frame gap/disconnection keeps the captured prefix and requires review; repeat missing speech separately.

The frame decision is source/analysis/owner scoped and checked again at acceptance. A newly accepted overlapping source invalidates an older preview. Lost decision acknowledgements survive reload: **Retry unconfirmed frame review** reuses the original request and activation. Sending stays held until the acknowledgement is confirmed. Stream/frame/decision/acceptance evidence participates in packages, backup/restore and conversation deletion; exported copies and older backups remain independent.

Replaying the current or earlier source stops microphone listening and confirms interruption of NPC output, including with an OOC Speak as selection. Any in-flight table PCM prefix is saved as interrupted input for review before playback takes over. Restart listening when finished; source playback does not create an NPC opening or a new introduction.

Older recordings without a frame clock retain all words for manual review. They do not gain invented reuse evidence. This verifies exact source-frame reuse; it does not identify room echo, separate overlapping voices or validate acoustic speaker recognition.

## Correct queued words or an accepted speaker boundary

Correcting input that has not entered a reply snapshot or generated output replaces that queued revision atomically. Its source order, reply timing and waiting B/C contributions stay intact. The correction audit shows `queued_replace`. Pending-budget or stale-revision failures roll back the entire correction, including name events. Once generation has started or output exists, the audit shows `retained_reply`: resolve affected dialogue as GM and explicitly retry or answer. Heard speech is never silently regenerated.

For accepted recorded groups, open **Correct ordered contributions**, then **Enable accepted boundary editing**. Replay the exact accepted source analysis if needed. Split at original words, select each speaker/role/delivery, apply text edits after splitting, and confirm every source contribution. Adjacent spans can merge after their assignments and delivery agree. Supply a correction reason and confirm the GM resolution policy, then **Apply boundary revision**. Every original word remains exactly once in order; an immutable audit maps each new span to its previous members. New words, dropped words or a different recording are rejected here. Unchanged casting and third-party introduction targets retain their accepted snapshots even after recasting; reassign them explicitly when appropriate.

Unconfirmed boundary commands survive reload and reuse their original operation, activation and body through **Retry unconfirmed group**. Generated/heard replies and old source revisions remain available. Boundary edits correct an existing source; a separate repetition uses the explicit link below.

## Repeat unclear or overlapping speech

First preserve the original recording as a reviewed group. Mark unintelligible spans **inaudible** and send that complete source group; missing words are not presented to the NPC. If only part of an already accepted contribution needs replacement, use accepted boundary editing first to isolate its original words. Do not invent clean speech from overlapping voices.

Record the speakers repeating separately. In the new source-word review, choose the speakers and roles independently and check every span. Select **Link this recording as a replacement for unclear speech**, choose **Original speech to replace**, then select the original contribution(s). Record a reason and confirm GM resolution before **Replace unclear speech with this recording**. The original source must belong to this conversation and recorder session. Replaying its accepted history source can help check the target.

The link atomically marks just those original spans inaudible, appends an immutable correction and accepts every new recording word. Old audio, text, frame/word ownership and heard replies stay in the audit. Unchanged original contributions remain. The repetition takes effect at its current capture position; an introduction cannot rename an earlier header. A stale revision, incomplete new source, queue overflow or already-linked target rejects the whole operation. Replace the latest replacement source if another repetition is necessary; the same original words cannot have two active replacements.

Unstarted input retains queue/timing behavior. If affected output already exists, the replacement stays pending: review the retained reply and explicitly **Answer pending input** or **Retry reply**. The app does not silently regenerate heard output. A lost acknowledgement is recovered through the exact saved operation in **Unconfirmed recording groups**, including after reload/resume. **Linked repetition history** shows the private reason and source spans. Packages/backup/restore preserve and validate links; conversation deletion removes their ledgers and source dependencies.

Ordinary repetition without a link remains new dialogue. Superseded original words cannot later be made audible by a transcript/boundary edit. A failed capture with no usable source-word analysis uses the whole-recording recovery below.

## Recover a whole failed or unclear recording

Select the original under **Pending recording**, open **Recover this whole recording by repeating it**, supply a reason and confirm retention of the original. Choose **Record replacement for this held source**. Ask participants to repeat clearly, one after another; end with **Send speech**. The app preserves the original audio/error and records a separate PCM source for independent review. This works even when no original words were recognized.

Replay the retained original and new recording if useful. Split at every speaker change, select each speaker/role/delivery, correct text and check every replacement contribution. Keep every replacement word, marking excluded speech OOC or inaudible. Confirm the full recovery and choose **Save complete recovery**. No original word IDs are fabricated, and the replacement cannot inherit an old speaker automatically.

Saving resolves the original received dependency and stores the complete reviewed draft on the PC. If its actual source position is ready, it can be accepted immediately. Otherwise **Whole-recording review saved on the PC** appears: review earlier pending sources, then choose **Commit saved recovery** explicitly. A held review creates no accepted utterance, name or opening. The replacement takes effect where it was actually recorded; earlier NPC knowledge and heard dialogue stay intact. Other missing/late/frame holds still need their own explicit decisions.

Normal unreviewed intake is four sources. One explicit unreviewed recovery may use an extra slot within existing worker/byte bounds. A fully checked saved recovery leaves unreviewed intake so several failed originals can be repaired serially; it stays held in source order. This does not bypass all-word review or accepted-input budgets. No automatic acceptance occurs after a restart or timeout.

Use **Revise saved recovery** when casting or text needs fresh review; earlier drafts stay audited. To repeat again physically, use the recovery control on the saved attempt: it targets the same original, and saving its full review explicitly supersedes the older attempt while retaining both audio files. A fresh unreviewed repair cannot create nested repair chains.

Lost save acknowledgements remain in **Unconfirmed recording groups → Retry unconfirmed group**. Lost commit acknowledgements expose **Retry unconfirmed recovery commit**, including after reload/resume. Both reuse their exact original operations; retrying an old save only confirms that save and cannot silently commit a held review. Cross-device takeover preserves saved recoveries under their original technical recorder session.

After acceptance, **Original recordings and source words** includes the retained whole original and the independently accepted replacement. A fresh recorder in the same conversation may replay accepted history; unrelated pending audio stays private to its recorder. Packages/backup/restore preserve the ledgers and audio; conversation deletion removes their dependencies and this browser's saved commands. Verification and measured limits (private local verification).

## Replay accepted speech

Use **Original source audio** beside a recorded history turn. It shows the original transcript, current reviewed text and accepted word spans, with the original audio. Older direct audio turns also expose their original recording. A new recorder session may replay accepted sources from the same conversation; another conversation cannot access them through that route. Pending recordings still belong to their original recorder session.

Reference playback preserves any current captured prefix, stops listening and interrupts NPC output. Starting a source player pauses other reference players. Listening/recording stays disabled until playback stops; close a source panel to stop its audio. Restart listening when finished. Replay creates no new dialogue, name event or NPC reply. This prevents application-level capture of reference playback; actual shared-room echo qualification remains outstanding.

## Recover PC-saved recordings on another device

Open the same NPC/conversation on the new device and resume it. Open **Recover recordings saved by another device**, then **Refresh other recorder sessions**. The private preview lists recordings the PC already acknowledged for that conversation. Audio that has not reached the PC remains in its original browser’s **Pending recording uploads**; it cannot be downloaded by this panel.

Stop this device's microphone and finish or clear its unsent scene/ordered-contribution drafts, saved uploads and unconfirmed commands. Choose the saved recorder session, record a takeover reason and confirm before **Take over original recorder session**. The app reloads under that original technical recorder session through a fresh activation. This does not change player casting, identify a physical person, introduce anyone to the NPC or generate an opening.

The older controller stops and must explicitly resume to take control again, including after reload. Any active table PCM prefix remains in that browser's outbox, with its original activation/frame clock and interrupted flag. Download or deliberately reopen/recover it there. Unuploaded earlier audio may require late-source recovery if it reaches the PC after later speech was accepted; handoff does not invent its words.

Review recovered transcripts and choose every speaker/role before sending. Original recording IDs, analyses, predecessor chains, frame evidence and command identities stay intact. Missing/late/frame holds still apply. New microphone capture gets a new stream. A full reviewed backlog prevents new uploads; retrying an existing failed predecessor remains possible within bounded worker slots, so later recordings can be unblocked without discarding it.

A stale preview, another conversation, ongoing original analysis or this device's own pending PC recordings rejects the takeover. A lost acknowledgement leaves **Retry unconfirmed recorder handoff** available even after its initiating activation ended. The exact original request is reused; an already committed handoff cannot create another activation or duplicate acceptance. If another selection superseded that result afterward, retry confirms the old receipt without reactivating it automatically. Packages/backup/restore preserve the immutable private receipt and its source references; deleting the conversation removes it and this tab's command drafts.

## Current limit

The default microphone path remains one speaker per recording; the opt-in multi-speaker path always requires review. Source chains detect and hold missing predecessors, including uploads still outside the PC. Whole failed-capture recovery is available on schema 22. Actual shared-room recognition, word retention and echo qualification remain pending. The complete feature is not release-qualified yet.
