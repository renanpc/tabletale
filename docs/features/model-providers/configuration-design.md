# Approved model configuration design

Approved configuration layout, 4 December 2026. Interactive review artifacts remain local.

Implemented in MP-05 and deployed in MP-06. [Screen usage](../../model-configuration-ui.md), release verification (private local verification).

## Settings → AI models

Four compact provider rows: LM Studio, Ollama, OpenAI and Claude. Each shows local/cloud mode, connection status and Configure. Expand one form at a time. Local forms contain the server address; cloud forms contain the PC-only masked key field. Ollama alone has a local/cloud choice. Save connection and metadata-only Test connection are the main actions. Keep an explicit neutral Test reply separate, explaining possible API charges. Do not mix it into connection testing or run it automatically.

Phones can view status/select models; key editing explains “Manage API keys on your PC.” Real keys are write-only. Saved keys offer Replace/Remove within the expanded form. No secret is restored into the browser.

## Campaign → Conversation model

Provider and Model, one Save campaign action. The model list comes from live discovery; example names in the mockup are not a production shortlist. A missing connection offers Connect provider and a route back. Collapsed advanced controls and exact model entry remain secondary. Preserve unavailable saved IDs. Explain the outbound NPC text for cloud models and that transcription, player recognition and voices remain local. Changes apply on next acknowledged start/resume.

## NPC editor → Model

Use campaign model is checked by default. Show the effective provider/model in a compact summary. Unchecking reveals the same provider/model fields; Save NPC changes only that NPC. Keep profile and voice configuration separate. Language is inherited from the campaign, with no second selector.

## Conversation

Keep Start/Pause, GM/player shortcuts and recognition controls unchanged. Place effective model/status quietly in options. Recovery/application controls appear only when relevant, rather than adding configuration forms to the talking screen.

## Implementation acceptance

Match the warm parchment/gold application theme in light/dark mode. Support 320px and phone layouts, visible labels, keyboard focus and clear save/status feedback. Implement these approved screens in MP-05 after MP-04 supplies the cloud adapters; no further design checkpoint is required unless scope materially changes.
