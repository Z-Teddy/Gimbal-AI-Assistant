#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : perf_summary.py
@Author  : Z-Teddy
@Brief   : 汇总性能 CSV 与运行日志中的平均值 / 峰值 / P95 指标
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant

示例：
1. 只汇总性能监控 CSV
   python tools/perf_summary.py --csv logs/runtime_voice_perf.csv

2. 只汇总运行日志中的延迟
   python tools/perf_summary.py --log logs/rk3588_tracker.log

3. 同时汇总 CSV 和日志
   python tools/perf_summary.py \
     --csv logs/runtime_voice_perf.csv \
     --log logs/rk3588_tracker.log \
     --tail 500
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG_PATH = PROJECT_ROOT / "logs" / "rk3588_tracker.log"

CSV_FIELDS: Sequence[tuple[str, str]] = (
    ("system_cpu_percent", "system_cpu_percent"),
    ("system_mem_used_percent", "system_mem_used_percent"),
    ("system_mem_used_mb", "system_mem_used_mb"),
    ("process_cpu_percent", "process_cpu_percent"),
    ("process_rss_mb", "process_rss_mb"),
    ("process_vms_mb", "process_vms_mb"),
    ("npu_load_percent", "npu_load_percent"),
    ("npu_freq_mhz", "npu_freq_mhz"),
    ("npu_temp_c", "npu_temp_c"),
)

VOICE_RESULT_RE = re.compile(
    r"语音结果: .*? asr=(?P<asr>\d+(?:\.\d+)?)ms resolve=(?P<resolve>\d+(?:\.\d+)?)ms pipeline=(?P<pipeline>\d+(?:\.\d+)?)ms"
)
LISTENER_RESULT_RE = re.compile(
    r"语音识别完成: .*? asr=(?P<asr>\d+(?:\.\d+)?)ms resolve=(?P<resolve>\d+(?:\.\d+)?)ms pipeline=(?P<pipeline>\d+(?:\.\d+)?)ms"
)
APPLY_RESULT_RE = re.compile(
    r"主线程(?:已应用语音命令|应用语音命令失败): .*? queue_wait=(?P<queue_wait>\d+(?:\.\d+)?)ms apply=(?P<apply>\d+(?:\.\d+)?)ms end_to_apply=(?P<end_to_apply>\d+(?:\.\d+)?)ms"
)
RKLLM_SUCCESS_RE = re.compile(
    r"RKLLM Runtime 推理成功: .*? latency=(?P<latency>\d+(?:\.\d+)?)ms"
)
RKLLM_TIMEOUT_RE = re.compile(
    r"RKLLM run 超时.*? latency=(?P<latency>\d+(?:\.\d+)?)ms"
)


@dataclass(frozen=True)
class MetricSummary:
    metric: str
    count: int
    average: float
    minimum: float
    peak: float
    p95: float


def parse_args():
    parser = argparse.ArgumentParser(description="汇总性能监控 CSV 与运行日志中的关键指标")
    parser.add_argument(
        "--csv",
        action="append",
        default=[],
        help="system_perf_monitor.py 生成的 CSV 文件，可重复指定",
    )
    parser.add_argument(
        "--log",
        action="append",
        default=[],
        help=f"运行日志文件，可重复指定；例如 {DEFAULT_LOG_PATH}",
    )
    parser.add_argument(
        "--tail",
        type=int,
        default=0,
        help="只统计最后 N 行 / N 条记录；0 表示统计全部",
    )
    return parser.parse_args()


def percentile(values: Sequence[float], ratio: float) -> float:
    if not values:
        raise ValueError("percentile 需要至少一个样本")
    if len(values) == 1:
        return float(values[0])

    rank = (len(values) - 1) * ratio
    lower_index = int(math.floor(rank))
    upper_index = int(math.ceil(rank))
    lower_value = float(values[lower_index])
    upper_value = float(values[upper_index])
    if lower_index == upper_index:
        return lower_value
    weight = rank - lower_index
    return lower_value + (upper_value - lower_value) * weight


def summarize_metric(metric: str, values: Sequence[float]) -> Optional[MetricSummary]:
    filtered = [float(value) for value in values if value is not None]
    if not filtered:
        return None

    ordered = sorted(filtered)
    count = len(ordered)
    average = sum(ordered) / count
    minimum = ordered[0]
    peak = ordered[-1]
    p95 = percentile(ordered, 0.95)
    return MetricSummary(
        metric=metric,
        count=count,
        average=average,
        minimum=minimum,
        peak=peak,
        p95=p95,
    )


