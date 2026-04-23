#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : npu_scheduler.py
@Author  : Z-Teddy
@Brief   : 统一管理视觉检测与 RKLLM 的 NPU 资源调度
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
import threading
import time
from typing import Iterator


class NPUBusyError(RuntimeError):
    """当前 NPU 正被其他运行时占用。"""


class NPUSchedulerMode(str, Enum):
    VISION_PRIORITY = "vision_priority"
    VOICE_CAPTURE = "voice_capture"
    LLM_REPLY = "llm_reply"


@dataclass(frozen=True)
class NPUSchedulerSnapshot:
    mode: str
    active: bool
    freeze_visual_state: bool
    skip_detector: bool
    remaining_sec: float
    voice_state: str
    owner: str


class NPUScheduler:
    """
    把“模式化资源策略”和“底层 NPU 互斥”统一收口。

    策略约定：
    - vision_priority: 正常视觉检测
    - voice_capture: 用户正在说话或刚结束，允许保守冻结视觉状态机，但不强制停检
    - llm_reply: RKLLM 正在占用 NPU，直接跳过视觉 NPU 推理，并冻结视觉状态机
    """

    def __init__(self, *, voice_capture_hold_sec: float = 0.45):
        self._runtime_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._voice_capture_hold_sec = max(0.0, float(voice_capture_hold_sec))
        self._voice_active_until = 0.0
        self._voice_state = "idle"
        self._llm_depth = 0
        self._llm_owner = ""

    def configure(self, *, voice_capture_hold_sec: float = None) -> None:
        with self._state_lock:
            if voice_capture_hold_sec is not None:
                self._voice_capture_hold_sec = max(0.0, float(voice_capture_hold_sec))

    def observe_voice_state(self, state: str, active: bool, now: float = None) -> None:
        now = time.monotonic() if now is None else float(now)
        with self._state_lock:
            self._voice_state = str(state or "idle")
            if active:
                self._voice_active_until = max(
                    self._voice_active_until,
                    now + self._voice_capture_hold_sec,
                )

    def snapshot(self, *, now: float = None) -> NPUSchedulerSnapshot:
        now = time.monotonic() if now is None else float(now)
        with self._state_lock:
            voice_remaining = max(0.0, self._voice_active_until - now)
            voice_state = self._voice_state
            llm_active = self._llm_depth > 0
            llm_owner = self._llm_owner

        if llm_active:
            return NPUSchedulerSnapshot(
                mode=NPUSchedulerMode.LLM_REPLY.value,
                active=True,
                freeze_visual_state=True,
                skip_detector=True,
                remaining_sec=0.0,
                voice_state=voice_state,
                owner=llm_owner or "llm",
            )

        if voice_remaining > 0.0:
            return NPUSchedulerSnapshot(
                mode=NPUSchedulerMode.VOICE_CAPTURE.value,
                active=True,
                freeze_visual_state=True,
                skip_detector=False,
                remaining_sec=voice_remaining,
                voice_state=voice_state,
                owner="voice_capture",
            )

        return NPUSchedulerSnapshot(
            mode=NPUSchedulerMode.VISION_PRIORITY.value,
            active=False,
            freeze_visual_state=False,
            skip_detector=False,
            remaining_sec=0.0,
            voice_state=voice_state,
            owner="vision",
        )

    @contextmanager
    def hold_llm(self, *, owner: str = "llm", blocking: bool = True) -> Iterator[None]:
        acquired = self._runtime_lock.acquire(blocking=blocking)
        if not acquired:
            raise NPUBusyError("npu_runtime_busy")

        with self._state_lock:
            self._llm_depth += 1
            self._llm_owner = str(owner or "llm")

        try:
            yield
        finally:
            with self._state_lock:
                self._llm_depth = max(0, self._llm_depth - 1)
                if self._llm_depth == 0:
                    self._llm_owner = ""
            self._runtime_lock.release()

    @contextmanager
    def hold_vision(self, *, owner: str = "vision", blocking: bool = False) -> Iterator[None]:
        del owner
        acquired = self._runtime_lock.acquire(blocking=blocking)
        if not acquired:
            raise NPUBusyError("npu_runtime_busy")
        try:
            yield
        finally:
            self._runtime_lock.release()


_GLOBAL_NPU_SCHEDULER = NPUScheduler()


def get_npu_scheduler() -> NPUScheduler:
    return _GLOBAL_NPU_SCHEDULER


__all__ = [
    "NPUBusyError",
    "NPUScheduler",
    "NPUSchedulerMode",
    "NPUSchedulerSnapshot",
    "get_npu_scheduler",
]
