"""No test here reaches a real provider: keys are fake and the wire test uses a localhost stub."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from livekit.agents import APIConnectOptions, llm
from livekit.agents.utils import is_given
from livekit.plugins import google, groq, xai

from avatar_agent.llm_provider import PROVIDERS, LLMConfigError, build_llm, parse_chain


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("LLM_CHAIN", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    for provider in PROVIDERS.values():
        monkeypatch.delenv(provider.key_env, raising=False)


@pytest.fixture
def all_keys(monkeypatch):
    for provider in PROVIDERS.values():
        monkeypatch.setenv(provider.key_env, "test-key")


def test_parse_uses_default_model_unless_named():
    assert parse_chain("gemini, grok:my-model") == [
        ("gemini", PROVIDERS["gemini"].default_model),
        ("grok", "my-model"),
    ]


def test_unknown_provider_is_rejected():
    with pytest.raises(LLMConfigError, match="unknown LLM provider 'openai'"):
        parse_chain("openai")


@pytest.mark.parametrize("name", sorted(PROVIDERS))
def test_each_provider_builds_with_its_default_model(all_keys, name):
    built = build_llm(name)
    assert built.model == PROVIDERS[name].default_model


def test_each_provider_uses_its_plugin(all_keys):
    assert isinstance(build_llm("gemini"), google.LLM)
    assert isinstance(build_llm("grok"), xai.responses.LLM)
    assert isinstance(build_llm("groq"), groq.LLM)


def test_groq_model_name_keeps_its_slash(all_keys):
    assert parse_chain("groq:openai/gpt-oss-20b") == [("groq", "openai/gpt-oss-20b")]


def test_env_chain_is_used_and_argument_overrides_it(all_keys, monkeypatch):
    monkeypatch.setenv("LLM_CHAIN", "grok")
    assert isinstance(build_llm(), xai.responses.LLM)
    assert isinstance(build_llm("gemini"), google.LLM)


def test_chain_keeps_order_in_fallback_adapter(all_keys):
    built = build_llm("gemini,grok,anthropic")
    assert isinstance(built, llm.FallbackAdapter)
    assert [i.model for i in built._llm_instances] == [
        PROVIDERS[n].default_model for n in ("gemini", "grok", "anthropic")
    ]


def test_missing_key_stops_start_up_and_names_every_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("XAI_API_KEY", "   ")
    with pytest.raises(LLMConfigError) as err:
        build_llm("gemini,grok,anthropic")
    assert "ANTHROPIC_API_KEY, XAI_API_KEY" in str(err.value)
    assert "GEMINI_API_KEY" not in str(err.value)


def test_gemini_deadline_is_raised_only_when_too_short(all_keys, monkeypatch):
    """Gemini answers 400 to deadlines under 10 s, and FallbackAdapter sends 5 s."""
    seen = []
    monkeypatch.setattr(google.LLM, "chat", lambda self, **kw: seen.append(kw["conn_options"].timeout))
    gemini = build_llm("gemini")
    gemini.chat(chat_ctx=llm.ChatContext(), conn_options=APIConnectOptions(timeout=5.0))
    gemini.chat(chat_ctx=llm.ChatContext(), conn_options=APIConnectOptions(timeout=20.0))
    assert seen == [10.0, 20.0]


def test_minimal_thinking_is_only_sent_to_3_5_flash_lite(all_keys):
    assert build_llm("gemini")._opts.thinking_config == {"thinking_level": "minimal"}
    assert not is_given(build_llm("gemini:gemini-3.8-flash")._opts.thinking_config)
    assert not is_given(build_llm("gemini:gemini-2.5-flash-lite")._opts.thinking_config)


def test_gemini_uses_v1beta_because_v1_rejects_system_prompts(all_keys):
    assert build_llm("gemini:gemini-2.5-flash-lite")._opts.http_options.api_version == "v1beta"


def test_gemini_model_env_is_used_unless_the_chain_names_one(all_keys, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash-lite")
    assert build_llm("gemini").model == "gemini-2.5-flash-lite"
    assert build_llm("gemini:gemini-3.5-flash-lite").model == "gemini-3.5-flash-lite"


def test_claude_request_asks_for_low_effort_and_streams(monkeypatch):
    """Read the JSON the Anthropic client really sends, using a stub that then refuses it."""
    seen = {}

    class Stub(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(400)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")

    async def call():
        ctx = llm.ChatContext()
        ctx.add_message(role="user", content="hello")
        with pytest.raises(Exception):
            async with build_llm("anthropic").chat(chat_ctx=ctx) as stream:
                async for _ in stream:
                    pass

    try:
        asyncio.run(call())
    finally:
        server.shutdown()

    assert seen["path"].endswith("/v1/messages")
    assert seen["body"]["model"] == "claude-haiku-5-5"
    assert seen["body"]["output_config"] == {"effort": "low"}
    assert seen["body"]["stream"] is True
    assert "temperature" not in seen["body"]
