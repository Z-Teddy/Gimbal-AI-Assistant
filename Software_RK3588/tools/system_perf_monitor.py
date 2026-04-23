#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : system_perf_monitor.py
@Author  : Z-Teddy
@Brief   : 实时监控 RK3588 系统 / 进程 / NPU 性能的小工具
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant

支持两种常见用法：
1. 先手动启动主程序，再用本脚本附着监控：
   python tools/system_perf_monitor.py --pid-pattern "main.py"

2. 直接让本脚本包着测试命令一起跑：
   python tools/system_perf_monitor.py \
     --pid-pattern "main.py" \
     --output logs/runtime_voice_perf.csv \
     -- bash scripts/run_voice.sh --headless
"""

from __future__ import annotations

import argparse
import csv
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_NPU_LOAD_PATH = Path("/sys/class/devfreq/fdab0000.npu/load")


@dataclass(frozen=True)
class CpuTimes:
    total: int
    idle: int


@dataclass(frozen=True)
class ProcessSample:
    pid: int
    name: str
    total_ticks: int
    rss_bytes: int
    vms_bytes: int


def parse_args():
    parser = argparse.ArgumentParser(description="实时采样系统 / 进程 / NPU 性能")
    parser.add_argument("--pid", type=int, default=0, help="直接监控指定 PID")
    parser.add_argument(
        "--pid-pattern",
        default="",
        help="从 /proc/*/cmdline 中匹配目标进程，例如 main.py",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="采样周期，单位秒，默认 1.0",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="总采样时长，单位秒；0 表示一直运行",
    )
    parser.add_argument(
        "--output",
        default="",
        help="可选 CSV 输出路径，例如 logs/runtime_voice_perf.csv",
    )
    parser.add_argument(
        "--npu-load-path",
        default=str(DEFAULT_NPU_LOAD_PATH),
        help="NPU load 节点路径",
    )
    parser.add_argument(
        "--npu-temp-path",
        default="",
        help="NPU 温度节点路径；为空时自动探测 npu-thermal",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="可选：通过 `-- <command ...>` 直接启动被测命令",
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

    hwmon_root = Path("/sys/class/hwmon")
    for hwmon_path in sorted(hwmon_root.glob("hwmon*")):
        name = read_text(hwmon_path / "name")
        if name and name.replace("_", "-") == "npu-thermal":
            temp_path = hwmon_path / "temp1_input"
            if temp_path.exists():
                return temp_path

    return None


def parse_npu_load_text(text: Optional[str]) -> tuple[Optional[float], Optional[float]]:
    if not text:
        return None, None

    payload = text.strip()
    if not payload:
        return None, None

    load_percent = None
    freq_hz = None

    if "@" in payload:
        load_text, freq_text = payload.split("@", 1)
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

    try:
        load_percent = float(payload)
    except ValueError:
        load_percent = None
    return load_percent, None


def read_cpu_times() -> CpuTimes:
    with Path("/proc/stat").open("r", encoding="utf-8") as handle:
        first_line = handle.readline().strip()
    fields = first_line.split()
    if not fields or fields[0] != "cpu":
        raise RuntimeError("无法解析 /proc/stat")

    values = [int(item) for item in fields[1:]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    total = sum(values)
    return CpuTimes(total=total, idle=idle)


def read_meminfo() -> tuple[Optional[float], Optional[float], Optional[float]]:
    total_kb = None
    available_kb = None
    try:
        with Path("/proc/meminfo").open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    total_kb = float(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    available_kb = float(line.split()[1])
    except (FileNotFoundError, PermissionError, OSError):
        return None, None, None

    if not total_kb or available_kb is None:
        return None, None, None

    used_kb = max(0.0, total_kb - available_kb)
    used_percent = used_kb / total_kb * 100.0 if total_kb > 0 else None
    return used_percent, used_kb / 1024.0, total_kb / 1024.0


def parse_process_stat_text(pid: int, text: str) -> ProcessSample:
    start = text.find("(")
    end = text.rfind(")")
    if start < 0 or end <= start:
        raise ValueError("无法解析 /proc/<pid>/stat 中的 comm 字段")

    name = text[start + 1 : end]
    tail = text[end + 2 :].split()
    if len(tail) < 22:
        raise ValueError("进程 stat 字段数量不足")

    utime = int(tail[11])
    stime = int(tail[12])
    vms_bytes = int(tail[20])
    rss_pages = int(tail[21])
    rss_bytes = rss_pages * os.sysconf("SC_PAGE_SIZE")

    return ProcessSample(
        pid=pid,
        name=name,
        total_ticks=utime + stime,
        rss_bytes=rss_bytes,
        vms_bytes=vms_bytes,
    )


def read_process_sample(pid: int) -> Optional[ProcessSample]:
    stat_path = Path("/proc") / str(pid) / "stat"
    text = read_text(stat_path)
    if not text:
        return None
    try:
        return parse_process_stat_text(pid, text)
    except (ValueError, OSError):
        return None


def compute_system_cpu_percent(previous: Optional[CpuTimes], current: CpuTimes) -> Optional[float]:
    if previous is None:
        return None
    total_delta = current.total - previous.total
    idle_delta = current.idle - previous.idle
    if total_delta <= 0:
        return None
    busy_delta = max(0, total_delta - idle_delta)
    return busy_delta / total_delta * 100.0


def compute_process_cpu_percent(
    previous: Optional[ProcessSample],
    current: Optional[ProcessSample],
    previous_cpu: Optional[CpuTimes],
    current_cpu: CpuTimes,
) -> Optional[float]:
    if previous is None or current is None or previous_cpu is None:
        return None
    total_delta = current_cpu.total - previous_cpu.total
    proc_delta = current.total_ticks - previous.total_ticks
    if total_delta <= 0 or proc_delta < 0:
        return None
    cpu_count = max(1, os.cpu_count() or 1)
    return proc_delta / total_delta * cpu_count * 100.0


def format_bytes_mb(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"{value / (1024.0 * 1024.0):.1f}MB"


def format_mb(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}MB"


def format_percent(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}%"


def format_temp(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}C"


def format_freq_mhz(value_hz: Optional[float]) -> str:
    if value_hz is None:
        return "-"
    return f"{value_hz / 1_000_000.0:.0f}MHz"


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


def find_pid_by_pattern(pattern: str) -> Optional[int]:
    pattern = pattern.strip()
    if not pattern:
        return None

    self_pid = os.getpid()
    candidates = []
    for proc_path in Path("/proc").iterdir():
        if not proc_path.name.isdigit():
            continue
        pid = int(proc_path.name)
        if pid == self_pid:
            continue

        cmdline_path = proc_path / "cmdline"
        cmdline_text = read_text(cmdline_path)
        if not cmdline_text:
            continue

        normalized = cmdline_text.replace("\x00", " ").strip()
        if pattern in normalized:
            candidates.append(pid)

    if not candidates:
        return None
    return max(candidates)


def start_command(command: Sequence[str]) -> subprocess.Popen:
    return subprocess.Popen(command, start_new_session=True)


def stop_command(process: subprocess.Popen, *, sig: int) -> None:
    try:
        os.killpg(process.pid, sig)
    except ProcessLookupError:
        return


def build_csv_writer(output_path: Optional[Path]):
    if output_path is None:
        return None, None

    output_path.parent.mkdir(parents=True, exist_ok=True)
    handle = output_path.open("w", encoding="utf-8", newline="")
    writer = csv.writer(handle)
    writer.writerow(
        [
            "timestamp",
            "pid",
            "process_name",
            "system_cpu_percent",
            "system_mem_used_percent",
            "system_mem_used_mb",
            "system_mem_total_mb",
            "process_cpu_percent",
            "process_rss_mb",
            "process_vms_mb",
            "npu_load_percent",
            "npu_freq_mhz",
            "npu_temp_c",
        ]
    )
    handle.flush()
    return handle, writer


def main() -> int:
    args = parse_args()
    if args.command and args.command[0] == "--":
        args.command = args.command[1:]

    if args.interval <= 0:
        raise SystemExit("--interval 必须大于 0")
    if args.duration < 0:
        raise SystemExit("--duration 不能小于 0")

    load_path = Path(args.npu_load_path)
    temp_path = Path(args.npu_temp_path) if args.npu_temp_path else discover_npu_temp_path()
    output_path = Path(args.output) if args.output else None

    csv_handle, csv_writer = build_csv_writer(output_path)
    child = None
    child_returncode = 0
    target_pid = int(args.pid) if args.pid > 0 else None
    target_name = "-"
    pattern_wait_logged = False

    try:
        if args.command:
            child = start_command(args.command)
            print(f"[monitor] 已启动命令 pid={child.pid}: {' '.join(args.command)}", flush=True)
            if target_pid is None and not args.pid_pattern:
                target_pid = child.pid

        if temp_path is not None:
            print(f"[monitor] NPU 温度节点: {temp_path}", flush=True)
        else:
            print("[monitor] 未找到 NPU 温度节点，将跳过温度采样", flush=True)

        if load_path.exists():
            print(f"[monitor] NPU 负载节点: {load_path}", flush=True)
        else:
            print(f"[monitor] NPU 负载节点不存在: {load_path}", flush=True)

        if output_path is not None:
            print(f"[monitor] CSV 输出: {output_path}", flush=True)

        start_at = time.monotonic()
        previous_cpu = None
        previous_process = None

        while True:
            if args.pid_pattern:
                found_pid = find_pid_by_pattern(args.pid_pattern)
                if found_pid is not None:
                    if found_pid != target_pid:
                        target_pid = found_pid
                        previous_process = None
                        pattern_wait_logged = False
                elif not pattern_wait_logged:
                    print(f"[monitor] 等待匹配进程: pattern={args.pid_pattern!r}", flush=True)
                    pattern_wait_logged = True
                    target_pid = None
                    previous_process = None

            current_cpu = read_cpu_times()
            system_cpu_percent = compute_system_cpu_percent(previous_cpu, current_cpu)
            system_mem_percent, system_mem_used_mb, system_mem_total_mb = read_meminfo()

            process_sample = None
            process_cpu_percent = None
            process_rss_mb = None
            process_vms_mb = None
            if target_pid is not None:
                process_sample = read_process_sample(target_pid)
                if process_sample is None:
                    target_name = "-"
                    if not args.pid_pattern and child is None:
                        print(f"[monitor] 目标进程不存在，停止监控: pid={target_pid}", flush=True)
                        break
                    target_pid = None
                    previous_process = None
                else:
                    target_name = process_sample.name
                    process_cpu_percent = compute_process_cpu_percent(
                        previous_process,
                        process_sample,
                        previous_cpu,
                        current_cpu,
                    )
                    process_rss_mb = process_sample.rss_bytes / (1024.0 * 1024.0)
                    process_vms_mb = process_sample.vms_bytes / (1024.0 * 1024.0)

            npu_load_percent, npu_freq_hz, npu_temp_c = read_npu_metrics(load_path, temp_path)

            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            line = (
                f"{timestamp} | "
                f"sys_cpu={format_percent(system_cpu_percent)} "
                f"sys_mem={format_percent(system_mem_percent)} "
                f"proc_cpu={format_percent(process_cpu_percent)} "
                f"rss={format_mb(process_rss_mb)} "
                f"vms={format_mb(process_vms_mb)} "
                f"npu={format_percent(npu_load_percent)}@{format_freq_mhz(npu_freq_hz)} "
                f"npu_temp={format_temp(npu_temp_c)} "
                f"pid={target_pid or '-'} "
                f"name={target_name}"
            )
            print(line, flush=True)

            if csv_writer is not None:
                csv_writer.writerow(
                    [
                        timestamp,
                        target_pid or "",
                        target_name if target_name != "-" else "",
                        "" if system_cpu_percent is None else f"{system_cpu_percent:.3f}",
                        "" if system_mem_percent is None else f"{system_mem_percent:.3f}",
                        "" if system_mem_used_mb is None else f"{system_mem_used_mb:.3f}",
                        "" if system_mem_total_mb is None else f"{system_mem_total_mb:.3f}",
                        "" if process_cpu_percent is None else f"{process_cpu_percent:.3f}",
                        "" if process_rss_mb is None else f"{process_rss_mb:.3f}",
                        "" if process_vms_mb is None else f"{process_vms_mb:.3f}",
                        "" if npu_load_percent is None else f"{npu_load_percent:.3f}",
                        "" if npu_freq_hz is None else f"{npu_freq_hz / 1_000_000.0:.3f}",
                        "" if npu_temp_c is None else f"{npu_temp_c:.3f}",
                    ]
                )
                csv_handle.flush()

            previous_cpu = current_cpu
            previous_process = process_sample

            if child is not None and child.poll() is not None:
                child_returncode = int(child.returncode or 0)
                print(f"[monitor] 被测命令已退出，returncode={child.returncode}", flush=True)
                break

            if args.duration > 0 and (time.monotonic() - start_at) >= args.duration:
                print("[monitor] 已达到指定 duration，停止采样", flush=True)
                if child is not None and child.poll() is None:
                    stop_command(child, sig=signal.SIGINT)
                    time.sleep(0.3)
                    if child.poll() is None:
                        stop_command(child, sig=signal.SIGTERM)
                        time.sleep(0.5)
                    if child.poll() is None:
                        stop_command(child, sig=signal.SIGKILL)
                        time.sleep(0.2)
                    if child.poll() is not None:
                        child_returncode = int(child.returncode or 0)
                break

            time.sleep(args.interval)

    except KeyboardInterrupt:
        print("\n[monitor] 收到 Ctrl+C，准备退出。", flush=True)
        if child is not None and child.poll() is None:
            stop_command(child, sig=signal.SIGINT)
            time.sleep(0.3)
            if child.poll() is None:
                stop_command(child, sig=signal.SIGTERM)
                time.sleep(0.5)
            if child.poll() is None:
                stop_command(child, sig=signal.SIGKILL)
                time.sleep(0.2)
        if child is not None and child.poll() is not None:
            child_returncode = int(child.returncode or 0)
    finally:
        if csv_handle is not None:
            csv_handle.close()

    return child_returncode


if __name__ == "__main__":
    raise SystemExit(main())
