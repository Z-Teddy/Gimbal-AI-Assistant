#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : realtime_listener.py
@Author  : Z-Teddy
@Brief   : USB 麦克风实时监听与命令识别
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import logging
import re
import subprocess
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
import soundfile as sf

try:
    import sherpa_onnx
except ImportError as exc:  # pragma: no cover - 依赖缺失时给出更清晰提示
    raise RuntimeError("未检测到 sherpa_onnx，请在 gimbal conda 环境中运行。") from exc

from app.voice.asr_runner import decode_samples
from app.voice.command_parser import VoiceCommand, parse_command
from app.voice.config import DEFAULT_RECORD_DEVICE_KEYWORD, VoiceRuntimeConfig
from app.voice.wake_word import WakeWordGate


_CARD_LINE_RE = re.compile(r"^card\s+(\d+):")


class AudioDeviceNotFoundError(RuntimeError):
    """未找到指定录音设备。"""


def apply_audio_gain(
    samples,
    *,
    input_gain: float,
    auto_gain_enabled: bool,
    auto_gain_target_rms: float,
    auto_gain_max_boost: float,
    auto_gain_min_rms: float,
) -> np.ndarray:
    """对音频做直流偏置去除、固定增益与温和自动增益。"""
    waveform = np.asarray(samples, dtype=np.float32)
    if waveform.size == 0:
        return waveform.reshape(-1)

    waveform = waveform - float(np.mean(waveform))
    if input_gain != 1.0:
        waveform = waveform * float(input_gain)

    if auto_gain_enabled:
        rms = float(np.sqrt(np.mean(np.square(waveform)))) if waveform.size else 0.0
        if auto_gain_min_rms < rms < auto_gain_target_rms:
            boost = min(float(auto_gain_target_rms) / max(rms, 1e-6), float(auto_gain_max_boost))
            waveform = waveform * boost

    return np.clip(waveform, -1.0, 1.0).astype(np.float32, copy=False)


@dataclass(frozen=True)
class VoiceRecognitionResult:
    text: str
    command: VoiceCommand
    action: str
    raw_action: str
    speech_duration_sec: float
    segment_ready_at_monotonic: float = 0.0
    recognized_at_monotonic: float = 0.0
    asr_latency_ms: float = 0.0
    resolve_latency_ms: float = 0.0
    pipeline_latency_ms: float = 0.0
    device: str = ""
    suppressed: bool = False
    segment_path: str = ""
    status_label: str = ""
    route_source: str = ""
    resolution_detail: str = ""
    fallback_used: bool = False
    utterance_route: str = ""
    reply_text: str = ""
    reply_source: str = ""


