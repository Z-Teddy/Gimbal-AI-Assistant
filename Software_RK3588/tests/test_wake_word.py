#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_wake_word.py
@Author  : Z-Teddy
@Brief   : 唤醒词门控与会话窗口回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.voice.wake_word import WakeWordConfig, WakeWordGate


class WakeWordGateTest(unittest.TestCase):
    def setUp(self):
        self.gate = WakeWordGate(
            WakeWordConfig(
                enabled=True,
                keyword="小派",
                aliases=("小白", "晓派"),
                active_window_sec=8.0,
                wake_reply_text="我在，你说。",
                extend_on_each_accepted_utterance=True,
            )
        )

    def test_rejects_utterance_without_keyword_when_inactive(self):
        decision = self.gate.evaluate("你是谁", now=1.0)
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "wake_word_required")

    def test_wake_only_returns_ready_reply(self):
        decision = self.gate.evaluate("小派", now=2.0)
        self.assertFalse(decision.accepted)
        self.assertTrue(decision.wake_only)
        self.assertEqual(decision.reply_text, "我在，你说。")
        self.assertTrue(self.gate.is_active(now=2.1))

    def test_keyword_is_stripped_from_forwarded_text(self):
        decision = self.gate.evaluate("小派，你是谁", now=3.0)
        self.assertTrue(decision.accepted)
        self.assertTrue(decision.triggered)
        self.assertEqual(decision.text, "你是谁")

    def test_alias_can_wake_the_system(self):
        decision = self.gate.evaluate("小白", now=3.2)
        self.assertFalse(decision.accepted)
        self.assertTrue(decision.wake_only)
        self.assertEqual(decision.reply_text, "我在，你说。")

    def test_short_near_sound_can_wake_the_system(self):
        decision = self.gate.evaluate("小拍", now=3.4)
        self.assertFalse(decision.accepted)
        self.assertTrue(decision.wake_only)
        self.assertEqual(decision.reply_text, "我在，你说。")

    def test_active_window_allows_follow_up_without_repeating_keyword(self):
        self.gate.evaluate("小派，你是谁", now=4.0)
        decision = self.gate.evaluate("你会做什么", now=4.5)
        self.assertTrue(decision.accepted)
        self.assertFalse(decision.triggered)
        self.assertEqual(decision.reason, "active_window")
        self.assertEqual(decision.text, "你会做什么")

    def test_timeout_event_is_reported_once(self):
        self.gate.evaluate("小派", now=6.0)
        self.assertFalse(self.gate.consume_timeout_event(now=13.5))
        self.assertTrue(self.gate.consume_timeout_event(now=14.1))
        self.assertFalse(self.gate.consume_timeout_event(now=14.2))
        self.assertFalse(self.gate.is_active(now=14.2))

    def test_extend_active_window_pushes_timeout_later(self):
        self.gate.evaluate("小派", now=20.0)
        self.gate.extend_active_window(5.0, now=24.0)
        snapshot = self.gate.snapshot(now=27.0)
        self.assertTrue(snapshot.active)
        self.assertGreater(snapshot.remaining_sec, 1.5)
        self.assertFalse(self.gate.consume_timeout_event(now=28.5))
        self.assertTrue(self.gate.consume_timeout_event(now=29.2))


if __name__ == "__main__":
    unittest.main()
