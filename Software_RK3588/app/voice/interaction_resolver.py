#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : interaction_resolver.py
@Author  : Z-Teddy
@Brief   : 顶层语音交互解析器，负责在控制链路和自由对话链路之间分流
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import logging
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, Optional

from app.dialog.manager import DialogueManager, DialogueManagerConfig
from app.dialog.router import UtteranceRoute, UtteranceRouter
from app.voice.command_parser import VoiceCommand
from app.voice.semantic_resolver import VoiceCommandResolution, VoiceCommandResolver


@dataclass(frozen=True)
class VoiceChatConfig:
    enabled: bool = False
    backend: str = "mock"
    route_unknown_to_chat: bool = True
    max_history_turns: int = 4
    history_ttl_sec: float = 180.0
    include_runtime_snapshot: bool = True
    allow_open_dialogue: bool = True
    reject_mixed_control_dialogue: bool = True
    llama_cpp: Dict[str, Any] = field(default_factory=dict)
    rkllm: Dict[str, Any] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_voice_settings(cls, voice_settings: Optional[Dict[str, Any]]) -> "VoiceChatConfig":
        settings = dict((voice_settings or {}).get("chat", {}) or {})
        return cls(
            enabled=bool(settings.get("enabled", False)),
            backend=str(settings.get("backend", "mock")).strip().lower() or "mock",
            route_unknown_to_chat=bool(settings.get("route_unknown_to_chat", True)),
            max_history_turns=int(settings.get("max_history_turns", 4)),
            history_ttl_sec=float(settings.get("history_ttl_sec", 180.0)),
            include_runtime_snapshot=bool(settings.get("include_runtime_snapshot", True)),
            allow_open_dialogue=bool(settings.get("allow_open_dialogue", True)),
            reject_mixed_control_dialogue=bool(settings.get("reject_mixed_control_dialogue", True)),
            llama_cpp=dict(settings.get("llama_cpp", {}) or {}),
            rkllm=dict(settings.get("rkllm", {}) or {}),
            extra={key: value for key, value in settings.items() if key not in {
                "enabled",
                "backend",
                "route_unknown_to_chat",
                "max_history_turns",
                "history_ttl_sec",
                "include_runtime_snapshot",
                "allow_open_dialogue",
                "reject_mixed_control_dialogue",
                "llama_cpp",
                "rkllm",
            }},
        )


class VoiceInteractionResolver:
    """对外保持 `resolve()` 接口，但内部先做顶层路由。"""

    def __init__(
        self,
        voice_settings: Optional[Dict[str, Any]],
        *,
        status_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        logger: Optional[logging.Logger] = None,
    ):
        self.logger = logger or logging.getLogger(__name__)
        self.status_provider = status_provider
        self.control_resolver = VoiceCommandResolver.from_voice_settings(
            voice_settings,
            status_provider=status_provider,
            logger=self.logger,
        )
        self.chat_config = VoiceChatConfig.from_voice_settings(voice_settings)
        self.utterance_router = UtteranceRouter(
            allow_open_dialogue=self.chat_config.allow_open_dialogue,
            reject_mixed_control_dialogue=self.chat_config.reject_mixed_control_dialogue,
            route_unknown_to_chat=self.chat_config.route_unknown_to_chat,
        )
        self.dialogue_manager = DialogueManager(
            DialogueManagerConfig(
                backend=self.chat_config.backend,
                max_history_turns=self.chat_config.max_history_turns,
                history_ttl_sec=self.chat_config.history_ttl_sec,
                include_runtime_snapshot=self.chat_config.include_runtime_snapshot,
                llama_cpp=self.chat_config.llama_cpp,
                rkllm=self.chat_config.rkllm,
            ),
            status_provider=status_provider,
            logger=self.logger,
        )

    @classmethod
    def from_voice_settings(
        cls,
        voice_settings: Optional[Dict[str, Any]],
        *,
        status_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        logger: Optional[logging.Logger] = None,
    ) -> "VoiceInteractionResolver":
        return cls(
            voice_settings,
            status_provider=status_provider,
            logger=logger,
        )

    def resolve(self, text: str) -> VoiceCommandResolution:
        route = self.utterance_router.route(text)
        if route.route == UtteranceRoute.STATUS_QA and self.control_resolver.can_resolve_status_queries():
            return replace(
                self.control_resolver.resolve_status_query(text),
                utterance_route=route.route.value,
            )

        if not self.chat_config.enabled:
            return self.control_resolver.resolve(text)

        if route.route == UtteranceRoute.CONTROL or route.route == UtteranceRoute.STATUS_QA:
            return replace(
                self.control_resolver.resolve(text),
                utterance_route=route.route.value,
            )

        if route.route == UtteranceRoute.DIALOGUE:
            reply = self.dialogue_manager.generate_reply(text)
            return VoiceCommandResolution(
                command=VoiceCommand.UNKNOWN,
                raw_action="noop",
                status_label="DIALOGUE",
                route_source=reply.source,
                detail=route.reason,
                utterance_route=route.route.value,
                reply_text=reply.text,
                reply_source=reply.source,
            )

        return VoiceCommandResolution(
            command=VoiceCommand.UNKNOWN,
            raw_action="noop",
            status_label="REJECTED",
            route_source="utterance_router",
            detail=route.reason,
            utterance_route=route.route.value,
            reply_text="当前还不支持把控制指令和自由对话混在同一句里，请拆开再说。",
            reply_source="utterance_router",
        )

    def resolve_prewake(self, text: str) -> VoiceCommandResolution:
        return replace(
            self.control_resolver.resolve_direct_command(
                text,
                route_source="prewake_strict_command",
                detail="prewake_v4_direct_command",
            ),
            utterance_route=UtteranceRoute.CONTROL.value,
        )

    def resolve_wake_session(self, text: str) -> VoiceCommandResolution:
        route = self.utterance_router.route(text)

        if route.route == UtteranceRoute.REJECTED:
            return VoiceCommandResolution(
                command=VoiceCommand.UNKNOWN,
                raw_action="noop",
                status_label="REJECTED",
                route_source="utterance_router",
                detail=route.reason,
                utterance_route=route.route.value,
                reply_text="当前还不支持把控制指令和自由对话混在同一句里，请拆开再说。",
                reply_source="utterance_router",
            )

        if route.route == UtteranceRoute.CONTROL:
            return replace(
                self.control_resolver.resolve_direct_command(
                    text,
                    route_source="wake_session_strict_command",
                    detail="wake_session_direct_command",
                ),
                utterance_route=route.route.value,
            )

        reply = self.dialogue_manager.generate_reply(text)
        return VoiceCommandResolution(
            command=VoiceCommand.UNKNOWN,
            raw_action="noop",
            status_label="DIALOGUE",
            route_source=reply.source,
            detail=route.reason or "wake_session_dialogue",
            utterance_route=UtteranceRoute.DIALOGUE.value,
            reply_text=reply.text,
            reply_source=reply.source,
        )

    def prewarm(self) -> None:
        self.control_resolver.prewarm()
        self.dialogue_manager.prewarm()

    def prewarm_dialogue(self) -> None:
        self.dialogue_manager.prewarm_dialogue_backend()