def read_csv_rows(path: Path, tail: int) -> List[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if tail > 0:
        return rows[-tail:]
    return rows


def parse_float(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def summarize_csv(path: Path, tail: int) -> List[MetricSummary]:
    rows = read_csv_rows(path, tail)
    summaries: List[MetricSummary] = []
    for field_name, display_name in CSV_FIELDS:
        values = [parse_float(row.get(field_name)) for row in rows]
        summary = summarize_metric(display_name, [value for value in values if value is not None])
        if summary is not None:
            summaries.append(summary)
    return summaries


def read_log_lines(path: Path, tail: int) -> List[str]:
    with path.open("r", encoding="utf-8") as handle:
        lines = handle.readlines()
    if tail > 0:
        return lines[-tail:]
    return lines


def add_group_values(store: Dict[str, List[float]], prefix: str, groups: dict) -> None:
    for key, value in groups.items():
        store.setdefault(f"{prefix}{key}_ms", []).append(float(value))


def summarize_log(path: Path, tail: int) -> List[MetricSummary]:
    lines = read_log_lines(path, tail)
    metrics: Dict[str, List[float]] = {}

    for line in lines:
        line = line.strip()
        if not line:
            continue

        match = VOICE_RESULT_RE.search(line)
        if match is not None:
            add_group_values(metrics, "runtime_", match.groupdict())
            continue

        match = LISTENER_RESULT_RE.search(line)
        if match is not None:
            add_group_values(metrics, "listener_", match.groupdict())
            continue

        match = APPLY_RESULT_RE.search(line)
        if match is not None:
            add_group_values(metrics, "apply_", match.groupdict())
            continue

        match = RKLLM_SUCCESS_RE.search(line)
        if match is not None:
            metrics.setdefault("rkllm_runtime_ms", []).append(float(match.group("latency")))
            continue

        match = RKLLM_TIMEOUT_RE.search(line)
        if match is not None:
            metrics.setdefault("rkllm_timeout_ms", []).append(float(match.group("latency")))

    summaries: List[MetricSummary] = []
    for metric_name in sorted(metrics):
        summary = summarize_metric(metric_name, metrics[metric_name])
        if summary is not None:
            summaries.append(summary)
    return summaries


def print_summary_table(title: str, summaries: Sequence[MetricSummary]) -> None:
    print(f"\n=== {title} ===")
    if not summaries:
        print("没有可汇总的数据。")
        return

    metric_width = max(len("metric"), *(len(item.metric) for item in summaries))
    count_width = max(len("samples"), *(len(str(item.count)) for item in summaries))
    avg_width = max(len("avg"), *(len(f"{item.average:.2f}") for item in summaries))
    min_width = max(len("min"), *(len(f"{item.minimum:.2f}") for item in summaries))
    peak_width = max(len("peak"), *(len(f"{item.peak:.2f}") for item in summaries))
    p95_width = max(len("p95"), *(len(f"{item.p95:.2f}") for item in summaries))

    header = (
        f"{'metric':<{metric_width}}  "
        f"{'samples':>{count_width}}  "
        f"{'avg':>{avg_width}}  "
        f"{'min':>{min_width}}  "
        f"{'peak':>{peak_width}}  "
        f"{'p95':>{p95_width}}"
    )
    print(header)
    print("-" * len(header))

    for item in summaries:
        print(
            f"{item.metric:<{metric_width}}  "
            f"{item.count:>{count_width}d}  "
            f"{item.average:>{avg_width}.2f}  "
            f"{item.minimum:>{min_width}.2f}  "
            f"{item.peak:>{peak_width}.2f}  "
            f"{item.p95:>{p95_width}.2f}"
        )


def ensure_inputs(csv_paths: Sequence[str], log_paths: Sequence[str]) -> tuple[List[Path], List[Path]]:
    resolved_csv: List[Path] = []
    resolved_log: List[Path] = []

    for raw_path in csv_paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = (PROJECT_ROOT / raw_path).resolve()
        resolved_csv.append(path)

    for raw_path in log_paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = (PROJECT_ROOT / raw_path).resolve()
        resolved_log.append(path)

    return resolved_csv, resolved_log


def main() -> int:
    args = parse_args()
    csv_paths, log_paths = ensure_inputs(args.csv, args.log)

    if not csv_paths and not log_paths:
        print("请至少提供一个 --csv 或 --log 输入。", file=sys.stderr)
        print(
            f"示例: python tools/perf_summary.py --csv logs/runtime_voice_perf.csv --log {DEFAULT_LOG_PATH}",
            file=sys.stderr,
        )
        return 2

    exit_code = 0

    for csv_path in csv_paths:
        if not csv_path.exists():
            print(f"[warn] CSV 文件不存在: {csv_path}", file=sys.stderr)
            exit_code = 1
            continue
        summaries = summarize_csv(csv_path, args.tail)
        print_summary_table(f"CSV Summary: {csv_path}", summaries)

    for log_path in log_paths:
        if not log_path.exists():
            print(f"[warn] 日志文件不存在: {log_path}", file=sys.stderr)
            exit_code = 1
            continue
        summaries = summarize_log(log_path, args.tail)
        print_summary_table(f"Log Summary: {log_path}", summaries)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
