#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : chat_prompts.py
@Author  : Z-Teddy
@Brief   : 自由对话 prompt 模板
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import re
from typing import Any, Dict, Iterable

from app.dialog.profile import PROJECT_CAPABILITIES, PROJECT_IDENTITY, PROJECT_NAME

CHAT_PROMPT_VERSION = "v5.2-dialogue-rkllm-fast"


def _clip_text(text: Any, *, limit: int = 28) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return "-"
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[:limit]}..."


def _format_runtime_snapshot(runtime_snapshot: Dict[str, Any]) -> str:
    snapshot = dict(runtime_snapshot or {})
    camera_enabled = snapshot.get("camera_enabled")
    target_visible = snapshot.get("target_visible")
    camera_label = "on" if camera_enabled is True else ("off" if camera_enabled is False else "unk")
    target_label = "yes" if target_visible is True else ("no" if target_visible is False else "unk")
    return (
        f"mode={snapshot.get('mode', 'unknown')};"
        f"camera={camera_label};"
        f"target={target_label};"
        f"activity={_clip_text(snapshot.get('activity', '-'))};"
        f"hold={_clip_text(snapshot.get('hold_reason', '-'), limit=18)}"
    )


def _format_history(history_turns: Iterable[Any]) -> str:
    lines = []
    turns = list(history_turns or ())[-2:]
    for turn in turns:
        role = getattr(turn, "role", "unknown")
        text = _clip_text(getattr(turn, "text", ""), limit=24)
        if not text:
            continue
        role_label = "U" if role == "user" else "A"
        lines.append(f"{role_label}:{text}")
    return " | ".join(lines) if lines else "-"


def build_dialogue_prompt(
    text: str,
    *,
    history_turns: Iterable[Any],
    runtime_snapshot: Dict[str, Any],
) -> str:
    """构造自由对话 prompt。"""

    return (
        f"你是{PROJECT_NAME}，不是手机、电脑或云端助手。\n"
        f"身份:{PROJECT_IDENTITY}\n"
        f"能力:{PROJECT_CAPABILITIES}\n"
        "规则:只用中文简短回答，优先1句，最多2句；"
        "不要说自己刚执行了硬件动作；"
        "状态相关内容只能依据SNAPSHOT，不知道就直说；"
        "只输出回答正文。\n"
        f"V={CHAT_PROMPT_VERSION}\n"
        f"SNAPSHOT:{_format_runtime_snapshot(runtime_snapshot)}\n"
        f"HISTORY:{_format_history(history_turns)}\n"
        f"SOURCE_TEXT: {text}\n"
        f"输入: {text}\n"
        f"USER:{_clip_text(text, limit=48)}\n"
        "答:"
    )
