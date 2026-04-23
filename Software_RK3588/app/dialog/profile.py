#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : profile.py
@Author  : Z-Teddy
@Brief   : 来自 README 的项目身份与能力简介
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from __future__ import annotations

from app.llm.parser import normalize_text


PROJECT_NAME = "Gimbal-AI-Assistant"
PROJECT_IDENTITY = (
    "我是 Gimbal-AI-Assistant，一个基于 RK3588（OrangePi 5 Plus）和 STM32 的桌面级嵌入式智能体助手项目。"
    "我当前阶段是一套异构嵌入式视觉云台系统，负责视觉感知、云台控制和基础语音交互，不是笔记本电脑或手机。"
)
PROJECT_IDENTITY_SHORT = (
    "我是小派，你的智能桌面助手"
)
PROJECT_CAPABILITIES = (
    "我现在主要能做这些事：视觉跟随目标、暂停待命、扫描找目标、回中、开关摄像头，"
    "以及回答模式、摄像头状态、目标是否可见和暂停原因这类本地可验证的问题。"
)
PROJECT_CONTROL_CAPABILITY = (
    "可以。"
    "我能通过明确的语音指令控制这套设备的跟随、暂停、扫描、回中和摄像头开关，"
    "但普通闲聊不会直接触发动作。"
)


_IDENTITY_PHRASES = (
    "你是谁",
    "你是什么",
    "介绍一下自己",
    "介绍你自己",
    "你是干什么的",
    "你叫什么",
)
_CAPABILITY_PHRASES = (
    "你能做什么",
    "你会做什么",
    "你可以做什么",
    "你都会什么",
)
_STATUS_ACTIVITY_PHRASES = (
    "你现在在干嘛",
    "现在在干嘛",
    "你现在在干什么",
    "现在在干什么",
    "你现在在做什么",
    "现在在做什么",
    "你现在在忙什么",
    "现在在忙什么",
)
_STATUS_MODE_PHRASES = (
    "现在是什么模式",
    "当前是什么模式",
    "现在什么模式",
    "当前模式",
)
_STATUS_CAMERA_PHRASES = (
    "摄像头开了吗",
    "摄像头打开了吗",
    "摄像头开着吗",
    "相机开了吗",
    "相机开着吗",
)
_STATUS_TARGET_PHRASES = (
    "你有看到我吗",
    "看到我了吗",
    "现在看到我了吗",
    "有看到目标吗",
    "看到目标了吗",
)
_STATUS_HOLD_REASON_PHRASES = (
    "你为什么停下来了",
    "为什么停下来了",
    "为什么不跟着我了",
    "为什么停住了",
    "为什么不动了",
)
_STATUS_OVERVIEW_PHRASES = (
    "现在什么状态",
    "当前什么状态",
    "你现在什么状态",
)


def build_identity_reply() -> str:
    return PROJECT_IDENTITY_SHORT


def build_capability_reply() -> str:
    return PROJECT_CAPABILITIES


def build_control_capability_reply() -> str:
    return PROJECT_CONTROL_CAPABILITY


def _looks_like_control_capability_query(normalized: str) -> bool:
    if not normalized:
        return False
    if not any(keyword in normalized for keyword in ("控制", "操控")):
        return False
    if not any(target in normalized for target in ("设备", "当前设备", "这台设备", "云台", "摄像头", "相机")):
        return False
    return any(prefix in normalized for prefix in ("你能", "你能够", "你可以", "能不能", "可不可以", "会不会"))


def _normalize_mode(mode: str) -> str:
    normalized = str(mode or "").strip().lower()
    if normalized in {"track", "hold", "scan", "return_home"}:
        return normalized
    return ""


def _humanize_mode(mode: str) -> str:
    return {
        "track": "TRACK（跟随）",
        "hold": "HOLD（暂停）",
        "scan": "SCAN（扫描）",
        "return_home": "RETURN_HOME（回中）",
    }.get(_normalize_mode(mode), "UNKNOWN")


