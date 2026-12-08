# Identity, introductions and NPC knowledge

**Status:** Proposed behavior contract for [speaker-aware conversations](README.md).

## Three independent identities

| Layer | Example | Who can see it? | Meaning |
|---|---|---|---|
| Physical speaker | Private label “Alex”, enrolled voice profile | GM/application | Which human is probably speaking |
| Active portrayal | That player is currently playing Alaric | GM/application | Which fictional entity owns the utterance |
| NPC contact | Gundren's familiar traveler, who called himself Raven | That NPC's model and GM | What this NPC can recognize and believes it knows |

A player is not a player character. A voice profile is not an NPC's cloned TTS voice. A roster entry is not an introduction. A name claim is not proof of identity.

Use campaign-scoped player and PC records, voice-profile revisions and explicit session casting. Use NPC-specific opaque contact references in prompts. Never construct NPC prompt labels from private roster display names.

An unenrolled guest in player-dialogue mode can receive an anonymous portrayal/contact without a roster entry. That person can introduce themselves and have a normal conversation. Session-only clustering does not promise automatic recognition after a restart; the GM can promote independently confirmed samples to a persistent profile or enable an explicitly described anonymous-voice retention option. An introduction alone does not silently enroll a permanent voiceprint.

The same player changing from Alaric to a temporary character must not carry Alaric's reputation or introduction into the new character. Conversely, another human temporarily portraying Alaric should not automatically erase what Gundren knows about the fictional Alaric once the GM confirms that portrayal.

## Two state machines

Acoustic attribution and acquaintance have different state transitions.

| Acoustic state | Meaning | Submission behavior |
|---|---|---|
| Unprocessed | Capture has not been analyzed | Hold generation |
| Matched | Above calibrated acceptance threshold with sufficient separation from competing matches | Use the privately mapped speaker if casting is unambiguous |
| Anonymous | Stable local cluster, no saved player match | Use anonymous contact; no private name |
| Uncertain | Short/noisy speech, close candidates, conflicting windows or unclear casting | Hold for GM review by default |
| Mixed/overlap | Multiple speakers or simultaneous speech cannot be assigned cleanly | Split if supported; otherwise request repeat/review |
| Excluded | NPC playback, non-speech, OOC or explicitly inaudible material | No NPC turn or identity learning |

| NPC contact state | Meaning | NPC-facing behavior |
|---|---|---|
| New/unnamed | First accepted encounter | Can address the person without a name |
| Familiar/unnamed | Previously encountered under permitted scene conditions | Can recognize continuity without inventing a name |
| Named by claim | Accepted first-person introduction or clear, resolved third-party introduction | May use the claimed name or alias |
| Conflicting claims | A different name is given later | Preserve both claims; express uncertainty or follow a GM-established explanation |
| GM corrected | A correction or explicit retcon changes the projection | Use corrected view for future turns; retain historical provenance |

High acoustic confidence never causes the acquaintance state to become “named”. Low confidence never silently transfers a known name to another participant.

## Private resolution and public projection

Private attribution can include player ID, voice-profile revision, canonical PC ID, assignment revision, model hash, nearest candidates and scores. The prompt receives a separate, deliberately limited projection:

```json
{
  "utterance_ref": "utterance-42",
  "speaker": {
    "contact_ref": "contact-b",
    "role": "player_character",
    "familiarity": "heard_before",
    "name_known_to_npc": null,
    "observable_description": null
  },
  "text": "Quanto você paga pelo trabalho?"
}
```

After a valid introduction, the same contact may expose:

```json
{
  "contact_ref": "contact-b",
  "familiarity": "introduced",
  "name_known_to_npc": {
    "value": "Corvo",
    "basis": "self_introduction",
    "certainty": "reported"
  }
}
```

These are proposed contracts, not current endpoints. Public contact references must be opaque to the model and distinct from GM roster IDs. A GM's descriptions may become observable descriptions only through explicit scene context, not a PC sheet lookup. Internal labels such as “Speaker B” are interface aids; the NPC should speak naturally rather than reciting tracking labels.

The same projection policy applies to current input, older turns, summaries, retries, restored sessions and generated reply-target metadata. Hiding a name only in the current prompt while including it in history is a failure.

## What counts as an introduction?

