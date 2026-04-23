#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : json_parser.py
@Author  : Z-Teddy
@Brief   : 语义 backend 输出到 SemanticIntent 的严格 JSON 解析器
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import json
from typing import Any, Dict, Optional, Tuple

from app.llm.schema import CameraAction, IntentType, SemanticIntent, TargetMode


_QUERY_STATUS_TARGETS = {
    "activity",
    "mode",
    "camera",
    "target_visibility",
    "hold_reason",
    "overview",
}


def _normalize_source_text(source_text: str) -> str:
    return str(source_text or "").strip()


def _has_any_marker(source_text: str, markers: Tuple[str, ...]) -> bool:
    normalized = _normalize_source_text(source_text)
    if not normalized:
        return False
    return any(marker in normalized for marker in markers)


def _looks_like_status_query(source_text: str) -> bool:
    normalized = _normalize_source_text(source_text)
    if not normalized:
        return False

    question_markers = (
        "?",
        "？",
        "吗",
        "什么",
        "几",
        "怎么",
        "怎样",
        "是否",
        "有没有",
        "有看到",
        "为什么",
        "干嘛",
    )
    return any(marker in normalized for marker in question_markers)


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped

    lines = stripped.splitlines()
    if not lines:
        return stripped
    if lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _trim_to_answer_region(text: str) -> str:
    """
    llama-cli 的 chat 模式可能会回显完整 prompt。

    prompt 尾部固定使用 "输出:" 作为回答边界；如果输出里带有
    prompt 回显，只解析最后一个回答边界之后的内容，避免把 prompt
    中的示例或字段说明误当成模型答案。
    """

    for marker in ("输出:", "JSON:"):
        if marker in text:
            return text.rsplit(marker, 1)[-1]
    return text


def _extract_last_json_object(text: str) -> Optional[str]:
    candidate = _strip_code_fence(_trim_to_answer_region(text))
    objects = []
    start_index = -1
    depth = 0
    in_string = False
    escaped = False

    for index, char in enumerate(candidate):
        if start_index < 0:
            if char == "{":
                start_index = index
                depth = 1
            continue

        if escaped:
            escaped = False
            continue
        if char == "\\" and in_string:
            escaped = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == "{":
            depth += 1
            continue
        if char == "}":
            depth -= 1
            if depth == 0:
                objects.append(candidate[start_index:index + 1])
                start_index = -1

    if not objects:
        return None
    return objects[-1]


def _normalize_confidence(value: Any) -> float:
    if not isinstance(value, (int, float)):
        return 0.0
    return max(0.0, min(1.0, float(value)))


def _normalize_text_field(payload: Dict[str, Any], key: str) -> str:
    value = payload.get(key, "")
    return value.strip() if isinstance(value, str) else ""


def _field_is_nullish(payload: Dict[str, Any], key: str) -> bool:
    value = payload.get(key)
    if value is None:
        return True
    return isinstance(value, str) and value.strip().lower() in {"", "null", "none"}


def _normalize_intent_aliases(
    payload: Dict[str, Any],
    intent_type_value: str,
) -> Tuple[Dict[str, Any], str]:
    normalized_payload = dict(payload)

    if intent_type_value in {mode.value for mode in TargetMode}:
        if _field_is_nullish(normalized_payload, "target_mode"):
            normalized_payload["target_mode"] = intent_type_value
        return normalized_payload, IntentType.SET_MODE.value

    if intent_type_value in {action.value for action in CameraAction}:
        if _field_is_nullish(normalized_payload, "camera_action"):
            normalized_payload["camera_action"] = intent_type_value
        return normalized_payload, IntentType.CAMERA_CONTROL.value

    return normalized_payload, intent_type_value


def _has_conflicting_camera_actions(source_text: str) -> bool:
    normalized = _normalize_source_text(source_text)
    if not normalized:
        return False

    open_markers = ("打开摄像头", "开启摄像头", "把摄像头打开", "把摄像头开")
    close_markers = ("关闭摄像头", "关掉摄像头", "把摄像头关闭", "把摄像头关")
    has_open = any(marker in normalized for marker in open_markers)
    has_close = any(marker in normalized for marker in close_markers)
    return has_open and has_close


