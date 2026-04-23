#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_semantic_resolver.py
@Author  : Z-Teddy
@Brief   : 受控语义解析链路回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import json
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

from app.voice.command_parser import VoiceCommand
from app.voice.semantic_resolver import VoiceCommandResolver


def build_voice_cfg(
    mode: str,
    *,
    backend: str = "mock",
    allow_status_query: bool = False,
    llama_cfg=None,
    rkllm_cfg=None,
):
    semantic_llama_cfg = {
        "enabled": False,
        "executable": "",
        "model_path": "",
        "max_tokens": 96,
        "temperature": 0.0,
        "timeout_sec": 3.0,
        "prompt_via_stdin": False,
        "extra_args": [],
        "fallback_to_mock": True,
    }
    if llama_cfg:
        semantic_llama_cfg.update(llama_cfg)

    semantic_rkllm_cfg = {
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
        "num_npu_core": 3,
        "timeout_sec": 3.0,
        "fallback_to_mock": True,
    }
    if rkllm_cfg:
        semantic_rkllm_cfg.update(rkllm_cfg)

    return {
        "semantic": {
            "enabled": True,
            "mode": mode,
            "backend": backend,
            "allow_status_query": allow_status_query,
            "reject_unknown": True,
            "log_intents": False,
            "llama_cpp": semantic_llama_cfg,
            "rkllm": semantic_rkllm_cfg,
        }
    }


