# Character library — milestone 01

## Start

Run `setup.ps1` after updating dependencies, then `run.ps1`. Open http://127.0.0.1:3002.

1. Create a campaign.
2. Choose New character and either Blank character or Gundren Rockseeker.
3. Edit the name, description, tags, favorite flag, profile, and response preferences.
4. Use Save draft for a working copy or Publish revision for a new profile version.
5. Select another character or reopen the app later to continue editing.

The real library starts empty; sample records are not inserted automatically. Creating or selecting a character never loads an extra AI engine or generates speech. Character voices and conversation activation remain milestones 02–04.

## Drafts and revisions

Draft saving is explicit. Unsaved edits display a warning and navigation requires confirmation before discarding them. Browser reload/close also warns while profile edits are unsaved.

Save draft persists the profile and metadata to SQLite but does not replace its published profile. Empty drafts are allowed; a published profile cannot be empty.

Publish revision atomically saves the editor and creates a new immutable revision when profile text changed. Publishing metadata-only changes does not create a duplicate profile revision.

Profile history lets you preview any saved revision. Restore as new revision publishes a copy of the selected historical profile and replaces the working draft; existing revisions remain unchanged. Save other edits before restoring. Loading a starter template changes only the working editor until you save/publish it.

Every write includes expected_version. A stale write returns HTTP 409 and does not alter stored data. The editor retains a copyable version of your unsaved profile; reload the latest character before merging and retrying. Conflicts also protect campaign records, global defaults, archive operations, portraits, and duplication.

## Metadata and roster

- Search matches names, descriptions, and tags.
- Tags are trimmed, deduplicated, and case-normalized.
- Favorites sort first; the remaining roster is alphabetical.
- Filter by tag, favorites, and active/archived/all state.
- Duplicate copies the published profile, saved working draft, description, tags, response overrides, portrait, and template provenance into independent records. The copy starts active with fresh IDs and its own initial revision.
- Archive hides a character from the active roster without deleting it. Use the archived filter and Restore character to bring it back.
- Campaign archive retains all characters and makes them read-only until the campaign is restored.

## Portraits

Upload a still PNG, JPEG, or WebP up to 2 MiB and 16 megapixels. The server verifies and decodes it, applies orientation, scales to at most 512 pixels per side, and saves a normalized PNG.

Small normalized portraits are immutable SQLite blobs, so portrait data and record updates commit together. Duplicates may refer to the same immutable portrait; replacing/removing one character's portrait does not change the other. Removal clears an assignment and does not permanently delete a shared image.

Larger/audio assets remain file-based future work. Portrait uploads are local and no remote image URL is fetched.

## Templates and canon

Bundled templates are read-only and versioned. Characters store their template ID/version and their own copied profile. Updating a bundled template never reseeds an existing character.

Gundren's opening template separates roleplaying interpretation from campaign facts: cargo delivery to Barthen's Provisions in Phandalin, 10 gp per adventurer, and advance travel with Sildar. It limits knowledge to the pre-journey setup and waits for GM direction. Source notes appear in the editor. A model's eventual roleplaying behavior is not yet evaluated by this milestone, because conversation inference is not connected.

## Response preferences

Global defaults are maximum words, maximum sentences, and temperature. Each character can override any subset; an empty override inherits the current global value. Saved effective values are shown in the editor.

Changing global defaults updates inheriting characters without rewriting their profile text or revisions. These are stored settings for later inference integration; they do not start a model request now.

## Storage and migration

Migration 3 adds campaigns, characters, portraits, profile revisions, indexes, deferred ownership foreign keys, and immutable-revision triggers. Migrations 1 and 2 are unchanged.

All mutations run under BEGIN IMMEDIATE and check the record version. Profile insertion plus active-profile assignment is atomic. Profile revisions cannot be updated or deleted directly through normal database writes.

Before the deployed schema upgrade, a SQLite backup was saved under data/backups/before-milestone-01-20261130T144613.sqlite3. It is a database snapshot; complete campaign export and backup management remain milestone 06.

## API

| Operation | Endpoint |
|---|---|
| List/create campaigns | GET / POST /api/campaigns |
| Update/soft-archive campaign | PUT /api/campaigns/{campaign_id} |
| List/filter/create characters | GET / POST /api/campaigns/{campaign_id}/characters |
| Read/save character draft | GET / PUT /api/characters/{character_id} |
| Publish profile revision | POST /api/characters/{character_id}/publish |
| Duplicate character | POST /api/characters/{character_id}/duplicate |
| Archive/restore character | PUT /api/characters/{character_id}/archive |
| List full profile history | GET /api/characters/{character_id}/revisions |
| Restore historical profile | POST /api/characters/{character_id}/revisions/{revision_id}/restore |
| Set/remove portrait assignment | PUT / DELETE /api/characters/{character_id}/portrait |
| Read normalized portrait | GET /api/portraits/{portrait_id} |
| List bundled templates | GET /api/templates |
| Read/update response defaults | GET / PUT /api/settings/response-defaults |

Write endpoints use validated JSON. All mutations of existing records require expected_version. Errors: 404 unknown record; 409 stale version or archived parent; 422 invalid input; 503 unavailable database. See /openapi.json for full request schemas.

Character draft/publish payloads include name, description, tags, favorite, draft_profile, response_overrides, and expected_version. Portrait payloads include expected_version and data_base64.

