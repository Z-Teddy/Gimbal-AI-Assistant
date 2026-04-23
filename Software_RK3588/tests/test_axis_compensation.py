#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_axis_compensation.py
@Author  : Z-Teddy
@Brief   : Y 轴防卡滞补偿相关回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.axis_compensation import YAxisCompensationConfig, YAxisCompensator
from app.settings import load_settings
from app.serial_ctrl import SerialController


class YAxisCompensationTest(unittest.TestCase):
    def test_runtime_voice_settings_enable_y_axis_compensation(self):
        settings = load_settings(ROOT / "configs" / "runtime_voice.yaml")
        y_axis = settings["serial"]["axis_compensation"]["y_axis"]
        self.assertTrue(y_axis["enabled"])
        self.assertGreaterEqual(y_axis["persistent_frames"], 4)
        self.assertGreater(y_axis["max_boost_px"], 0.0)

    def test_compensation_waits_until_error_persists(self):
        compensator = YAxisCompensator(
            YAxisCompensationConfig(
                enabled=True,
                persistent_error_px=16.0,
                persistent_frames=3,
                min_boost_px=12.0,
                max_boost_px=36.0,
                gain=0.45,
                soft_min_y_px=40,
                soft_max_y_px=440,
            ),
            frame_height=480,
        )

        first = compensator.apply(320, 320, mode="track")
        second = compensator.apply(320, 320, mode="track")
        third = compensator.apply(320, 320, mode="track")

        self.assertFalse(first.applied)
        self.assertFalse(second.applied)
        self.assertTrue(third.applied)
        self.assertGreater(third.y, third.original_y)

    def test_compensation_resets_when_mode_is_not_track(self):
        compensator = YAxisCompensator(
            YAxisCompensationConfig(
                enabled=True,
                persistent_error_px=16.0,
                persistent_frames=2,
                min_boost_px=12.0,
                max_boost_px=36.0,
                gain=0.45,
                soft_min_y_px=40,
                soft_max_y_px=440,
            ),
            frame_height=480,
        )

        compensator.apply(320, 320, mode="track")
        applied = compensator.apply(320, 320, mode="track")
        self.assertTrue(applied.applied)

        released = compensator.apply(320, 320, mode="scan")
        self.assertFalse(released.applied)
        self.assertEqual(released.y, released.original_y)

        after_reset = compensator.apply(320, 320, mode="track")
        self.assertFalse(after_reset.applied)

    def test_compensation_respects_soft_limits(self):
        compensator = YAxisCompensator(
            YAxisCompensationConfig(
                enabled=True,
                persistent_error_px=16.0,
                persistent_frames=1,
                min_boost_px=20.0,
                max_boost_px=40.0,
                gain=0.45,
                soft_min_y_px=40,
                soft_max_y_px=440,
            ),
            frame_height=480,
        )

        top = compensator.apply(320, 20, mode="track")
        bottom = compensator.apply(320, 470, mode="track")

        self.assertGreaterEqual(top.y, 40)
        self.assertLessEqual(bottom.y, 440)

    def test_serial_controller_can_suspend_visual_motion(self):
        controller = object.__new__(SerialController)
        controller.logger = mock.Mock()
        controller.y_axis_compensation = mock.Mock()
        controller._y_compensation_active = True
        controller._motion_suppressed = False

        controller.set_motion_suppressed(True, reason="voice_capture")
        self.assertTrue(controller._motion_suppressed)
        controller.y_axis_compensation.reset.assert_called_once()
        controller.logger.info.assert_any_call("Y轴防卡滞补偿释放")
        controller.logger.info.assert_any_call("语音期间暂停下发视觉坐标: %s", "voice_capture")


if __name__ == "__main__":
    unittest.main()