def _resolve_runtime_query_target(normalized: str) -> str:
    if not normalized:
        return ""
    if any(phrase in normalized for phrase in _STATUS_ACTIVITY_PHRASES):
        return "activity"
    if any(phrase in normalized for phrase in _STATUS_MODE_PHRASES):
        return "mode"
    if any(phrase in normalized for phrase in _STATUS_CAMERA_PHRASES):
        return "camera"
    if any(phrase in normalized for phrase in _STATUS_TARGET_PHRASES):
        return "target_visibility"
    if any(phrase in normalized for phrase in _STATUS_HOLD_REASON_PHRASES):
        return "hold_reason"
    if any(phrase in normalized for phrase in _STATUS_OVERVIEW_PHRASES):
        return "overview"
    return ""


def build_runtime_status_reply(runtime_snapshot, query_target: str) -> str:
    snapshot = dict(runtime_snapshot or {})
    mode = _normalize_mode(snapshot.get("mode"))
    mode_label = _humanize_mode(mode)
    camera_enabled = snapshot.get("camera_enabled")
    target_visible = snapshot.get("target_visible")
    hold_reason = str(snapshot.get("hold_reason", "") or "").strip()
    activity = str(snapshot.get("activity", "") or "").strip()

    if query_target == "mode":
        if not mode:
            return "当前模式暂时未知。"
        return f"当前模式是{mode_label}。"

    if query_target == "camera":
        if camera_enabled is True:
            return "摄像头当前已打开。"
        if camera_enabled is False:
            return "摄像头当前已关闭。"
        return "摄像头状态暂时未知。"

    if query_target == "target_visibility":
        if target_visible is True:
            return "当前有看到目标。"
        if target_visible is False:
            return "当前还没有看到目标。"
        return "当前没有可靠的目标可见性信息。"

    if query_target == "hold_reason":
        if hold_reason:
            return hold_reason
        if mode == "hold":
            return "当前处于暂停状态，但还没有更具体的停下原因。"
        return "当前并不在暂停状态。"

    if query_target == "activity":
        if activity:
            return activity
        if mode == "track":
            if target_visible is False:
                return "当前在跟随模式下等待重新发现目标。"
            return "当前正在跟随目标。"
        if mode == "scan":
            return "当前正在扫描寻找目标。"
        if mode == "return_home":
            return "当前正在回到中间位置。"
        if mode == "hold":
            if camera_enabled is False:
                return "当前处于暂停状态，摄像头也已经关闭。"
            return "当前处于暂停待命状态。"
        return "当前状态信息还不完整。"

    parts = []
    if mode:
        parts.append(f"模式是{mode_label}")
    if camera_enabled is True:
        parts.append("摄像头已打开")
    elif camera_enabled is False:
        parts.append("摄像头已关闭")
    if target_visible is True:
        parts.append("当前看得到目标")
    elif target_visible is False:
        parts.append("当前还没看到目标")
    if not parts:
        return "当前状态信息还不完整。"
    return "，".join(parts) + "。"


def get_curated_runtime_reply(text: str, runtime_snapshot) -> str:
    normalized = normalize_text(text)
    query_target = _resolve_runtime_query_target(normalized)
    if not query_target:
        return ""
    return build_runtime_status_reply(runtime_snapshot, query_target)


def get_curated_dialogue_reply(text: str) -> str:
    normalized = normalize_text(text)
    if not normalized:
        return ""
    if any(phrase in normalized for phrase in _IDENTITY_PHRASES):
        return build_identity_reply()
    if _looks_like_control_capability_query(normalized):
        return build_control_capability_reply()
    if any(phrase in normalized for phrase in _CAPABILITY_PHRASES):
        return build_capability_reply()
    return ""


__all__ = [
    "PROJECT_NAME",
    "PROJECT_IDENTITY",
    "PROJECT_IDENTITY_SHORT",
    "PROJECT_CAPABILITIES",
    "PROJECT_CONTROL_CAPABILITY",
    "build_identity_reply",
    "build_capability_reply",
    "build_control_capability_reply",
    "build_runtime_status_reply",
    "get_curated_dialogue_reply",
    "get_curated_runtime_reply",
]
