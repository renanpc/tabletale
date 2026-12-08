# Manual table speakers

Current behavior (2026-12-03): saved compatible voices can match without room calibration, including a single enrolled player. Calibration below is optional; unknown and ambiguous voices still require confirmation. See [the application guide](application-guide.md).

Milestone 07 adds the private identity foundation. Automatic voice recognition and durable introduction learning remain planned in milestones 08–10; this guide describes what is currently usable.

1. Select the campaign and open **Players & characters · private GM roster**.
2. Add private player labels and player characters. Notes and names here are GM-only metadata; creating them does not introduce anyone to an NPC.
3. Create a table session and enable **table speaker attribution**.
4. Choose a player, current PC or anonymous portrayal, and default input role; click **Save portrayal**. Save another portrayal for each player as needed.
5. Choose **Speak as** and the role for the next input. The preview shows what the selected NPC can perceive about that participant.
6. Open the NPC's Conversation tab, start/resume it, and send a typed line or a reviewed audio transcript. With a table speaker selected, audio review is required so you can confirm who spoke before submitting.

**Player dialogue** is addressed to the NPC. **GM narration** establishes scene context. **Out of character** is retained in the transcript but produces no NPC reply and is excluded from subsequent NPC conversation context.

Each accepted input freezes its attribution. Editing the portrayal later changes future turns, not old lines or retries. Selecting another NPC gives that NPC a separate anonymous contact. Different people explicitly portraying the same PC map to that PC's contact; one person changing PCs gets a different contact. Anonymous portrayals are scoped by the saved casting and are not an automatic guess about a person's true identity.

The GM sees private player/PC labels in the transcript. The NPC receives only its own opaque contact reference, input role and whether it has heard that contact before. No private name or notes are sent merely because a roster entry exists. Names actually spoken in accepted dialogue can still be understood as part of that conversation; durable NPC-specific introduction events are the next acquaintance milestone.

To return to the existing single-GM flow, select **Legacy GM input · table attribution off** or disable the table session. Selecting an actor does not start the microphone or generate an opening line.

Campaign packages include the private roster/casting/contact records. NPC-only packages include records needed by that NPC's exported history/contacts, rather than unrelated players. Imports use fresh IDs, and schema-8 packages are upgraded to empty roster/legacy GM input. Backups preserve the complete local state. Deleting a conversation does not delete the private roster or erase the fact that an unnamed contact has been heard; durable name-evidence deletion choices are part of milestone 10.

See the [full feature plan](features/speaker-aware-conversations/README.md) for automatic enrollment, confidence-based matching, introductions, multi-speaker captures and release gates.

For explicit changes to earlier inputs or pending audio, see [input correction and recording recovery](input-corrections-and-recovery.md). These actions retain original evidence; they do not silently edit an accepted attribution revision.
