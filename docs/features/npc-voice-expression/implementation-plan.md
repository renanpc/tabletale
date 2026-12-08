# Implementation steps

Updated 6 December 2026. The user authorized one NPC flag, enabled by default, superseding the earlier three-mode, Off-default proposal.

## VE-00 — Native investigation

Implemented `tools/verify_voice_expression.py`. It uses the same installed GPU model, reference, conditioning, texts and seeds in isolated work directories. Measure generation, first audio, full readiness, VRAM and streaming integrity; exercise cancellation and a following request. Test dialogue/calibration never enters the live campaign.

Completed 56 original samples (8 Off + 48 expression), followed by 24 samples comparing neutral and firmer impatience. Neutral PCM matched previous Off exactly; concatenated streamed audio equalled each full clip. The original impatient cue was too subtle; the firmer direction received affirmative user feedback. Other tones remain experimental and not individually listener-qualified.

## VE-01 — Persistence

Implemented migration 28, NPC boolean defaulting on, independent copy semantics, omitted-field compatibility, optimistic version checks, no-op voice revision handling and package/backup round trips. Activation freezes policy and eligibility; speech snapshots freeze typed resolved delivery. Legacy snapshots omit the new field. Unsupported engines preserve the preference while using normal synthesis.

## VE-02 — Select delivery in the existing model request

Implemented one provider-neutral JSON envelope and bounded incremental decoder. Preserve campaign language, existing privacy/group context, provider completion/usage, clean text deltas, offsets and history. Validate before scheduling speech. Invalid delivery uses neutral; malformed text fails through explicit retry. No second classifier or automatic billable retry.

## VE-03 — Continuous local synthesis

Implemented fixed allowlisted instructions in fast CUDA, composed with the Portuguese question cue. One selected tone per reply, same model/reference, existing cache fallback, codec chunking, final tail and cancellation. Record requested tone, applied-instruction status and template version. Neutral adds no instruction. Artificial speed/pitch/volume changes do not substitute for expression.

## VE-04 — One checkbox

Implemented **Automatic voice expression** in the existing compact voice editor. Default on. Save/Cancel and unsaved Preview retain existing semantics. No chat controls, fixed-tone selector, strength slider, second language selector or shared-preset policy. Caption marks Qwen control experimental and explains normal delivery for unsupported engines. Desktop and 390px mobile widths verified.

## VE-05 — Regression and release

Validate parser boundaries/Unicode, provider terminal failures, NPC isolation, previews without save, revisions, copying, package import, migration and restoration. Run backend/frontend suites and an isolated browser conversation with actual PCM capture, continuous playback, pause/resume and NPC switching.

Deployment requires a verified biometric-inclusive recovery backup, owned-platform-only restart, schema migration, existing speaker/Qwen worker warm-up, persistent-data/settings comparison, authenticated LAN HTTPS and a checked source/frontend release. Never reset player voices or change provider/model selection. See the report (private local verification) for final evidence/status.

A schema-27 binary is not a direct rollback for a migrated schema-28 library. Disable the checkbox for a behavior rollback; database rollback requires the verified compatible predeployment backup and matching binary with the owned app stopped. Preserve subsequent conversations before restoring.

Listening qualification beyond the approved impatient comparison remains separate from software completion.
