#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_voice_interaction_resolver.py
@Author  : Z-Teddy
@Brief   : 顶层语音交互分流回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import logging
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.settings import load_settings
from app.voice.command_parser import VoiceCommand
from app.voice.interaction_resolver import VoiceInteractionResolver


def build_voice_cfg(
    *,
    semantic_mode: str = "semantic_fallback",
    allow_status_query: bool = True,
    chat_enabled: bool = True,
    chat_backend: str = "mock",
    chat_llama_cfg=None,
    chat_rkllm_cfg=None,
):
    chat_llama = {
        "enabled": False,
        "executable": "",
        "model_path": "",
        "max_tokens": 128,
        "temperature": 0.7,
        "timeout_sec": 30.0,
        "prompt_via_stdin": False,
        "extra_args": [],
        "fallback_to_mock": True,
    }
    if chat_llama_cfg:
        chat_llama.update(chat_llama_cfg)

    chat_rkllm = {
        "enabled": False,
        "runtime_path": "",
        "model_path": "",
        "max_context_len": 2048,
        "max_new_tokens": 128,
        "top_k": 1,
        "top_p": 0.9,
        "temperature": 0.7,
        "repeat_penalty": 1.1,
        "frequency_penalty": 0.0,
        "presence_penalty": 0.0,
        "mirostat": 0,
        "mirostat_tau": 5.0,
        "mirostat_eta": 0.1,
        "logprobs": False,
        "top_logprobs": 0,
        "use_gpu": False,
        "num_npu_core": 1,
        "timeout_sec": 30.0,
        "fallback_to_mock": True,
    }
    if chat_rkllm_cfg:
        chat_rkllm.update(chat_rkllm_cfg)

    return {
        "semantic": {
            "enabled": True,
            "mode": semantic_mode,
            "backend": "mock",
            "allow_status_query": allow_status_query,
            "reject_unknown": True,
            "log_intents": False,
            "llama_cpp": {
                "enabled": False,
                "executable": "",
                "model_path": "",
                "max_tokens": 96,
                "temperature": 0.0,
                "timeout_sec": 3.0,
                "prompt_via_stdin": False,
                "extra_args": [],
                "fallback_to_mock": True,
            },
            "rkllm": {
                "enabled": False,
                "runtime_path": "",
                "model_path": "",
                "max_context_len": 2048,
                "max_new_tokens": 128,
                "top_k": 1,
                "top_p": 0.9,
                "temperature": 0.0,
                "repeat_penalty": 1.1,
                "frequency_penalty": 0.0,
                "presence_penalty": 0.0,
                "mirostat": 0,
                "mirostat_tau": 5.0,
                "mirostat_eta": 0.1,
                "logprobs": False,
                "top_logprobs": 0,
                "use_gpu": False,
                "num_npu_core": 1,
                "timeout_sec": 3.0,
                "fallback_to_mock": True,
            },
        },
        "chat": {
            "enabled": chat_enabled,
            "backend": chat_backend,
            "route_unknown_to_chat": True,
            "max_history_turns": 4,
            "history_ttl_sec": 180.0,
            "include_runtime_snapshot": True,
            "allow_open_dialogue": True,
            "reject_mixed_control_dialogue": True,
            "llama_cpp": chat_llama,
            "rkllm": chat_rkllm,
        },
    }


