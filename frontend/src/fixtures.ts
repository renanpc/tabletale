// UI proof only. These are never presented as saved database records.
export interface SampleCharacter { id: string; name: string; initials: string; role: string; color: string; profile: string }
export const characters: SampleCharacter[] = [
  {
    id: "gundren", name: "Gundren Rockseeker", initials: "GR", role: "Dwarven prospector", color: "ochre",
    profile: `IDENTITY & PERSONALITY
A warm, ambitious dwarf; excited about a discovery, but guarded about its details. Loyal to his brothers Tharden and Nundro.

HISTORY & KNOWLEDGE
The Rockseeker brothers have rediscovered Wave Echo Cave. Gundren knows Sildar Hallwinter. He does not foresee future ambushes.

CURRENT INTENTIONS
Hire trustworthy adventurers to deliver a wagon of provisions to Barthen's Provisions in Phandalin. Offer 10 gp per adventurer for safe delivery. Gundren and Sildar intend to ride ahead.

GM DIRECTION
Start silently. Let the GM establish the scene. Describe only your own intended actions and let the GM resolve outcomes.`,
  },
  {
    id: "sildar", name: "Sildar Hallwinter", initials: "SH", role: "Warrior & companion", color: "sage",
    profile: `IDENTITY & PERSONALITY
A courteous, disciplined human warrior. Values duty and dependable companions.

HISTORY & KNOWLEDGE
Gundren's travelling companion. Knowledge is limited to what the GM establishes.

CURRENT INTENTIONS
Accompany Gundren to Phandalin and attend to business there.

GM DIRECTION
Start silently. Respond to the GM's scene without controlling anyone else's actions.`,
  },
  {
    id: "innkeeper", name: "The innkeeper", initials: "IN", role: "Blank-slate character", color: "clay",
    profile: `IDENTITY & PERSONALITY
Describe your own NPC here.

HISTORY & KNOWLEDGE
What has this character experienced? What do they know?

CURRENT INTENTIONS
What do they want right now?

GM DIRECTION
Start silently and wait for the GM's scene.`,
  },
];

