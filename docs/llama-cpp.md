# llama.cpp local text models

llama.cpp is a separate local text provider in **Settings → AI models**. The LM Studio provider uses `/api/v1/models`, which llama-server does not implement; pointing that connection at llama-server will fail model discovery/readiness. The new provider uses llama.cpp's `/health`, `/v1/models` and streaming `/v1/chat/completions` endpoints.

## Configure

1. Start a current llama.cpp `llama-server` with a chat-capable GGUF model on the same PC. For example, replace the example model path with your actual file:

   ```powershell
   llama-server.exe -m "D:\Models\your-model.gguf" --host 127.0.0.1 --port 8080 --alias npc
   ```

2. Open **Settings → AI models → llama.cpp → Configure**.
3. Use **Server address** `http://127.0.0.1:8080`, or your chosen local port. Enter the root address without `/v1`, credentials or query parameters. Save and Test connection.
4. Open your campaign's AI model configuration, choose **llama.cpp**, refresh models, select the listed model ID (`npc` with the example alias), and save. NPCs inherit it unless they have an explicit override.
5. To test generation without campaign content, expand **Test a reply**, refresh models and select/enter its exact ID. This is a local request and needs no cloud billing acknowledgement.

## Behavior

The provider shares the existing completed-stream validation and NPC context pipeline. Private player labels remain outside NPC-visible context; thinking-only deltas are not spoken. llama.cpp's `reasoning_effort: none` and `chat_template_kwargs.enable_thinking: false` request non-thinking replies. The model and server chat template must support chat correctly. Generation controls, GPU offload and context allocation remain llama-server settings.

Model discovery is read-only. Missing models, model loading, unusable non-text models, malformed responses, HTTP errors and cut-off streams are surfaced without falling back to LM Studio or cloud providers. Connection/model selections, inherited settings and execution provenance are versioned using the existing schema.

This connection supports loopback HTTP servers without API-key authentication. It does not launch/stop llama-server, load/download model weights, edit LM Studio configuration or move an existing campaign to another provider. Existing voice synthesis, transcription and player recognition remain local and independent of the text provider.

Official API reference: [llama.cpp server documentation](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md).