def _infer_expected_control(source_text: str) -> str:
    normalized = _normalize_source_text(source_text)
    if not normalized or _looks_like_status_query(normalized):
        return ""

    if _has_conflicting_camera_actions(normalized):
        return "camera_conflict"

    if _has_any_marker(
        normalized,
        (
            "不要跟着我",
            "不要跟着我了",
            "不要再跟着我",
            "别跟着我",
            "别跟着了",
            "先别跟着",
            "停止跟踪",
            "先停下",
        ),
    ):
        return "hold"

    if _has_any_marker(
        normalized,
        (
            "开始跟踪",
            "开始跟着我",
            "跟着我",
            "看着我",
            "你看着我",
        ),
    ):
        return "track"

    if _has_any_marker(normalized, ("搜索", "扫描", "找人")):
        return "scan"

    if _has_any_marker(normalized, ("回家", "回到中间", "回中", "回中间")):
        return "return_home"

    if _has_any_marker(
        normalized,
        ("打开摄像头", "开启摄像头", "把摄像头打开", "把摄像头开"),
    ):
        return "camera_open"

    if _has_any_marker(
        normalized,
        ("关闭摄像头", "关掉摄像头", "把摄像头关闭", "把摄像头关"),
    ):
        return "camera_close"

    return ""


def _intent_matches_expected_control(
    *,
    expected_control: str,
    intent_type: IntentType,
    target_mode: Optional[TargetMode],
    camera_action: Optional[CameraAction],
) -> bool:
    if not expected_control:
        return False

    if expected_control == "camera_conflict":
        return intent_type == IntentType.REJECTED

    if intent_type == IntentType.SET_MODE and target_mode is not None:
        return {
            "track": target_mode == TargetMode.TRACK,
            "hold": target_mode == TargetMode.HOLD,
            "scan": target_mode == TargetMode.SCAN,
            "return_home": target_mode == TargetMode.RETURN_HOME,
        }.get(expected_control, False)

    if intent_type == IntentType.CAMERA_CONTROL and camera_action is not None:
        return {
            "camera_open": camera_action == CameraAction.OPEN,
            "camera_close": camera_action == CameraAction.CLOSE,
        }.get(expected_control, False)

    return False


def _should_downgrade_generic_rejection(
    *,
    source_text: str,
    rejection_reason: str,
) -> bool:
    normalized_reason = str(rejection_reason or "").strip().lower()
    if normalized_reason not in {"rkllm_rejected", "llama_cpp_rejected"}:
        return False
    if _has_conflicting_camera_actions(source_text):
        return False
    if _looks_like_status_query(source_text):
        return False
    return True


def _convert_to_unknown(
    *,
    intent_type: IntentType,
    metadata: Dict[str, Any],
    downgrade_reason: str,
) -> Tuple[IntentType, Optional[TargetMode], Optional[CameraAction], str]:
    metadata["downgraded_intent_type"] = intent_type.value
    metadata["downgrade_reason"] = downgrade_reason
    return IntentType.UNKNOWN, None, None, ""


def _convert_to_query_status(
    *,
    intent_type: IntentType,
    metadata: Dict[str, Any],
    downgrade_reason: str,
) -> Tuple[IntentType, Optional[TargetMode], Optional[CameraAction], str, str]:
    metadata["downgraded_intent_type"] = intent_type.value
    metadata["downgrade_reason"] = downgrade_reason
    return IntentType.QUERY_STATUS, None, None, "", ""


