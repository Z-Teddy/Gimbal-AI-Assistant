#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : __init__.py
@Author  : Z-Teddy
@Brief   : v5.0 语义理解后端导出入口
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

__all__ = [
    "CameraAction",
    "IntentType",
    "LlamaCppBackendConfig",
    "LlamaCppSemanticBackend",
    "MockSemanticBackend",
    "RKLLMBackendConfig",
    "RKLLMSemanticBackend",
    "RKLLMRuntimeSession",
    "SemanticBackend",
    "SemanticBackendOptions",
    "SemanticIntent",
    "TargetMode",
]


def __getattr__(name):
    if name in {"SemanticBackend", "SemanticBackendOptions"}:
        from app.llm.base import SemanticBackend, SemanticBackendOptions

        return {
            "SemanticBackend": SemanticBackend,
            "SemanticBackendOptions": SemanticBackendOptions,
        }[name]

    if name in {"MockSemanticBackend"}:
        from app.llm.mock_backend import MockSemanticBackend

        return {
            "MockSemanticBackend": MockSemanticBackend,
        }[name]

    if name in {"LlamaCppBackendConfig", "LlamaCppSemanticBackend"}:
        from app.llm.llama_cpp_backend import LlamaCppBackendConfig, LlamaCppSemanticBackend

        return {
            "LlamaCppBackendConfig": LlamaCppBackendConfig,
            "LlamaCppSemanticBackend": LlamaCppSemanticBackend,
        }[name]

    if name in {"RKLLMBackendConfig", "RKLLMSemanticBackend", "RKLLMRuntimeSession"}:
        from app.llm.rkllm_backend import (
            RKLLMBackendConfig,
            RKLLMSemanticBackend,
            RKLLMRuntimeSession,
        )

        return {
            "RKLLMBackendConfig": RKLLMBackendConfig,
            "RKLLMSemanticBackend": RKLLMSemanticBackend,
            "RKLLMRuntimeSession": RKLLMRuntimeSession,
        }[name]

    if name in {"CameraAction", "IntentType", "SemanticIntent", "TargetMode"}:
        from app.llm.schema import CameraAction, IntentType, SemanticIntent, TargetMode

        return {
            "CameraAction": CameraAction,
            "IntentType": IntentType,
            "SemanticIntent": SemanticIntent,
            "TargetMode": TargetMode,
        }[name]

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
