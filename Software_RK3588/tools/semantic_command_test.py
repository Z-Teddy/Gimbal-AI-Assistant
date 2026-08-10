#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : semantic_command_test.py
@Author  : Z-Teddy
@Brief   : v5.0 第一阶段语义链路独立测试工具
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import argparse
import logging
import sys
from copy import deepcopy
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.voice.semantic_resolver import VoiceCommandResolver
from app.llm.prompt_profiles import (
    PROMPT_PROFILE_AUTO,
    SUPPORTED_RKLLM_PROMPT_PROFILES,
)


DEFAULT_CASES = [
    ("negative_follow_stop", "不要跟着我了"),
    ("negative_follow_group", "先别跟着我们"),
    ("negative_follow_again", "不要再跟着我"),
    ("negative_track_command", "停止跟踪"),
    ("legacy_keyword", "开始跟踪"),
    ("positive_follow", "跟着我"),
    ("positive_follow_start", "开始跟着我"),
    ("natural_language", "你看着我"),
    ("natural_hold", "先别跟着了"),
    ("camera_control", "把摄像头打开"),
    ("camera_control_informal_open", "把摄像头开了"),
    ("camera_control_informal_close", "把摄像头关了"),
    ("legacy_short_keyword", "回家"),
    ("legacy_scan_keyword", "搜索"),
    ("ambiguous_conflict", "打开摄像头然后关闭摄像头"),
    ("vague_unknown", "帮我处理一下"),
]


def parse_args():
    parser = argparse.ArgumentParser(description="v5.0 第一阶段语义链路测试工具")
    parser.add_argument(
        "--config",
        default=str(ROOT / "configs" / "runtime_voice.yaml"),
        help="加载语音配置的 YAML 文件路径",
    )
    parser.add_argument(
        "--mode",
        choices=("strict_command", "semantic_fallback", "semantic_only"),
        default="semantic_fallback",
        help="测试时强制使用的语义解析模式",
    )
    parser.add_argument(
        "--backend",
        choices=("mock", "llama_cpp", "rkllm"),
        default="mock",
        help="语义 backend 选择；llama_cpp / rkllm 均为开发验证路径",
    )
    parser.add_argument(
        "--allow-status-query",
        action="store_true",
        help="允许 QUERY_STATUS 接口识别",
    )
    parser.add_argument(
        "--quiet-intents",
        action="store_true",
        help="关闭 resolver 的 INFO 级 intent / route 日志",
    )
    parser.add_argument(
        "--compare-modes",
        action="store_true",
        help="对同一批输入依次展示 strict_command / semantic_fallback / semantic_only 的差异",
    )
    parser.add_argument(
        "--llama-executable",
        default="",
        help="llama.cpp CLI 可执行文件路径或命令名",
    )
    parser.add_argument(
        "--llama-model-path",
        default="",
        help="llama.cpp 模型文件路径",
    )
    parser.add_argument(
        "--llama-timeout-sec",
        type=float,
        default=8.0,
        help="llama.cpp CLI 超时时间（秒）",
    )
    parser.add_argument(
        "--llama-max-tokens",
        type=int,
        default=96,
        help="llama.cpp 生成最大 token 数",
    )
    parser.add_argument(
        "--llama-temperature",
        type=float,
        default=0.0,
        help="llama.cpp temperature",
    )
    parser.add_argument(
        "--llama-prompt-via-stdin",
        action="store_true",
        help="通过 stdin 而不是 -p 传 prompt，便于兼容包装脚本",
    )
    parser.add_argument(
        "--llama-disable-mock-fallback",
        action="store_true",
        help="当 llama.cpp 不可用或输出非法时，不退回 mock backend",
    )
    parser.add_argument(
        "--llama-extra-arg",
        action="append",
        default=[],
        help="额外传给 llama.cpp CLI 的参数，可重复指定",
    )
    parser.add_argument(
        "--rkllm-runtime-path",
        default="",
        help="RKLLM runtime 动态库路径；为空时尝试系统默认 librkllmrt.so",
    )
    parser.add_argument(
        "--rkllm-model-path",
        default="",
        help="RKLLM 模型文件路径（*.rkllm）",
    )
    parser.add_argument(
        "--rkllm-prompt-profile",
        choices=tuple(sorted(SUPPORTED_RKLLM_PROMPT_PROFILES)),
        default=PROMPT_PROFILE_AUTO,
        help="RKLLM Prompt profile；auto 根据模型文件名选择 Qwen1.5/Qwen2",
    )
    parser.add_argument(
        "--rkllm-timeout-sec",
        type=float,
        default=15.0,
        help="RKLLM 推理超时时间（秒）",
    )
    parser.add_argument(
        "--rkllm-max-context-len",
        type=int,
        default=2048,
        help="RKLLM 最大 context 长度",
    )
    parser.add_argument(
        "--rkllm-max-new-tokens",
        type=int,
        default=128,
        help="RKLLM 最大生成 token 数",
    )
    parser.add_argument(
        "--rkllm-num-npu-core",
        type=int,
        default=3,
        help="RKLLM 使用的 NPU core 数",
    )
    parser.add_argument(
        "--rkllm-disable-mock-fallback",
        action="store_true",
        help="当 RKLLM 不可用或输出非法时，不退回 mock backend",
    )
    parser.add_argument(
        "--status-mode",
        choices=("unknown", "track", "hold", "scan", "return_home"),
        default="unknown",
        help="为 QUERY_STATUS 提供当前模式快照",
    )
    parser.add_argument(
        "--status-camera",
        choices=("unknown", "on", "off"),
        default="unknown",
        help="为 QUERY_STATUS 提供当前摄像头状态快照",
    )
    parser.add_argument(
        "--status-target",
        choices=("unknown", "visible", "hidden"),
        default="unknown",
        help="为 QUERY_STATUS 提供当前目标可见性快照",
    )
    parser.add_argument(
        "--status-hold-reason",
        default="",
        help="为 QUERY_STATUS 提供当前暂停原因快照",
    )
    parser.add_argument("texts", nargs="*", help="待测试短句；为空时使用内置样例")
    return parser.parse_args()


