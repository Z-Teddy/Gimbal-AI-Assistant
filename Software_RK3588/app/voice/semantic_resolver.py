#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : semantic_resolver.py
@Author  : Z-Teddy
@Brief   : 语音 ASR 文本到受控命令的桥接解析层
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import logging
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Callable, Dict, Optional

from app.dialog.state import DialogState
from app.llm.base import SemanticBackendOptions
from app.llm.llama_cpp_backend import LlamaCppBackendConfig, LlamaCppSemanticBackend
from app.llm.mock_backend import MockSemanticBackend
from app.llm.rkllm_backend import RKLLMBackendConfig, RKLLMSemanticBackend
from app.llm.schema import IntentType, SemanticIntent
from app.skills.actions import SkillRouteResult
from app.skills.router import SkillRouter
from app.voice.command_parser import VoiceCommand, parse_command
from app.voice.dispatcher import dispatch_command


class VoiceSemanticMode(str, Enum):
    STRICT_COMMAND = "strict_command"
    SEMANTIC_FALLBACK = "semantic_fallback"
    SEMANTIC_ONLY = "semantic_only"


@dataclass(frozen=True)
class VoiceSemanticConfig:
    enabled: bool = False
    mode: VoiceSemanticMode = VoiceSemanticMode.STRICT_COMMAND
    backend: str = "mock"
    allow_status_query: bool = False
    reject_unknown: bool = True
    log_intents: bool = True
    llama_cpp: Dict[str, Any] = field(default_factory=dict)
    rkllm: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_voice_settings(cls, voice_settings: Optional[Dict[str, Any]]) -> "VoiceSemanticConfig":
        settings = dict((voice_settings or {}).get("semantic", {}) or {})
        mode_value = str(settings.get("mode", VoiceSemanticMode.STRICT_COMMAND.value))
        try:
            mode = VoiceSemanticMode(mode_value)
        except ValueError as exc:
            raise ValueError(f"不支持的 voice.semantic.mode: {mode_value!r}") from exc

        return cls(
            enabled=bool(settings.get("enabled", False)),
            mode=mode,
            backend=str(settings.get("backend", "mock")),
            allow_status_query=bool(settings.get("allow_status_query", False)),
            reject_unknown=bool(settings.get("reject_unknown", True)),
            log_intents=bool(settings.get("log_intents", True)),
            llama_cpp=dict(settings.get("llama_cpp", {}) or {}),
            rkllm=dict(settings.get("rkllm", {}) or {}),
        )


@dataclass(frozen=True)
class VoiceCommandResolution:
    command: VoiceCommand
    raw_action: str
    status_label: str
    route_source: str
    intent: Optional[SemanticIntent] = None
    route: Optional[SkillRouteResult] = None
    detail: str = ""
    fallback_used: bool = False
    utterance_route: str = ""
    reply_text: str = ""
    reply_source: str = ""


@dataclass
class RuntimeStatusSnapshot:
    mode: str = ""
    camera_enabled: Optional[bool] = None
    target_visible: Optional[bool] = None
    hold_reason: str = ""
    activity: str = ""
    last_update_source: str = ""


