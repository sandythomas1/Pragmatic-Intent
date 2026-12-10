"""Tests for the demo's live interpreter (src.demo.live). No network: a fake transport stands in."""

from __future__ import annotations

import json
import unittest
from typing import Any

from src.demo.live import (MAX_CONTEXT_LINES, MAX_TARGET_WORDS, Interpreter, LiveError, budget, check_target,
                           parse_context, server_url)
from src.llm.prompt import Instructions
from src.llm.schema import Invalid, MainAnswer

SLOT_KEYS = ("hotel.parking", "train.arrive", "train.day")
INSTRUCTIONS = Instructions("main", "Analyse the target utterance.")
VALID = {"route": "indirect", "category": "recommendation", "slots": [{"slot": "hotel.parking", "value": "yes"}],
         "requested_slots": []}


def fake(reply: Any, done_reason: str = "stop", calls: list | None = None):
    def transport(url: str, body: dict) -> dict:
        if calls is not None:
            calls.append((url, body))
        return {"message": {"content": reply if isinstance(reply, str) else json.dumps(reply)},
                "done_reason": done_reason}
    return transport


def interpreter(transport) -> Interpreter:
    return Interpreter(INSTRUCTIONS, SLOT_KEYS, "http://pc.local:11434", "qwen2.5:7b-instruct", transport)


class ReadTests(unittest.TestCase):
    def test_sends_frozen_prompt_schema_and_greedy_decoding(self):
        calls: list = []
        reading = interpreter(fake(VALID, calls=calls)).read("I'll have the car with me.", "System: Any preferences?")
        url, body = calls[0]
        self.assertEqual(url, "http://pc.local:11434/api/chat")
        self.assertEqual(body["options"], {"temperature": 0, "num_predict": 256})
        self.assertEqual(body["format"]["required"], ["route", "category", "slots", "requested_slots"])
        self.assertEqual(body["messages"][0], {"role": "system", "content": INSTRUCTIONS.text})
        user = body["messages"][1]["content"]
        self.assertIn("<target_utterance>\nI'll have the car with me.\n</target_utterance>", user)
        self.assertIn("System: Any preferences?", user)
        self.assertEqual(reading.answer, MainAnswer("indirect", "recommendation", (("hotel.parking", "yes"),), ()))

    def test_empty_context_is_rendered_as_no_earlier_turns(self):
        calls: list = []
        interpreter(fake(VALID, calls=calls)).read("Thanks!", "")
        self.assertIn("(no earlier turns shown)", calls[0][1]["messages"][1]["content"])

    def test_unknown_slot_is_invalid_not_repaired(self):
        bad = dict(VALID, slots=[{"slot": "spaceship.colour", "value": "red"}])
        self.assertEqual(interpreter(fake(bad)).read("Paint it red.").answer, Invalid("slot_key"))

    def test_truncated_output_is_invalid(self):
        self.assertIsInstance(interpreter(fake('{"route": "dir', "length")).read("Hi").answer, Invalid)

    def test_unexpected_server_reply_is_a_live_error(self):
        with self.assertRaises(LiveError):
            interpreter(lambda url, body: {"error": "model not found"}).read("Hi")


class InputTests(unittest.TestCase):
    def test_context_lines_need_a_known_speaker(self):
        for line in ("Bot: hello", "User:", "no speaker here"):
            with self.subTest(line=line), self.assertRaises(LiveError):
                parse_context(line)

    def test_context_is_normalized_and_blank_lines_dropped(self):
        self.assertEqual(parse_context("  User : hi \n\nSystem:  hello there "), ["User: hi", "System: hello there"])

    def test_context_line_limit(self):
        with self.assertRaises(LiveError):
            parse_context("\n".join(["User: hi"] * (MAX_CONTEXT_LINES + 1)))

    def test_budget_drops_oldest_lines_first(self):
        lines = ["User: " + "a " * 10, "System: " + "b " * 10, "User: " + "c " * 10]
        context, dropped = budget(lines, "target words here", words=20)
        self.assertEqual(dropped, 2)
        self.assertTrue(context.startswith("User: c"))

    def test_budget_keeps_everything_that_fits(self):
        self.assertEqual(budget(["User: hi", "System: hello"], "ok"), ("User: hi\nSystem: hello", 0))

    def test_target_must_be_present_and_bounded(self):
        for target in ("", "   ", "word " * (MAX_TARGET_WORDS + 1)):
            with self.subTest(target=target[:10]), self.assertRaises(LiveError):
                check_target(target)

    def test_server_url_rejects_odd_values(self):
        for url in ("file:///etc/passwd", "ftp://pc:11434", "http://", "http://pc:11434/api"):
            with self.subTest(url=url), self.assertRaises(LiveError):
                server_url(url)

    def test_server_url_accepts_lan_host(self):
        self.assertEqual(server_url("http://192.168.1.20:11434/"), "http://192.168.1.20:11434")


if __name__ == "__main__":
    unittest.main()