class VoiceInteractionResolverTest(unittest.TestCase):
    def setUp(self):
        self.logger = logging.getLogger("voice_interaction_resolver_test")
        logging.disable(logging.CRITICAL)

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def _build_llama_stub(self, mapping):
        temp_dir = tempfile.TemporaryDirectory()
        script_path = Path(temp_dir.name) / "fake_llama_chat.py"
        model_path = Path(temp_dir.name) / "fake.gguf"
        model_path.write_text("fake-model", encoding="utf-8")
        script_path.write_text(
            """#!/usr/bin/env python3
import sys

MAPPING = """
            + repr(mapping)
            + """

def read_prompt(argv):
    if "-p" in argv:
        index = argv.index("-p")
        return argv[index + 1]
    return sys.stdin.read()

def extract_source_text(prompt):
    value = ""
    for line in prompt.splitlines():
        if line.startswith("SOURCE_TEXT: "):
            value = line.split("SOURCE_TEXT: ", 1)[1].strip()
        if line.startswith("输入: "):
            value = line.split("输入: ", 1)[1].strip()
    return value

prompt = read_prompt(sys.argv[1:])
source_text = extract_source_text(prompt)
output = MAPPING.get(source_text, "默认测试回复")
sys.stdout.write(output)
""",
            encoding="utf-8",
        )
        script_path.chmod(0o755)
        return temp_dir, script_path, model_path

    def _build_rkllm_stub(self, mapping):
        compiler = shutil.which("cc") or shutil.which("gcc")
        if compiler is None:
            self.skipTest("未检测到可用 C 编译器，跳过 RKLLM chat stub 测试")

        temp_dir = tempfile.TemporaryDirectory()
        source_path = Path(temp_dir.name) / "fake_rkllm_chat.c"
        library_path = Path(temp_dir.name) / "librkllmrt_stub.so"
        model_path = Path(temp_dir.name) / "fake.rkllm"
        model_path.write_text("fake-model", encoding="utf-8")

        def _escape_c_string(value: str) -> str:
            return (
                value.replace("\\", "\\\\")
                .replace('"', '\\"')
                .replace("\n", "\\n")
            )

        case_lines = []
        for source_text, output in mapping.items():
            case_lines.append(
                '    if (strcmp(source_text, "{source}") == 0) {{ emit_result("{output}", userdata); return 0; }}'.format(
                    source=_escape_c_string(source_text),
                    output=_escape_c_string(output),
                )
            )

        c_source = """#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef void* LLMHandle;

typedef enum {
    LLM_RUN_NORMAL = 0,
    LLM_RUN_FINISH = 1,
    LLM_RUN_ERROR = 2
} LLMCallState;

typedef struct {
    const char* model_path;
    int32_t num_npu_core;
    int32_t max_context_len;
    int32_t max_new_tokens;
    int32_t top_k;
    float top_p;
    float temperature;
    float repeat_penalty;
    float frequency_penalty;
    float presence_penalty;
    int32_t mirostat;
    float mirostat_tau;
    float mirostat_eta;
    bool logprobs;
    int32_t top_logprobs;
    bool use_gpu;
} RKLLMParam;

typedef struct {
    float logprob;
    int id;
} Token;

typedef struct {
    const char* text;
    Token* tokens;
    int num;
} RKLLMResult;

typedef void(*LLMResultCallback)(RKLLMResult* result, void* userdata, LLMCallState state);

static LLMResultCallback g_callback = NULL;

static void emit_result(const char* text, void* userdata) {
    RKLLMResult result;
    result.text = text;
    result.tokens = NULL;
    result.num = 0;
    if (g_callback != NULL) {
        g_callback(&result, userdata, LLM_RUN_NORMAL);
        g_callback(&result, userdata, LLM_RUN_FINISH);
    }
}

static void extract_source_text(const char* prompt, char* buffer, size_t buffer_size) {
    const char* cursor = prompt;
    const char* match = NULL;
    const char* marker = "输入: ";
    size_t marker_len = strlen(marker);
    buffer[0] = '\\0';

    while ((cursor = strstr(cursor, marker)) != NULL) {
        match = cursor + marker_len;
        cursor = match;
    }
    if (match == NULL) {
        return;
    }

    const char* end = strchr(match, '\\n');
    size_t len = end == NULL ? strlen(match) : (size_t)(end - match);
    if (len >= buffer_size) {
        len = buffer_size - 1;
    }
    memcpy(buffer, match, len);
    buffer[len] = '\\0';
}

RKLLMParam rkllm_createDefaultParam() {
    RKLLMParam param;
    memset(&param, 0, sizeof(param));
    return param;
}

int rkllm_init(LLMHandle* handle, RKLLMParam param, LLMResultCallback callback) {
    (void)param;
    g_callback = callback;
    *handle = (void*)0x1;
    return 0;
}

int rkllm_destroy(LLMHandle handle) {
    (void)handle;
    return 0;
}

int rkllm_abort(LLMHandle handle) {
    (void)handle;
    return 0;
}

int rkllm_run(LLMHandle handle, const char* prompt, void* userdata) {
    char source_text[512];
    (void)handle;
    extract_source_text(prompt, source_text, sizeof(source_text));
__CASES__
    emit_result("默认 RKLLM 测试回复", userdata);
    return 0;
}
"""
        c_source = c_source.replace("__CASES__", "\n".join(case_lines))
        source_path.write_text(c_source, encoding="utf-8")
        subprocess.run(
            [compiler, "-shared", "-fPIC", "-O2", "-o", str(library_path), str(source_path)],
            check=True,
        )
        return temp_dir, library_path, model_path

    def test_runtime_voice_dialog_settings_accepts_chat_fields(self):
        settings = load_settings(ROOT / "configs" / "runtime_voice_dialog.yaml")
        voice = settings["voice"]
        self.assertTrue(voice["tts"]["enabled"])
        self.assertEqual(voice["tts"]["backend"], "piper")
        self.assertIn("zh_CN-huayan-medium.onnx", voice["tts"]["piper_model_path"])
        self.assertEqual(voice["activation"]["active_window_sec"], 24.0)
        self.assertTrue(voice["chat"]["enabled"])
        self.assertEqual(voice["chat"]["backend"], "rkllm")
        self.assertEqual(voice["chat"]["max_history_turns"], 2)
        self.assertTrue(voice["chat"]["reject_mixed_control_dialogue"])
        self.assertTrue(voice["chat"]["rkllm"]["enabled"])
        self.assertEqual(voice["chat"]["rkllm"]["max_context_len"], 1024)
        self.assertEqual(voice["chat"]["rkllm"]["max_new_tokens"], 48)

    def test_dialogue_sentence_returns_reply_only_result(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            logger=self.logger,
        )
        result = resolver.resolve("你是谁")
        self.assertEqual(result.status_label, "DIALOGUE")
        self.assertEqual(result.command, VoiceCommand.UNKNOWN)
        self.assertEqual(result.raw_action, "noop")
        self.assertEqual(result.utterance_route, "DIALOGUE")
        self.assertEqual(result.reply_text, "我是小派，你的智能桌面助手")

    def test_mixed_control_and_dialogue_sentence_is_rejected(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            logger=self.logger,
        )
        result = resolver.resolve("你先介绍一下自己，然后把摄像头打开")
        self.assertEqual(result.status_label, "REJECTED")
        self.assertEqual(result.command, VoiceCommand.UNKNOWN)
        self.assertEqual(result.utterance_route, "REJECTED")
        self.assertIn("拆开再说", result.reply_text)

    def test_status_query_still_uses_controlled_status_path(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            status_provider=lambda: {
                "mode": "hold",
                "camera_enabled": False,
            },
            logger=self.logger,
        )
        result = resolver.resolve("摄像头开了吗")
        self.assertEqual(result.status_label, "QUERY_STATUS")
        self.assertEqual(result.utterance_route, "STATUS_QA")
        self.assertIn("已关闭", result.reply_text)

    def test_prewake_uses_local_direct_command_path(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            logger=self.logger,
        )
        result = resolver.resolve_prewake("把摄像头打开")
        self.assertEqual(result.command, VoiceCommand.OPEN_CAMERA)
        self.assertEqual(result.route_source, "prewake_strict_command")
        self.assertEqual(result.utterance_route, "CONTROL")

    def test_wake_session_routes_runtime_question_to_dialogue(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            status_provider=lambda: {
                "mode": "scan",
                "camera_enabled": True,
            },
            logger=self.logger,
        )

        class ExplodingBackend:
            def infer_intent(self, text, *, dialog_state=None):
                raise AssertionError("唤醒会话里的状态问答不应再调用语义 backend")

        resolver.control_resolver.backend = ExplodingBackend()
        result = resolver.resolve_wake_session("你现在在干什么")
        self.assertEqual(result.status_label, "DIALOGUE")
        self.assertEqual(result.utterance_route, "DIALOGUE")
        self.assertEqual(result.reply_source, "dialogue:runtime_status")
        self.assertIn("扫描", result.reply_text)

    def test_wake_session_only_routes_obvious_control_to_control_path(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            logger=self.logger,
        )
        result = resolver.resolve_wake_session("跟着我")
        self.assertEqual(result.command, VoiceCommand.TRACK)
        self.assertEqual(result.route_source, "wake_session_strict_command")
        self.assertEqual(result.utterance_route, "CONTROL")

    def test_activity_status_query_uses_local_status_short_circuit(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            status_provider=lambda: {
                "mode": "track",
                "camera_enabled": True,
                "target_visible": True,
            },
            logger=self.logger,
        )

        class ExplodingBackend:
            def infer_intent(self, text, *, dialog_state=None):
                raise AssertionError("STATUS_QA 不应再调用语义 backend")

        resolver.control_resolver.backend = ExplodingBackend()
        result = resolver.resolve("你现在在干什么")

        self.assertEqual(result.status_label, "QUERY_STATUS")
        self.assertEqual(result.utterance_route, "STATUS_QA")
        self.assertEqual(result.route_source, "status_query_local")
        self.assertIn("跟随", result.reply_text)

    def test_activity_status_query_uses_local_short_circuit_even_when_chat_disabled(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(chat_enabled=False),
            status_provider=lambda: {
                "mode": "hold",
                "camera_enabled": True,
            },
            logger=self.logger,
        )

        class ExplodingBackend:
            def infer_intent(self, text, *, dialog_state=None):
                raise AssertionError("STATUS_QA 不应在关闭聊天后退回语义 backend")

        resolver.control_resolver.backend = ExplodingBackend()
        result = resolver.resolve("你现在在干什么")

        self.assertEqual(result.status_label, "QUERY_STATUS")
        self.assertEqual(result.utterance_route, "STATUS_QA")
        self.assertEqual(result.route_source, "status_query_local")
        self.assertIn("暂停", result.reply_text)

    def test_control_sentence_still_routes_to_existing_command_path(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(),
            logger=self.logger,
        )
        result = resolver.resolve("跟着我")
        self.assertEqual(result.command, VoiceCommand.TRACK)
        self.assertEqual(result.raw_action, "set_mode:TRACK")
        self.assertEqual(result.utterance_route, "CONTROL")

    def test_llama_cpp_dialogue_backend_stub_returns_reply(self):
        stub_dir, script_path, model_path = self._build_llama_stub(
            {"为什么你刚才没动": "我是 llama.cpp 测试回复。"}
        )
        try:
            resolver = VoiceInteractionResolver.from_voice_settings(
                build_voice_cfg(
                    chat_backend="llama_cpp",
                    chat_llama_cfg={
                        "enabled": True,
                        "executable": str(script_path),
                        "model_path": str(model_path),
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("为什么你刚才没动")
            self.assertEqual(result.status_label, "DIALOGUE")
            self.assertEqual(result.reply_text, "我是 llama.cpp 测试回复。")
            self.assertEqual(result.reply_source, "dialogue:llama_cpp")
        finally:
            stub_dir.cleanup()

    def test_rkllm_dialogue_backend_stub_returns_reply(self):
        stub_dir, library_path, model_path = self._build_rkllm_stub(
            {"为什么你刚才没动": "我是 RKLLM 测试回复。"}
        )
        try:
            resolver = VoiceInteractionResolver.from_voice_settings(
                build_voice_cfg(
                    chat_backend="rkllm",
                    chat_rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("为什么你刚才没动")
            self.assertEqual(result.status_label, "DIALOGUE")
            self.assertEqual(result.reply_text, "我是 RKLLM 测试回复。")
            self.assertEqual(result.reply_source, "dialogue:rkllm")
        finally:
            stub_dir.cleanup()

    def test_identity_query_uses_project_profile_even_if_backend_would_hallucinate(self):
        stub_dir, library_path, model_path = self._build_rkllm_stub(
            {"你是谁": "当然可以，我的设备型号是华为MateBook X Pro。"}
        )
        try:
            resolver = VoiceInteractionResolver.from_voice_settings(
                build_voice_cfg(
                    chat_backend="rkllm",
                    chat_rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("你是谁")
            self.assertEqual(result.status_label, "DIALOGUE")
            self.assertEqual(result.reply_source, "dialogue:project_profile")
            self.assertEqual(result.reply_text, "我是小派，你的智能桌面助手")
            self.assertNotIn("MateBook", result.reply_text)
        finally:
            stub_dir.cleanup()

    def test_control_capability_query_uses_project_profile_reply(self):
        stub_dir, library_path, model_path = self._build_rkllm_stub(
            {"你能够控制当前的设备吗": "��能控制当前的设备，但是我不确定是否可以控制云台。"}
        )
        try:
            resolver = VoiceInteractionResolver.from_voice_settings(
                build_voice_cfg(
                    chat_backend="rkllm",
                    chat_rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("你能够控制当前的设备吗")
            self.assertEqual(result.status_label, "DIALOGUE")
            self.assertEqual(result.reply_source, "dialogue:project_profile")
            self.assertIn("明确的语音指令", result.reply_text)
            self.assertIn("回中", result.reply_text)
            self.assertNotIn("不确定", result.reply_text)
        finally:
            stub_dir.cleanup()

    def test_rkllm_dialogue_output_replacement_chars_are_sanitized(self):
        stub_dir, library_path, model_path = self._build_rkllm_stub(
            {"为什么今天这么慢": "��我现在回复会慢一点。"}
        )
        try:
            resolver = VoiceInteractionResolver.from_voice_settings(
                build_voice_cfg(
                    chat_backend="rkllm",
                    chat_rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("为什么今天这么慢")
            self.assertEqual(result.status_label, "DIALOGUE")
            self.assertEqual(result.reply_source, "dialogue:rkllm")
            self.assertEqual(result.reply_text, "我现在回复会慢一点。")
            self.assertNotIn("�", result.reply_text)
        finally:
            stub_dir.cleanup()

    def test_rkllm_dialogue_backend_failure_can_fallback_to_mock(self):
        resolver = VoiceInteractionResolver.from_voice_settings(
            build_voice_cfg(
                chat_backend="rkllm",
                chat_rkllm_cfg={
                    "enabled": True,
                    "runtime_path": "/tmp/missing_librkllmrt.so",
                    "model_path": "/tmp/missing_model.rkllm",
                    "fallback_to_mock": True,
                },
            ),
            logger=self.logger,
        )
        result = resolver.resolve("你是谁")
        self.assertEqual(result.status_label, "DIALOGUE")
        self.assertEqual(result.reply_text, "我是小派，你的智能桌面助手")
        self.assertEqual(result.reply_source, "dialogue:project_profile")


if __name__ == "__main__":
    unittest.main()
