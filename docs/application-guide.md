# Campaign workspace

The approved simplified design is implemented in the application. Start with `run.ps1`, then open http://127.0.0.1:3002. The existing authenticated HTTPS phone setup continues to work.

## Talk to an NPC — Voice first

Choose your campaign. Hover an NPC name in the menu and click Play, or click the NPC card. Its saved conversation opens silently, local engines prepare, and the microphone starts. The main screen has a central Talk/Pause button and a speaker card directly under the NPC's name. Menu and header Pause/Resume control the same conversation. Space works outside form fields/buttons.

**Start conversation** uses automatic speaker recognition. To skip recognition, click **GM** or a campaign player's name under **Or talk directly as**. The chosen button is highlighted and the speaker card says **Speaking as [name] · Recognition skipped**. No saved player voice is needed. All subsequent speech belongs to that choice until you switch or pause; **Use automatic** switches back to recognition. Switching finishes the current recording under its original speaker before starting another. **Start conversation**, the menu Play button and the header Resume always start automatic mode again.

The two **Automatic recognition** checkboxes independently control **Single speaker** and **Multiple speakers**. Pause to change them. A disabled case asks who spoke instead of automatically submitting its matches. With both off, speech is transcribed without running speaker recognition, then waits for a speaker choice. Named shortcuts bypass recognition regardless of these checkboxes. Preferences are saved per campaign in this browser; another device has its own choices. Pending recordings keep the settings and speaker choice captured when speech began.

The speaker card shows receiving-speech feedback immediately. It clears the previous name while a new utterance is recorded, then shows Identifying speaker while transcription and local voice analysis finish. A real match shows private player → character names. Identity is established after the recorded utterance is analyzed, not guessed from microphone level or before enough speech exists. A compatible saved player voice is enough for automatic matches, including campaigns with one enrolled player. The room voice check is optional.

Clear, current matched speech sends automatically by default, including several detected speakers in one recording. Uncertain speech opens **Who said this?**, showing one phrase at a time with a speaker selector and editable words. Choose a speaker and press **Next phrase**; only the final **Send to [NPC]** submits the whole exchange. Split inline by clicking the first word spoken by another person, join with the previous phrase, or Undo. Back retains the review draft. Older single-speaker recordings retain their existing **Who spoke? → Confirm & continue** recovery. The complete recording remains saved until acknowledgment. Someone new confirms an unidentified participant for this source; it creates no fake voiceprint, trains no recognizer and does not infer a player's private identity. It does not merge unrelated uncertain voices. The NPC learns fictional names only from the established introduction/acquaintance rules.

Use **Correct** on the speaker card to revise the exact accepted utterance. This pauses listening. Choose the corrected speaker and confirm. Original replies and playback evidence remain saved; correction never automatically repeats a reply. To regenerate deliberately, use Show conversation → Retry reply. Transcript/role/source corrections and multi-speaker reviews remain in Saved speech & recovery.

**Pause** stops microphone and playback, retaining the current audio position and valid captured speech. **Resume** continues paused audio and listening. A disconnect, permission failure or another browser taking control leaves a paused, retryable state with a visible message. Viewing History does not pause listening. Selecting another history, creating a new one, editing an NPC, opening Options/recovery or navigating elsewhere does pause it.

**Type instead** reveals a scene/dialogue field. Typed input is GM narration unless an explicit advanced attribution is selected. Sending opens the transcript so text replies are visible even when audio is paused. Typing can initialize the saved conversation without enabling the microphone. NPCs with no assigned voice automatically reveal their text replies.

**Show conversation** reveals the transcript; it is optional during normal voice use. **History** opens a small separate dialog with saved conversations and New conversation. Archive/export/delete, reply timing and recorder/source audits are under More history options. **Options** contains voice input preferences, explicit advanced speaker overrides, scene/listener controls, and Saved speech & recovery. Input mode is automatic in Voice first. Shared-room identification pauses capture while the NPC speaks to avoid capturing its playback; the main Pause button is always available. Multi-speaker detection runs during normal Voice first capture. Detected overlap always requires review; the compact card can replay each locally recovered voice. See [several players in one recording](multi-speaker-conversations.md).

Each NPC retains its own history. Recovered recorder sessions reopen their original NPC/history paused. Microphone and speaker configuration remains local; the existing authenticated HTTPS phone setup continues to work.

## Create or edit an NPC

Use Add NPC or Edit on its card. The form combines name, description, Personality/history/intentions, conversation language, and saved voice. Save NPC publishes the profile. Portraits, revisions, templates and response preferences are available in advanced options. Open Add or customize local voices for the compact voice setup: choose a local voice, preview it, then Save voice. Ready-made voices need no recording. Use a recording reveals an automatic upload and sample preview; speaking speed and volume stay under More options. Advanced voice tools retain the full library and history controls.

Choose English or Português brasileiro once in Campaigns → Edit campaign → Campaign language. Every NPC and the player voice setup prompts use that language. There is no NPC language override. Changing it pauses the active conversation; resume to use the new language. Saved history keeps its original language.

