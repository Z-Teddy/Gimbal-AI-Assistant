#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : visual_pause.py
@Author  : Z-Teddy
@Brief   : 语音活跃期间的视觉暂停窗口控制
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class VisualPauseSnapshot:
    active: bool
    remaining_sec: float
    state: str


class VisualPauseController:
    """基于短租约窗口，让主线程在语音活跃期暂停视觉状态推进。"""

    def __init__(self, *, hold_sec: float = 0.35):
        self.hold_sec = max(0.0, float(hold_sec))
        self._lock = threading.Lock()
        self._active_until = 0.0
        self._last_state = ""

    def observe_state(self, state: str, *, active: bool, now: float = None) -> None:
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            self._last_state = str(state or "")
            if active:
                self._active_until = max(self._active_until, now + self.hold_sec)

    def snapshot(self, *, now: float = None) -> VisualPauseSnapshot:
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            remaining = max(0.0, self._active_until - now)
            return VisualPauseSnapshot(
                active=remaining > 0.0,
                remaining_sec=remaining,
                state=self._last_state,
            )
