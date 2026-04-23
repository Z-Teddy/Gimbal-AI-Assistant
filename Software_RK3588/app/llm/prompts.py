#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : prompts.py
@Author  : Z-Teddy
@Brief   : v5.0 语义理解 prompt 模板
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

PROMPT_VERSION = "v5.0-semantic-status-dev"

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
) -> str:
    """构造通用 JSON 语义 backend 的最小受控 prompt。"""

    allow_status = "true" if allow_status_query else "false"
    status_rule = (
        "QUERY_STATUS 可用于状态询问。"
        if allow_status_query
        else "QUERY_STATUS 当前不启用，不确定就 UNKNOWN。"
    )
    status_examples = ""
    status_constraints = ""
    if allow_status_query:
        status_examples = (
            "输入: 你现在在干嘛\n"
            '输出: {"intent_type":"QUERY_STATUS","target_mode":null,"camera_action":null,'
            '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{"query_target":"activity"}}\n'
            "输入: 你现在在干什么\n"
            '输出: {"intent_type":"QUERY_STATUS","target_mode":null,"camera_action":null,'
            '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{"query_target":"activity"}}\n'
            "输入: 现在是什么模式\n"
            '输出: {"intent_type":"QUERY_STATUS","target_mode":null,"camera_action":null,'
            '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{"query_target":"mode"}}\n'
            "输入: 摄像头开了吗\n"
            '输出: {"intent_type":"QUERY_STATUS","target_mode":null,"camera_action":null,'
            '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{"query_target":"camera"}}\n'
            "输入: 你有看到我吗\n"
            '输出: {"intent_type":"QUERY_STATUS","target_mode":null,"camera_action":null,'
            '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{"query_target":"target_visibility"}}\n'
            "输入: 你为什么停下来了\n"
            '输出: {"intent_type":"QUERY_STATUS","target_mode":null,"camera_action":null,'
            '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{"query_target":"hold_reason"}}\n'
        )
        status_constraints = (
            "QUERY_STATUS 特别规则: 你只负责识别查询类别，不负责编造设备当前状态。"
            "当识别为状态问答时，reply_text 置空，由本地系统填充最终回答。"
            "query_target 仅允许: activity, mode, camera, target_visibility, hold_reason, overview。\n\n"
        )
    return (
        "你是短命令分类器。任务只是分类，不执行动作。只输出一个 JSON 对象。\n\n"
        "可用字段: intent_type, target_mode, camera_action, confidence, reply_text, "
        "rejection_reason, metadata。\n"
        "未使用字段必须为 null。metadata 默认是 {}；只有 QUERY_STATUS 时，"
        "metadata 可以包含 query_target。\n"
        "intent_type 只允许是: SET_MODE, CAMERA_CONTROL, QUERY_STATUS, UNKNOWN, REJECTED。\n"
        "绝对不要输出 TRACK、HOLD、SCAN、RETURN_HOME、OPEN、CLOSE 作为 intent_type。\n"
        f"{status_rule}\n\n"
        "示例:\n"
        "输入: 跟着我\n"
        '输出: {"intent_type":"SET_MODE","target_mode":"TRACK","camera_action":null,'
        '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{}}\n'
        "输入: 不要跟着我了\n"
        '输出: {"intent_type":"SET_MODE","target_mode":"HOLD","camera_action":null,'
        '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{}}\n'
        "输入: 把摄像头打开\n"
        '输出: {"intent_type":"CAMERA_CONTROL","target_mode":null,"camera_action":"OPEN",'
        '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{}}\n'
        "输入: 把摄像头关掉\n"
        '输出: {"intent_type":"CAMERA_CONTROL","target_mode":null,"camera_action":"CLOSE",'
        '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{}}\n'
        "输入: 打开摄像头然后关闭摄像头\n"
        '输出: {"intent_type":"REJECTED","target_mode":null,"camera_action":null,'
        '"confidence":1.0,"reply_text":"","rejection_reason":"multiple_conflicting_actions",'
        '"metadata":{}}\n'
        "输入: 帮我处理一下\n"
        '输出: {"intent_type":"UNKNOWN","target_mode":null,"camera_action":null,'
        '"confidence":0.0,"reply_text":"","rejection_reason":"","metadata":{}}\n\n'
        "输入: 回家\n"
        '输出: {"intent_type":"SET_MODE","target_mode":"RETURN_HOME","camera_action":null,'
        '"confidence":1.0,"reply_text":"","rejection_reason":"","metadata":{}}\n'
        f"{status_examples}\n"
        "匹配规则: 跟着/看着/开始跟踪=>TRACK；不要跟着/别跟着/停止跟踪=>HOLD；"
        "搜索/扫描/找人=>SCAN；回家/回到中间=>RETURN_HOME；"
        "打开摄像头/摄像头开了=>OPEN；关闭摄像头/摄像头关了/关掉=>CLOSE；"
        "打开和关闭同时出现=>REJECTED；状态问答=>QUERY_STATUS；没有命中=>UNKNOWN。\n\n"
        f"{status_constraints}"
        "特别注意: “不要跟着我了” 表示停止跟随，必须输出 SET_MODE + HOLD，"
        "不是 REJECTED，也不是 UNKNOWN。短句“跟着我”必须输出 SET_MODE + TRACK。\n"
        "如果句子里同时出现“打开摄像头”和“关闭摄像头”，必须输出 REJECTED，"
        "不能擅自只选 OPEN 或 CLOSE。\n"
        "现在分类下面输入，只输出 JSON。\n"
        f"ALLOW_STATUS_QUERY: {allow_status}\n"
        f"输入: {text}\n"
        "输出:"
    )