class VoiceCommandResolver:
    """统一管理 strict command / semantic fallback / semantic only 三种解析模式。"""

    def __init__(
        self,
        semantic_config: Optional[VoiceSemanticConfig] = None,
        *,
        status_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        logger: Optional[logging.Logger] = None,
    ):
        self.semantic_config = semantic_config or VoiceSemanticConfig()
        self.status_provider = status_provider
        self.logger = logger or logging.getLogger(__name__)
        self.dialog_state = DialogState()
        self.router = SkillRouter()
        self.backend = None
        self.runtime_status = RuntimeStatusSnapshot()

        if self.semantic_config.enabled and self.semantic_config.mode != VoiceSemanticMode.STRICT_COMMAND:
            self.backend = self._build_backend()

    @classmethod
    def from_voice_settings(
        cls,
        voice_settings: Optional[Dict[str, Any]],
        *,
        status_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        logger: Optional[logging.Logger] = None,
    ) -> "VoiceCommandResolver":
        return cls(
            semantic_config=VoiceSemanticConfig.from_voice_settings(voice_settings),
            status_provider=status_provider,
            logger=logger,
        )

    def resolve(self, text: str) -> VoiceCommandResolution:
        if (
            not self.semantic_config.enabled
            or self.semantic_config.mode == VoiceSemanticMode.STRICT_COMMAND
        ):
            return self._resolve_legacy(
                text,
                route_source=VoiceSemanticMode.STRICT_COMMAND.value,
            )

        intent = self.backend.infer_intent(text, dialog_state=self.dialog_state)
        route = self.router.route(intent)
        if route.accepted and intent.intent_type == IntentType.QUERY_STATUS:
            intent, route = self._hydrate_status_query(text, intent, route)
        self.dialog_state.remember(text, intent)
        self._log_semantic_result(text, intent, route)

        if route.accepted and route.action.voice_command is not None:
            resolution = VoiceCommandResolution(
                command=route.action.voice_command,
                raw_action=route.action.runtime_action,
                status_label=route.action.voice_command.value,
                route_source="semantic_direct",
                intent=intent,
                route=route,
                detail=route.reason,
                reply_text=route.action.reply_text or intent.reply_text,
                reply_source=intent.backend,
            )
            self._observe_resolution(resolution)
            self._log_semantic_output(resolution)
            return resolution

        if route.accepted:
            resolution = VoiceCommandResolution(
                command=VoiceCommand.UNKNOWN,
                raw_action=route.action.runtime_action,
                status_label=intent.intent_type.value,
                route_source="semantic_placeholder",
                intent=intent,
                route=route,
                detail=route.reason,
                reply_text=route.action.reply_text or intent.reply_text,
                reply_source=intent.backend,
            )
            self._observe_resolution(resolution)
            self._log_semantic_output(resolution)
            return resolution

        if (
            self.semantic_config.mode == VoiceSemanticMode.SEMANTIC_FALLBACK
            and intent.intent_type == IntentType.UNKNOWN
        ):
            legacy = self._resolve_legacy(
                text,
                route_source="semantic_fallback",
                intent=intent,
                route=route,
                detail="semantic_unknown_then_legacy_command_parser",
                fallback_used=True,
            )
            if legacy.command != VoiceCommand.UNKNOWN:
                self.logger.info(
                    "语义链路未产生命令，回退旧命令词: text=%s legacy_cmd=%s",
                    text,
                    legacy.command.value,
                )
                self._log_semantic_output(legacy)
                self._observe_resolution(legacy)
                return legacy

        if intent.intent_type == IntentType.REJECTED:
            self.logger.warning(
                "语义链路拒绝执行且不会 fallback: text=%s reason=%s",
                text,
                intent.rejection_reason or route.reason or "-",
            )

        resolution = VoiceCommandResolution(
            command=VoiceCommand.UNKNOWN,
            raw_action="noop",
            status_label=intent.intent_type.value,
            route_source="semantic_noop",
            intent=intent,
            route=route,
            detail=route.reason,
            reply_text=route.action.reply_text or intent.reply_text,
            reply_source=intent.backend,
        )
        self._observe_resolution(resolution)
        self._log_semantic_output(resolution)
        return resolution

    def resolve_direct_command(
        self,
        text: str,
        *,
        route_source: str = "strict_command",
        detail: str = "legacy_command_parser",
    ) -> VoiceCommandResolution:
        resolution = self._resolve_legacy(
            text,
            route_source=route_source,
            detail=detail,
        )
        self._observe_resolution(resolution)
        return resolution

    def can_resolve_status_queries(self) -> bool:
        return bool(self.semantic_config.allow_status_query)

    def resolve_status_query(self, text: str) -> VoiceCommandResolution:
        """顶层已经判定为状态问答时，直接走本地状态快照。"""
        if not self.can_resolve_status_queries():
            return self.resolve(text)

        intent = SemanticIntent(
            intent_type=IntentType.QUERY_STATUS,
            confidence=1.0,
            source_text=text,
            metadata={"route_hint": "status_query_local"},
            backend="status_query_local",
        )
        route = self.router.route(intent)
        intent, route = self._hydrate_status_query(text, intent, route)
        self.dialog_state.remember(text, intent)
        self._log_semantic_result(text, intent, route)

        resolution = VoiceCommandResolution(
            command=VoiceCommand.UNKNOWN,
            raw_action=route.action.runtime_action,
            status_label=intent.intent_type.value,
            route_source="status_query_local",
            intent=intent,
            route=route,
            detail="status_query_local_short_circuit",
            reply_text=route.action.reply_text or intent.reply_text,
            reply_source=intent.backend,
        )
        self._observe_resolution(resolution)
        self._log_semantic_output(resolution)
        return resolution

    def prewarm(self) -> None:
        """预热真实语义 backend，减少首条命令的冷启动延迟。"""
        if self.backend is None:
            return
        try:
            self.backend.prewarm()
        except Exception as exc:
            self.logger.warning("语义 backend 预热失败: %s", exc)

    def _build_backend(self):
        backend_name = self.semantic_config.backend.strip().lower()
        options = SemanticBackendOptions(
            allow_status_query=self.semantic_config.allow_status_query,
            reject_unknown=self.semantic_config.reject_unknown,
        )
        if backend_name == "mock":
            return MockSemanticBackend(options=options)

        if backend_name == "llama_cpp":
            return LlamaCppSemanticBackend(
                config=LlamaCppBackendConfig.from_settings(self.semantic_config.llama_cpp),
                options=options,
                logger=self.logger,
            )

        if backend_name == "rkllm":
            return RKLLMSemanticBackend(
                config=RKLLMBackendConfig.from_settings(self.semantic_config.rkllm),
                options=options,
                logger=self.logger,
            )

        raise ValueError(f"不支持的语义后端: {backend_name!r}")

    def _resolve_legacy(
        self,
        text: str,
        *,
        route_source: str,
        intent: Optional[SemanticIntent] = None,
        route: Optional[SkillRouteResult] = None,
        detail: str = "legacy_command_parser",
        fallback_used: bool = False,
    ) -> VoiceCommandResolution:
        command = parse_command(text)
        return VoiceCommandResolution(
            command=command,
            raw_action=dispatch_command(command),
            status_label=command.value,
            route_source=route_source,
            intent=intent,
            route=route,
            detail=detail,
            fallback_used=fallback_used,
        )

    def _log_semantic_result(
        self,
        text: str,
        intent: SemanticIntent,
        route: SkillRouteResult,
    ) -> None:
        if not self.semantic_config.log_intents:
            return

        self.logger.info("语义解析结果: text=%s intent=%s", text, intent)
        self.logger.info("技能路由结果: text=%s route=%s", text, route)

        if intent.intent_type in {IntentType.UNKNOWN, IntentType.REJECTED}:
            self.logger.warning(
                "语义链路未执行动作: text=%s intent_type=%s reason=%s",
                text,
                intent.intent_type.value,
                intent.rejection_reason or route.reason or "-",
            )
        elif intent.intent_type == IntentType.QUERY_STATUS:
            self.logger.info(
                "语义链路识别为 QUERY_STATUS 占位接口：当前仅记录，不触发 runtime 控制。"
            )

    def _log_semantic_output(self, resolution: VoiceCommandResolution) -> None:
        if not self.semantic_config.log_intents:
            return

        self.logger.info(
            "语义链路输出: source=%s status=%s cmd=%s action=%s fallback=%s detail=%s",
            resolution.route_source,
            resolution.status_label,
            resolution.command.value,
            resolution.raw_action,
            resolution.fallback_used,
            resolution.detail,
        )

    def _hydrate_status_query(
        self,
        text: str,
        intent: SemanticIntent,
        route: SkillRouteResult,
    ):
        query_target = self._resolve_query_target(intent, text)
        reply_text = self._render_status_reply(query_target)
        intent_metadata = dict(intent.metadata or {})
        if query_target:
            intent_metadata["query_target"] = query_target
        hydrated_intent = replace(
            intent,
            reply_text=reply_text,
            metadata=intent_metadata,
        )
        action_metadata = dict(route.action.metadata or {})
        if query_target:
            action_metadata["query_target"] = query_target
        hydrated_route = replace(
            route,
            action=replace(
                route.action,
                reply_text=reply_text,
                detail="query_status_resolved",
                metadata=action_metadata,
            ),
            reason="query_status_resolved",
        )
        return hydrated_intent, hydrated_route

    def _resolve_query_target(self, intent: SemanticIntent, text: str) -> str:
        metadata = dict(intent.metadata or {})
        query_target = str(metadata.get("query_target", "")).strip().lower()
        if query_target:
            return query_target

        normalized = text.strip()
        if "摄像头" in normalized or "相机" in normalized:
            return "camera"
        if "模式" in normalized or "跟着" in normalized:
            return "mode"
        if "看到我" in normalized or "看到目标" in normalized or "有目标" in normalized:
            return "target_visibility"
        if "为什么停" in normalized or "为什么不跟" in normalized:
            return "hold_reason"
        if any(token in normalized for token in ("干嘛", "干什么", "做什么", "忙什么")):
            return "activity"
        return "overview"

    def _render_status_reply(self, query_target: str) -> str:
        snapshot = self._get_status_snapshot()
        mode_label = self._humanize_mode(snapshot.mode)

        if query_target == "mode":
            if not snapshot.mode:
                return "当前模式暂时未知。"
            return f"当前模式是{mode_label}。"

        if query_target == "camera":
            if snapshot.camera_enabled is True:
                return "摄像头当前已打开。"
            if snapshot.camera_enabled is False:
                return "摄像头当前已关闭。"
            return "摄像头状态暂时未知。"

        if query_target == "target_visibility":
            if snapshot.target_visible is True:
                return "当前有看到目标。"
            if snapshot.target_visible is False:
                return "当前还没有看到目标。"
            return "当前没有可靠的目标可见性信息。"

        if query_target == "hold_reason":
            if snapshot.hold_reason:
                return snapshot.hold_reason
            if snapshot.mode.lower() == "hold":
                return "当前处于暂停状态，但没有更具体的停下原因。"
            return "当前并不在暂停状态。"

        if query_target == "activity":
            if snapshot.activity:
                return snapshot.activity
            if snapshot.mode.lower() == "track":
                if snapshot.target_visible is False:
                    return "当前在跟随模式下等待重新发现目标。"
                return "当前正在跟随目标。"
            if snapshot.mode.lower() == "scan":
                return "当前正在扫描寻找目标。"
            if snapshot.mode.lower() == "return_home":
                return "当前正在回到中间位置。"
            if snapshot.mode.lower() == "hold":
                if snapshot.camera_enabled is False:
                    return "当前处于暂停状态，摄像头也已经关闭。"
                return "当前处于暂停待命状态。"
            return "当前状态信息还不完整。"

        parts = []
        if snapshot.mode:
            parts.append(f"模式是{mode_label}")
        if snapshot.camera_enabled is True:
            parts.append("摄像头已打开")
        elif snapshot.camera_enabled is False:
            parts.append("摄像头已关闭")
        if snapshot.target_visible is True:
            parts.append("当前看得到目标")
        elif snapshot.target_visible is False:
            parts.append("当前还没看到目标")
        if not parts:
            return "当前状态信息还不完整。"
        return "，".join(parts) + "。"

    def _get_status_snapshot(self) -> RuntimeStatusSnapshot:
        snapshot = RuntimeStatusSnapshot(
            mode=self.runtime_status.mode,
            camera_enabled=self.runtime_status.camera_enabled,
            target_visible=self.runtime_status.target_visible,
            hold_reason=self.runtime_status.hold_reason,
            activity=self.runtime_status.activity,
            last_update_source=self.runtime_status.last_update_source,
        )

        if self.status_provider is None:
            return snapshot

        try:
            provider_snapshot = self.status_provider() or {}
        except Exception as exc:
            self.logger.warning("状态提供器调用失败: %s", exc)
            return snapshot

        if not isinstance(provider_snapshot, dict):
            return snapshot

        mode = self._normalize_mode(provider_snapshot.get("mode"))
        if mode:
            snapshot.mode = mode

        if isinstance(provider_snapshot.get("camera_enabled"), bool):
            snapshot.camera_enabled = provider_snapshot.get("camera_enabled")

        if isinstance(provider_snapshot.get("target_visible"), bool):
            snapshot.target_visible = provider_snapshot.get("target_visible")

        hold_reason = provider_snapshot.get("hold_reason")
        if isinstance(hold_reason, str) and hold_reason.strip():
            snapshot.hold_reason = hold_reason.strip()

        activity = provider_snapshot.get("activity")
        if isinstance(activity, str) and activity.strip():
            snapshot.activity = activity.strip()

        source = provider_snapshot.get("last_update_source")
        if isinstance(source, str) and source.strip():
            snapshot.last_update_source = source.strip()

        return snapshot

    def _observe_resolution(self, resolution: VoiceCommandResolution) -> None:
        command = resolution.command
        if command == VoiceCommand.TRACK:
            self.runtime_status.mode = "track"
            self.runtime_status.activity = "当前正在跟随目标。"
            self.runtime_status.hold_reason = ""
        elif command == VoiceCommand.HOLD:
            self.runtime_status.mode = "hold"
            self.runtime_status.activity = "当前处于暂停待命状态。"
            self.runtime_status.hold_reason = self._derive_hold_reason(resolution)
        elif command == VoiceCommand.SCAN:
            self.runtime_status.mode = "scan"
            self.runtime_status.activity = "当前正在扫描寻找目标。"
            self.runtime_status.hold_reason = ""
        elif command == VoiceCommand.HOME:
            self.runtime_status.mode = "return_home"
            self.runtime_status.activity = "当前正在回到中间位置。"
            self.runtime_status.hold_reason = ""
        elif command == VoiceCommand.OPEN_CAMERA:
            self.runtime_status.camera_enabled = True
        elif command == VoiceCommand.CLOSE_CAMERA:
            self.runtime_status.camera_enabled = False

        self.runtime_status.last_update_source = resolution.route_source

    def _derive_hold_reason(self, resolution: VoiceCommandResolution) -> str:
        text = ""
        if resolution.intent is not None:
            text = resolution.intent.source_text
        if any(keyword in text for keyword in ("不要跟着", "别跟着", "停止跟踪", "停下", "别动")):
            return "因为你刚才要求我停止跟随。"
        if resolution.fallback_used:
            return "因为语义链路没有形成可执行动作，回退到了旧命令控制。"
        return "因为最近一条控制命令要求暂停。"

    def _normalize_mode(self, value: Any) -> str:
        if not isinstance(value, str):
            return ""
        normalized = value.strip().lower()
        if normalized in {"track", "hold", "scan", "return_home"}:
            return normalized
        return ""

    def _humanize_mode(self, mode: str) -> str:
        normalized = self._normalize_mode(mode)
        return {
            "track": "TRACK（跟随）",
            "hold": "HOLD（暂停）",
            "scan": "SCAN（扫描）",
            "return_home": "RETURN_HOME（回中）",
        }.get(normalized, "UNKNOWN")
