#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : __init__.py
@Author  : Z-Teddy
@Brief   : 对话相关导出入口
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

__all__ = [
    "DialogState",
    "DialogueManager",
    "DialogueManagerConfig",
    "DialogueMemory",
    "DialogueReply",
    "DialogueTurn",
    "UtteranceRoute",
    "UtteranceRouteResult",
    "UtteranceRouter",
]


def __getattr__(name):
    """按需导出对话组件，避免基础状态类型触发完整对话/LLM 导入链。"""
    if name in {"DialogueManager", "DialogueManagerConfig"}:
        from app.dialog.manager import DialogueManager, DialogueManagerConfig

        return {
            "DialogueManager": DialogueManager,
            "DialogueManagerConfig": DialogueManagerConfig,
        }[name]

    if name in {"DialogueMemory", "DialogueTurn"}:
        from app.dialog.memory import DialogueMemory, DialogueTurn

        return {
            "DialogueMemory": DialogueMemory,
            "DialogueTurn": DialogueTurn,
        }[name]

    if name == "DialogueReply":
        from app.dialog.reply import DialogueReply

        return DialogueReply

    if name in {"UtteranceRoute", "UtteranceRouteResult", "UtteranceRouter"}:
        from app.dialog.router import UtteranceRoute, UtteranceRouteResult, UtteranceRouter

        return {
            "UtteranceRoute": UtteranceRoute,
            "UtteranceRouteResult": UtteranceRouteResult,
            "UtteranceRouter": UtteranceRouter,
        }[name]

    if name == "DialogState":
        from app.dialog.state import DialogState

        return DialogState

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
