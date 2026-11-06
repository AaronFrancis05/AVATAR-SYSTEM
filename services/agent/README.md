# Agent worker

Live conversation worker: LiveKit, speech recognition, LLM, speech, visemes. Python 3.12 with `uv`.
Speech runs on LiveKit Inference until the GPU is available, using the LiveKit keys.

```
uv sync
uv run pytest
uv run python -m avatar_agent.worker start
```

To test it, leave the worker running and play speech at it. Run `make_audio.ps1` once first.

```
powershell -File ../../tools/gatebot/make_audio.ps1
uv run python -u ../../tools/gatebot/run.py --audio ../../tools/gatebot/audio
```

## LLM stage

Pick providers with `LLM_CHAIN` in `.env.local`. The first entry answers and later entries take over if it fails. A persona can pass its own chain to `build_llm()`.

```
LLM_CHAIN=groq,gemini
LLM_CHAIN=gemini,groq:openai/gpt-oss-20b
```

| Provider | Key | Default model | Thinking |
|---|---|---|---|
| `anthropic` (default) | `ANTHROPIC_API_KEY` | `claude-haiku-5-5` | Low effort |
| `gemini` | `GEMINI_API_KEY` | `GEMINI_MODEL`, else `gemini-3.5-flash-lite` | Minimal on 3.5 Flash-Lite, model default otherwise |
| `groq` (Groq, hosts open models) | `GROQ_API_KEY` | `openai/gpt-oss-120b` | Low |
| `grok` (xAI, a different company) | `XAI_API_KEY` | `grok-4-1-fast-non-reasoning` | None |

Every provider in the chain needs its key, or the worker stops at start-up. It never skips to another vendor on its own, because each vendor in the chain receives transcripts (NFR-PRV-03).

`anthropic` and `grok` have not been called live yet. `gemini-3.8-flash` works but took 16.7 s to its first word, so it is not for live use.

To add a provider, add one entry to `PROVIDERS` in `src/avatar_agent/llm_provider.py`.
