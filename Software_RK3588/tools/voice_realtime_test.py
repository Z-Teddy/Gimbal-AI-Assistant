#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : voice_realtime_test.py
@Author  : Z-Teddy
@Brief   : 实时语音监听独立测试工具
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import argparse
import logging
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.voice.config import (
    DEFAULT_AUTO_GAIN_MAX_BOOST,
    DEFAULT_AUTO_GAIN_MIN_RMS,
    DEFAULT_AUTO_GAIN_TARGET_RMS,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_COOLDOWN_SEC,
    DEFAULT_INPUT_GAIN,
    DEFAULT_MAX_SPEECH_SEC,
    DEFAULT_MIN_SPEECH_SEC,
    DEFAULT_RECORD_DEVICE_KEYWORD,
    DEFAULT_SILENCE_SEC,
    DEFAULT_VAD_THRESHOLD,
    VoiceRuntimeConfig,
)
from app.voice.realtime_listener import VoiceRecognitionResult, VoiceRealtimeListener
from app.voice.runtime_bridge import VoiceRuntimeBridge


def parse_args():
    parser = argparse.ArgumentParser(description="实时长驻语音监听测试工具")
    parser.add_argument(
        "--device-keyword",
        default=DEFAULT_RECORD_DEVICE_KEYWORD,
        help="用于从 arecord -l 中匹配 USB 麦克风的关键字",
    )
    parser.add_argument(
        "--cooldown",
        type=float,
        default=DEFAULT_COOLDOWN_SEC,
        help="同一动作的冷却时间，单位秒",
    )
    parser.add_argument(
        "--gain",
        type=float,
        default=DEFAULT_INPUT_GAIN,
        help="软件输入增益，默认 1.0",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help="每次从 arecord 读取的采样点数，默认使用主配置推荐值",
    )
    parser.add_argument(
        "--max-speech-sec",
        type=float,
        default=DEFAULT_MAX_SPEECH_SEC,
        help="单段语音最长时长，默认 8.0 秒",
    )
    parser.add_argument(
        "--vad-threshold",
        type=float,
        default=DEFAULT_VAD_THRESHOLD,
        help="Silero VAD 阈值，默认 0.35",
    )
    parser.add_argument(
        "--min-speech-sec",
        type=float,
        default=DEFAULT_MIN_SPEECH_SEC,
        help="最短语音段时长，默认 0.3 秒",
    )
    parser.add_argument(
        "--silence-sec",
        type=float,
        default=DEFAULT_SILENCE_SEC,
        help="结束判定静音时长，默认 0.6 秒",
    )
    parser.add_argument(
        "--auto-gain-target-rms",
        type=float,
        default=DEFAULT_AUTO_GAIN_TARGET_RMS,
        help="自动增益目标 RMS，默认使用主配置推荐值",
    )
    parser.add_argument(
        "--auto-gain-max-boost",
        type=float,
        default=DEFAULT_AUTO_GAIN_MAX_BOOST,
        help="自动增益最大附加放大量，默认使用主配置推荐值",
    )
    parser.add_argument(
        "--auto-gain-min-rms",
        type=float,
        default=DEFAULT_AUTO_GAIN_MIN_RMS,
        help="只有超过该 RMS 才会触发自动增益，避免放大纯静音",
    )
    parser.add_argument(
        "--disable-auto-gain",
        action="store_true",
        help="关闭自动增益，只保留固定输入增益",
    )
    parser.add_argument(
        "--execute-actions",
        action="store_true",
        help="识别成功后，真正桥接到当前仓库的 serial/camera 控制",
    )
    parser.add_argument("--debug", action="store_true", help="输出更详细的调试日志")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    runtime_config = VoiceRuntimeConfig(
        record_device_keyword=args.device_keyword,
        cooldown_sec=args.cooldown,
        max_speech_sec=args.max_speech_sec,
        chunk_size=args.chunk_size,
        input_gain=args.gain,
        vad_threshold=args.vad_threshold,
        min_speech_sec=args.min_speech_sec,
        silence_sec=args.silence_sec,
        auto_gain_enabled=not args.disable_auto_gain,
        auto_gain_target_rms=args.auto_gain_target_rms,
        auto_gain_max_boost=args.auto_gain_max_boost,
        auto_gain_min_rms=args.auto_gain_min_rms,
    )
    listener = VoiceRealtimeListener(runtime_config=runtime_config, debug=args.debug)
    runtime_bridge = VoiceRuntimeBridge() if args.execute_actions else None

    print(
        f"开始实时语音监听，device_keyword={runtime_config.record_device_keyword!r}，按 Ctrl+C 退出。",
        flush=True,
    )
    print(
        f"语音调优: chunk={runtime_config.chunk_size} gain={runtime_config.input_gain:.1f}x auto_gain={runtime_config.auto_gain_enabled} target_rms={runtime_config.auto_gain_target_rms:.3f} max_boost={runtime_config.auto_gain_max_boost:.1f}x min_rms={runtime_config.auto_gain_min_rms:.3f} max_speech={runtime_config.max_speech_sec:.2f}s vad_threshold={runtime_config.vad_threshold:.2f} min_speech={runtime_config.min_speech_sec:.2f}s silence={runtime_config.silence_sec:.2f}s",
        flush=True,
    )
    if args.execute_actions:
        print("已开启真实动作执行：mode 命令将走 SerialController，camera 命令将走 CameraManager。", flush=True)

    def handle_result(result: VoiceRecognitionResult) -> None:
        print(f"ASR: {result.text}", flush=True)
        print(f"CMD: {result.command.value}", flush=True)
        print(f"ACTION: {result.action}", flush=True)
        if args.debug and result.segment_path:
            print(f"SEGMENT: {result.segment_path}", flush=True)

        if runtime_bridge is not None and not result.suppressed and result.raw_action != "noop":
            bridge_result = runtime_bridge.execute(result.command)
            logging.getLogger(__name__).info(
                "动作执行: success=%s detail=%s action=%s",
                bridge_result.success,
                bridge_result.detail,
                bridge_result.action,
            )

        print("", flush=True)

    try:
        listener.run_forever(on_result=handle_result)
    except KeyboardInterrupt:
        print("\n收到 Ctrl+C，语音监听已退出。", flush=True)
    finally:
        listener.stop()
        if runtime_bridge is not None:
            runtime_bridge.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
