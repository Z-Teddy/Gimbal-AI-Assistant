#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : memory.py
@Author  : Z-Teddy
@Brief   : 自由对话短期记忆
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List


@dataclass(frozen=True)
class DialogueTurn:
    role: str
    text: str
    created_at: float
    metadata: Dict[str, Any] = field(default_factory=dict)


class DialogueMemory:
    """只保留短期、有限轮次的对话记忆。"""

    def __init__(self, *, max_turns: int = 4, ttl_sec: float = 180.0):
        self.max_turns = max(1, int(max_turns))
        self.ttl_sec = max(0.0, float(ttl_sec))
        self._turns: Deque[DialogueTurn] = deque()

    def append(
        self,
        role: str,
        text: str,
        *,
        metadata: Dict[str, Any] = None,
        created_at: float = None,
    ) -> DialogueTurn:
        turn = DialogueTurn(
            role=str(role or "unknown"),
            text=str(text or ""),
            created_at=time.monotonic() if created_at is None else float(created_at),
            metadata=dict(metadata or {}),
        )
        self._turns.append(turn)
        self._prune()
        return turn

    def recent_turns(self, *, now: float = None) -> List[DialogueTurn]:
        self._prune(now=now)
        return list(self._turns)

    def clear(self) -> None:
        self._turns.clear()

    def _prune(self, *, now: float = None) -> None:
        current = time.monotonic() if now is None else float(now)
        if self.ttl_sec > 0.0:
            while self._turns and current - self._turns[0].created_at > self.ttl_sec:
                self._turns.popleft()
        while len(self._turns) > self.max_turns:
            self._turns.popleft()

