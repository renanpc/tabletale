# Basalt local text models

Basalt is available in **Settings → AI models → Basalt → Configure**, using the same compact connection form as the other local providers.

1. Keep Basalt running on the same PC. Enter its root **Server address**, normally `http://127.0.0.1:8080`, without `/v1`.
2. **Save connection**, then **Test connection**. This only reads model metadata.
3. Open the campaign's **AI model** configuration, choose **Basalt**, refresh models and select the exact listed model ID. For the server tested here it is `qwen4-35b-a3b`.
4. **Save campaign**. NPCs inherit this model unless they have an explicit AI model override. Pause and apply the new model if a conversation is already active, or start/resume it afterward.

An optional **Test a reply** in the connection form generates one neutral local sample without campaign content. No cloud account or billing acknowledgement is needed. This connection supports loopback HTTP servers without API-key authentication; a key-protected server reports that limitation explicitly.

## Behavior

Discovery uses `/v1/models`, readiness reads `/health`, and replies stream from `/v1/chat/completions`. Basalt's native `enable_thinking: false` and `reasoning_effort: none` request direct dialogue. Internal reasoning deltas are excluded from speech; interrupted, malformed or token-limited streams never count as completed replies. Errors do not fall back to another provider.

Loading models are reported as loading. Unloaded/sleeping catalogue entries stay selectable because Basalt can load or wake them when a generation request arrives; metadata checks never load/wake a model. GPU allocation, context length, model loading and downloads remain Basalt settings. Basalt and llama.cpp commonly use the same default port: use the address of the server you actually started.

Existing campaign choices are preserved when this support is installed. Speech synthesis, transcription and player recognition keep their existing local engines. No database migration or voice re-enrollment is needed.

Official references: [Basalt server](https://github.com/jesdga95/basalt), [sampling and thinking controls](https://github.com/jesdga95/basalt/blob/main/docs/configuration/sampling.md), [HTTP routes](https://github.com/jesdga95/basalt/blob/main/serve/handler.py).

For developer verification, `python -m tools.basalt_live_probe --model qwen4-35b-a3b` reads readiness/catalogue only. Add `--generate` to explicitly request a neutral local sample; it refuses to start while Basalt reports busy. It never writes application model selections or conversation history.