| Input | Proposed result |
|---|---|
| “My name is Alaric.” / “Meu nome é Alaric.” | First-person name claim for the resolved current contact |
| “Call me Raven.” / “Pode me chamar de Corvo.” | Preferred alias, with the original wording retained |
| “I'm a wizard.” / “Sou um mago.” | Occupation/class claim; no name |
| “Alaric sent us.” | Mentioned third party; no self-introduction |
| “This is Mira.” / “Esta é a Mira.” | Bind to another contact only when the referent is unambiguous; otherwise suggest for GM review |
| “My character is called Alaric” in OOC mode | No NPC learning |
| A private roster already contains Alaric | No NPC learning |
| A new NPC is selected | No transfer of the earlier NPC's introductions |
| GM says “You already know this traveler as Alaric” | Explicit NPC-specific acquaintance grant with provenance |
| GM narrates an introduction while acting as narrator | Apply only if the GM explicitly targets the contact and listening NPCs |

The first implementation should automatically accept only narrow, high-confidence self-introduction cases. It should work without requiring an extra LLM call on every turn. A constrained local extractor can suggest harder cases later, but must return a name quoted from the accepted transcript, a subject reference and evidence offsets. Reject invented names, arbitrary JSON actions and unresolved subjects.

An ambiguous extraction can be reviewed after the NPC's reply; a clear introduction should be available before that reply. The NPC can naturally respond to the words in the current accepted utterance without waiting for a background summary.

## Memory policy

Create an NPC-personal identity-event stream rather than silently approving global campaign knowledge. A direct introduction records **NPC heard contact claim name X**. It does not assert that X is the character's true name or that a claimed title is legitimate.

Each event carries campaign, scene position, NPC, contact, source utterance, accepted attribution revision, exact evidence, event type and event time. Enforce an idempotency key such as `(source_utterance_id, npc_id, event_kind, evidence_span)`.

Commit an introduction when the input is accepted as heard by the NPC, even if the NPC's reply is interrupted or synthesis fails. Do not commit from discarded captures, low-confidence unaccepted text, OOC speech or model-generated NPC output. A transcript correction before acceptance replaces a candidate; a later correction creates a superseding event and never rewrites the original source silently.

The existing GM-approved `knowledge_entries` remain the authority for campaign facts and outcomes. Identity events may be displayed alongside memory but must not be copied there as approved facts without the existing approval workflow.

## Scene, timeline and perception

- Only NPCs explicitly participating and able to hear an accepted utterance acquire its introduction. The selected NPC is the default listener; a GM may add other present listeners deliberately.
- A later arrival does not inherit the earlier introduction. A scene rewind reconstructs acquaintance from events valid at that scene position.
- Recognizing the same machine voice does not grant supernatural recognition through a disguise, possession, impersonation or a fictional body change. The GM can suppress perceived recognition or create a separate contact while retaining the private acoustic match.
- In-character secrecy and trust still apply. Recognizing Alaric is not permission to reveal every secret Gundren knows.
- Language changes do not create a new person. Names and aliases retain their spoken spelling; they are not translated automatically.
- A clear statement that a name changed becomes a new claim, with the older name retained as an alias/history unless the GM chooses a retcon.

## GM roles and corrections

Provide persistent session modes **Player dialogue**, **GM narration** and **Out of character**, plus quick **Speak as…** and manual speaker override controls. Regular players with one active PC can be routed automatically. The GM and anyone portraying several characters need an explicit role/character selection; acoustic recognition cannot infer theatrical intent reliably.

The correction panel must distinguish:

1. **Wrong human speaker** — correct this utterance; offer a separate, explicit action to review similar recent assignments.
2. **Wrong active character** — correct portrayal without merging voice identities or NPC relationships.
3. **Wrong transcript/name spelling** — preserve original ASR text and record the accepted correction.
4. **Wrong NPC belief** — correct or retcon the acquaintance event, with a choice about affected later turns.
5. **Two anonymous clusters are one person** / **one cluster contains two people** — preview the affected utterances and contacts before merging or splitting.

Corrections do not automatically retrain a voiceprint, rerun spoken replies or revise established campaign outcomes. For a wrong reply already played, mark it as needing GM resolution. Future generation uses the corrected projection; regenerate only through an explicit retry.

## Interface views

**Players & characters:** private player label, active PC, enrollment quality, room calibration, archived status and voice-profile management.

**Conversation:** speaker chip on every utterance, role, matching state, direct text, reply addressee, an unobtrusive unresolved-speaker queue and a one-click correction action. Show the difference between **privately mapped character** and **NPC knows this person as…**.

**NPC acquaintance:** known and unnamed contacts, learned aliases, evidence, scene position, listening NPCs and correction history. Offer **Clear/retcon this acquaintance** separately from **Delete voice profile**.

**Diagnostics:** model/version, timings, queue state, uncertainty/rejection counts and source-device changes. Numeric similarity is a diagnostic score, not a percentage guarantee of identity.
