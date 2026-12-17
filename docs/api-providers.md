# AI model providers

IMOS separates model profiles from agent tools. Multiple model connections can be configured and switched without changing the agent runtime.

## Native adapters

- OpenAI
- Anthropic
- Groq

These adapters use their provider-specific request formats.

## OpenAI-compatible presets

- OpenRouter
- DeepSeek
- Mistral
- Together AI
- Fireworks AI
- Gemini's OpenAI-compatible endpoint
- Ollama
- LM Studio
- vLLM
- Custom OpenAI-compatible servers

A compatible endpoint must implement the OpenAI chat-completions/tool-calling protocol used by IMOS. A provider having an HTTP API does not automatically make it compatible.

## Configure

```text
imos model add primary --provider openai --model gpt-4o --default
imos model add local-qwen --provider ollama --model qwen2.5 --base-url http://localhost:11434/v1
imos model add my-server --provider custom --model my-model --base-url http://localhost:8000/v1
imos model list
imos model test primary
imos model use local-qwen
imos model remove local-qwen
```

For headless use, pass an environment-variable name with `--api-key-env`. Do not pass secret values as command-line arguments. The interactive prompt hides typed credentials.

## Agentic compatibility

The dynamic tool loop requires tool calling. The currently supported paths are native OpenAI, Anthropic and Groq, plus the shared OpenAI-compatible adapter. A text-only model may answer questions but cannot be assumed to support tool execution.