class VoiceRealtimeListener:
    """
    常驻监听 USB 麦克风，检测语音段并输出命令识别结果。

    设计上保持独立，后续可以在主程序中将 run_forever() 放入单独线程。
    状态机流转为: idle -> speech_started -> buffering -> speech_end -> decode -> cooldown。
    """

    def __init__(
        self,
        runtime_config: Optional[VoiceRuntimeConfig] = None,
        *,
        device_keyword: Optional[str] = None,
        cooldown_sec: Optional[float] = None,
        command_resolver: Optional[Any] = None,
        activity_callback: Optional[Callable[[str, bool], None]] = None,
        wake_word_gate: Optional[WakeWordGate] = None,
        debug: bool = False,
    ):
        config = runtime_config or VoiceRuntimeConfig()
        if device_keyword is not None:
            config = replace(config, record_device_keyword=device_keyword)
        if cooldown_sec is not None:
            config = replace(config, cooldown_sec=float(cooldown_sec))

        self.config = config.validate()
        self.debug = bool(debug)
        self.logger = logging.getLogger(__name__)
        self._stop_event = threading.Event()
        self._recorder_process = None
        self._vad_window_size = 512
        self._vad = self._create_vad()
        self._state = "idle"
        self._speech_detected = False
        self._last_action = ""
        self._last_action_at = 0.0
        self._chunk_count = 0
        self._window_count = 0
        self._total_bytes = 0
        self._last_chunk_log_at = 0.0
        self._pcm_remainder = b""
        self._vad_input_buffer = np.empty((0,), dtype=np.float32)
        self._segment_index = 0
        self._last_wake_reject_log_at = 0.0
        self._pause_lock = threading.Lock()
        self._capture_paused = False
        self._capture_suspend_until = 0.0
        self._capture_pause_reason = ""
        self._vad_reset_requested = False
        self._debug_dump_dir = Path(self.config.debug_dump_dir)
        if command_resolver is None:
            from app.voice.semantic_resolver import VoiceCommandResolver

            command_resolver = VoiceCommandResolver()
        self._command_resolver = command_resolver
        self._activity_callback = activity_callback
        self._wake_word_gate = wake_word_gate or WakeWordGate()
        if self.debug:
            self._debug_dump_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def resolve_record_device(keyword: str = DEFAULT_RECORD_DEVICE_KEYWORD) -> str:
        """从 `arecord -l` 输出中解析 USB 麦克风卡号。"""
        try:
            result = subprocess.run(
                ["arecord", "-l"],
                check=False,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("未找到 arecord，请确认系统已安装 ALSA 录音工具。") from exc

        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            raise RuntimeError(f"`arecord -l` 执行失败: {stderr or 'unknown error'}")

        for line in result.stdout.splitlines():
            if keyword not in line:
                continue

            match = _CARD_LINE_RE.search(line.strip())
            if not match:
                raise RuntimeError(f"匹配到了 USB 麦克风，但无法解析 card 编号: {line.strip()}")

            card_index = match.group(1)
            return f"plughw:{card_index},0"

        raise AudioDeviceNotFoundError(
            f"未检测到 USB 麦克风，关键字={keyword!r}。请先执行 `arecord -l` 确认设备是否存在。"
        )

    def stop(self) -> None:
        """请求停止监听。"""
        self._stop_event.set()
        self._stop_recorder()

    def set_capture_paused(self, paused: bool, *, reason: str = "") -> None:
        with self._pause_lock:
            self._capture_paused = bool(paused)
            if paused:
                self._capture_pause_reason = str(reason or "external_pause")
                self._vad_reset_requested = True
            elif time.monotonic() >= self._capture_suspend_until:
                self._capture_pause_reason = ""

    def suspend_capture_for(self, duration_sec: float, *, reason: str = "") -> None:
        duration_sec = max(0.0, float(duration_sec))
        if duration_sec <= 0.0:
            return
        now = time.monotonic()
        with self._pause_lock:
            self._capture_suspend_until = max(self._capture_suspend_until, now + duration_sec)
            self._capture_pause_reason = str(reason or "external_suspend")
            self._vad_reset_requested = True

    def process_segment_samples(
        self,
        samples,
        *,
        sample_rate: Optional[int] = None,
        device: str = "",
        segment_ready_at_monotonic: float = 0.0,
    ) -> Optional[VoiceRecognitionResult]:
        """对完整语音段执行 ASR -> 命令解析 -> 动作派发。"""
        pipeline_started_at = time.monotonic()
        if segment_ready_at_monotonic <= 0.0:
            segment_ready_at_monotonic = pipeline_started_at

        rate = int(sample_rate or self.config.sample_rate)
        waveform = np.asarray(samples, dtype=np.float32).reshape(-1)
        if waveform.size == 0:
            return None

        speech_duration_sec = waveform.size / float(rate)
        if speech_duration_sec < self.config.min_speech_sec:
            if self.debug:
                self.logger.debug("忽略过短语音段: %.3fs", speech_duration_sec)
            return None

        asr_started_at = time.monotonic()
        try:
            text = decode_samples(waveform, rate).strip()
        except Exception as exc:
            self.logger.exception("ASR 识别失败: %s", exc)
            return None
        asr_finished_at = time.monotonic()

        if not text:
            if self.debug:
                self.logger.debug("ASR 结果为空，忽略本次语音段。")
            return None

        wake_decision = self._wake_word_gate.evaluate(text)
        resolution = None
        if not wake_decision.accepted:
            if wake_decision.wake_only and wake_decision.reply_text:
                recognized_at_monotonic = time.monotonic()
                return VoiceRecognitionResult(
                    text=text,
                    command=VoiceCommand.UNKNOWN,
                    action="noop",
                    raw_action="noop",
                    speech_duration_sec=speech_duration_sec,
                    segment_ready_at_monotonic=segment_ready_at_monotonic,
                    recognized_at_monotonic=recognized_at_monotonic,
                    asr_latency_ms=max(0.0, (asr_finished_at - asr_started_at) * 1000.0),
                    resolve_latency_ms=0.0,
                    pipeline_latency_ms=max(
                        0.0,
                        (recognized_at_monotonic - segment_ready_at_monotonic) * 1000.0,
                    ),
                    device=device,
                    suppressed=False,
                    segment_path=self._dump_debug_segment(waveform, rate) if self.debug else "",
                    status_label="WAKE_READY",
                    route_source="wake_word",
                    resolution_detail=wake_decision.reason,
                    fallback_used=False,
                    utterance_route="WAKE_WORD",
                    reply_text=wake_decision.reply_text,
                    reply_source="wake_word",
                )
            resolve_started_at = time.monotonic()
            resolution = self._resolve_prewake_command(text)
            if resolution is not None:
                resolve_finished_at = time.monotonic()
            else:
                if self.debug:
                    self.logger.debug("唤醒词未命中，忽略本次语音段: text=%s", text)
                else:
                    now = time.monotonic()
                    if now - self._last_wake_reject_log_at >= 1.0:
                        self._last_wake_reject_log_at = now
                        self.logger.info(
                            "唤醒词未命中，已忽略本次语音: asr=%s reason=%s",
                            text,
                            wake_decision.reason,
                        )
                return None
        else:
            text = wake_decision.text or text
            resolve_started_at = time.monotonic()
            resolution = self._resolve_wake_session_text(text)
            resolve_finished_at = time.monotonic()

        command = resolution.command
        raw_action = resolution.raw_action
        segment_path = self._dump_debug_segment(waveform, rate) if self.debug else ""

        suppressed = False
        final_action = raw_action
        if self._should_suppress(raw_action):
            suppressed = True
            final_action = f"noop (cooldown:{raw_action})"
            self._set_state("cooldown")
        elif raw_action != "noop":
            self._last_action = raw_action
            self._last_action_at = time.monotonic()

        recognized_at_monotonic = time.monotonic()
        result = VoiceRecognitionResult(
            text=text,
            command=command,
            action=final_action,
            raw_action=raw_action,
            speech_duration_sec=speech_duration_sec,
            segment_ready_at_monotonic=segment_ready_at_monotonic,
            recognized_at_monotonic=recognized_at_monotonic,
            asr_latency_ms=max(0.0, (asr_finished_at - asr_started_at) * 1000.0),
            resolve_latency_ms=max(0.0, (resolve_finished_at - resolve_started_at) * 1000.0),
            pipeline_latency_ms=max(0.0, (recognized_at_monotonic - segment_ready_at_monotonic) * 1000.0),
            device=device,
            suppressed=suppressed,
            segment_path=segment_path,
            status_label=resolution.status_label or command.value,
            route_source=resolution.route_source,
            resolution_detail=resolution.detail,
            fallback_used=resolution.fallback_used,
            utterance_route=resolution.utterance_route,
            reply_text=resolution.reply_text,
            reply_source=resolution.reply_source,
        )

        log_method = self.logger.info
        if result.status_label in {"UNKNOWN", "REJECTED"}:
            log_method = self.logger.warning

        log_method(
            "语音识别完成: text=%s route=%s status=%s cmd=%s action=%s suppressed=%s source=%s fallback=%s detail=%s reply=%s speech=%.2fs asr=%.1fms resolve=%.1fms pipeline=%.1fms",
            result.text,
            result.utterance_route or "-",
            result.status_label,
            result.command.value,
            result.action,
            result.suppressed,
            result.route_source or "-",
            result.fallback_used,
            result.resolution_detail or "-",
            (result.reply_text[:60] + "...") if len(result.reply_text) > 60 else (result.reply_text or "-"),
            result.speech_duration_sec,
            result.asr_latency_ms,
            result.resolve_latency_ms,
            result.pipeline_latency_ms,
        )
        if self.debug and result.segment_path:
            self.logger.debug("voice_segment=%s", result.segment_path)

        return result

    def _resolve_prewake_command(self, text: str):
        if hasattr(self._command_resolver, "resolve_prewake"):
            resolution = self._command_resolver.resolve_prewake(text)
            if resolution.command != VoiceCommand.UNKNOWN:
                return resolution
            return None

        command = parse_command(text)
        if command == VoiceCommand.UNKNOWN:
            return None
        return self._command_resolver.resolve(text)

    def _resolve_wake_session_text(self, text: str):
        if hasattr(self._command_resolver, "resolve_wake_session"):
            return self._command_resolver.resolve_wake_session(text)
        return self._command_resolver.resolve(text)

    def run_forever(
        self,
        on_result: Optional[Callable[[VoiceRecognitionResult], None]] = None,
    ) -> None:
        """常驻监听，直到收到 stop() 或 Ctrl+C。"""
        result_handler = on_result or self._print_result

        while not self._stop_event.is_set():
            try:
                device = self.resolve_record_device(self.config.record_device_keyword)
                self.logger.info(
                    "语音监听启动: device=%s keyword=%s",
                    device,
                    self.config.record_device_keyword,
                )
                self._run_recorder_session(device, result_handler)
            except KeyboardInterrupt:
                raise
            except AudioDeviceNotFoundError as exc:
                self.logger.error("%s", exc)
            except Exception as exc:
                self.logger.exception("语音监听异常: %s", exc)
            finally:
                self._stop_recorder()
                self._reset_vad()

            if self._stop_event.wait(self.config.retry_interval_sec):
                break

    def _create_vad(self):
        vad_config = sherpa_onnx.VadModelConfig()
        vad_config.sample_rate = self.config.sample_rate
        vad_config.num_threads = 1
        vad_config.provider = "cpu"
        vad_config.debug = self.debug
        vad_config.silero_vad.model = str(Path(self.config.vad_model_path))
        vad_config.silero_vad.threshold = self.config.vad_threshold
        vad_config.silero_vad.min_speech_duration = self.config.min_speech_sec
        vad_config.silero_vad.min_silence_duration = self.config.silence_sec
        vad_config.silero_vad.max_speech_duration = self.config.max_speech_sec
        self._vad_window_size = int(vad_config.silero_vad.window_size)
        return sherpa_onnx.VoiceActivityDetector(vad_config, self.config.vad_buffer_sec)

    def _run_recorder_session(
        self,
        device: str,
        result_handler: Callable[[VoiceRecognitionResult], None],
    ) -> None:
        self._reset_vad()
        process = self._start_recorder(device)
        self._recorder_process = process
        bytes_per_chunk = self.config.chunk_size * self.config.channels * 2
        self._chunk_count = 0
        self._window_count = 0
        self._total_bytes = 0
        self._last_chunk_log_at = 0.0
        self._pcm_remainder = b""
        self._vad_input_buffer = np.empty((0,), dtype=np.float32)

        if self.debug:
            self.logger.debug(
                "录音命令已启动: chunk=%s sample_rate=%s channels=%s vad_window=%s vad_threshold=%.2f input_gain=%.1fx auto_gain=%s target_rms=%.3f max_boost=%.1fx min_rms=%.3f min_speech=%.2fs max_speech=%.2fs silence=%.2fs",
                self.config.chunk_size,
                self.config.sample_rate,
                self.config.channels,
                self._vad_window_size,
                self.config.vad_threshold,
                self.config.input_gain,
                self.config.auto_gain_enabled,
                self.config.auto_gain_target_rms,
                self.config.auto_gain_max_boost,
                self.config.auto_gain_min_rms,
                self.config.min_speech_sec,
                self.config.max_speech_sec,
                self.config.silence_sec,
            )

        while not self._stop_event.is_set():
            if process.stdout is None:
                raise RuntimeError("arecord stdout 未正确打开")

            raw_bytes = process.stdout.read(bytes_per_chunk)
            if not raw_bytes:
                break
            self._chunk_count += 1
            self._total_bytes += len(raw_bytes)

            samples = self._decode_pcm_chunk(raw_bytes)
            if samples.size == 0:
                self._maybe_log_chunk_stats(len(raw_bytes), 0.0, 0.0)
                continue

            try:
                rms = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0
                peak = float(np.max(np.abs(samples))) if samples.size else 0.0
                self._consume_chunk(samples, device, result_handler)
                self._maybe_log_chunk_stats(len(raw_bytes), rms, peak)
            except Exception as exc:
                self.logger.exception("音频处理异常，已重置当前 VAD 状态: %s", exc)
                self._reset_vad()

        self._flush_pending_segments(device, result_handler)

        if self._stop_event.is_set():
            return

        returncode = process.poll()
        stderr_text = self._read_stderr(process) if returncode is not None else ""
        if returncode not in (0, None):
            self.logger.warning(
                "录音进程退出: returncode=%s detail=%s",
                returncode,
                stderr_text or "unknown error",
            )
        elif stderr_text and self.debug:
            self.logger.debug("arecord: %s", stderr_text)

    def _consume_chunk(
        self,
        samples: np.ndarray,
        device: str,
        result_handler: Callable[[VoiceRecognitionResult], None],
    ) -> None:
        if self._apply_capture_control():
            return
        # 这里按块推进一个简单状态机:
        # idle -> speech_started -> buffering -> speech_end -> decode -> cooldown
        if self._vad_input_buffer.size == 0:
            buffered = np.asarray(samples, dtype=np.float32)
        else:
            buffered = np.concatenate((self._vad_input_buffer, np.asarray(samples, dtype=np.float32)))

        offset = 0
        while offset + self._vad_window_size <= buffered.size:
            if self._apply_capture_control():
                return
            window = buffered[offset : offset + self._vad_window_size]
            self._window_count += 1
            self._consume_vad_window(window, device, result_handler)
            offset += self._vad_window_size

        self._vad_input_buffer = buffered[offset:]

    def _consume_vad_window(
        self,
        window: np.ndarray,
        device: str,
        result_handler: Callable[[VoiceRecognitionResult], None],
    ) -> None:
        was_speech_detected = self._speech_detected
        self._vad.accept_waveform(window.tolist())
        is_speech_detected = bool(self._vad.is_speech_detected())

        if not was_speech_detected and is_speech_detected:
            self._set_state("speech_started")
        elif is_speech_detected:
            self._set_state("buffering")
        elif was_speech_detected and not is_speech_detected:
            self._set_state("speech_end")

        self._speech_detected = is_speech_detected
        self._drain_ready_segments(device, result_handler)

        if not self._speech_detected and self._state not in {"decode", "cooldown"}:
            self._set_state("idle")

    def _drain_ready_segments(
        self,
        device: str,
        result_handler: Callable[[VoiceRecognitionResult], None],
    ) -> None:
        while not self._vad.empty():
            self._set_state("decode")
            segment = self._vad.front
            segment_samples = np.asarray(segment.samples, dtype=np.float32).copy()
            self._vad.pop()
            segment_ready_at_monotonic = time.monotonic()

            result = self.process_segment_samples(
                segment_samples,
                sample_rate=self.config.sample_rate,
                device=device,
                segment_ready_at_monotonic=segment_ready_at_monotonic,
            )
            if result is not None:
                result_handler(result)

        if not self._speech_detected:
            self._set_state("idle")

    def _flush_pending_segments(
        self,
        device: str,
        result_handler: Callable[[VoiceRecognitionResult], None],
    ) -> None:
        try:
            if self._vad_input_buffer.size > 0:
                self._vad.accept_waveform(self._vad_input_buffer.tolist())
                self._vad_input_buffer = np.empty((0,), dtype=np.float32)
            self._vad.flush()
            self._speech_detected = False
            self._drain_ready_segments(device, result_handler)
        except Exception as exc:
            self.logger.exception("刷新 VAD 缓冲失败: %s", exc)
        finally:
            self._reset_vad()

    def _reset_vad(self) -> None:
        self._vad.reset()
        self._speech_detected = False
        self._vad_input_buffer = np.empty((0,), dtype=np.float32)
        self._pcm_remainder = b""
        self._set_state("idle")

    def _should_suppress(self, raw_action: str) -> bool:
        if raw_action == "noop":
            return False

        return (
            self._last_action == raw_action
            and time.monotonic() - self._last_action_at < self.config.cooldown_sec
        )

    def _start_recorder(self, device: str):
        try:
            return subprocess.Popen(
                [
                    "arecord",
                    "-q",
                    "-D",
                    device,
                    "-f",
                    "S16_LE",
                    "-r",
                    str(self.config.sample_rate),
                    "-c",
                    str(self.config.channels),
                    "--buffer-size",
                    str(self.config.chunk_size * 4),
                    "--period-size",
                    str(self.config.chunk_size),
                    "-t",
                    "raw",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("未找到 arecord，请确认系统已安装 ALSA 录音工具。") from exc

    def _stop_recorder(self) -> None:
        process = self._recorder_process
        self._recorder_process = None
        if process is None:
            return

        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=1.0)

        self._read_stderr(process)

    def _decode_pcm_chunk(self, raw_bytes: bytes) -> np.ndarray:
        if self._pcm_remainder:
            raw_bytes = self._pcm_remainder + raw_bytes
            self._pcm_remainder = b""

        if len(raw_bytes) % 2 != 0:
            self._pcm_remainder = raw_bytes[-1:]
            raw_bytes = raw_bytes[:-1]

        pcm = np.frombuffer(raw_bytes, dtype=np.int16)
        if pcm.size == 0:
            return np.empty((0,), dtype=np.float32)

        samples = pcm.astype(np.float32) / 32768.0
        if samples.size == 0:
            return samples

        return apply_audio_gain(
            samples,
            input_gain=self.config.input_gain,
            auto_gain_enabled=self.config.auto_gain_enabled,
            auto_gain_target_rms=self.config.auto_gain_target_rms,
            auto_gain_max_boost=self.config.auto_gain_max_boost,
            auto_gain_min_rms=self.config.auto_gain_min_rms,
        )

    @staticmethod
    def _read_stderr(process) -> str:
        if process is None or process.stderr is None:
            return ""
        try:
            data = process.stderr.read()
        except Exception:
            return ""
        return data.decode("utf-8", errors="ignore").strip()

    def _is_capture_paused(self, *, now: float = None) -> bool:
        now = time.monotonic() if now is None else float(now)
        with self._pause_lock:
            if self._capture_paused:
                return True
            if now < self._capture_suspend_until:
                return True
            if self._capture_suspend_until > 0.0:
                self._capture_suspend_until = 0.0
                self._capture_pause_reason = ""
        return False

    def _apply_capture_control(self, *, now: float = None) -> bool:
        now = time.monotonic() if now is None else float(now)
        should_reset = False
        with self._pause_lock:
            paused = self._capture_paused or now < self._capture_suspend_until
            if self._capture_suspend_until > 0.0 and now >= self._capture_suspend_until:
                self._capture_suspend_until = 0.0
                if not self._capture_paused:
                    self._capture_pause_reason = ""
            if self._vad_reset_requested:
                should_reset = True
                self._vad_reset_requested = False

        if should_reset:
            self._reset_vad()

        return paused

    def _set_state(self, state: str) -> None:
        if state == self._state:
            return
        if self.debug:
            self.logger.debug("voice_state=%s", state)
        self._state = state
        if self._activity_callback is not None:
            try:
                self._activity_callback(state, state in {"speech_started", "buffering", "speech_end", "decode"})
            except Exception:
                self.logger.debug("voice activity callback failed", exc_info=True)

    def _maybe_log_chunk_stats(self, bytes_read: int, rms: float, peak: float) -> None:
        if not self.debug:
            return

        now = time.monotonic()
        if now - self._last_chunk_log_at < self.config.debug_log_interval_sec:
            return

        self._last_chunk_log_at = now
        self.logger.debug(
            "audio_chunk chunk_count=%s window_count=%s bytes_read=%s total_bytes=%s rms=%.5f peak=%.5f is_speech_detected=%s state=%s",
            self._chunk_count,
            self._window_count,
            bytes_read,
            self._total_bytes,
            rms,
            peak,
            self._speech_detected,
            self._state,
        )

    def _dump_debug_segment(self, samples: np.ndarray, sample_rate: int) -> str:
        self._segment_index += 1
        segment_path = self._debug_dump_dir / f"segment_{self._segment_index:04d}.wav"
        try:
            sf.write(str(segment_path), samples, sample_rate)
            self.logger.debug("segment_dump=%s", segment_path)
            return str(segment_path)
        except Exception as exc:
            self.logger.warning("保存调试语音段失败: %s", exc)
            return ""

    @staticmethod
    def _print_result(result: VoiceRecognitionResult) -> None:
        print(f"ASR: {result.text}", flush=True)
        print(f"CMD: {result.command.value}", flush=True)
        print(f"ACTION: {result.action}", flush=True)
        print("", flush=True)
