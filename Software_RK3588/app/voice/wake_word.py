#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : wake_word.py
@Author  : Z-Teddy
@Brief   : 语音唤醒词“小派”门控
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import threading
import time
from typing import Iterable, Tuple

from app.llm.parser import normalize_text


_TRIM_CHARS = " \t\r\n,，.。!！?？、:：;；"
_DEFAULT_WAKE_ALIASES = ("小白", "晓派")


@dataclass(frozen=True)
class WakeWordConfig:
    enabled: bool = False
    keyword: str = "小派"
    aliases: Tuple[str, ...] = ()
    active_window_sec: float = 10.0
    reply_when_woken: bool = True
    wake_reply_text: str = "我在，你说。"
    extend_on_each_accepted_utterance: bool = True

    @classmethod
    def from_voice_settings(cls, voice_settings) -> "WakeWordConfig":
        activation = dict((voice_settings or {}).get("activation", {}) or {})
        aliases = tuple(
            item.strip()
            for item in (activation.get("aliases", []) or [])
            if isinstance(item, str) and item.strip()
        )
        keyword = str(activation.get("keyword", "小派")).strip() or "小派"
        if bool(activation.get("enabled", False)) and not aliases:
            aliases = _DEFAULT_WAKE_ALIASES
        return cls(
            enabled=bool(activation.get("enabled", False)),
            keyword=keyword,
            aliases=aliases,
            active_window_sec=max(0.1, float(activation.get("active_window_sec", 10.0))),
            reply_when_woken=bool(activation.get("reply_when_woken", True)),
            wake_reply_text=str(activation.get("wake_reply_text", "我在，你说。")).strip() or "我在，你说。",
            extend_on_each_accepted_utterance=bool(
                activation.get("extend_on_each_accepted_utterance", True)
            ),
        )

    @property
    def keywords(self) -> Tuple[str, ...]:
        values = [self.keyword, *self.aliases]
        deduped = []
        seen = set()
        for item in values:
            if item not in seen:
                seen.add(item)
                deduped.append(item)
        return tuple(deduped)


@dataclass(frozen=True)
class WakeWordDecision:
    accepted: bool
    text: str
    triggered: bool
    wake_only: bool
    reply_text: str
    reason: str


@dataclass(frozen=True)
class WakeWordSessionSnapshot:
    active: bool
    remaining_sec: float


class WakeWordGate:
    """维护一个短时唤醒会话窗口。"""

    def __init__(self, config: WakeWordConfig = None):
        self.config = config or WakeWordConfig()
        self._lock = threading.Lock()
        self._active_until = 0.0
        self._timeout_reported = True
        keywords = sorted(self.config.keywords, key=len, reverse=True)
        self._keyword_regex = re.compile("|".join(re.escape(item) for item in keywords)) if keywords else None
        self._normalized_keywords = tuple(
            (keyword, normalize_text(keyword))
            for keyword in keywords
            if normalize_text(keyword)
        )

    def evaluate(self, text: str, *, now: float = None) -> WakeWordDecision:
        raw_text = str(text or "").strip()
        if not self.config.enabled:
            return WakeWordDecision(
                accepted=True,
                text=raw_text,
                triggered=False,
                wake_only=False,
                reply_text="",
                reason="disabled",
            )

        now = time.monotonic() if now is None else float(now)
        keyword, stripped_text = self._match_keyword(raw_text)
        with self._lock:
            session_active = now < self._active_until
            if keyword:
                self._active_until = now + self.config.active_window_sec
                self._timeout_reported = False
                session_active = True
            elif session_active and self.config.extend_on_each_accepted_utterance:
                self._active_until = now + self.config.active_window_sec

        if keyword:
            stripped = self._cleanup_text(stripped_text)
            if stripped:
                return WakeWordDecision(
                    accepted=True,
                    text=stripped,
                    triggered=True,
                    wake_only=False,
                    reply_text="",
                    reason="wake_word_triggered",
                )
            return WakeWordDecision(
                accepted=False,
                text="",
                triggered=True,
                wake_only=True,
                reply_text=self.config.wake_reply_text if self.config.reply_when_woken else "",
                reason="wake_word_only",
            )

        if session_active:
            return WakeWordDecision(
                accepted=True,
                text=raw_text,
                triggered=False,
                wake_only=False,
                reply_text="",
                reason="active_window",
            )

        return WakeWordDecision(
            accepted=False,
            text="",
            triggered=False,
            wake_only=False,
            reply_text="",
            reason="wake_word_required",
        )

    def is_active(self, *, now: float = None) -> bool:
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            return now < self._active_until

    def snapshot(self, *, now: float = None) -> WakeWordSessionSnapshot:
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            remaining_sec = max(0.0, self._active_until - now)
        return WakeWordSessionSnapshot(
            active=remaining_sec > 0.0,
            remaining_sec=remaining_sec,
        )

    def extend_active_window(self, duration_sec: float, *, now: float = None) -> None:
        duration_sec = max(0.0, float(duration_sec))
        if duration_sec <= 0.0:
            return
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            self._active_until = max(self._active_until, now + duration_sec)
            if self._active_until > now:
                self._timeout_reported = False

    def consume_timeout_event(self, *, now: float = None) -> bool:
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            if self._active_until <= 0.0 or now < self._active_until:
                return False
            if self._timeout_reported:
                return False
            self._timeout_reported = True
            self._active_until = 0.0
            return True

    def _match_keyword(self, text: str):
        raw_text = str(text or "").strip()
        if not raw_text:
            return "", ""

        if self._keyword_regex is not None:
            match = self._keyword_regex.search(raw_text)
            if match:
                keyword = match.group(0)
                return keyword, self._strip_keyword(raw_text, keyword)

        normalized = normalize_text(raw_text)
        if not normalized:
            return "", ""

        for keyword, normalized_keyword in self._normalized_keywords:
            if normalized == normalized_keyword:
                return keyword, ""
            if normalized_keyword in normalized:
                return keyword, raw_text

        # 针对短唤醒词做一层保守近音容错，例如“小白/小拍”等常见 ASR 偏差。
        if len(normalized) <= 4:
            for keyword, normalized_keyword in self._normalized_keywords:
                sample = normalized[: len(normalized_keyword)]
                if sample and self._edit_distance_leq_one(sample, normalized_keyword):
                    if len(normalized) == len(sample):
                        return keyword, ""
                    return keyword, raw_text

        return "", ""

    @staticmethod
    def _cleanup_text(text: str) -> str:
        cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
        return cleaned.strip(_TRIM_CHARS).strip()

    def _strip_keyword(self, text: str, keyword: str) -> str:
        if not keyword:
            return self._cleanup_text(text)
        stripped = re.sub(re.escape(keyword), " ", text, count=1)
        return self._cleanup_text(stripped)

    @staticmethod
    def _edit_distance_leq_one(left: str, right: str) -> bool:
        if left == right:
            return True
        if abs(len(left) - len(right)) > 1:
            return False

        if len(left) == len(right):
            mismatches = sum(1 for a, b in zip(left, right) if a != b)
            return mismatches <= 1

        if len(left) < len(right):
            left, right = right, left

        i = 0
        j = 0
        mismatches = 0
        while i < len(left) and j < len(right):
            if left[i] == right[j]:
                i += 1
                j += 1
                continue
            mismatches += 1
            if mismatches > 1:
                return False
            i += 1
        return True


__all__ = [
    "WakeWordConfig",
    "WakeWordDecision",
    "WakeWordSessionSnapshot",
    "WakeWordGate",
]
