# NPC acquaintance preview

NPC acquaintance is available in the running schema-13 app. Refresh an already open browser tab to load its new controls. Voice recognition still requires actual-room calibration and validation.

## Names and private casting

The private player label and character sheet never establish an NPC's acquaintance. A resolved, audible player introduction such as **“My name is Mira”**, **“Meu nome é João”** or **“Pode me chamar de Corvo”** creates a reported name claim for the listening NPC. It is available for that reply and later conversations with the same contact. An alias never approves a campaign fact or reveals a canonical private name.

Quoted, negated, hypothetical and ambiguous claims become review suggestions. Occupations such as “I'm a wizard” do not establish names. For “This is Mira”, the GM must identify the introduced participant; the system does not assume the speaker is Mira.

## Interface

In **Players & characters → What this NPC knows about participants**, inspect known names, aliases, source transcripts, timeline positions and supersession history. Private assignment stays in the GM interface; the NPC view shows only what that NPC learned.

Select the intended portrayal in **Speak as**, enter a reason, then establish explicit prior acquaintance at a chosen timeline position. Name corrections and withdrawals append evidence rather than rewriting the original transcript or heard audio. A saved command can be retried after a lost acknowledgement without applying the change twice.

Use the recognition controls to treat the selected portrayal as an unrecognized disguise, or establish that the NPC recognizes the original contact. These controls affect this NPC's perception and timeline, not the physical voice profile. A disguise does not automatically inherit the familiar contact's name.

In the conversation tab, **Who hears this input / introduced participant** controls audibility, additional listening NPCs and the explicit subject of a third-party introduction. Additional listeners can learn introductions without producing replies. Clear the introduced-participant selection after using it. Inaudible and OOC inputs remain GM records and produce no NPC reply or acquaintance.

## Corrections, rewind and deletion

A corrected accepted utterance withdraws its earlier identity evidence and derives new evidence from the corrected text and participant. Previously generated speech remains inspectable. GM identity edits stop affected in-flight replies; regeneration requires an explicit retry. Model history and recaps reproject names and filter withdrawn name claims while keeping original storage intact.

Scene rewinds exclude later introductions and perception changes. Prior acquaintance only becomes available from its declared position. A different NPC has an independent contact and name history.

Deleting a conversation with name evidence requires **Acquaintance source deletion** to explicitly keep acquaintance with archived receipts or withdraw the source's claims. Approved campaign-knowledge dependencies still block deletion. Character packages retain an archived receipt when an introduction was heard in another NPC's conversation; they do not export that NPC's entire private history. Biometric inclusion remains a separate explicit choice.

Schema 14 minimizes deleted or out-of-package source receipts to their exact name clause, source metadata and original-content hashes. Encounters retain no dialogue. An immutable redaction audit permits only that exact receipt change; event identity, kind, evidence and source fields remain immutable. Related contact-command impact receipts lose deleted dialogue too. Startup/import/restore repair older orphaned source receipts. Existing backup/export files remain independent copies. See [ordered contributions](ordered-contributions.md) for per-member introduction ordering and corrections.

## Merging and splitting contacts

In the acquaintance panel, open **Merge or split NPC contacts**. Choose the two contacts and the effective timeline position, then preview the affected names and stored inputs. Review the impact, supply a GM reason and explicitly apply it. New evidence invalidates an old preview. A split withdraws a particular merge; incoming linked contacts remain together where the preview shows that result. Original utterances and names remain attached to their source, including introductions made while contacts were linked. Physical voice profiles and other NPCs are unchanged.

A name taught in an unresolved introduction remains flagged in history and recaps until the GM resolves its subject. Superseded greetings from a withdrawn link do not establish the old identity again.

## Remaining validation

Sequential speakers within one capture and overlap recovery belong to milestone 11. Actual room-microphone accuracy, echo, latency/contention and sustained-table validation remain deferred until real-player recordings are available.
