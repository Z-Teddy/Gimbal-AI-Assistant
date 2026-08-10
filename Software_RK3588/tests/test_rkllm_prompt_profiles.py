#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : test_rkllm_prompt_profiles.py
@Author  : Z-Teddy
@Brief   : 验证 Qwen1.5 / Qwen2 Prompt profile、配置路由与 RKLLM backend 兼容性
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.llm.chat_prompts import (
    QWEN15_CHAT_PROMPT_VERSION,
    build_dialogue_prompt,
    get_dialogue_prompt_version,
)
from app.llm.prompt_profiles import (
    PROMPT_PROFILE_QWEN15,
    PROMPT_PROFILE_QWEN2,
    detect_model_prompt_profile,
    resolve_prompt_profile,
)
from app.llm.prompts import (
    PROMPT_VERSION,
    QWEN15_PROMPT_VERSION,
    build_semantic_json_prompt,
    get_semantic_prompt_version,
)
from app.llm.rkllm_backend import RKLLMBackendConfig
from app.llm.rkllm_backend import RKLLMSemanticBackend
from app.llm.chat_backend import RKLLMDialogueBackend, sanitize_dialogue_output
from app.llm.schema import IntentType, TargetMode
from app.settings import load_settings


class RKLLMPromptProfilesTest(unittest.TestCase):
    def test_auto_detects_supported_model_families(self):
        self.assertEqual(
            detect_model_prompt_profile("models/Qwen1.5-0.5B-w8a8-rk3588.rkllm"),
            PROMPT_PROFILE_QWEN15,
        )
        self.assertEqual(
            detect_model_prompt_profile("models/Qwen2-0.5B-Instruct-w8a8.rkllm"),
            PROMPT_PROFILE_QWEN2,
        )
        self.assertEqual(
            resolve_prompt_profile("auto", "models/Qwen1.5-0.5B.rkllm"),
            PROMPT_PROFILE_QWEN15,
        )

    def test_explicit_model_profile_mismatch_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "model_path 与 prompt_profile 不匹配"):
            resolve_prompt_profile(
                PROMPT_PROFILE_QWEN2,
                "models/Qwen1.5-0.5B-w8a8-rk3588.rkllm",
            )
        config = RKLLMBackendConfig(
            enabled=True,
            model_path="models/Qwen2-0.5B-Instruct.rkllm",
            prompt_profile=PROMPT_PROFILE_QWEN15,
        )
        with self.assertRaisesRegex(ValueError, "model_path 与 prompt_profile 不匹配"):
            _ = config.resolved_prompt_profile

    def test_semantic_profiles_use_distinct_model_formats(self):
        qwen2_prompt = build_semantic_json_prompt(
            "跟着我",
            allow_status_query=True,
            prompt_profile=PROMPT_PROFILE_QWEN2,
        )
        qwen15_prompt = build_semantic_json_prompt(
            "跟着我",
            allow_status_query=True,
            prompt_profile=PROMPT_PROFILE_QWEN15,
        )
        self.assertIn("<|im_start|>system", qwen2_prompt)
        self.assertIn("JSON:", qwen2_prompt)
        self.assertNotIn("<|im_start|>", qwen15_prompt)
        self.assertTrue(qwen15_prompt.endswith("输入: 跟着我\n输出:"))
        self.assertLess(len(qwen15_prompt), 1024)
        self.assertLess(len(qwen2_prompt), 1200)
        self.assertEqual(get_semantic_prompt_version(PROMPT_PROFILE_QWEN2), PROMPT_VERSION)
        self.assertEqual(
            get_semantic_prompt_version(PROMPT_PROFILE_QWEN15),
            QWEN15_PROMPT_VERSION,
        )

    def test_qwen15_status_disabled_prompt_does_not_enable_query_example(self):
        prompt = build_semantic_json_prompt(
            "现在什么模式",
            allow_status_query=False,
            prompt_profile=PROMPT_PROFILE_QWEN15,
        )
        self.assertIn("不允许QUERY_STATUS", prompt)
        self.assertNotIn('"query_target":"activity"', prompt)

    def test_dialogue_profiles_use_distinct_formats(self):
        snapshot = {
            "mode": "hold",
            "camera_enabled": False,
            "target_visible": False,
            "activity": "暂停待命",
            "hold_reason": "等待指令",
        }
        history = [SimpleNamespace(role="user", text="我叫小李")]
        qwen2_prompt = build_dialogue_prompt(
            "你还记得我吗",
            history_turns=history,
            runtime_snapshot=snapshot,
            prompt_profile=PROMPT_PROFILE_QWEN2,
        )
        qwen15_prompt = build_dialogue_prompt(
            "你还记得我吗",
            history_turns=history,
            runtime_snapshot=snapshot,
            prompt_profile=PROMPT_PROFILE_QWEN15,
        )
        self.assertIn("SNAPSHOT:mode=hold", qwen2_prompt)
        self.assertIn("设备状态：模式=hold，摄像头=已关闭", qwen15_prompt)
        self.assertIn("最近对话：用户：我叫小李", qwen15_prompt)
        self.assertTrue(qwen15_prompt.endswith("用户：你还记得我吗\n助手："))
        self.assertEqual(
            get_dialogue_prompt_version(PROMPT_PROFILE_QWEN15),
            QWEN15_CHAT_PROMPT_VERSION,
        )

    def test_dialogue_sanitizer_stops_qwen15_user_turn_continuation(self):
        raw = "我是桌面智能体助手。 用户：你有什么功能？\n助手：我还能继续回答。"
        self.assertEqual(sanitize_dialogue_output(raw), "我是桌面智能体助手。")
        self.assertEqual(
            sanitize_dialogue_output("用户：介绍一下自己\n助手：我是桌面智能体助手。"),
            "我是桌面智能体助手。",
        )

    def test_qwen15_and_qwen2_configs_load_as_complete_pairs(self):
        qwen2 = load_settings(ROOT / "configs" / "runtime_voice.yaml")
        qwen15 = load_settings(ROOT / "configs" / "runtime_voice_qwen15.yaml")
        qwen15_dialogue = load_settings(
            ROOT / "configs" / "runtime_voice_dialog_qwen15.yaml"
        )

        qwen2_semantic = qwen2["voice"]["semantic"]["rkllm"]
        self.assertIn("Qwen2-0.5B-Instruct", qwen2_semantic["model_path"])
        self.assertFalse(Path(qwen2_semantic["model_path"]).is_absolute())
        self.assertEqual(qwen2_semantic["prompt_profile"], PROMPT_PROFILE_QWEN2)

        qwen15_semantic = qwen15["voice"]["semantic"]["rkllm"]
        self.assertIn("Qwen1.5-0.5B", qwen15_semantic["model_path"])
        self.assertFalse(Path(qwen15_semantic["model_path"]).is_absolute())
        self.assertEqual(qwen15_semantic["prompt_profile"], PROMPT_PROFILE_QWEN15)

        qwen15_dialogue_semantic = qwen15_dialogue["voice"]["semantic"]["rkllm"]
        qwen15_dialogue_chat = qwen15_dialogue["voice"]["chat"]["rkllm"]
        self.assertEqual(
            qwen15_dialogue_semantic["prompt_profile"],
            PROMPT_PROFILE_QWEN15,
        )
        self.assertEqual(qwen15_dialogue_chat["prompt_profile"], PROMPT_PROFILE_QWEN15)
        self.assertEqual(
            qwen15_dialogue_semantic["model_path"],
            qwen15_dialogue_chat["model_path"],
        )

    def test_semantic_backend_applies_qwen15_profile_and_version(self):
        backend = RKLLMSemanticBackend(
            config=RKLLMBackendConfig(
                enabled=True,
                model_path="models/Qwen1.5-0.5B.rkllm",
                prompt_profile=PROMPT_PROFILE_QWEN15,
                fallback_to_mock=False,
            )
        )
        backend.runtime.generate = Mock(
            return_value=(
                '{"intent_type":"SET_MODE","target_mode":"TRACK","confidence":1}',
                "",
            )
        )
        intent = backend.infer_intent("跟着我")
        prompt = backend.runtime.generate.call_args.args[0]
        prompt_version = backend.runtime.generate.call_args.kwargs["prompt_version"]
        self.assertEqual(intent.intent_type, IntentType.SET_MODE)
        self.assertEqual(intent.target_mode, TargetMode.TRACK)
        self.assertNotIn("<|im_start|>", prompt)
        self.assertEqual(prompt_version, QWEN15_PROMPT_VERSION)
        self.assertEqual(intent.metadata["prompt_profile"], PROMPT_PROFILE_QWEN15)
        self.assertEqual(intent.metadata["prompt_version"], QWEN15_PROMPT_VERSION)

    def test_dialogue_backend_applies_qwen15_profile_and_version(self):
        backend = RKLLMDialogueBackend(
            config=RKLLMBackendConfig(
                enabled=True,
                model_path="models/Qwen1.5-0.5B.rkllm",
                prompt_profile=PROMPT_PROFILE_QWEN15,
                fallback_to_mock=False,
            )
        )
        backend.runtime.generate = Mock(return_value=("可以，我们聊聊。", ""))
        result = backend.generate_reply(
            "陪我聊聊",
            history_turns=[],
            runtime_snapshot={"mode": "hold", "camera_enabled": False},
        )
        prompt = backend.runtime.generate.call_args.args[0]
        prompt_version = backend.runtime.generate.call_args.kwargs["prompt_version"]
        self.assertEqual(result.text, "可以，我们聊聊。")
        self.assertIn("设备状态：模式=hold，摄像头=已关闭", prompt)
        self.assertEqual(prompt_version, QWEN15_CHAT_PROMPT_VERSION)
        self.assertEqual(result.metadata["prompt_profile"], PROMPT_PROFILE_QWEN15)


if __name__ == "__main__":
    unittest.main()
