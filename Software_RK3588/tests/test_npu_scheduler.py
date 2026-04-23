#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_npu_scheduler.py
@Author  : Z-Teddy
@Brief   : NPU 调度器行为回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.npu_scheduler import NPUBusyError, NPUScheduler, NPUSchedulerMode


class NPUSchedulerTest(unittest.TestCase):
    def test_voice_capture_mode_freezes_state_without_skipping_detector(self):
        scheduler = NPUScheduler(voice_capture_hold_sec=0.5)
        scheduler.observe_voice_state("decode", True, now=10.0)
        snapshot = scheduler.snapshot(now=10.2)
        self.assertEqual(snapshot.mode, NPUSchedulerMode.VOICE_CAPTURE.value)
        self.assertTrue(snapshot.freeze_visual_state)
        self.assertFalse(snapshot.skip_detector)
        self.assertEqual(snapshot.voice_state, "decode")

    def test_llm_reply_mode_blocks_vision_runtime(self):
        scheduler = NPUScheduler(voice_capture_hold_sec=0.3)
        with scheduler.hold_llm(owner="dialogue_test", blocking=True):
            snapshot = scheduler.snapshot()
            self.assertEqual(snapshot.mode, NPUSchedulerMode.LLM_REPLY.value)
            self.assertTrue(snapshot.skip_detector)
            self.assertEqual(snapshot.owner, "dialogue_test")
            with self.assertRaises(NPUBusyError):
                with scheduler.hold_vision(blocking=False):
                    pass

    def test_llm_reply_has_higher_priority_than_voice_capture(self):
        scheduler = NPUScheduler(voice_capture_hold_sec=1.0)
        scheduler.observe_voice_state("buffering", True, now=5.0)
        with scheduler.hold_llm(owner="semantic_test", blocking=True):
            snapshot = scheduler.snapshot(now=5.1)
            self.assertEqual(snapshot.mode, NPUSchedulerMode.LLM_REPLY.value)
            self.assertTrue(snapshot.freeze_visual_state)
            self.assertTrue(snapshot.skip_detector)


if __name__ == "__main__":
    unittest.main()