## Players and their voices

Players belong to the campaign. Add a player's real name and their character's name in one form. No separate group or casting setup is needed. The NPC receives only its fictional acquaintance and introductions, not the private roster names.

Choose Set up voice on a player. Confirm consent and record three independent clips, totaling at least 20 seconds of detected speech. Prompts follow the campaign language, English or Brazilian Portuguese; extra clips are requested when necessary. Use the actual microphone and room. You can upload existing recordings from the collapsed option. Save voice publishes only the confirmed samples; it preserves the old voice until successful publication.

Unfinished recordings are saved on the PC and appear as **Continue voice setup**, with clip count and detected speech duration. They reopen even in a new tab or on your phone. Recording clips alone does not publish a voice: finish the required speech and explicitly press **Save voice**. Loading failures offer a retry rather than pretending there are no clips. **Discard clips and start again** asks for confirmation and discards only the displayed unfinished clips; a published voice and its historical recordings remain intact.

Until at least one player voice is saved, the conversation shows **Player voices need setup**, the number of saved voices, and **Set up voices**. Saved speech can still be attributed manually using **Who spoke?**. Once setup is complete, very short speech may still need confirmation; speak a longer complete sentence for enough voice evidence. The microphone activity indicator alone cannot identify a player.

After saving a voice, you can talk immediately or use Try recognition. With at least two enrolled players, you may optionally choose Check voices to adjust thresholds for your room. The guide asks each person for two fresh clips, then asks an unenrolled guest for two clips. It assigns evaluation labels and fits the recognition threshold automatically. You can finish later; recorded progress is retained. Changing profiles or character assignments can require another check. Try recognition collects separate held-out recordings without changing the saved voice or tuning thresholds. Actual shared-room recognition accuracy still requires real players and the established evaluation protocol.

## Campaigns, notes and settings

The model-provider backend supports versioned application/campaign/NPC selections and secure PC-only credentials on schema 27. LM Studio and [Ollama local](ollama-local.md) are available through the [configuration APIs](model-provider-configuration.md). The saved default is preserved until you explicitly change it. Cloud adapters arrive in MP-04 and the simple settings screen in MP-05; keys are never returned to the browser or exported.

Campaigns supports creating, editing, archiving and permanently deleting campaigns. Choose Delete on a campaign card, review the counts, and type the exact campaign name to confirm. Deletion includes archived NPCs, profiles, voices, conversations, notes, acquaintance, player voiceprints and unshared recordings. Shared assets used by another campaign are retained. Backups and exports are separate copies and are kept. Pause and wait for an occupied worker before confirming. Locked file removal is retried on request or the next app start. Campaign notes uses one text field and a Who can know this? choice: GM only by default, all NPCs, or selected NPCs. Save explicitly establishes the note; advanced timeline, knowledge review and source tools remain available below.

Settings contains audio devices, runtime settings, diagnostics, export/import, full backup/restore and retention. NPC profiles, voice references, history, private identity records and source/correction audit trails stay local. Exports exclude biometrics unless explicitly requested.

## Existing data

Schema 23 adds a campaign-owned player workspace flag. The most recently maintained existing group is adopted when the campaign opens. Other legacy groups and all their original IDs, source recordings, history and acquaintance remain stored. Existing migrations 01–22 are unchanged. Renaming a player or their character preserves the fictional identity; removing a character assignment creates a fresh anonymous portrayal. Archived players and NPCs remain accessible for restoration.


### Choose an NPC speech model

Open the NPC's voice setup and choose **Voice model**. **Kokoro** uses ready-made voices for quick replies. **Qwen3-TTS 0.6B Base** and **Chatterbox** use your saved or uploaded recording. Qwen additionally shows **Words in the sample**, transcribed locally and editable for corrections. Preview, then save for that NPC. The campaign supplies the reply language. Your recording remains available when you switch models.

Qwen's first setup downloads its local runtime and weights; a **Set up model** button appears when needed. It is installed already on this PC. The optimized Qwen backend plays normal replies as one continuous clip and stays loaded between turns; its first preparation takes longer than subsequent replies. Kokoro remains available for ready-made voices. Existing NPCs keep their saved model until explicitly changed.

Speaker recognition identifies physical people, not fictional characters or intonations. If one person records several player profiles, their voices may be indistinguishable and require manual selection. Enroll each actual player using their own microphone recordings. NPCs still learn fictional names only through introductions.

The room check leaves separation headroom between saved player and guest recordings, rather than choosing a cutoff just below the weakest practice sample. Compatible older checks are automatically refitted from their original calibration recordings on the next recognition request. Incoming chat audio and held-out Try recognition labels do not tune the thresholds. Previously saved speaker decisions and accepted turns are retained unchanged; an old pending unrecognized recording may still need confirmation once before new live speech can proceed.

Schema 25 adds a narrowly scoped campaign-deletion guard and a durable file-cleanup queue. Immutable revision protection remains active outside confirmed campaign deletion.
