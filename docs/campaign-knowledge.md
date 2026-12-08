# Campaign knowledge and memory

Expand **Campaign knowledge & memory** below the campaign selector. This is the GM's editor; its contents are not automatically sent to NPCs.

Create a note, timeline event or character memory. Choose an evidence classification:

| Classification | Meaning |
|---|---|
| Fact | Established setting information |
| Belief | A rumor, inference or uncertain claim |
| Intent | A proposed action; success remains unresolved |
| Outcome | An event explicitly adjudicated by the GM |

Choose **GM only**, **Common knowledge**, or **Selected NPCs / private secret**. Select every NPC who knows a private fact or witnessed an event. Sharing requires adding recipients or deliberately changing visibility; proximity, conversation switching and duplicate profiles do not share knowledge.

Entries start as **suggested**. Set **approved** and save to make one usable. Rejected, archived and suggested entries never enter campaign reference context. An approved belief stays uncertain; an approved intention does not become a successful action. The GM must classify and approve an outcome explicitly.

Each entry has an **Available from timeline position**. Position 0 is the pre-journey starting point. The **Current campaign point** is an integer and a GM navigation label. An entry at point 5 stays hidden until the current point reaches 5. Advancing the point does not approve suggestions or share private events. The scene label itself is navigation metadata; write approved scene facts as entries. Moving the point backwards excludes later references, but does not erase what was already said in a conversation. Start a new conversation when replaying an earlier branch of the story.

Use **What will this NPC know?** to inspect the permitted campaign reference set. The bounded budget is 10,000 serialized characters; the preview reports omitted entries. More recent timeline positions take priority. Keep important entries concise. This preview concerns campaign references: the selected character's own profile and conversation also contribute context.

**Review / edit** creates a new immutable revision with a reason. **History** shows previous approval states, wording, provenance and source quotes. Corrections apply to subsequently accepted turns; earlier turn configurations, transcripts, corrected speech and reply attempts remain unchanged. An in-flight turn and a retry retain the context originally accepted for that turn. Send a new turn to use new facts or corrections.

**Suggest memory from conversation evidence** is optional. Select an NPC, conversation, turn and speaker. This copies an excerpt for review, without generating additional claims. GM excerpts start as beliefs, NPC excerpts as intentions; both remain suggestions. The exact original source quote and turn association are immutable even when you correct the proposed memory. Full original recognition and accepted transcription remain on the source turn. No background process approves or invents campaign canon.

At turn acceptance the server reads only approved entries for the NPC's campaign, timeline and recipients. GM-only text and other NPC secrets are excluded before constructing the prompt. The saved turn configuration contains the exact selected revision IDs, text, classification, scene position/version and omission count. The turn context records reference IDs alongside recent-turn and recap provenance. Retrieved material is identified as reference data, not instructions. One initial system message accommodates the installed Qwen template.

Conversation history is still evidence rather than approved canon. Corrections are instructed to take precedence over prior speculation; the underlying model can make mistakes. Visibility filtering is enforced by application code, while faithful roleplay and instruction following remain model-dependent. Do not put unrevealed GM secrets directly into an NPC's freeform profile or spoken input.

The Gundren template remains at the pre-journey recruitment point: hiring cargo escorts, ten gold per adventurer on safe delivery to Barthen's, and advance travel with Sildar. It assumes no meeting dialogue or knowledge of future ambushes. Existing edited profiles are never reseeded. See the template audit (private local verification).
