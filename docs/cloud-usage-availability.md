# Cloud usage before saving a model

Cloud model choices now require fresh access evidence before they can be saved as an application default, campaign default or NPC override. Returning an NPC to an inherited cloud campaign model has the same guard. The UI shows **Checking cloud usage**, **Usage available**, **No usage available** or **Usage not verified** above Save. A missing key, failed check, unknown status or exhausted account cannot enable Save. Saving credentials remains possible so the account can be checked.

## Provider checks

- **Ollama Cloud:** automatically reads the authenticated, non-generating [`GET /api/balance`](https://docs.ollama.com/api/balance). Modern included/purchased credits and legacy session/weekly remaining percentages are supported. Usage history and public model discovery are not treated as remaining credits. A malformed, inaccessible or unsupported balance response stays unverified and blocks saving. No scraping or browser billing cookies are used.
- **OpenAI and Claude:** a normal model key's model catalogue or usage history does not prove remaining credit. The screen requires an explicitly acknowledged **Check access**, which makes one small neutral generation request and may incur charges. A valid complete response verifies present access for that exact model; it does not invent a remaining dollar amount. The existing Connections → Test a reply can provide the same evidence. The application does not request organization-admin keys. See [OpenAI usage/cost reporting](https://developers.openai.com/cookbook/examples/completions_usage_api) and [Claude usage/cost reporting](https://platform.claude.com/docs/en/manage-claude/usage-cost-api).

There are no automatic paid checks, automatic generation retries or campaign/profile/audio submissions for an access test. Only deliberate clicks after acknowledging charges make the neutral request. A quota/billing failure revokes previous evidence. Billing exhaustion is distinguished from temporary request rate limiting, including [OpenAI credit and spend-limit codes](https://developers.openai.com/api/docs/guides/spend-limits) and Claude's low-credit error.

## Freshness and limits

Ollama balance evidence is cached for up to **60 seconds**, with concurrent checks shared across models/tabs. The [balance API recommends polling once per minute](https://docs.ollama.com/api/balance). **Check usage** uses this bounded cache; newly added credits may take a minute to appear. A successful explicit generation check is valid for **five minutes** for its exact model. Failed account-access evidence lasts up to one minute, but an explicitly requested new access test can verify restored service sooner.

Evidence is backend-only and tied to connection revision, credential fingerprint and, for generation checks, exact model. Key replacement, connection changes, another model, expiry or application restart requires a new check. The UI disables Save immediately when a different model is selected. The backend independently refuses an unverified cloud save with HTTP 409, including inheritance; editing a request cannot bypass the UI.

No check reserves credit or guarantees a later reply: other requests/team members can consume it after verification, and account/model limits still apply. Existing saved choices and frozen attempts are preserved; the feature guards new saves rather than silently changing models or rewriting history. Local LM Studio and Ollama selections require no cloud check. Language, voice, transcription, speaker recognition and campaign data are unchanged.

## Verification

Automated checks use isolated libraries, native protocol fixtures and synthetic keys. Coverage includes modern/legacy balances, zero credit, malformed/nonnumeric balances, missing proof, exact-model/key binding, expired proof, inherited cloud choices, explicit paid-test acknowledgement and quota-error invalidation. The Chrome scenario verifies disabled Save, zero implicit generation, explicit access confirmation, rejection of a direct API bypass, and recovery after an account is restored. Runtime evidence is retained locally under `work/cloud-availability-*`; it contains no provider key values.

No real OpenAI/Claude generation is run for implementation verification. A saved Ollama connection can be checked with the non-generating balance endpoint after deployment; the actual result is reported separately from fixture results.

## Deployed result — 2026-12-04

The full backend suite passed **682 tests**; the frontend suite passed **134 tests**. TypeScript/production build and the Chrome configuration/usage/recovery scenario passed. No database migration or dependency was added (schema 27).

The matching backend/UI were deployed after a verified full backup. Settings, connections/credentials and the campaign’s LM Studio `qwen/qwen3.5-9b` selection were preserved. The real saved Ollama account’s non-generating balance check returned **exhausted**. Attempting to save that cloud choice through the API returned **409**, and the existing campaign selection/version remained identical. No real paid generation test was made. Private deployment/backup details are identified by `work/cloud-availability-deployment-current.txt`; the sanitized result is in `work/cloud-availability-live.json`.
