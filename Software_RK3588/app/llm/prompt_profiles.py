#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : prompt_profiles.py
@Author  : Z-Teddy
@Brief   : 选择 Qwen1.5 / Qwen2 对应的 RKLLM Prompt profile 并校验模型匹配关系
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from pathlib import Path


PROMPT_PROFILE_AUTO = "auto"
PROMPT_PROFILE_QWEN15 = "qwen15_plain"
PROMPT_PROFILE_QWEN2 = "qwen2_chatml"
SUPPORTED_RKLLM_PROMPT_PROFILES = frozenset(
    {
        PROMPT_PROFILE_AUTO,
        PROMPT_PROFILE_QWEN15,
        PROMPT_PROFILE_QWEN2,
    }
)


def normalize_prompt_profile(value: str) -> str:
    profile = str(value or PROMPT_PROFILE_AUTO).strip().lower()
    if profile not in SUPPORTED_RKLLM_PROMPT_PROFILES:
        supported = ", ".join(sorted(SUPPORTED_RKLLM_PROMPT_PROFILES))
        raise ValueError(f"不支持的 RKLLM prompt_profile: {value!r}；可选值: {supported}")
    return profile


def detect_model_prompt_profile(model_path: str) -> str:
    name = Path(str(model_path or "")).name.lower()
    if any(marker in name for marker in ("qwen1.5", "qwen-1.5", "qwen1_5", "qwen15")):
        return PROMPT_PROFILE_QWEN15
    if any(marker in name for marker in ("qwen2", "qwen_2", "qwen-2")):
        return PROMPT_PROFILE_QWEN2
    return ""


def resolve_prompt_profile(profile: str, model_path: str = "") -> str:
    requested = normalize_prompt_profile(profile)
    detected = detect_model_prompt_profile(model_path)
    if requested == PROMPT_PROFILE_AUTO:
        return detected or PROMPT_PROFILE_QWEN2
    if detected and detected != requested:
        raise ValueError(
            "RKLLM model_path 与 prompt_profile 不匹配: "
            f"model={model_path!r}, detected={detected!r}, configured={requested!r}"
        )
    return requested


__all__ = [
    "PROMPT_PROFILE_AUTO",
    "PROMPT_PROFILE_QWEN15",
    "PROMPT_PROFILE_QWEN2",
    "SUPPORTED_RKLLM_PROMPT_PROFILES",
    "detect_model_prompt_profile",
    "normalize_prompt_profile",
    "resolve_prompt_profile",
]
