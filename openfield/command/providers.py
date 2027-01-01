"""Which language model service the officers use, and how each one differs.

API keys come from .env.local (git-ignored) or an environment variable, which
wins if both are set. Never from a command-line argument: those are visible to
other programs and saved in shell history.
"""

from __future__ import annotations

import argparse
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openfield.command.backends import Backend, ChatBackend, KeywordBackend

KEY_FILE = Path(__file__).resolve().parents[2] / ".env.local"


@dataclass(frozen=True)
class Provider:
    url: str
    model: str
    key_variable: str
    keys_page: str
    key_check: str  # a cheap GET, relative to url, that fails without a valid key
    extra: Callable[[str], dict[str, Any]]  # model name -> service-specific settings
    # Stand-ins while the default model is over its limit. Only useful where
    # limits are per model, and only models that enforce the answer format.
    fallbacks: tuple[str, ...] = ()
    # For the few questions worth reasoning about: a cohort commander's.
    thinking: dict[str, Any] = field(default_factory=dict)


def _groq_extra(model: str) -> dict[str, Any]:
    # gpt-oss can't stop reasoning, only do less of it; Qwen can.
    return {"reasoning_effort": "none" if model.startswith("qwen/") else "low"}


def _cerebras_extra(model: str) -> dict[str, Any]:
    return {"reasoning_effort": "none" if model.startswith("qwen") else "low"}


def _openrouter_extra(model: str) -> dict[str, Any]:
    del model
    return {
        "reasoning": {"effort": "low"},
        # Only use hosts that enforce the answer format.
        "provider": {"require_parameters": True},
    }


HOSTED = {
    "groq": Provider(
        url="https://api.groq.com/openai/v1",
        model="openai/gpt-oss-120b",
        key_variable="GROQ_API_KEY",
        keys_page="https://console.groq.com/keys",
        key_check="/models",
        extra=_groq_extra,
        fallbacks=("openai/gpt-oss-20b", "qwen/qwen3.8-27b"),
    ),
    "cerebras": Provider(
        url="https://api.cerebras.ai/v1",
        model="qwen-3.8-27b",
        key_variable="CEREBRAS_API_KEY",
        keys_page="https://cloud.cerebras.ai",
        key_check="/models",
        extra=_cerebras_extra,
        thinking={"reasoning_effort": "low", "max_tokens": 5000},
    ),
    "openrouter": Provider(
        url="https://openrouter.ai/api/v1",
        model="z-ai/glm-5.3:free",
        key_variable="OPENROUTER_API_KEY",
        keys_page="https://openrouter.ai/settings/keys",
        key_check="/key",
        extra=_openrouter_extra,
    ),
}
PROVIDER_NAMES = ("local", *HOSTED, "keyword")


class SetupError(Exception):
    """Something the player has to fix before officers can answer."""


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--provider",
        choices=PROVIDER_NAMES,
        default="local",
        help="who answers for the officers (default: a model server on this machine)",
    )
    parser.add_argument("--model", help="a model name, instead of the provider's default")
    parser.add_argument(
        "--url", default="http://127.0.0.1:8080/v1", help="server address, for --provider local"
    )


def connect(provider: str, model: str | None = None, url: str = "", **settings: Any) -> Backend:
    """A backend that has been checked to be reachable. `settings` go to
    ChatBackend. Naming a `model` means that one only, with no stand-ins.
    Raises SetupError with instructions if the service can't be used."""
    if provider == "keyword":
        return KeywordBackend()
    if provider == "local":
        _check(
            f"{url.rstrip('/')}/models",
            "",
            f"No officer model at {url}.\n"
            "Start one with scripts/serve_officers.sh, or see --provider.",
        )
        # Answer directly: a "thinking" preamble costs many seconds on a CPU.
        no_thinking = {"chat_template_kwargs": {"enable_thinking": False}}
        return ChatBackend(url, model or "default", extra=no_thinking, **settings)

    service = HOSTED[provider]
    raw_key = os.environ.get(service.key_variable) or _saved_key(service.key_variable)
    key = _clean_key(raw_key)
    if not key:
        problem = "has no key in it, so the paste didn't work" if raw_key else "is not set"
        raise SetupError(
            f"{service.key_variable} {problem}.\n"
            f"1. Create a key at {service.keys_page}\n"
            f"2. Open {KEY_FILE}\n"
            f"   and put it after {service.key_variable}= then save."
        )
    _check(
        service.url + service.key_check,
        key,
        f"Couldn't sign in to {provider}. Check your connection and {service.key_variable} "
        f"(it holds {len(key)} characters; is that the whole key?).",
    )
    name = model or service.model
    return ChatBackend(
        service.url,
        name,
        api_key=key,
        extra=service.extra(name),
        fallbacks=() if model else tuple((m, service.extra(m)) for m in service.fallbacks),
        thinking=service.thinking,
        max_tokens=600,  # includes a little reasoning; the answer itself is about 40
        limit_text_length=False,
        **settings,
    )


def _saved_key(variable: str) -> str:
    """The value on a `NAME=value` line of KEY_FILE, or "" if there is none."""
    if not KEY_FILE.exists():
        return ""
    for line in KEY_FILE.read_text(encoding="utf-8-sig").splitlines():
        name, _, value = line.strip().removeprefix("export ").partition("=")
        if name.strip() == variable:
            return value.strip().strip("\"'")
    return ""


def _clean_key(text: str) -> str:
    """Drops what a terminal can add invisibly when a key is pasted into a
    hidden prompt: bracketed-paste markers, and the control character that
    Ctrl+V types instead of pasting. Services answer those with a bare 400."""
    text = re.sub(r"\x1b\[20[01]~", "", text)
    return "".join(c for c in text if c.isprintable()).strip()


def _check(url: str, key: str, problem: str) -> None:
    headers = {"User-Agent": "python-client/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10):
            return
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise SetupError(f"{problem}\n({error})") from None
