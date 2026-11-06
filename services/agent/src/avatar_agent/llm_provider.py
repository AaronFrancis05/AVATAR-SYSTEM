"""The LLM stage behind one interface (NFR-MNT-01).

`LLM_CHAIN` is an ordered, comma-separated list of `provider` or `provider:model`:

    LLM_CHAIN=anthropic
    LLM_CHAIN=gemini,groq:openai/gpt-oss-20b

The first entry answers. Later entries take over if it fails. A persona can pass its own chain.
Every entry needs its key: skipping one silently would send transcripts to a vendor nobody chose
for that conversation (NFR-PRV-03), so a missing key stops the worker at start-up instead.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from google.genai import types as genai_types
from livekit.agents import llm
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN, APIConnectOptions, NotGivenOr
from livekit.agents.utils import is_given
from livekit.plugins import anthropic, google, groq, xai

DEFAULT_CHAIN = "anthropic"
GEMINI_MIN_DEADLINE_S = 10.0


class LLMConfigError(ValueError):
    """The chain names an unknown provider or a provider with no key."""


class _LiveAnthropicLLM(anthropic.LLM):
    """Claude at low effort: the plugin has no setting for it, and thinking delays the first word."""

    def chat(self, *, extra_kwargs: NotGivenOr[dict[str, Any]] = NOT_GIVEN, **kwargs: Any):
        extra = {"output_config": {"effort": "low"}}
        if is_given(extra_kwargs):
            extra.update(extra_kwargs)
        return super().chat(extra_kwargs=extra, **kwargs)


class _LiveGeminiLLM(google.LLM):
    """Gemini answers 400 to a deadline under 10 s, and FallbackAdapter sends 5 s to every LLM."""

    def chat(self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS, **kwargs: Any):
        timeout = max(conn_options.timeout, GEMINI_MIN_DEADLINE_S)
        return super().chat(conn_options=replace(conn_options, timeout=timeout), **kwargs)


def _build_gemini(model: str) -> llm.LLM:
    # "minimal" is checked on 3.5 Flash-Lite only; gemini-3.8-flash answers 400 to it.
    thinking = {"thinking_level": "minimal"} if "3.5-flash-lite" in model else NOT_GIVEN
    return _LiveGeminiLLM(
        model=model,
        api_key=os.environ["GEMINI_API_KEY"],
        thinking_config=thinking,
        # The plugin sends 2.5 models to v1, which answers 400 to any system prompt.
        http_options=genai_types.HttpOptions(api_version="v1beta"),
    )


@dataclass(frozen=True)
class Provider:
    key_env: str
    default_model: str
    build: Callable[[str], llm.LLM]
    model_env: str = ""


PROVIDERS: dict[str, Provider] = {
    "anthropic": Provider(
        "ANTHROPIC_API_KEY",
        "claude-haiku-5-5",
        lambda model: _LiveAnthropicLLM(model=model),
    ),
    "gemini": Provider(
        "GEMINI_API_KEY",
        "gemini-3.5-flash-lite",
        _build_gemini,
        model_env="GEMINI_MODEL",
    ),
    "groq": Provider(
        "GROQ_API_KEY",
        "openai/gpt-oss-120b",
        lambda model: groq.LLM(model=model),
    ),
    "grok": Provider(
        "XAI_API_KEY",
        "grok-4-1-fast-non-reasoning",
        lambda model: xai.responses.LLM(model=model),
    ),
}


def parse_chain(spec: str) -> list[tuple[str, str]]:
    """Turn `gemini,grok:some-model` into `[(provider, model), ...]`."""
    chain = []
    for entry in spec.split(","):
        name, _, model = entry.strip().partition(":")
        if name not in PROVIDERS:
            raise LLMConfigError(f"unknown LLM provider {name!r}; use one of {sorted(PROVIDERS)}")
        provider = PROVIDERS[name]
        chain.append((name, model or os.environ.get(provider.model_env) or provider.default_model))
    return chain


def build_llm(chain: str | None = None) -> llm.LLM:
    """Build the LLM for a persona's chain, else `LLM_CHAIN`, else the default."""
    entries = parse_chain(chain or os.environ.get("LLM_CHAIN") or DEFAULT_CHAIN)

    missing = sorted(
        {
            PROVIDERS[name].key_env
            for name, _ in entries
            if not os.environ.get(PROVIDERS[name].key_env, "").strip()
        }
    )
    if missing:
        raise LLMConfigError(f"LLM chain needs these keys set: {', '.join(missing)}")

    llms = [PROVIDERS[name].build(model) for name, model in entries]
    return llms[0] if len(llms) == 1 else llm.FallbackAdapter(llms)
