# MP-02 execution plan

2026-12-04. Scope: backend configuration, secure credentials, migration and preservation. The compact settings UI remains MP-05; generation adapters remain MP-03/04.

1. Add schema 27: immutable connection revisions, versioned inherited selections and append-only execution/result evidence. Seed LM Studio from existing settings without changing historical snapshots.
2. Implement Windows Credential Manager and environment credentials, with no plaintext fallback. Keep credential routes PC-only and deny/mark all forwarded LAN requests.
3. Implement validated connection/selection APIs, catalogue cache and selected-model readiness. Freeze resolved endpoints/models/options in activations; record attempt results without secrets.
4. Extend scoped export/import, full restore and deletion. Imports receive new disabled connection identities; campaign defaults are materialized so inheritance stays portable.
5. Test migration, inheritance, concurrency, credential isolation, frozen retries, LAN rejection, portability and deletion. Verify the OS backend with a temporary synthetic key, then remove it.
6. Back up, deploy and audit the original library and phone bridge. Record automated results separately from unavailable provider/model checks.