def build_voice_config(config_path: str, logger: logging.Logger):
    config_source = config_path
    try:
        import config

        config.configure(config_path)
        voice_cfg = deepcopy(config.get_settings().get("voice", {}))
    except ModuleNotFoundError as exc:
        if exc.name != "yaml":
            raise

        logger.warning(
            "未检测到 PyYAML，semantic_command_test 将使用内置最小 voice 配置，不加载 %s",
            config_path,
        )
        config_source = "builtin_voice_defaults"
        voice_cfg = {
            "semantic": {
                "enabled": False,
                "mode": "strict_command",
                "backend": "mock",
                "allow_status_query": False,
                "reject_unknown": True,
                "log_intents": True,
                "llama_cpp": {
                    "enabled": False,
                    "executable": "",
                    "model_path": "",
                    "max_tokens": 96,
                    "temperature": 0.0,
                    "timeout_sec": 8.0,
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
                    "num_npu_core": 3,
                    "timeout_sec": 15.0,
                    "fallback_to_mock": True,
                },
            }
        }

    return config_source, voice_cfg


def build_resolver(
    voice_cfg,
    *,
    mode: str,
    backend: str,
    allow_status_query: bool,
    quiet_intents: bool,
    llama_cfg,
    rkllm_cfg,
    status_provider,
    logger: logging.Logger,
):
    semantic_cfg = dict(voice_cfg.get("semantic", {}) or {})
    semantic_cfg["enabled"] = True
    semantic_cfg["mode"] = mode
    semantic_cfg["backend"] = backend
    semantic_cfg["allow_status_query"] = bool(allow_status_query)
    semantic_cfg["log_intents"] = not quiet_intents
    semantic_cfg["llama_cpp"] = dict(semantic_cfg.get("llama_cpp", {}) or {})
    semantic_cfg["llama_cpp"].update(llama_cfg)
    semantic_cfg["rkllm"] = dict(semantic_cfg.get("rkllm", {}) or {})
    semantic_cfg["rkllm"].update(rkllm_cfg)
    next_voice_cfg = deepcopy(voice_cfg)
    next_voice_cfg["semantic"] = semantic_cfg
    resolver = VoiceCommandResolver.from_voice_settings(
        next_voice_cfg,
        status_provider=status_provider,
        logger=logger,
    )
    return semantic_cfg, resolver


def build_status_provider(args):
    snapshot = {}
    if args.status_mode != "unknown":
        snapshot["mode"] = args.status_mode
    if args.status_camera == "on":
        snapshot["camera_enabled"] = True
    elif args.status_camera == "off":
        snapshot["camera_enabled"] = False
    if args.status_target == "visible":
        snapshot["target_visible"] = True
    elif args.status_target == "hidden":
        snapshot["target_visible"] = False
    if args.status_hold_reason.strip():
        snapshot["hold_reason"] = args.status_hold_reason.strip()
    if not snapshot:
        return None
    return lambda: dict(snapshot)


def resolve_cases(
    *,
    resolver: VoiceCommandResolver,
    cases,
):
    rows = []
    for label, text in cases:
        resolution = resolver.resolve(text)
        rows.append((label, text, resolution))
    return rows


