#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_visual_preview.py
@Author  : Z-Teddy
@Brief   : GUI 轻量预览辅助回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import unittest
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.visual_preview import prepare_live_preview_frame


class VisualPreviewTest(unittest.TestCase):
    def test_prepare_live_preview_applies_flip_consistently(self):
        frame = np.zeros((2, 2, 3), dtype=np.uint8)
        frame[0, 0] = (10, 0, 0)
        frame[0, 1] = (20, 0, 0)
        preview = prepare_live_preview_frame(frame, flip=1, target_center=None)
        self.assertEqual(int(preview[0, 0, 0]), 20)
        self.assertEqual(int(preview[0, 1, 0]), 10)


if __name__ == "__main__":
    unittest.main()
