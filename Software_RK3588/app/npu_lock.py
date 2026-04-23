#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : npu_lock.py
@Author  : Z-Teddy
@Brief   : 兼容层，已迁移到统一 NPU Scheduler
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from contextlib import contextmanager

from app.npu_scheduler import NPUBusyError, get_npu_scheduler


@contextmanager
def hold_npu(*, blocking: bool = True):
    scheduler = get_npu_scheduler()
    with scheduler.hold_llm(owner="legacy_npu_lock", blocking=blocking):
        yield


__all__ = [
    "NPUBusyError",
    "hold_npu",
]
