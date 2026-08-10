#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : prompts.py
@Author  : Z-Teddy
@Brief   : v5.0 语义理解 prompt 模板
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from app.llm.prompt_profiles import (
    PROMPT_PROFILE_QWEN15,
    PROMPT_PROFILE_QWEN2,
    resolve_prompt_profile,
)


PROMPT_VERSION = "v5.1-semantic-qwen2-compact"
QWEN15_PROMPT_VERSION = "v5.1-semantic-qwen15-plain-compact"

_PROMPT_VERSIONS = {
    PROMPT_PROFILE_QWEN15: QWEN15_PROMPT_VERSION,
    PROMPT_PROFILE_QWEN2: PROMPT_VERSION,
}

SEMANTIC_SYSTEM_PROMPT = """
你是桌面云台助手的受限语义理解层。
只允许输出高层受控 intent，不允许输出底层舵机 / PWM / PID / 串口细节。
当前阶段仅允许:
- SET_MODE(TRACK/HOLD/SCAN/RETURN_HOME)
- CAMERA_CONTROL(OPEN/CLOSE)
- QUERY_STATUS
- UNKNOWN / REJECTED
""".strip()


def build_semantic_json_prompt(
    text: str,
    *,
    allow_status_query: bool,
    prompt_profile: str = PROMPT_PROFILE_QWEN2,
) -> str:
    """按模型 family 构造适合 1024 token 板端上下文的受控 prompt。"""

    resolved_profile = resolve_prompt_profile(prompt_profile)
    if resolved_profile == PROMPT_PROFILE_QWEN15:
        return _build_qwen15_plain_prompt(
            text,
            allow_status_query=allow_status_query,
        )
    return _build_qwen2_chatml_prompt(
        text,
        allow_status_query=allow_status_query,
    )


def get_semantic_prompt_version(prompt_profile: str) -> str:
    resolved_profile = resolve_prompt_profile(prompt_profile)
    return _PROMPT_VERSIONS[resolved_profile]


def _build_qwen2_chatml_prompt(text: str, *, allow_status_query: bool) -> str:

    status_rule = (
        "问当前活动/模式/摄像头/是否看到目标/停止原因=>QUERY_STATUS；"
        "metadata.query_target 依次只能为 activity/mode/camera/target_visibility/hold_reason/overview。"
        if allow_status_query
        else "不允许 QUERY_STATUS；所有状态问题=>UNKNOWN。"
    )
    status_example = (
        '\n你现在在干嘛=>{"intent_type":"QUERY_STATUS","confidence":1,'
        '"metadata":{"query_target":"activity"}}'
        if allow_status_query
        else ""
    )
    return (
        "<|im_start|>system\n"
        "你是桌面云台的短命令分类器，不执行动作。只输出一行合法JSON，不解释。\n"
        "intent_type仅允许SET_MODE,CAMERA_CONTROL,QUERY_STATUS,UNKNOWN,REJECTED。\n"
        "SET_MODE时target_mode仅允许TRACK,HOLD,SCAN,RETURN_HOME；"
        "CAMERA_CONTROL时camera_action仅允许OPEN,CLOSE。"
        "可省略无用字段。confidence取0到1。\n"
        "规则:跟着/看着=>TRACK；不要跟着/停止跟踪=>HOLD；搜索/扫描/找人=>SCAN；"
        "回家/回中=>RETURN_HOME；打开摄像头=>OPEN；关闭摄像头=>CLOSE；"
        "同时打开和关闭=>REJECTED且rejection_reason=multiple_conflicting_actions；"
        f"{status_rule} 未命中=>UNKNOWN。\n"
        "示例:\n"
        '跟着我=>{"intent_type":"SET_MODE","target_mode":"TRACK","confidence":1}\n'
        '不要跟着我了=>{"intent_type":"SET_MODE","target_mode":"HOLD","confidence":1}\n'
        '打开摄像头=>{"intent_type":"CAMERA_CONTROL","camera_action":"OPEN","confidence":1}\n'
        '回家=>{"intent_type":"SET_MODE","target_mode":"RETURN_HOME","confidence":1}'
        f"{status_example}\n"
        "<|im_end|>\n<|im_start|>user\n"
        f"输入: {text}\n只输出JSON。"
        "<|im_end|>\n<|im_start|>assistant\nJSON:"
    )


def _build_qwen15_plain_prompt(text: str, *, allow_status_query: bool) -> str:
    status_rule = (
        "询问活动、模式、摄像头、目标或停下原因时为QUERY_STATUS。"
        if allow_status_query
        else "不允许QUERY_STATUS，所有状态问题为UNKNOWN。"
    )
    status_example = (
        "输入: 你现在在干嘛\n"
        '输出: {"intent_type":"QUERY_STATUS","confidence":1,'
        '"metadata":{"query_target":"activity"}}\n'
        if allow_status_query
        else ""
    )
    return (
        "你是桌面云台的短命令分类器，不执行动作。只输出一行JSON，不解释。\n"
        "intent_type只允许SET_MODE、CAMERA_CONTROL、QUERY_STATUS、UNKNOWN、REJECTED。\n"
        "SET_MODE的target_mode只允许TRACK、HOLD、SCAN、RETURN_HOME；"
        "CAMERA_CONTROL的camera_action只允许OPEN、CLOSE。\n"
        "规则：跟着、看着、开始追踪为TRACK；不要跟着、停止追踪、停下、待命为HOLD；"
        "搜索、扫描、找人为SCAN；回家、回中、回到原位为RETURN_HOME；"
        "打开摄像头为OPEN；关闭摄像头为CLOSE；多个冲突动作必须REJECTED；"
        f"{status_rule}其他输入为UNKNOWN。\n"
        "示例：\n"
        "输入: ��着我\n"
        '输出: {"intent_type":"SET_MODE","target_mode":"TRACK","confidence":1}\n'
        "输入: 不要跟着我了\n"
        '输出: {"intent_type":"SET_MODE","target_mode":"HOLD","confidence":1}\n'
        "输入: 打开摄像头然后关闭摄像头\n"
        '输出: {"intent_type":"REJECTED",'
        '"rejection_reason":"multiple_conflicting_actions"}\n'
        f"{status_example}"
        f"输入: {text}\n"
        "输出:"
    )


__all__ = [
    "PROMPT_VERSION",
    "QWEN15_PROMPT_VERSION",
    "SEMANTIC_SYSTEM_PROMPT",
    "build_semantic_json_prompt",
    "get_semantic_prompt_version",
]
