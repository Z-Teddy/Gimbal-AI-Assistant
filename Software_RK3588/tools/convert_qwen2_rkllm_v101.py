#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : convert_qwen2_rkllm_v101.py
@Author  : Z-Teddy
@Brief   : 使用 RKLLM Toolkit 1.0.1 将固定版本的 Qwen2-0.5B-Instruct 转换为 RK3588 W8A8 模型
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import argparse
import hashlib
import json
import platform
import sys
import time
from pathlib import Path

import rkllm
import torch
import transformers
from rkllm.api import RKLLM


EXPECTED_MODEL_TYPE = "qwen2"
EXPECTED_ARCHITECTURE = "Qwen2ForCausalLM"
EXPECTED_SOURCE_REVISION = "c540970f9e29518b1d8f06ab8b24cba66ad77b6d"
EXPECTED_SOURCE_WEIGHT_SHA256 = "130282af0dfa9fe5840737cc49a0d339d06075f83c5a315c3372c9a0740d0b96"
TARGET_PLATFORM = "rk3588"
QUANTIZED_DTYPE = "w8a8"
OPTIMIZATION_LEVEL = 1


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def event(name: str, **fields: object) -> None:
    print(json.dumps({"event": name, **fields}, ensure_ascii=False), flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    model_dir = args.model_dir.resolve()
    output = args.output.resolve()
    config_path = model_dir / "config.json"
    weight_path = model_dir / "model.safetensors"

    if not config_path.is_file() or not weight_path.is_file():
        raise FileNotFoundError("model directory lacks config.json or model.safetensors")
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing output: {output}")

    config = json.loads(config_path.read_text(encoding="utf-8"))
    architectures = config.get("architectures", [])
    if config.get("model_type") != EXPECTED_MODEL_TYPE:
        raise ValueError(f"unexpected model_type: {config.get('model_type')!r}")
    if EXPECTED_ARCHITECTURE not in architectures:
        raise ValueError(f"unexpected architectures: {architectures!r}")

    source_weight_sha256 = sha256_file(weight_path)
    if source_weight_sha256 != EXPECTED_SOURCE_WEIGHT_SHA256:
        raise ValueError(
            "source weight SHA-256 mismatch: "
            f"expected {EXPECTED_SOURCE_WEIGHT_SHA256}, got {source_weight_sha256}"
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    event(
        "conversion_start",
        python=sys.version.split()[0],
        platform=platform.platform(),
        rkllm_version=(Path(rkllm.__path__[0]) / "VERSION").read_text().strip(),
        torch_version=torch.__version__,
        transformers_version=transformers.__version__,
        model_dir=str(model_dir),
        source_revision=EXPECTED_SOURCE_REVISION,
        source_weight_sha256=source_weight_sha256,
        output=str(output),
        do_quantization=True,
        optimization_level=OPTIMIZATION_LEVEL,
        quantized_dtype=QUANTIZED_DTYPE,
        target_platform=TARGET_PLATFORM,
    )

    started = time.monotonic()
    converter = RKLLM()
    load_started = time.monotonic()
    ret = converter.load_huggingface(model=str(model_dir), device="cpu")
    event("load_huggingface_done", return_code=ret, elapsed_sec=round(time.monotonic() - load_started, 3))
    if ret != 0:
        return ret

    build_started = time.monotonic()
    ret = converter.build(
        do_quantization=True,
        optimization_level=OPTIMIZATION_LEVEL,
        quantized_dtype=QUANTIZED_DTYPE,
        target_platform=TARGET_PLATFORM,
    )
    event("build_done", return_code=ret, elapsed_sec=round(time.monotonic() - build_started, 3))
    if ret != 0:
        return ret

    export_started = time.monotonic()
    ret = converter.export_rkllm(str(output))
    event("export_done", return_code=ret, elapsed_sec=round(time.monotonic() - export_started, 3))
    if ret != 0:
        return ret

    event(
        "conversion_complete",
        elapsed_sec=round(time.monotonic() - started, 3),
        output_size=output.stat().st_size,
        output_sha256=sha256_file(output),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
