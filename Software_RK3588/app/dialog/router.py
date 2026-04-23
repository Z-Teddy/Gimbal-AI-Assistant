#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : router.py
@Author  : Z-Teddy
@Brief   : 顶层语句路由：控制 / 状态问答 / 自由对话 / 拒绝
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict

from app.llm.mock_backend import MockSemanticBackend
from app.llm.parser import normalize_text
from app.voice.command_parser import VoiceCommand, parse_command


class UtteranceRoute(str, Enum):
    CONTROL = "CONTROL"
    STATUS_QA = "STATUS_QA"
    DIALOGUE = "DIALOGUE"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class UtteranceRouteResult:
    route: UtteranceRoute
    reason: str
    metadata: Dict[str, Any] = field(default_factory=dict)


_DIALOGUE_PHRASES = (
    "你是谁",
    "介绍一下自己",
    "介绍你自己",
    "你能做什么",
    "你会做什么",
    "你可以做什么",
    "你都会什么",
    "陪我聊聊",
    "陪我说说话",
    "和我聊聊",
    "聊聊天",
    "天气怎么样",
    "今天天气怎么样",
    "外面天气怎么样",
)
_DIALOGUE_HINTS = (
    "是谁",
    "介绍",
    "聊天",
    "聊聊",
    "天气",
    "怎么样",
    "为什么",
    "怎么",
    "可以做什么",
    "能做什么",
)
_MULTI_INTENT_CONNECTORS = (
    "然后",
    "顺便",
    "再",
    "并且",
    "同时",
)
_STATUS_PHRASES = (
    *MockSemanticBackend._STATUS_ACTIVITY_PHRASES,
    *MockSemanticBackend._STATUS_MODE_PHRASES,
    *MockSemanticBackend._STATUS_CAMERA_PHRASES,
    *MockSemanticBackend._STATUS_TARGET_PHRASES,
    *MockSemanticBackend._STATUS_HOLD_REASON_PHRASES,
    *MockSemanticBackend._STATUS_OVERVIEW_PHRASES,
)
_CONTROL_PHRASES = (
    *MockSemanticBackend._OPEN_CAMERA_PHRASES,
    *MockSemanticBackend._CLOSE_CAMERA_PHRASES,
    *MockSemanticBackend._TRACK_PHRASES,
    *MockSemanticBackend._NEGATIVE_TRACK_PHRASES,
    *MockSemanticBackend._HOLD_PHRASES,
    *MockSemanticBackend._SCAN_PHRASES,
    *MockSemanticBackend._RETURN_HOME_PHRASES,
)


class UtteranceRouter:
    """在进入控制语义层前先决定句子的顶层意图路径。"""

    def __init__(
        self,
        *,
        allow_open_dialogue: bool = True,
        reject_mixed_control_dialogue: bool = True,
        route_unknown_to_chat: bool = True,
    ):
        self.allow_open_dialogue = bool(allow_open_dialogue)
        self.reject_mixed_control_dialogue = bool(reject_mixed_control_dialogue)
        self.route_unknown_to_chat = bool(route_unknown_to_chat)

    def route(self, text: str) -> UtteranceRouteResult:
        normalized = normalize_text(text)
        if not normalized:
            return UtteranceRouteResult(
                route=UtteranceRoute.REJECTED,
                reason="empty_text",
            )

        has_control = self._looks_like_control(normalized)
        has_status = self._looks_like_status_query(normalized)
        has_dialogue = self._looks_like_dialogue(normalized)
        has_connector = any(connector in normalized for connector in _MULTI_INTENT_CONNECTORS)

        if self.reject_mixed_control_dialogue and has_connector:
            route_count = sum((has_control, has_status, has_dialogue))
            if route_count >= 2:
                return UtteranceRouteResult(
                    route=UtteranceRoute.REJECTED,
                    reason="mixed_multi_intent_utterance",
                    metadata={
                        "has_control": has_control,
                        "has_status": has_status,
                        "has_dialogue": has_dialogue,
                    },
                )

        if has_control:
            return UtteranceRouteResult(
                route=UtteranceRoute.CONTROL,
                reason="control_pattern_detected",
            )

        if has_status:
            return UtteranceRouteResult(
                route=UtteranceRoute.STATUS_QA,
                reason="status_query_detected",
            )

        if has_dialogue:
            return UtteranceRouteResult(
                route=UtteranceRoute.DIALOGUE,
                reason="dialogue_pattern_detected",
            )

        if self.allow_open_dialogue and self.route_unknown_to_chat:
            return UtteranceRouteResult(
                route=UtteranceRoute.DIALOGUE,
                reason="unknown_routed_to_dialogue",
            )

        return UtteranceRouteResult(
            route=UtteranceRoute.REJECTED,
            reason="no_supported_route",
        )

    def is_control_utterance(self, text: str) -> bool:
        return self._looks_like_control(normalize_text(text))

    def is_mixed_utterance(self, text: str) -> bool:
        normalized = normalize_text(text)
        if not normalized:
            return False
        has_control = self._looks_like_control(normalized)
        has_status = self._looks_like_status_query(normalized)
        has_dialogue = self._looks_like_dialogue(normalized)
        has_connector = any(connector in normalized for connector in _MULTI_INTENT_CONNECTORS)
        return bool(has_connector and sum((has_control, has_status, has_dialogue)) >= 2)

    def _looks_like_control(self, normalized: str) -> bool:
        if parse_command(normalized) != VoiceCommand.UNKNOWN:
            return True
        return any(phrase in normalized for phrase in _CONTROL_PHRASES)

    def _looks_like_status_query(self, normalized: str) -> bool:
        if any(phrase in normalized for phrase in _STATUS_PHRASES):
            return True
        if "摄像头" in normalized and any(token in normalized for token in ("开了吗", "开着吗", "关闭了吗")):
            return True
        if any(
            token in normalized
            for token in (
                "现在在干嘛",
                "现在在干什么",
                "现在在做什么",
                "现在在忙什么",
                "什么模式",
                "什么状态",
                "为什么停",
            )
        ):
            return True
        return False

    def _looks_like_dialogue(self, normalized: str) -> bool:
        if any(phrase in normalized for phrase in _DIALOGUE_PHRASES):
            return True
        if any(hint in normalized for hint in _DIALOGUE_HINTS):
            return True
        return False
