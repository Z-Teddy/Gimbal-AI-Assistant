#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : benchmark_retinaface_fps.py
@Author  : Z-Teddy
@Brief   : RetinaFace 实时 FPS / 延迟 benchmark
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant

示例：
  python scripts/benchmark_retinaface_fps.py \
    --config configs/runtime_tracking.yaml \
    --duration 30 \
    --output logs/profiles/retinaface_benchmark.csv
"""

from __future__ import annotations

import argparse
import csv
import logging
import math
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

import cv2


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from app.camera_manager import CameraManager  # noqa: E402
from app.detectors import create_detector  # noqa: E402


DEFAULT_NPU_LOAD_PATH = Path("/sys/class/devfreq/fdab0000.npu/load")


def parse_args():
    parser = argparse.ArgumentParser(description="RetinaFace 实时 FPS / 延迟 benchmark")
    parser.add_argument(
        "--config",
        default=str(ROOT / "configs" / "runtime_tracking.yaml"),
        help="YAML 配置文件路径，建议使用 runtime_tracking.yaml",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=30.0,
        help="正式统计时长（秒），不含 warmup，默认 30 秒",
    )
    parser.add_argument(
        "--warmup-sec",
        type=float,
        default=3.0,
        help="预热时长（秒），默认 3 秒",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=0,
        help="最多统计多少帧；0 表示不限制",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="显示实时预览窗口，按 q 可提前结束",
    )
    parser.add_argument(
        "--print-every",
        type=int,
        default=30,
        help="每处理多少帧打印一次进度，默认 30",
    )
    parser.add_argument(
        "--output",
        default="",
        help="可选：逐帧 CSV 输出路径",
    )
    parser.add_argument(
        "--summary-output",
        default="",
        help="可选：将最终 summary 文本保存到文件",
    )
    parser.add_argument(
        "--npu-load-path",
        default=str(DEFAULT_NPU_LOAD_PATH),
        help="NPU load 节点路径",
    )
    parser.add_argument(
        "--npu-temp-path",
        default="",
        help="NPU 温度节点路径；为空时自动探测",
    )
    return parser.parse_args()


def read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (FileNotFoundError, PermissionError, OSError):
        return None


def discover_npu_temp_path() -> Optional[Path]:
    thermal_root = Path("/sys/class/thermal")
    for zone_path in sorted(thermal_root.glob("thermal_zone*")):
        zone_type = read_text(zone_path / "type")
        if zone_type and zone_type.replace("_", "-") == "npu-thermal":
            temp_path = zone_path / "temp"
            if temp_path.exists():
                return temp_path
    return None


def parse_npu_load_text(text: Optional[str]) -> tuple[Optional[float], Optional[float]]:
    if not text:
        return None, None

    payload = text.strip()
    if not payload:
        return None, None

    if "@" not in payload:
        try:
            return float(payload), None
        except ValueError:
            return None, None

    load_text, freq_text = payload.split("@", 1)
    load_percent = None
    freq_hz = None
    try:
        load_percent = float(load_text)
    except ValueError:
        load_percent = None

    freq_text = freq_text.strip()
    if freq_text.endswith("Hz"):
        freq_text = freq_text[:-2]
    try:
        freq_hz = float(freq_text)
    except ValueError:
        freq_hz = None
    return load_percent, freq_hz


def read_npu_metrics(load_path: Path, temp_path: Optional[Path]) -> tuple[Optional[float], Optional[float], Optional[float]]:
    load_text = read_text(load_path)
    load_percent, freq_hz = parse_npu_load_text(load_text)

    temp_c = None
    if temp_path is not None:
        temp_text = read_text(temp_path)
        if temp_text:
            try:
                temp_c = float(temp_text) / 1000.0
            except ValueError:
                temp_c = None

    return load_percent, freq_hz, temp_c


def percentile(values: Sequence[float], ratio: float) -> float:
    if not values:
        raise ValueError("percentile 需要至少一个样本")
    if len(values) == 1:
        return float(values[0])

    ordered = sorted(float(value) for value in values)
    rank = (len(ordered) - 1) * ratio
    lower_index = int(math.floor(rank))
    upper_index = int(math.ceil(rank))
    lower_value = ordered[lower_index]
    upper_value = ordered[upper_index]
    if lower_index == upper_index:
        return lower_value
    weight = rank - lower_index
    return lower_value + (upper_value - lower_value) * weight


def avg(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def maybe_make_parent(path_text: str) -> Path:
    path = Path(path_text)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def format_optional(value: Optional[float], fmt: str) -> str:
    if value is None:
        return "-"
    return format(value, fmt)


def main() -> int:
    args = parse_args()
    if args.duration <= 0:
        raise SystemExit("--duration 必须大于 0")
    if args.warmup_sec < 0:
        raise SystemExit("--warmup-sec 不能小于 0")
    if args.print_every <= 0:
        raise SystemExit("--print-every 必须大于 0")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    config.configure(args.config, mode_override="gui" if args.preview else "headless")
    settings = config.get_settings()
    detector_type = str(settings.get("detector", {}).get("type", "unknown"))

    load_path = Path(args.npu_load_path)
    temp_path = Path(args.npu_temp_path) if args.npu_temp_path else discover_npu_temp_path()

    csv_file = None
    csv_writer = None
    if args.output:
        csv_path = maybe_make_parent(args.output)
        csv_file = csv_path.open("w", encoding="utf-8", newline="")
        csv_writer = csv.writer(csv_file)
        csv_writer.writerow(
            [
                "frame_index",
                "elapsed_sec",
                "detect_latency_ms",
                "found",
                "npu_load_percent",
                "npu_freq_mhz",
                "npu_temp_c",
            ]
        )

    summary_path = maybe_make_parent(args.summary_output) if args.summary_output else None

    camera = CameraManager()
    detector = create_detector(settings)

    frame_count = 0
    empty_reads = 0
    found_count = 0
    latency_ms_values = []
    npu_load_values = []
    npu_temp_values = []
    npu_freq_values = []
    measure_started_at = None
    measure_ended_at = None
    benchmark_started_at = time.monotonic()
    warmup_end_at = benchmark_started_at + float(args.warmup_sec)
    benchmark_end_at = warmup_end_at + float(args.duration)

    print("=== RetinaFace FPS Benchmark ===", flush=True)
    print(f"config={settings.get('_meta', {}).get('config_path', args.config)}", flush=True)
    print(f"detector={detector_type}", flush=True)
    print(f"camera={config.CAM_INDEX} {config.CAM_WIDTH}x{config.CAM_HEIGHT}", flush=True)
    print(f"warmup_sec={args.warmup_sec:.1f}", flush=True)
    print(f"duration_sec={args.duration:.1f}", flush=True)
    print(f"preview={args.preview}", flush=True)
    print(f"npu_load_path={load_path}", flush=True)
    print(f"npu_temp_path={temp_path or '-'}", flush=True)
    print("", flush=True)

    try:
        while True:
            now = time.monotonic()
            if now >= benchmark_end_at:
                break
            if args.max_frames > 0 and frame_count >= args.max_frames:
                break

            frame = camera.read_frame()
            if frame is None:
                empty_reads += 1
                continue

            detect_started_at = time.monotonic()
            result = detector.detect(frame)
            detect_finished_at = time.monotonic()

            if args.preview:
                cv2.imshow("RetinaFace Benchmark", result.annotated_frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

            if detect_finished_at < warmup_end_at:
                continue

            if measure_started_at is None:
                measure_started_at = detect_started_at
            measure_ended_at = detect_finished_at

            frame_count += 1
            if result.found:
                found_count += 1

            detect_latency_ms = max(0.0, (detect_finished_at - detect_started_at) * 1000.0)
            latency_ms_values.append(detect_latency_ms)

            npu_load_percent, npu_freq_hz, npu_temp_c = read_npu_metrics(load_path, temp_path)
            if npu_load_percent is not None:
                npu_load_values.append(npu_load_percent)
            if npu_freq_hz is not None:
                npu_freq_values.append(npu_freq_hz / 1_000_000.0)
            if npu_temp_c is not None:
                npu_temp_values.append(npu_temp_c)

            elapsed_sec = max(0.0, detect_finished_at - measure_started_at)
            if csv_writer is not None:
                csv_writer.writerow(
                    [
                        frame_count,
                        f"{elapsed_sec:.6f}",
                        f"{detect_latency_ms:.3f}",
                        int(bool(result.found)),
                        "" if npu_load_percent is None else f"{npu_load_percent:.3f}",
                        "" if npu_freq_hz is None else f"{npu_freq_hz / 1_000_000.0:.3f}",
                        "" if npu_temp_c is None else f"{npu_temp_c:.3f}",
                    ]
                )
                csv_file.flush()

            if frame_count % args.print_every == 0 and measure_started_at is not None:
                measured_sec = max(1e-6, measure_ended_at - measure_started_at)
                fps = frame_count / measured_sec
                print(
                    f"[progress] frames={frame_count} fps={fps:.2f} "
                    f"avg_latency_ms={avg(latency_ms_values):.2f} "
                    f"found_rate={found_count / frame_count * 100.0:.1f}%",
                    flush=True,
                )
    finally:
        if csv_file is not None:
            csv_file.close()
        if hasattr(detector, "close"):
            detector.close()
        camera.close()
        if args.preview:
            cv2.destroyAllWindows()

    if frame_count <= 0 or measure_started_at is None or measure_ended_at is None:
        print("正式统计阶段没有采到任何有效帧，请检查摄像头、模型和运行时。", flush=True)
        return 1

    measured_sec = max(1e-6, measure_ended_at - measure_started_at)
    fps = frame_count / measured_sec
    found_rate = found_count / frame_count * 100.0
    avg_latency_ms = avg(latency_ms_values)
    min_latency_ms = min(latency_ms_values)
    p95_latency_ms = percentile(latency_ms_values, 0.95)
    peak_latency_ms = max(latency_ms_values)
    avg_npu_load = avg(npu_load_values) if npu_load_values else None
    avg_npu_freq = avg(npu_freq_values) if npu_freq_values else None
    avg_npu_temp = avg(npu_temp_values) if npu_temp_values else None
    peak_npu_temp = max(npu_temp_values) if npu_temp_values else None

    summary_lines = [
        "=== RetinaFace FPS Benchmark Summary ===",
        f"config={settings.get('_meta', {}).get('config_path', args.config)}",
        f"detector={detector_type}",
        f"measured_frames={frame_count}",
        f"measured_sec={measured_sec:.2f}",
        f"empty_reads={empty_reads}",
        f"avg_fps={fps:.2f}",
        f"found_rate={found_rate:.2f}%",
        f"detect_latency_avg_ms={avg_latency_ms:.2f}",
        f"detect_latency_min_ms={min_latency_ms:.2f}",
        f"detect_latency_p95_ms={p95_latency_ms:.2f}",
        f"detect_latency_peak_ms={peak_latency_ms:.2f}",
        f"npu_load_avg_percent={format_optional(avg_npu_load, '.2f')}",
        f"npu_freq_avg_mhz={format_optional(avg_npu_freq, '.2f')}",
        f"npu_temp_avg_c={format_optional(avg_npu_temp, '.2f')}",
        f"npu_temp_peak_c={format_optional(peak_npu_temp, '.2f')}",
    ]

    print("", flush=True)
    print("\n".join(summary_lines), flush=True)

    if summary_path is not None:
        summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
        print(f"summary_saved={summary_path}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
