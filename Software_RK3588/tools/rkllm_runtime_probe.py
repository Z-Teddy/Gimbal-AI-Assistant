#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : rkllm_runtime_probe.py
@Author  : Z-Teddy
@Brief   : RKLLM Runtime 最小探测工具，优先验证板端 runtime 与模型加载
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import argparse
import logging
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.llm.json_parser import parse_semantic_json_output
from app.llm.prompt_profiles import (
    PROMPT_PROFILE_AUTO,
    SUPPORTED_RKLLM_PROMPT_PROFILES,
)
from app.llm.prompts import build_semantic_json_prompt
from app.llm.rkllm_backend import RKLLMBackendConfig, RKLLMSemanticBackend


def parse_args():
    parser = argparse.ArgumentParser(description="RKLLM Runtime 最小探测工具")
    parser.add_argument("--runtime-path", default="/usr/lib/librkllmrt.so", help="RKLLM runtime 路径")
    parser.add_argument("--model-path", required=True, help="RKLLM 模型路径（*.rkllm）")
    parser.add_argument(
        "--prompt-profile",
        choices=tuple(sorted(SUPPORTED_RKLLM_PROMPT_PROFILES)),
        default=PROMPT_PROFILE_AUTO,
        help="Prompt profile；auto 会根据模型文件名识别 Qwen1.5/Qwen2",
    )
    parser.add_argument("--timeout-sec", type=float, default=15.0, help="推理超时时间（秒）")
    parser.add_argument("--max-context-len", type=int, default=2048, help="最大 context 长度")
    parser.add_argument("--max-new-tokens", type=int, default=128, help="最大生成 token 数")
    parser.add_argument("--num-npu-core", type=int, default=3, help="使用的 NPU core 数")
    parser.add_argument(
        "--allow-status-query",
        action="store_true",
        help="允许 QUERY_STATUS 解析",
    )
    parser.add_argument(
        "--print-prompt",
        action="store_true",
        help="打印最终发送给 RKLLM 的 prompt",
    )
    parser.add_argument("text", help="待测试短句")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger("rkllm_probe")

    config = RKLLMBackendConfig(
        enabled=True,
        runtime_path=args.runtime_path,
        model_path=args.model_path,
        prompt_profile=args.prompt_profile,
        max_context_len=max(1, int(args.max_context_len)),
        max_new_tokens=max(1, int(args.max_new_tokens)),
        num_npu_core=max(1, int(args.num_npu_core)),
        timeout_sec=max(0.1, float(args.timeout_sec)),
        fallback_to_mock=False,
    )
    backend = RKLLMSemanticBackend(config=config, logger=logger)
    prompt = build_semantic_json_prompt(
        args.text,
        allow_status_query=bool(args.allow_status_query),
        prompt_profile=backend.prompt_profile,
    )

    print(f"prompt_profile={backend.prompt_profile}", flush=True)
    print(f"prompt_version={backend.prompt_version}", flush=True)
    print(f"runtime_path={config.runtime_path or 'librkllmrt.so'}", flush=True)
    print(f"model_path={config.model_path}", flush=True)
    print(f"allow_status_query={args.allow_status_query}", flush=True)
    print("", flush=True)

    if args.print_prompt:
        print("=== PROMPT ===", flush=True)
        print(prompt, flush=True)
        print("", flush=True)

    try:
        raw_output, error_reason = backend.probe_prompt(prompt)
        print("=== RKLLM RESULT ===", flush=True)
        print(f"error={error_reason or '-'}", flush=True)
        print(f"raw_output={raw_output or '-'}", flush=True)
        print("", flush=True)

        if error_reason:
            return 1

        intent, parse_error = parse_semantic_json_output(
            raw_output,
            source_text=args.text,
            backend_name="rkllm",
            allow_status_query=bool(args.allow_status_query),
        )
        print("=== PARSE RESULT ===", flush=True)
        print(f"intent={intent or '-'}", flush=True)
        print(f"parse_error={parse_error or '-'}", flush=True)
        return 0 if intent is not None else 2
    finally:
        backend.close()


if __name__ == "__main__":
    raise SystemExit(main())
