#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_visual_pause.py
@Author  : Z-Teddy
@Brief   : 语音活跃期视觉暂停窗口回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.voice.visual_pause import VisualPauseController


class VisualPauseControllerTest(unittest.TestCase):
    def test_active_state_creates_pause_window(self):
        controller = VisualPauseController(hold_sec=0.5)
        controller.observe_state("decode", active=True, now=10.0)
        snapshot = controller.snapshot(now=10.2)
        self.assertTrue(snapshot.active)
        self.assertEqual(snapshot.state, "decode")
        self.assertGreater(snapshot.remaining_sec, 0.0)

    def test_pause_window_expires_without_new_activity(self):
        controller = VisualPauseController(hold_sec=0.3)
        controller.observe_state("buffering", active=True, now=5.0)
        snapshot = controller.snapshot(now=5.4)
        self.assertFalse(snapshot.active)
        self.assertEqual(snapshot.state, "buffering")

    def test_idle_update_does_not_extend_pause_window(self):
        controller = VisualPauseController(hold_sec=0.3)
        controller.observe_state("decode", active=True, now=1.0)
        controller.observe_state("idle", active=False, now=1.1)
        snapshot = controller.snapshot(now=1.2)
        self.assertTrue(snapshot.active)
        self.assertEqual(snapshot.state, "idle")
        expired = controller.snapshot(now=1.5)
        self.assertFalse(expired.active)


if __name__ == "__main__":
    unittest.main()
