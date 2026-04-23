#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : manager.py
@Author  : Z-Teddy
@Brief   : 自由对话管理器
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from app.dialog.memory import DialogueMemory
from app.dialog.profile import get_curated_dialogue_reply, get_curated_runtime_reply
from app.dialog.reply import DialogueReply
from app.llm.chat_backend import (
    LlamaCppDialogueBackend,
    MockDialogueBackend,
    RKLLMDialogueBackend,
)
from app.llm.llama_cpp_backend import LlamaCppBackendConfig
from app.llm.rkllm_backend import RKLLMBackendConfig


@dataclass(frozen=True)
class DialogueManagerConfig:
    backend: str = "mock"
    max_history_turns: int = 4
    history_ttl_sec: float = 180.0
    include_runtime_snapshot: bool = True
    llama_cpp: Dict[str, Any] = field(default_factory=dict)
    rkllm: Dict[str, Any] = field(default_factory=dict)


class DialogueManager:
    """统一管理自由对话 backend、记忆与运行时快照。"""

    def __init__(
        self,
        config: Optional[DialogueManagerConfig] = None,
        *,
        status_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        logger: Optional[logging.Logger] = None,
    ):
        self.config = config or DialogueManagerConfig()
        self.status_provider = status_provider
        self.logger = logger or logging.getLogger(__name__)
        self.memory = DialogueMemory(
            max_turns=self.config.max_history_turns * 2,
            ttl_sec=self.config.history_ttl_sec,
        )
        self.backend = self._build_backend()

    def generate_reply(self, text: str) -> DialogueReply:
        snapshot = self._get_runtime_snapshot() if self.config.include_runtime_snapshot else {}
        history_turns = self.memory.recent_turns()
        runtime_reply = get_curated_runtime_reply(text, snapshot)
        if runtime_reply:
            self.memory.append("user", text, metadata={"source": "voice"})
            self.memory.append(
                "assistant",
                runtime_reply,
                metadata={"backend": "runtime_status"},
            )
            return DialogueReply(
                text=runtime_reply,
                source="dialogue:runtime_status",
                metadata={
                    "history_turns": len(self.memory.recent_turns()),
                    "backend": "runtime_status",
                },
            )
        curated_reply = get_curated_dialogue_reply(text)
        if curated_reply:
            self.memory.append("user", text, metadata={"source": "voice"})
            self.memory.append(
                "assistant",
                curated_reply,
                metadata={"backend": "project_profile"},
            )
            return DialogueReply(
                text=curated_reply,
                source="dialogue:project_profile",
                metadata={
                    "history_turns": len(self.memory.recent_turns()),
                    "backend": "project_profile",
                },
            )
        backend_result = self.backend.generate_reply(
            text,
            history_turns=history_turns,
            runtime_snapshot=snapshot,
        )
        self.memory.append("user", text, metadata={"source": "voice"})
        self.memory.append(
            "assistant",
            backend_result.text,
            metadata=dict(backend_result.metadata or {}),
        )
        return DialogueReply(
            text=backend_result.text,
            source=backend_result.source,
            metadata={
                "history_turns": len(self.memory.recent_turns()),
                "backend": self.config.backend,
                **dict(backend_result.metadata or {}),
            },
        )

    def prewarm(self) -> None:
        self.backend.prewarm()

    def prewarm_dialogue_backend(self) -> None:
        self.backend.prewarm()

    def _get_runtime_snapshot(self) -> Dict[str, Any]:
        if self.status_provider is None:
            return {}
        try:
            snapshot = self.status_provider() or {}
        except Exception as exc:
            self.logger.warning("对话状态提供器调用失败: %s", exc)
            return {}
        if not isinstance(snapshot, dict):
            return {}
        return dict(snapshot)

    def _build_backend(self):
        backend_name = str(self.config.backend or "mock").strip().lower()
        if backend_name == "mock":
            return MockDialogueBackend()
        if backend_name == "llama_cpp":
            return LlamaCppDialogueBackend(
                config=LlamaCppBackendConfig.from_settings(self.config.llama_cpp),
                logger=self.logger,
            )
        if backend_name == "rkllm":
            return RKLLMDialogueBackend(
                config=RKLLMBackendConfig.from_settings(self.config.rkllm),
                logger=self.logger,
            )
        raise ValueError(f"不支持的对话后端: {backend_name!r}")
