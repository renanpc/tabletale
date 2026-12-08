# Milestone 05 implementation plan

Status: complete. Preserve original conversation evidence and keep every knowledge change under GM control.

1. Add checksummed schema 7: campaign scene cursor, knowledge identities and immutable revisions with approval, visibility, recipients, provenance and fact/intent/outcome classification.
2. Implement campaign notes/timeline, explicit NPC assignment, suggested-memory review, corrections and revision history. Conversation suggestions are opt-in extracts, never auto-approved.
3. Snapshot only approved, currently revealed, permitted entries at turn acceptance. Include exact revision IDs and bounded text in the saved turn configuration; respect corrections over earlier speculation without rewriting originals.
4. Build the GM knowledge editor, timeline controls, character context preview and turn-evidence suggestion workflow. Keep GM-only content out of NPC model requests.
5. Verify privacy across Gundren/Sildar, future events, suggestions, corrections, immutable provenance and real local model behavior. Audit the Gundren pre-journey template with source/access limitations recorded.

Acceptance evidence will be recorded in `docs/reports/milestone-05-verification.md` before completion.

Completed evidence: milestone verification (private local verification).
