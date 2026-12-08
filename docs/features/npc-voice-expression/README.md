# NPC voice expression

Implemented, updated 6 December 2026. See [implementation steps](implementation-plan.md), [validation](validation.md), and report (private local verification).

The approved scope is one **Automatic voice expression** checkbox on each NPC's compact voice screen, **on by default** for existing and new NPCs. This replaces the earlier Off/Automatic/Fixed and strength-control proposal. The preference belongs to the NPC independently of any shared voice preset. Language remains configured per campaign.

```text
Gundren's voice
Voice model       [ Qwen3-TTS 0.6B Base       v ]
Voice sample      [ Existing recording          ]

[x] Automatic voice expression
    Adapt the tone to the conversation. Experimental.

[ Preview voice ]                   [ Save voice ]
```

The existing reply model selects neutral, warm, curious, impatient, worried or whispered delivery in the same request that writes the reply. The app extracts clean spoken text and translates the selected tone into a fixed synthesis instruction. A complete reply has one tone throughout its continuous audio stream. No extra classifier request or sentence-by-sentence emotion synthesis is added.

Preview respects unsaved settings and uses warm delivery, or curious delivery for a question. It neither saves the checkbox nor starts a conversation. A toggle-only save changes the NPC version without creating a voice revision. Older clients omitting the field preserve its saved value. Copying, export/import and backup/restore preserve it.

## Runtime support

| Runtime | Behavior |
| --- | --- |
| Installed faster-qwen3-tts, CUDA, Qwen3-TTS 0.6B Base | Experimental instructions, retaining the same weights and cloned reference. |
| Upstream Qwen / CPU | Normal speech; preference retained for switching back. |
| Kokoro / Chatterbox | Normal speech; caption explains that the current engine uses its normal delivery. |

Qwen Base is a cloning model, not an officially guaranteed general emotion-control model. Accepted instructions do not establish perceptually reliable emotion. The first impatient sample was too subtle according to the user. A stronger, bounded impatient direction was tested with the same voice, and the user confirmed **“Yes, this is clearer.”** This supports that English comparison, not every tone/language/voice.

No alternate model is downloaded or silently selected. Volume, playback rate, speaker identity, pronunciation rules and the Portuguese question cue retain their existing roles.

## Internal contract

```json
{"delivery":{"tone":"impatient"},"text":"Ten gold each, payable on delivery. Are you interested?"}
```

`npc-expression-v1` versions the bounded envelope/snapshot contract. `npc-expression-clear-v2` versions current instruction templates. The LLM supplies an allowlisted tone, never arbitrary TTS instruction text. Selection uses only context already permitted for the NPC; it does not infer a player's real emotions or disclose private identities.

The bounded decoder streams only decoded text, validates complete output, rejects malformed/duplicate envelopes, and retains provider termination checks. Valid text with invalid delivery falls back to neutral. Plain text falls back without another model call. Unrecoverable output uses existing failed-turn/retry behavior. Off, unavailable speech, and unsupported runtimes keep plain-text generation.

Migration 28 adds `characters.automatic_expression`, default 1. Activation freezes eligibility and preference. Old activations without the field retain previous behavior until resumed/reapplied. Individual speech snapshots freeze resolved delivery, and attempt context records fallback reasons. Optional snapshot metadata is omitted when absent, preserving old serialization.

## References

- [Official Qwen3-TTS project](https://github.com/QwenLM/Qwen3-TTS)
- [Qwen3-TTS 0.6B Base model card](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base)
- [Official inference implementation](https://github.com/QwenLM/Qwen3-TTS/blob/main/qwen_tts/inference/qwen3_tts_model.py)
