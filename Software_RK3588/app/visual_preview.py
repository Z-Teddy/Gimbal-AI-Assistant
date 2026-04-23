#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : visual_preview.py
@Author  : Z-Teddy
@Brief   : 语音/LLM 处理期间的轻量 GUI 预览辅助
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from __future__ import annotations

from typing import Optional, Tuple

import cv2
import numpy as np


TargetCenter = Optional[Tuple[int, int]]


def prepare_live_preview_frame(
    frame,
    *,
    flip: Optional[int] = None,
    target_center: TargetCenter = None,
):
    preview = np.asarray(frame).copy()
    if flip is not None:
        preview = cv2.flip(preview, flip)

    if target_center is not None:
        cv2.circle(preview, target_center, 5, (0, 0, 255), -1)
        cv2.putText(
            preview,
            f"Target: {target_center}",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 0, 255),
            2,
        )
    else:
        cv2.putText(
            preview,
            "Voice Processing...",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 200, 255),
            2,
        )

    return preview


__all__ = [
    "prepare_live_preview_frame",
]