def print_mode_report(
    *,
    config_source: str,
    semantic_cfg,
    rows,
    mode: str,
    status_snapshot,
):
    print(f"=== MODE: {mode} ===", flush=True)
    print(f"config={config_source}", flush=True)
    print(
        "semantic.enabled=true "
        f"mode={semantic_cfg['mode']} "
        f"backend={semantic_cfg['backend']} "
        f"allow_status_query={semantic_cfg['allow_status_query']}",
        flush=True,
    )
    if status_snapshot:
        print(f"status_snapshot={status_snapshot}", flush=True)
    if semantic_cfg["backend"] == "llama_cpp":
        llama_cfg = semantic_cfg.get("llama_cpp", {}) or {}
        print(
            "llama_cpp."
            f"enabled={llama_cfg.get('enabled', False)} "
            f"prompt_via_stdin={llama_cfg.get('prompt_via_stdin', False)} "
            f"fallback_to_mock={llama_cfg.get('fallback_to_mock', True)} "
            f"executable={llama_cfg.get('executable', '') or '-'} "
            f"model_path={llama_cfg.get('model_path', '') or '-'}",
            flush=True,
        )
    if semantic_cfg["backend"] == "rkllm":
        rkllm_cfg = semantic_cfg.get("rkllm", {}) or {}
        print(
            "rkllm."
            f"enabled={rkllm_cfg.get('enabled', False)} "
            f"fallback_to_mock={rkllm_cfg.get('fallback_to_mock', True)} "
            f"runtime_path={rkllm_cfg.get('runtime_path', '') or '-'} "
            f"model_path={rkllm_cfg.get('model_path', '') or '-'} "
            f"npu_core={rkllm_cfg.get('num_npu_core', '-')}",
            flush=True,
        )
    print("", flush=True)

    for label, text, resolution in rows:
        print(f"CASE: {label}", flush=True)
        print(f"TEXT: {text}", flush=True)
        print(f"INTENT: {resolution.intent or '-'}", flush=True)
        print(f"ROUTE: {resolution.route or '-'}", flush=True)
        print(f"STATUS: {resolution.status_label}", flush=True)
        print(f"COMMAND: {resolution.command.value}", flush=True)
        print(f"ACTION: {resolution.raw_action}", flush=True)
        print(f"SOURCE: {resolution.route_source}", flush=True)
        print(f"FALLBACK: {'YES' if resolution.fallback_used else 'NO'}", flush=True)
        print(f"DETAIL: {resolution.detail or '-'}", flush=True)
        print("", flush=True)


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger("semantic_test")

    config_source, voice_cfg = build_voice_config(args.config, logger)
    status_provider = build_status_provider(args)
    status_snapshot = status_provider() if status_provider is not None else {}
    llama_cfg = {
        "enabled": args.backend == "llama_cpp",
        "executable": args.llama_executable,
        "model_path": args.llama_model_path,
        "max_tokens": max(1, int(args.llama_max_tokens)),
        "temperature": max(0.0, float(args.llama_temperature)),
        "timeout_sec": max(0.1, float(args.llama_timeout_sec)),
        "prompt_via_stdin": bool(args.llama_prompt_via_stdin),
        "extra_args": list(args.llama_extra_arg),
        "fallback_to_mock": not args.llama_disable_mock_fallback,
    }
    rkllm_cfg = {
        "enabled": args.backend == "rkllm",
        "runtime_path": args.rkllm_runtime_path,
        "model_path": args.rkllm_model_path,
        "prompt_profile": args.rkllm_prompt_profile,
        "max_context_len": max(1, int(args.rkllm_max_context_len)),
        "max_new_tokens": max(1, int(args.rkllm_max_new_tokens)),
        "num_npu_core": max(1, int(args.rkllm_num_npu_core)),
        "timeout_sec": max(0.1, float(args.rkllm_timeout_sec)),
        "fallback_to_mock": not args.rkllm_disable_mock_fallback,
    }

    if args.texts:
        cases = [("custom", text) for text in args.texts]
    else:
        cases = list(DEFAULT_CASES)
        if args.allow_status_query:
            cases.append(("query_status_placeholder", "你现在在干嘛"))

    modes = [args.mode]
    if args.compare_modes:
        modes = ["strict_command", "semantic_fallback", "semantic_only"]

    for index, mode in enumerate(modes):
        semantic_cfg, resolver = build_resolver(
            voice_cfg,
            mode=mode,
            backend=args.backend,
            allow_status_query=args.allow_status_query,
            quiet_intents=args.quiet_intents,
            llama_cfg=llama_cfg,
            rkllm_cfg=rkllm_cfg,
            status_provider=status_provider,
            logger=logger,
        )
        rows = resolve_cases(resolver=resolver, cases=cases)
        if index > 0:
            print("", flush=True)
        print_mode_report(
            config_source=config_source,
            semantic_cfg=semantic_cfg,
            rows=rows,
            mode=mode,
            status_snapshot=status_snapshot,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
