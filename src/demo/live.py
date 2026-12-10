"""Live interpretation of new, made-up inputs with the frozen Qwen prompt (the demo app's live tab).

The study ran Qwen2.5-7B-Instruct on vLLM with guided JSON decoding. This module asks the same
question of a local Ollama server: the frozen P2 instructions (``render_main``), the same closed
JSON schema (``main_schema``, passed as Ollama's ``format``), temperature 0 and the same 256-token
cap, then validates the answer with the study's strict parser (``parse_main``), without repair.

Two honest differences from the paper, which the app states on screen: Ollama serves a 4-bit
quantized build, not the bf16 weights, and the paper's hybrid routes with DeBERTa-v3-large, whose
weights are not on the demo machine. The live tab is the *Qwen-only* system.

Inputs are bounded before they are sent: the target and the context are checked for length and
the context gets the render-v1 budget (oldest turns dropped first, ``BUDGET_WORDS`` in total).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from src.data.contexts import BUDGET_WORDS, word_count
from src.llm.prompt import Instructions, main_instructions, render_main
from src.llm.schema import Invalid, MainAnswer, load_slot_keys, main_schema, parse_main

DEFAULT_URL = "http://localhost:11434"
DEFAULT_MODEL = "qwen2.5:7b-instruct"
PROMPT_PATH = Path("outputs/llm/prompts/p2.txt")
SLOT_KEYS_PATH = Path("configs/llm/slot_keys.json")
MAX_TOKENS = 256
TIMEOUT_SECONDS = 120
MAX_TARGET_WORDS = 80
MAX_CONTEXT_LINES = 40
SPEAKERS = ("User", "System")

# One HTTP POST: (url, JSON body) -> parsed JSON response. Injected so tests never touch a network.
Transport = Callable[[str, Mapping[str, Any]], Mapping[str, Any]]


class LiveError(ValueError):
    """Bad input or an unreachable/unhappy model server; the message is safe to show a user."""


@dataclass(frozen=True)
class Reading:
    """What the model made of one input."""

    context: str  # the context actually sent, after the budget
    dropped: int  # context lines removed by the budget
    answer: MainAnswer | Invalid
    raw: str  # the model's raw text, shown for transparency


def server_url(value: str | None = None) -> str:
    """The Ollama base URL; only plain http(s) with a host, so a typo can't point somewhere odd."""
    url = (value or os.environ.get("OLLAMA_URL") or DEFAULT_URL).rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.path not in ("", "/"):
        raise LiveError("OLLAMA_URL must look like http://<host>:11434")
    return url


def parse_context(text: str) -> list[str]:
    """Context lines, each ``User: ...`` or ``System: ...``; blank lines are ignored."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > MAX_CONTEXT_LINES:
        raise LiveError(f"keep the context to {MAX_CONTEXT_LINES} lines or fewer")
    for number, line in enumerate(lines, 1):
        speaker, _, said = line.partition(":")
        if speaker.strip() not in SPEAKERS or not said.strip():
            raise LiveError(f"context line {number} must start with 'User:' or 'System:'")
    return [f"{line.partition(':')[0].strip()}: {line.partition(':')[2].strip()}" for line in lines]


def budget(lines: Sequence[str], target: str, words: int = BUDGET_WORDS) -> tuple[str, int]:
    """render-v1's rule: drop the oldest lines until context plus target fit in ``words``."""
    room = words - word_count(target)
    kept = list(lines)
    while kept and sum(word_count(line) for line in kept) > room:
        kept.pop(0)
    return "\n".join(kept), len(lines) - len(kept)


def check_target(target: str) -> str:
    target = " ".join(target.split())
    if not target:
        raise LiveError("type something the user says")
    if word_count(target) > MAX_TARGET_WORDS:
        raise LiveError(f"keep the user's turn to {MAX_TARGET_WORDS} words or fewer")
    return target


@dataclass(frozen=True)
class Interpreter:
    """The frozen prompt and schema, bound to one model on one server."""

    instructions: Instructions
    slot_keys: tuple[str, ...]
    url: str
    model: str
    transport: Transport

    def read(self, target: str, context_text: str = "") -> Reading:
        target = check_target(target)
        context, dropped = budget(parse_context(context_text), target)
        messages = render_main(self.instructions, {"context": context, "target": target})
        body = {"model": self.model, "messages": messages, "stream": False,
                "format": main_schema(self.slot_keys),
                "options": {"temperature": 0, "num_predict": MAX_TOKENS}}
        response = self.transport(f"{self.url}/api/chat", body)
        raw = (response.get("message") or {}).get("content")
        if not isinstance(raw, str):
            raise LiveError("the model server sent an unexpected reply")
        finish = "length" if response.get("done_reason") == "length" else "stop"
        return Reading(context, dropped, parse_main(raw, finish, self.slot_keys), raw)


def http_transport(url: str, body: Mapping[str, Any]) -> Mapping[str, Any]:
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 (scheme checked)
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        raise LiveError(f"the model server refused the request (HTTP {error.code}); "
                        "is the model pulled on that machine?") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise LiveError("can't reach the model server; check OLLAMA_URL and that Ollama is running") from None
    except json.JSONDecodeError:
        raise LiveError("the model server sent a reply that isn't JSON") from None


def load_interpreter(transport: Transport = http_transport, url: str | None = None,
                     model: str | None = None) -> Interpreter:
    """The interpreter with the frozen P2 prompt; P2 must be rendered first (``src.llm.prompt_gen render``)."""
    if not PROMPT_PATH.is_file():
        raise LiveError(f"{PROMPT_PATH} is missing; run: python -m src.llm.prompt_gen render")
    slot_keys = load_slot_keys(SLOT_KEYS_PATH)
    return Interpreter(main_instructions(PROMPT_PATH, slot_keys), slot_keys, server_url(url),
                       model or os.environ.get("OLLAMA_MODEL") or DEFAULT_MODEL, transport)
