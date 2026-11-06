# Agent worker

Live conversation worker: LiveKit, speech recognition, LLM, speech, visemes. Python 3.12 with `uv`.
So far only the LLM stage exists.

```
uv sync
uv run pytest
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