class SemanticResolverTest(unittest.TestCase):
    def setUp(self):
        self.logger = logging.getLogger("semantic_resolver_test")
        logging.disable(logging.CRITICAL)

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def _build_llama_stub(self, mapping):
        temp_dir = tempfile.TemporaryDirectory()
        script_path = Path(temp_dir.name) / "fake_llama_cli.py"
        model_path = Path(temp_dir.name) / "fake.gguf"
        model_path.write_text("fake-model", encoding="utf-8")
        script_path.write_text(
            """#!/usr/bin/env python3
import json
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
payload = MAPPING.get(
    source_text,
    {
        "intent_type": "UNKNOWN",
        "target_mode": None,
        "camera_action": None,
        "confidence": 0.25,
        "reply_text": "",
        "rejection_reason": "",
        "metadata": {"stub_default": True},
    },
)

if payload == "__INVALID_JSON__":
    sys.stdout.write("not-a-json-object")
    raise SystemExit(0)

if payload == "__EXIT_ERROR__":
    sys.stderr.write("stub-error")
    raise SystemExit(3)

if isinstance(payload, dict) and "__raw_stdout__" in payload:
    sys.stdout.write(payload["__raw_stdout__"])
    raise SystemExit(0)

sys.stdout.write(json.dumps(payload, ensure_ascii=False))
""",
            encoding="utf-8",
        )
        script_path.chmod(0o755)
        return temp_dir, script_path, model_path

    def _build_rkllm_stub(self, mapping):
        compiler = shutil.which("cc") or shutil.which("gcc")
        if compiler is None:
            self.skipTest("未检测到可用 C 编译器，跳过 RKLLM stub 测试")

        temp_dir = tempfile.TemporaryDirectory()
        source_path = Path(temp_dir.name) / "fake_rkllm.c"
        library_path = Path(temp_dir.name) / "librkllmrt_stub.so"
        model_path = Path(temp_dir.name) / "fake.rkllm"
        model_path.write_text("fake-model", encoding="utf-8")

        def _escape_c_string(value: str) -> str:
            return (
                value.replace("\\", "\\\\")
                .replace('"', '\\"')
                .replace("\n", "\\n")
            )

        default_payload = json.dumps(
            {
                "intent_type": "UNKNOWN",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.25,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_default": True},
            },
            ensure_ascii=False,
        )

        case_lines = []
        for source_text, payload in mapping.items():
            if payload == "__INVALID_JSON__":
                output = "not-a-json-object"
            elif isinstance(payload, dict) and "__raw_output__" in payload:
                output = payload["__raw_output__"]
            else:
                output = json.dumps(payload, ensure_ascii=False)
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
    emit_result("__DEFAULT_OUTPUT__", userdata);
    return 0;
}
"""
        c_source = c_source.replace("__CASES__", "\n".join(case_lines))
        c_source = c_source.replace("__DEFAULT_OUTPUT__", _escape_c_string(default_payload))
        source_path.write_text(c_source, encoding="utf-8")
        subprocess.run(
            [compiler, "-shared", "-fPIC", "-O2", "-o", str(library_path), str(source_path)],
            check=True,
        )
        return temp_dir, library_path, model_path

    def test_strict_command_matches_legacy_behavior(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("strict_command"),
            logger=self.logger,
        )
        result = resolver.resolve("开始跟踪")
        self.assertEqual(result.command, VoiceCommand.TRACK)
        self.assertEqual(result.route_source, "strict_command")
        self.assertFalse(result.fallback_used)

    def test_semantic_fallback_uses_legacy_parser_for_short_legacy_keyword(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_fallback"),
            logger=self.logger,
        )
        result = resolver.resolve("回家")
        self.assertEqual(result.command, VoiceCommand.HOME)
        self.assertEqual(result.route_source, "semantic_fallback")
        self.assertTrue(result.fallback_used)

    def test_semantic_fallback_uses_legacy_parser_for_short_scan_keyword(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_fallback"),
            logger=self.logger,
        )
        result = resolver.resolve("搜索")
        self.assertEqual(result.command, VoiceCommand.SCAN)
        self.assertEqual(result.route_source, "semantic_fallback")
        self.assertTrue(result.fallback_used)

    def test_semantic_fallback_blocks_rejected_input_without_legacy_fallback(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_fallback"),
            logger=self.logger,
        )
        result = resolver.resolve("打开摄像头然后关闭摄像头")
        self.assertEqual(result.status_label, "REJECTED")
        self.assertEqual(result.command, VoiceCommand.UNKNOWN)
        self.assertEqual(result.raw_action, "noop")
        self.assertFalse(result.fallback_used)

    def test_semantic_only_is_conservative_for_short_legacy_keyword(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_only"),
            logger=self.logger,
        )
        result = resolver.resolve("搜索")
        self.assertEqual(result.status_label, "UNKNOWN")
        self.assertEqual(result.command, VoiceCommand.UNKNOWN)
        self.assertEqual(result.raw_action, "noop")

    def test_negative_follow_phrases_do_not_resolve_to_track(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_only"),
            logger=self.logger,
        )
        negative_samples = (
            "不要跟着我了",
            "别跟着我了",
            "先别跟着了",
            "先别跟着我们",
            "停止跟踪",
            "不要再跟着我",
        )
        for text in negative_samples:
            with self.subTest(text=text):
                result = resolver.resolve(text)
                self.assertNotEqual(result.command, VoiceCommand.TRACK)
                self.assertNotEqual(result.raw_action, "set_mode:TRACK")
                self.assertEqual(result.command, VoiceCommand.HOLD)

    def test_positive_follow_phrases_still_resolve_to_track(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_only"),
            logger=self.logger,
        )
        positive_samples = (
            "跟着我",
            "你看着我",
            "开始跟踪",
            "开始跟着我",
            "看着我",
        )
        for text in positive_samples:
            with self.subTest(text=text):
                result = resolver.resolve(text)
                self.assertEqual(result.command, VoiceCommand.TRACK)
                self.assertEqual(result.raw_action, "set_mode:TRACK")

    def test_camera_open_still_routes_normally(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_only"),
            logger=self.logger,
        )
        result = resolver.resolve("把摄像头打开")
        self.assertEqual(result.command, VoiceCommand.OPEN_CAMERA)
        self.assertEqual(result.raw_action, "camera:open")

    def test_camera_informal_open_close_route_normally(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_only"),
            logger=self.logger,
        )
        open_result = resolver.resolve("把摄像头开了")
        close_result = resolver.resolve("把摄像头关了")
        legacy_open_result = resolver.resolve("把摄像头打开")
        legacy_close_result = resolver.resolve("把摄像头关掉")

        self.assertEqual(open_result.command, VoiceCommand.OPEN_CAMERA)
        self.assertEqual(open_result.raw_action, "camera:open")
        self.assertEqual(close_result.command, VoiceCommand.CLOSE_CAMERA)
        self.assertEqual(close_result.raw_action, "camera:close")
        self.assertEqual(legacy_open_result.command, VoiceCommand.OPEN_CAMERA)
        self.assertEqual(legacy_close_result.command, VoiceCommand.CLOSE_CAMERA)

    def test_vague_text_stays_unknown(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_only"),
            logger=self.logger,
        )
        result = resolver.resolve("帮我处理一下")
        self.assertEqual(result.status_label, "UNKNOWN")
        self.assertEqual(result.command, VoiceCommand.UNKNOWN)
        self.assertEqual(result.raw_action, "noop")

    def test_query_status_returns_controlled_reply_text(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_fallback", allow_status_query=True),
            status_provider=lambda: {
                "mode": "track",
                "camera_enabled": True,
                "target_visible": True,
            },
            logger=self.logger,
        )
        result = resolver.resolve("你现在在干嘛")
        self.assertEqual(result.status_label, "QUERY_STATUS")
        self.assertEqual(result.command, VoiceCommand.UNKNOWN)
        self.assertEqual(result.raw_action, "noop")
        self.assertEqual(result.route_source, "semantic_placeholder")
        self.assertEqual(result.intent.metadata.get("query_target"), "activity")
        self.assertIn("跟随", result.intent.reply_text)

    def test_query_status_activity_variant_uses_activity_target(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_fallback", allow_status_query=True),
            status_provider=lambda: {
                "mode": "scan",
                "camera_enabled": True,
            },
            logger=self.logger,
        )
        result = resolver.resolve_status_query("你现在在干什么")
        self.assertEqual(result.status_label, "QUERY_STATUS")
        self.assertEqual(result.route_source, "status_query_local")
        self.assertEqual(result.intent.metadata.get("query_target"), "activity")
        self.assertIn("扫描", result.intent.reply_text)

    def test_query_status_mode_and_camera_use_snapshot(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg("semantic_only", allow_status_query=True),
            status_provider=lambda: {
                "mode": "hold",
                "camera_enabled": False,
                "hold_reason": "因为当前没有检测到目标。",
            },
            logger=self.logger,
        )
        mode_result = resolver.resolve("现在是什么模式")
        camera_result = resolver.resolve("摄像头开了吗")
        hold_reason_result = resolver.resolve("你为什么停下来了")

        self.assertEqual(mode_result.status_label, "QUERY_STATUS")
        self.assertIn("HOLD", mode_result.intent.reply_text)
        self.assertEqual(camera_result.status_label, "QUERY_STATUS")
        self.assertIn("已关闭", camera_result.intent.reply_text)
        self.assertEqual(hold_reason_result.status_label, "QUERY_STATUS")
        self.assertEqual(hold_reason_result.intent.reply_text, "因为当前没有检测到目标。")

    def test_llama_cpp_backend_missing_executable_falls_back_to_mock(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir) / "fake.gguf"
            model_path.write_text("fake-model", encoding="utf-8")
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="llama_cpp",
                    llama_cfg={
                        "enabled": True,
                        "executable": str(Path(temp_dir) / "missing_llama_cli"),
                        "model_path": str(model_path),
                        "fallback_to_mock": True,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("跟着我")
            self.assertEqual(result.command, VoiceCommand.TRACK)
            self.assertEqual(result.intent.backend, "llama_cpp(mock_fallback)")
            self.assertEqual(result.intent.metadata.get("backend_fallback"), "mock")

    def test_llama_cpp_backend_missing_executable_can_fail_closed_without_mock(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir) / "fake.gguf"
            model_path.write_text("fake-model", encoding="utf-8")
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="llama_cpp",
                    llama_cfg={
                        "enabled": True,
                        "executable": str(Path(temp_dir) / "missing_llama_cli"),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("跟着我")
            self.assertEqual(result.status_label, "UNKNOWN")
            self.assertEqual(result.command, VoiceCommand.UNKNOWN)
            self.assertEqual(result.raw_action, "noop")
            self.assertEqual(
                result.intent.metadata.get("backend_error_reason"),
                "llama_cpp_executable_not_found",
            )

    def test_llama_cpp_backend_stub_routes_control_intents(self):
        mapping = {
            "跟着我": {
                "intent_type": "SET_MODE",
                "target_mode": "TRACK",
                "camera_action": None,
                "confidence": 0.93,
                "reply_text": "收到，跟随你。",
                "rejection_reason": "",
                "metadata": {"stub_case": "track"},
            },
            "不要跟着我了": {
                "intent_type": "SET_MODE",
                "target_mode": "HOLD",
                "camera_action": None,
                "confidence": 0.95,
                "reply_text": "收到，先停住。",
                "rejection_reason": "",
                "metadata": {"stub_case": "hold"},
            },
            "把摄像头打开": {
                "intent_type": "CAMERA_CONTROL",
                "target_mode": None,
                "camera_action": "OPEN",
                "confidence": 0.96,
                "reply_text": "收到，打开摄像头。",
                "rejection_reason": "",
                "metadata": {"stub_case": "open_camera"},
            },
        }
        stub_dir, script_path, model_path = self._build_llama_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="llama_cpp",
                    llama_cfg={
                        "enabled": True,
                        "executable": str(script_path),
                        "model_path": str(model_path),
                    },
                ),
                logger=self.logger,
            )
            self.assertEqual(resolver.resolve("跟着我").command, VoiceCommand.TRACK)
            self.assertEqual(resolver.resolve("不要跟着我了").command, VoiceCommand.HOLD)
            self.assertEqual(resolver.resolve("把摄像头打开").command, VoiceCommand.OPEN_CAMERA)
        finally:
            stub_dir.cleanup()

    def test_llama_cpp_backend_stub_rejects_conflict_and_unknown_stays_noop(self):
        mapping = {
            "打开摄像头然后关闭摄像头": {
                "intent_type": "REJECTED",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.99,
                "reply_text": "",
                "rejection_reason": "multiple_conflicting_actions",
                "metadata": {"stub_case": "conflict"},
            },
            "帮我处理一下": {
                "intent_type": "UNKNOWN",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.22,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "unknown"},
            },
        }
        stub_dir, script_path, model_path = self._build_llama_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="llama_cpp",
                    llama_cfg={
                        "enabled": True,
                        "executable": str(script_path),
                        "model_path": str(model_path),
                    },
                ),
                logger=self.logger,
            )
            rejected = resolver.resolve("打开摄像头然后关闭摄像头")
            unknown = resolver.resolve("帮我处理一下")

            self.assertEqual(rejected.status_label, "REJECTED")
            self.assertEqual(rejected.command, VoiceCommand.UNKNOWN)
            self.assertEqual(rejected.raw_action, "noop")
            self.assertFalse(rejected.fallback_used)

            self.assertEqual(unknown.status_label, "UNKNOWN")
            self.assertEqual(unknown.command, VoiceCommand.UNKNOWN)
            self.assertEqual(unknown.raw_action, "noop")
        finally:
            stub_dir.cleanup()

    def test_llama_cpp_backend_uses_last_json_object_when_stdout_contains_echo(self):
        mapping = {
            "不要跟着我了": {
                "__raw_stdout__": (
                    'SOURCE_TEXT: 示例\n'
                    '{"intent_type":"SET_MODE","target_mode":"TRACK","camera_action":null,'
                    '"confidence":0.50,"reply_text":"示例","rejection_reason":"","metadata":{"example":true}}\n'
                    '{"intent_type":"SET_MODE","target_mode":"HOLD","camera_action":null,'
                    '"confidence":0.95,"reply_text":"收到，先停住。","rejection_reason":"","metadata":{"stub_case":"echo_last_json"}}'
                )
            }
        }
        stub_dir, script_path, model_path = self._build_llama_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="llama_cpp",
                    llama_cfg={
                        "enabled": True,
                        "executable": str(script_path),
                        "model_path": str(model_path),
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("不要跟着我了")
            self.assertEqual(result.command, VoiceCommand.HOLD)
            self.assertEqual(result.raw_action, "set_mode:HOLD")
            self.assertEqual(result.intent.metadata.get("stub_case"), "echo_last_json")
        finally:
            stub_dir.cleanup()

    def test_llama_cpp_backend_ignores_prompt_echo_before_json_marker(self):
        mapping = {
            "不要跟着我了": {
                "__raw_stdout__": (
                    'SOURCE_TEXT: 示例\n'
                    '{"intent_type":"SET_MODE","target_mode":"TRACK","camera_action":null,'
                    '"confidence":0.50,"reply_text":"示例","rejection_reason":"","metadata":{"example":true}}\n'
                    'JSON:\n'
                    '{"intent_type":"SET_MODE","target_mode":"HOLD","camera_action":null,'
                    '"confidence":0.95,"reply_text":"收到，先停住。","rejection_reason":"","metadata":{"stub_case":"json_marker"}}'
                )
            }
        }
        stub_dir, script_path, model_path = self._build_llama_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="llama_cpp",
                    llama_cfg={
                        "enabled": True,
                        "executable": str(script_path),
                        "model_path": str(model_path),
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("不要跟着我了")
            self.assertEqual(result.command, VoiceCommand.HOLD)
            self.assertEqual(result.raw_action, "set_mode:HOLD")
            self.assertEqual(result.intent.metadata.get("stub_case"), "json_marker")
        finally:
            stub_dir.cleanup()

    def test_llama_cpp_backend_rejects_conflicting_unused_action_fields(self):
        mapping = {
            "跟着我": {
                "intent_type": "SET_MODE",
                "target_mode": "TRACK",
                "camera_action": "OPEN",
                "confidence": 0.90,
                "reply_text": "收到，跟随你。",
                "rejection_reason": "",
                "metadata": {"stub_case": "bad_unused_field"},
            },
        }
        stub_dir, script_path, model_path = self._build_llama_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="llama_cpp",
                    llama_cfg={
                        "enabled": True,
                        "executable": str(script_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("跟着我")
            self.assertEqual(result.status_label, "UNKNOWN")
            self.assertEqual(result.command, VoiceCommand.UNKNOWN)
            self.assertEqual(result.raw_action, "noop")
            self.assertIn(
                "unexpected_camera_action_for_set_mode",
                result.intent.metadata.get("backend_error_reason", ""),
            )
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_missing_model_path_falls_back_to_mock(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg(
                "semantic_only",
                backend="rkllm",
                rkllm_cfg={
                    "enabled": True,
                    "runtime_path": "/usr/lib/librkllmrt.so",
                    "model_path": "",
                    "fallback_to_mock": True,
                },
            ),
            logger=self.logger,
        )
        result = resolver.resolve("跟着我")
        self.assertEqual(result.command, VoiceCommand.TRACK)
        self.assertEqual(result.intent.backend, "rkllm(mock_fallback)")
        self.assertEqual(result.intent.metadata.get("backend_fallback"), "mock")
        self.assertEqual(
            result.intent.metadata.get("backend_error_reason"),
            "rkllm_model_path_missing",
        )

    def test_rkllm_backend_missing_model_path_can_fail_closed_without_mock(self):
        resolver = VoiceCommandResolver.from_voice_settings(
            build_voice_cfg(
                "semantic_only",
                backend="rkllm",
                rkllm_cfg={
                    "enabled": True,
                    "runtime_path": "/usr/lib/librkllmrt.so",
                    "model_path": "",
                    "fallback_to_mock": False,
                },
            ),
            logger=self.logger,
        )
        result = resolver.resolve("跟着我")
        self.assertEqual(result.status_label, "UNKNOWN")
        self.assertEqual(result.command, VoiceCommand.UNKNOWN)
        self.assertEqual(result.raw_action, "noop")
        self.assertEqual(
            result.intent.metadata.get("backend_error_reason"),
            "rkllm_model_path_missing",
        )

    def test_rkllm_backend_stub_routes_control_intents(self):
        mapping = {
            "跟着我": {
                "intent_type": "SET_MODE",
                "target_mode": "TRACK",
                "camera_action": None,
                "confidence": 0.93,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "track"},
            },
            "不要跟着我了": {
                "intent_type": "SET_MODE",
                "target_mode": "HOLD",
                "camera_action": None,
                "confidence": 0.95,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "hold"},
            },
            "把摄像头打开": {
                "intent_type": "CAMERA_CONTROL",
                "target_mode": None,
                "camera_action": "OPEN",
                "confidence": 0.96,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "open_camera"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="rkllm",
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            self.assertEqual(resolver.resolve("跟着我").command, VoiceCommand.TRACK)
            self.assertEqual(resolver.resolve("不要跟着我了").command, VoiceCommand.HOLD)
            self.assertEqual(resolver.resolve("把摄像头打开").command, VoiceCommand.OPEN_CAMERA)
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_stub_rejects_conflict_and_unknown_stays_noop(self):
        mapping = {
            "打开摄像头然后关闭摄像头": {
                "intent_type": "REJECTED",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.99,
                "reply_text": "",
                "rejection_reason": "multiple_conflicting_actions",
                "metadata": {"stub_case": "conflict"},
            },
            "帮我处理一下": {
                "intent_type": "UNKNOWN",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.22,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "unknown"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="rkllm",
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            rejected = resolver.resolve("打开摄像头然后关闭摄像头")
            unknown = resolver.resolve("帮我处理一下")

            self.assertEqual(rejected.status_label, "REJECTED")
            self.assertEqual(rejected.command, VoiceCommand.UNKNOWN)
            self.assertEqual(rejected.raw_action, "noop")
            self.assertFalse(rejected.fallback_used)

            self.assertEqual(unknown.status_label, "UNKNOWN")
            self.assertEqual(unknown.command, VoiceCommand.UNKNOWN)
            self.assertEqual(unknown.raw_action, "noop")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_stub_supports_status_query_with_local_reply_rendering(self):
        mapping = {
            "现在是什么模式": {
                "intent_type": "QUERY_STATUS",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.91,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"query_target": "mode", "stub_case": "mode_query"},
            },
            "摄像头开了吗": {
                "intent_type": "QUERY_STATUS",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.91,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"query_target": "camera", "stub_case": "camera_query"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="rkllm",
                    allow_status_query=True,
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                status_provider=lambda: {
                    "mode": "scan",
                    "camera_enabled": True,
                },
                logger=self.logger,
            )
            mode_result = resolver.resolve("现在是什么模式")
            camera_result = resolver.resolve("摄像头开了吗")

            self.assertEqual(mode_result.status_label, "QUERY_STATUS")
            self.assertIn("SCAN", mode_result.intent.reply_text)
            self.assertEqual(mode_result.route_source, "semantic_placeholder")
            self.assertEqual(camera_result.status_label, "QUERY_STATUS")
            self.assertIn("已打开", camera_result.intent.reply_text)
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_normalizes_camera_close_intent_alias(self):
        mapping = {
            "把摄像头关掉": {
                "intent_type": "CLOSE",
                "target_mode": None,
                "camera_action": "CLOSE",
                "confidence": 0.98,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "close_alias"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="rkllm",
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("把摄像头关掉")
            self.assertEqual(result.command, VoiceCommand.CLOSE_CAMERA)
            self.assertEqual(result.raw_action, "camera:close")
            self.assertEqual(result.intent.camera_action.value, "CLOSE")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_rejects_conflicting_camera_text_even_if_model_picks_one(self):
        mapping = {
            "打开摄像头然后关闭摄像头": {
                "intent_type": "CLOSE",
                "target_mode": None,
                "camera_action": "CLOSE",
                "confidence": 0.99,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "unsafe_single_pick"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="rkllm",
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("打开摄像头然后关闭摄像头")
            self.assertEqual(result.status_label, "REJECTED")
            self.assertEqual(result.command, VoiceCommand.UNKNOWN)
            self.assertEqual(result.raw_action, "noop")
            self.assertEqual(result.intent.rejection_reason, "multiple_conflicting_actions")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_status_query_ignores_stray_fields_and_uses_text_target(self):
        mapping = {
            "摄像头开了吗": {
                "intent_type": "QUERY_STATUS",
                "target_mode": "HOLD",
                "camera_action": None,
                "confidence": 0.92,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"query_target": "activity", "stub_case": "camera_query_with_noise"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_only",
                    backend="rkllm",
                    allow_status_query=True,
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                status_provider=lambda: {
                    "mode": "hold",
                    "camera_enabled": True,
                },
                logger=self.logger,
            )
            result = resolver.resolve("摄像头开了吗")
            self.assertEqual(result.status_label, "QUERY_STATUS")
            self.assertIn("已打开", result.intent.reply_text)
            self.assertEqual(result.intent.metadata.get("query_target"), "camera")
            self.assertEqual(result.intent.metadata.get("model_query_target"), "activity")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_imperative_query_status_downgrades_to_unknown_then_falls_back(self):
        mapping = {
            "把摄像头打开": {
                "intent_type": "QUERY_STATUS",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.91,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"query_target": "camera", "stub_case": "imperative_misclassified_as_query"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_fallback",
                    backend="rkllm",
                    allow_status_query=True,
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("把摄像头打开")
            self.assertEqual(result.status_label, "OPEN_CAMERA")
            self.assertTrue(result.fallback_used)
            self.assertEqual(result.route_source, "semantic_fallback")
            self.assertEqual(result.intent.intent_type.value, "UNKNOWN")
            self.assertEqual(result.intent.metadata.get("downgraded_intent_type"), "QUERY_STATUS")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_generic_rejection_downgrades_to_unknown_then_falls_back(self):
        mapping = {
            "回家": {
                "intent_type": "REJECTED",
                "target_mode": None,
                "camera_action": None,
                "confidence": 0.88,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "generic_rejection"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_fallback",
                    backend="rkllm",
                    allow_status_query=True,
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("回家")
            self.assertEqual(result.status_label, "HOME")
            self.assertTrue(result.fallback_used)
            self.assertEqual(result.route_source, "semantic_fallback")
            self.assertEqual(result.intent.intent_type.value, "UNKNOWN")
            self.assertEqual(result.intent.metadata.get("downgraded_intent_type"), "REJECTED")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_mismatched_control_intent_downgrades_to_unknown_then_falls_back(self):
        mapping = {
            "把摄像头打开": {
                "intent_type": "SET_MODE",
                "target_mode": "HOLD",
                "camera_action": None,
                "confidence": 0.89,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "wrong_hold_for_camera_open"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_fallback",
                    backend="rkllm",
                    allow_status_query=True,
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("把摄像头打开")
            self.assertEqual(result.status_label, "OPEN_CAMERA")
            self.assertTrue(result.fallback_used)
            self.assertEqual(result.route_source, "semantic_fallback")
            self.assertEqual(result.intent.intent_type.value, "UNKNOWN")
            self.assertEqual(result.intent.metadata.get("downgrade_reason"), "mismatched_control_intent")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_query_text_action_downgrades_to_query_status(self):
        mapping = {
            "摄像头开了吗": {
                "intent_type": "CAMERA_CONTROL",
                "target_mode": None,
                "camera_action": "OPEN",
                "confidence": 0.87,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "camera_question_as_action"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_fallback",
                    backend="rkllm",
                    allow_status_query=True,
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                status_provider=lambda: {
                    "mode": "hold",
                    "camera_enabled": False,
                },
                logger=self.logger,
            )
            result = resolver.resolve("摄像头开了吗")
            self.assertEqual(result.status_label, "QUERY_STATUS")
            self.assertFalse(result.fallback_used)
            self.assertIn("已关闭", result.intent.reply_text)
            self.assertEqual(result.intent.metadata.get("downgraded_intent_type"), "CAMERA_CONTROL")
            self.assertEqual(result.intent.metadata.get("query_target"), "camera")
        finally:
            stub_dir.cleanup()

    def test_rkllm_backend_unrecognized_control_text_downgrades_to_unknown(self):
        mapping = {
            "帮我处理一下": {
                "intent_type": "CAMERA_CONTROL",
                "target_mode": None,
                "camera_action": "OPEN",
                "confidence": 0.84,
                "reply_text": "",
                "rejection_reason": "",
                "metadata": {"stub_case": "vague_text_as_action"},
            },
        }
        stub_dir, library_path, model_path = self._build_rkllm_stub(mapping)
        try:
            resolver = VoiceCommandResolver.from_voice_settings(
                build_voice_cfg(
                    "semantic_fallback",
                    backend="rkllm",
                    allow_status_query=True,
                    rkllm_cfg={
                        "enabled": True,
                        "runtime_path": str(library_path),
                        "model_path": str(model_path),
                        "fallback_to_mock": False,
                    },
                ),
                logger=self.logger,
            )
            result = resolver.resolve("帮我处理一下")
            self.assertEqual(result.status_label, "UNKNOWN")
            self.assertEqual(result.command, VoiceCommand.UNKNOWN)
            self.assertFalse(result.fallback_used)
            self.assertEqual(result.intent.metadata.get("downgraded_intent_type"), "CAMERA_CONTROL")
            self.assertEqual(result.intent.metadata.get("downgrade_reason"), "unrecognized_control_text")
        finally:
            stub_dir.cleanup()


if __name__ == "__main__":
    unittest.main()
