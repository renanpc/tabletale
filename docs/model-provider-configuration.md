# Model configuration backend (MP-02–05)

MP-02 adds configuration and credential APIs. MP-03 adds [Ollama local generation](ollama-local.md), MP-04 adds [OpenAI, Claude and Ollama Cloud](cloud-models.md), and MP-05 implements the [approved compact settings interface](model-configuration-ui.md). The matching UI/backend are deployed; see MP-06 verification (private local verification). Configuring a provider does not start its server or download a model. `adapter_modes` reports implemented modes: LM Studio local, llama.cpp local, Basalt local, Ollama local/cloud, OpenAI cloud and Anthropic cloud. See [Basalt setup](basalt.md).

## Inheritance and saved replies

The effective model is **NPC override → campaign default → application default**. The first schema-27 startup seeds the application's current LM Studio URL/model. Empty campaign/NPC selections inherit. A selection has its own version; saves require that version, with zero used for a selection that does not exist yet.

At activation, the backend freezes the resolved connection revision, endpoint, model and generation options. Resume/reapply to use a changed default. Queued and retried replies retain their original selection; changing a model does not rewrite a profile, voice, old reply or accepted speaker input. Disabling a connection or removing its key can prevent a saved attempt from running, but never redirects it to another provider.

The seeded LM Studio connection/default continues following the existing runtime-settings restart workflow until explicitly customized through the model APIs. Other model configuration changes need only a new activation, not a process restart.

## APIs

| Endpoint | Purpose |
|---|---|
| `GET /api/model-connections` | Sanitized connections, credential-presence status and implemented adapter names |
| `GET /api/model-connections/{id}/capabilities?model=...` | Non-generating adapter policy for supported advanced controls |
| `POST /api/model-connections` | Create a connection: provider, mode, name, optional endpoint and enabled flag |
| `PUT /api/model-connections/{id}` | Save name, endpoint and enabled flag with `expected_version`; provider/mode stay fixed |
| `GET /api/model-connections/{id}/catalogue` | Cached metadata-only model discovery; `?refresh=true` requests a new check |
| `POST /api/model-connections/{id}/check` | Metadata-only check, with `expected_version` and optional exact `model`; never verifies generation by submitting content |
| `POST /api/model-connections/{id}/test-reply` | Explicit neutral generation test: version, exact model, `allow_billable:true`, optional `language` and neutral `sample` (`connection` or `roleplay`); no campaign content |
| `GET /api/model-connections/{id}/availability?model=...&expected_version=...` | Non-generating remaining-balance/access status; unverified/exhausted cloud choices cannot be saved |
| `PUT /api/model-credentials/{id}` | PC-only key replacement with `expected_version` and `key` |
| `DELETE /api/model-credentials/{id}` | PC-only removal of the Windows key with `expected_version` |
| `GET/PUT /api/model-selections/application` | Application default |
| `GET/PUT /api/campaigns/{id}/model-selection` | Campaign default or inheritance |
| `GET/PUT /api/characters/{id}/model-selection` | NPC override or inheritance |
| `GET /api/turns/{id}/model-executions` | Frozen attempt selections, terminal outcomes and available usage/timing evidence |
| `POST /api/activations/{id}/apply-model` | Version-checked model-only acknowledged activation; same conversation and frozen profile/voice |
| `POST /api/activations/{id}/turns/{turn}/retry-current-model` | Explicit current-choice retry with immutable intent evidence; ordinary Retry remains frozen |

Example selection body, using an actual connection ID returned by the API:

```json
{
  "expected_version": 0,
  "connection_id": "<connection UUID>",
  "model": "<exact model identifier>",
  "options": {"temperature": 0.65, "max_output_tokens": 512}
}
```

For inheritance, send `connection_id:null`, `model:null` and empty `options`. The application default cannot inherit. Options are optional; omitted values preserve existing NPC reply-length behavior. Unsupported or unavailable adapters return an actionable unavailable state; discovery never loads/downloads a model or submits campaign content. Cache entries are isolated by connection/version and never substituted for another provider.

Cloud saves, including inherited cloud defaults, require fresh backend [usage/access evidence](cloud-usage-availability.md); otherwise they return 409 without changing the saved selection. Catalogue/metadata checks alone do not satisfy this guard.

Local addresses are loopback HTTP. Cloud addresses are fixed official HTTPS origins. Arbitrary gateways, embedded URL credentials and query parameters are rejected. Shared connections are disabled rather than permanently deleted, preserving historical revision evidence. Deleting a campaign removes its selections and execution records while retaining shared machine connections.

## Credentials

Keys are saved in Windows Credential Manager under an application/data-directory namespace. No key value or reusable credential binding is stored in SQLite, settings, browser storage, logs or exported packages. API responses contain only presence/source/storage-availability status. There is no key-retrieval endpoint and no plaintext fallback.

Server environment overrides are supported:

- `RPG_OPENAI_API_KEY`
- `RPG_ANTHROPIC_API_KEY`
- `RPG_OLLAMA_API_KEY` (hosted Ollama only)

An environment override takes precedence over a Windows key. Removing the saved Windows key does not remove a server environment variable; status continues to show `source: environment`. Local providers do not accept API keys. Keys must be printable ASCII without internal whitespace/control characters; surrounding pasted whitespace is trimmed.

Key mutation is permitted only from the PC's loopback app address with an appropriate same-origin request. The phone bridge rejects secret routes and marks every forwarded request, and the backend independently rejects marked/nonlocal/cross-origin key changes. Phones can inspect status and select models without receiving keys. Use the actual PC app address, not the Vite development origin, for key mutation.

The connection listing includes `can_manage_credentials`, derived from the same request authorization. Capabilities are policy metadata and make no provider request. Model apply takes `client_id`, `command_id`, `selection_sequence` and an exact `expected_selection` from the saved effective choice. Current-model retry takes client/command IDs, `expected_attempt` and `expected_selection`. Choice/version/controller conflicts fail before changing an attempt or invalidating an activation. Duplicate acknowledged commands are idempotent. Current retry records intent in the immutable previous-attempt snapshot; only the new attempt's model fields change.

## Portability and recovery

Campaign/character exports include only relevant nonsecret connections/revisions and scoped choices. An inherited application default is materialized into the exported campaign. Import assigns new identities and disables every imported connection, so another machine/account is never contacted implicitly. Reconfigure/enable the imported connection explicitly or choose an existing machine connection for future conversations.

Full backups include provider configuration and execution evidence, but not Windows/environment keys. Restoring to another directory or Windows account does not restore key bindings. Missing keys show **Connect provider**. Restored defaults are preserved rather than overwritten by the receiving machine's legacy LM Studio settings.

Each attempted generation records an immutable start snapshot and one terminal result. Missing usage is unknown, not zero. Interrupted/process-stopped operations are recovered with a failure/cancellation outcome. Keys and raw transport errors are excluded from this evidence. Existing legacy model-only snapshots retain their local behavior.