def parse_semantic_json_output(
    output_text: str,
    *,
    source_text: str,
    backend_name: str,
    allow_status_query: bool,
) -> Tuple[Optional[SemanticIntent], str]:
    """
    将模型输出解析为受控 SemanticIntent。

    Returns:
        Tuple[Optional[SemanticIntent], str]:
            - 成功时返回 (SemanticIntent, "")
            - 失败时返回 (None, parse_error_reason)
    """

    json_blob = _extract_last_json_object(output_text or "")
    if json_blob is None:
        return None, "json_object_not_found"

    try:
        payload = json.loads(json_blob)
    except json.JSONDecodeError:
        return None, "invalid_json"

    if not isinstance(payload, dict):
        return None, "json_root_not_object"

    intent_type_value = _normalize_text_field(payload, "intent_type").upper()
    if not intent_type_value:
        return None, "missing_intent_type"

    payload, intent_type_value = _normalize_intent_aliases(payload, intent_type_value)

    try:
        intent_type = IntentType(intent_type_value)
    except ValueError:
        return None, "invalid_intent_type"

    reply_text = _normalize_text_field(payload, "reply_text")
    rejection_reason = _normalize_text_field(payload, "rejection_reason")
    confidence = _normalize_confidence(payload.get("confidence", 0.0))
    metadata = payload.get("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}
    metadata = dict(metadata)
    metadata["parser"] = f"{backend_name}_json"

    if _has_conflicting_camera_actions(source_text):
        metadata["safety_conflict_detected"] = True
        return (
            SemanticIntent(
                intent_type=IntentType.REJECTED,
                confidence=confidence,
                source_text=source_text,
                metadata=metadata,
                backend=backend_name,
                rejection_reason="multiple_conflicting_actions",
            ),
            "",
        )

    target_mode = None
    camera_action = None

    if intent_type == IntentType.SET_MODE:
        if not _field_is_nullish(payload, "camera_action"):
            return None, "unexpected_camera_action_for_set_mode"
        target_mode_value = _normalize_text_field(payload, "target_mode").upper()
        if not target_mode_value:
            return None, "missing_target_mode"
        try:
            target_mode = TargetMode(target_mode_value)
        except ValueError:
            return None, "invalid_target_mode"

    elif intent_type == IntentType.CAMERA_CONTROL:
        if not _field_is_nullish(payload, "target_mode"):
            return None, "unexpected_target_mode_for_camera_control"
        camera_action_value = _normalize_text_field(payload, "camera_action").upper()
        if not camera_action_value:
            return None, "missing_camera_action"
        try:
            camera_action = CameraAction(camera_action_value)
        except ValueError:
            return None, "invalid_camera_action"

    elif intent_type == IntentType.QUERY_STATUS:
        model_query_target = str(metadata.get("query_target", "")).strip().lower()
        if model_query_target in _QUERY_STATUS_TARGETS:
            metadata["model_query_target"] = model_query_target
        metadata.pop("query_target", None)

        if not allow_status_query:
            metadata["downgraded_intent_type"] = IntentType.QUERY_STATUS.value
            metadata["downgrade_reason"] = "status_query_disabled"
            intent_type = IntentType.UNKNOWN
            reply_text = ""
        elif not _looks_like_status_query(source_text):
            metadata["downgraded_intent_type"] = IntentType.QUERY_STATUS.value
            metadata["downgrade_reason"] = "non_query_text"
            intent_type = IntentType.UNKNOWN
            reply_text = ""

    else:
        # UNKNOWN / REJECTED 等非执行意图只保留高层类型，不因冗余字段直接失败。
        target_mode = None
        camera_action = None

    if intent_type == IntentType.REJECTED and not rejection_reason:
        rejection_reason = f"{backend_name}_rejected"

    expected_control = _infer_expected_control(source_text)
    if intent_type in {IntentType.SET_MODE, IntentType.CAMERA_CONTROL}:
        if allow_status_query and _looks_like_status_query(source_text):
            intent_type, target_mode, camera_action, reply_text, rejection_reason = _convert_to_query_status(
                intent_type=intent_type,
                metadata=metadata,
                downgrade_reason="query_text_non_query_intent",
            )
        elif expected_control:
            if not _intent_matches_expected_control(
                expected_control=expected_control,
                intent_type=intent_type,
                target_mode=target_mode,
                camera_action=camera_action,
            ):
                intent_type, target_mode, camera_action, reply_text = _convert_to_unknown(
                    intent_type=intent_type,
                    metadata=metadata,
                    downgrade_reason="mismatched_control_intent",
                )
        else:
            intent_type, target_mode, camera_action, reply_text = _convert_to_unknown(
                intent_type=intent_type,
                metadata=metadata,
                downgrade_reason="unrecognized_control_text",
            )

    if intent_type == IntentType.REJECTED and _should_downgrade_generic_rejection(
        source_text=source_text,
        rejection_reason=rejection_reason,
    ):
        intent_type, target_mode, camera_action, reply_text = _convert_to_unknown(
            intent_type=IntentType.REJECTED,
            metadata=metadata,
            downgrade_reason="generic_rejection_on_non_query_text",
        )
        rejection_reason = ""

    if (
        intent_type == IntentType.REJECTED
        and allow_status_query
        and _looks_like_status_query(source_text)
        and not _has_conflicting_camera_actions(source_text)
    ):
        intent_type, target_mode, camera_action, reply_text, rejection_reason = _convert_to_query_status(
            intent_type=IntentType.REJECTED,
            metadata=metadata,
            downgrade_reason="query_text_generic_rejection",
        )

    return (
        SemanticIntent(
            intent_type=intent_type,
            target_mode=target_mode,
            camera_action=camera_action,
            reply_text=reply_text,
            confidence=confidence,
            source_text=source_text,
            metadata=metadata,
            backend=backend_name,
            rejection_reason=rejection_reason,
        ),
        "",
    )
