#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : tts.py
@Author  : Z-Teddy
@Brief   : 本地 TTS 播报管理
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from __future__ import annotations

from dataclasses import dataclass
import array
import importlib
import logging
import os
from pathlib import Path
from queue import Empty, Queue
import re
import shutil
import subprocess
import sys
import threading
from typing import Callable, List, Optional, Tuple
import wave


_TTS_ASCII_PUNCT = str.maketrans(
    {
        ",": "，",
        ";": "；",
        ":": "：",
        "!": "！",
        "?": "？",
    }
)


@dataclass(frozen=True)
class VoiceTTSConfig:
    enabled: bool = False
    backend: str = "spd_say"
    executable: str = ""
    player_executable: str = ""
    data_path: str = ""
    alsa_device: str = ""
    piper_model_path: str = ""
    piper_config_path: str = ""
    piper_speaker_id: int = -1
    piper_length_scale: float = 1.0
    piper_noise_scale: float = 0.667
    piper_noise_w_scale: float = 0.8
    piper_sentence_silence_sec: float = 0.0
    piper_volume: float = 1.0
    piper_use_cuda: bool = False
    language: str = "zh_CN"
    rate: int = 0
    pitch: int = 0
    volume: int = 0
    wait_until_done: bool = False
    timeout_sec: float = 20.0
    post_speech_cooldown_sec: float = 0.6
    estimated_chars_per_sec: float = 4.0
    min_playback_sec: float = 1.5
    max_playback_sec: float = 8.0
    speak_wake_reply: bool = True
    speak_dialogue_reply: bool = True
    speak_status_reply: bool = True
    speak_rejected_reply: bool = False
    pause_asr_during_playback: bool = True
    preferred_sink: str = ""
    require_preferred_sink: bool = False

    @classmethod
    def from_voice_settings(cls, voice_settings) -> "VoiceTTSConfig":
        settings = dict((voice_settings or {}).get("tts", {}) or {})
        return cls(
            enabled=bool(settings.get("enabled", False)),
            backend=str(settings.get("backend", "spd_say")).strip().lower() or "spd_say",
            executable=str(settings.get("executable", "")).strip(),
            player_executable=str(settings.get("player_executable", "")).strip(),
            data_path=str(settings.get("data_path", "")).strip(),
            alsa_device=str(settings.get("alsa_device", "")).strip(),
            piper_model_path=str(settings.get("piper_model_path", "")).strip(),
            piper_config_path=str(settings.get("piper_config_path", "")).strip(),
            piper_speaker_id=int(settings.get("piper_speaker_id", -1)),
            piper_length_scale=max(0.01, float(settings.get("piper_length_scale", 1.0))),
            piper_noise_scale=max(0.0, float(settings.get("piper_noise_scale", 0.667))),
            piper_noise_w_scale=max(0.0, float(settings.get("piper_noise_w_scale", 0.8))),
            piper_sentence_silence_sec=max(0.0, float(settings.get("piper_sentence_silence_sec", 0.0))),
            piper_volume=max(0.01, float(settings.get("piper_volume", 1.0))),
            piper_use_cuda=bool(settings.get("piper_use_cuda", False)),
            language=str(settings.get("language", "zh_CN")).strip() or "zh_CN",
            rate=max(-100, min(100, int(settings.get("rate", 0)))),
            pitch=max(-100, min(100, int(settings.get("pitch", 0)))),
            volume=max(-100, min(100, int(settings.get("volume", 0)))),
            wait_until_done=bool(settings.get("wait_until_done", False)),
            timeout_sec=max(0.1, float(settings.get("timeout_sec", 20.0))),
            post_speech_cooldown_sec=max(0.0, float(settings.get("post_speech_cooldown_sec", 0.6))),
            estimated_chars_per_sec=max(0.1, float(settings.get("estimated_chars_per_sec", 4.0))),
            min_playback_sec=max(0.1, float(settings.get("min_playback_sec", 1.5))),
            max_playback_sec=max(0.1, float(settings.get("max_playback_sec", 8.0))),
            speak_wake_reply=bool(settings.get("speak_wake_reply", True)),
            speak_dialogue_reply=bool(settings.get("speak_dialogue_reply", True)),
            speak_status_reply=bool(settings.get("speak_status_reply", True)),
            speak_rejected_reply=bool(settings.get("speak_rejected_reply", False)),
            pause_asr_during_playback=bool(settings.get("pause_asr_during_playback", True)),
            preferred_sink=str(settings.get("preferred_sink", "")).strip(),
            require_preferred_sink=bool(settings.get("require_preferred_sink", False)),
        )


@dataclass(frozen=True)
class TTSRequest:
    text: str
    status_label: str
    source: str


class VoiceTTSPlayer:
    """后台串行执行本地 TTS，避免阻塞主线程。"""

    def __init__(
        self,
        config: VoiceTTSConfig = None,
        *,
        logger: Optional[logging.Logger] = None,
        on_playback_active: Optional[Callable[[bool], None]] = None,
        on_capture_guard: Optional[Callable[[float], None]] = None,
    ):
        self.config = config or VoiceTTSConfig()
        self.logger = logger or logging.getLogger(__name__)
        self._on_playback_active = on_playback_active
        self._on_capture_guard = on_capture_guard
        self._queue: Queue = Queue()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._warned_unavailable = False
        self._warned_sink_unavailable = False
        self._piper_voice = None
        self._piper_module = None
        self._piper_lock = threading.Lock()
        self._piper_model_key = ""

    def maybe_speak_result(self, result) -> bool:
        if result is None:
            return False
        text = str(getattr(result, "reply_text", "") or "").strip()
        status_label = str(getattr(result, "status_label", "") or "").strip()
        source = str(getattr(result, "reply_source", "") or "").strip()
        if not text or not self.should_speak_status(status_label):
            return False
        return self.speak(text, status_label=status_label, source=source or "voice")

    def should_speak_status(self, status_label: str) -> bool:
        status = str(status_label or "").upper()
        if status == "WAKE_READY":
            return self.config.speak_wake_reply
        if status == "DIALOGUE":
            return self.config.speak_dialogue_reply
        if status == "QUERY_STATUS":
            return self.config.speak_status_reply
        if status == "REJECTED":
            return self.config.speak_rejected_reply
        return False

    def speak(self, text: str, *, status_label: str = "", source: str = "") -> bool:
        if not self.config.enabled:
            return False
        cleaned = self._normalize_text_for_tts(text)
        if not cleaned:
            return False
        if not self._is_backend_available():
            if not self._warned_unavailable:
                self._warned_unavailable = True
                self.logger.warning(
                    "TTS backend 不可用: backend=%s executable=%s",
                    self.config.backend,
                    self.config.executable or "-",
                )
            return False
        self._ensure_worker()
        self._queue.put(
            TTSRequest(
                text=cleaned,
                status_label=str(status_label or ""),
                source=str(source or ""),
            )
        )
        return True

    @staticmethod
    def _normalize_text_for_tts(text: str) -> str:
        cleaned = str(text or "")
        cleaned = re.sub(r"```.*?```", " ", cleaned, flags=re.S)
        cleaned = cleaned.replace("**", " ")
        cleaned = cleaned.replace("`", " ")
        cleaned = cleaned.replace("#", " ")
        cleaned = cleaned.replace(">", " ")
        cleaned = re.sub(r"[\r\n\t]+", "，", cleaned)
        cleaned = cleaned.translate(_TTS_ASCII_PUNCT)
        cleaned = cleaned.replace("……", "，")
        cleaned = cleaned.replace("...", "，")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        cleaned = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", cleaned)
        cleaned = re.sub(r"\s*([，。！？；：])\s*", r"\1", cleaned)
        cleaned = cleaned.strip(" ,;:!?，；：！？")
        if cleaned and cleaned[-1] not in "。！？":
            cleaned = f"{cleaned}。"
        return cleaned

    def stop(self) -> None:
        self._stop_event.set()
        if self._worker is not None:
            self._worker.join(timeout=2.0)

    def _ensure_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._worker = threading.Thread(
            target=self._run,
            name="voice-tts",
            daemon=True,
        )
        self._worker.start()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                request = self._queue.get(timeout=0.2)
            except Empty:
                continue
            try:
                self._speak_blocking(request)
            except Exception:
                self.logger.warning("TTS 播报失败", exc_info=True)

    def _speak_blocking(self, request: TTSRequest) -> None:
        if self.config.backend == "mock":
            self.logger.info(
                "TTS mock 播报: status=%s source=%s text=%s",
                request.status_label or "-",
                request.source or "-",
                request.text,
            )
            return
        estimated_playback_sec = self._estimate_playback_sec(request.text)
        capture_guard_sec = estimated_playback_sec + self.config.post_speech_cooldown_sec
        sink_name = self._resolve_preferred_sink()
        self._prepare_preferred_sink(sink_name)
        if "es8388" in self.config.alsa_device.lower():
            self._prepare_es8388_output()
        self.logger.info(
            "TTS 播报开始: status=%s source=%s chars=%s wait=%s est=%.2fs sink=%s alsa_device=%s",
            request.status_label or "-",
            request.source or "-",
            len(request.text),
            self.config.wait_until_done,
            estimated_playback_sec,
            sink_name or "default",
            self.config.alsa_device or "-",
        )
        if self.config.pause_asr_during_playback and self._on_capture_guard is not None:
            self._on_capture_guard(capture_guard_sec)

        hold_capture_during_playback = bool(
            self.config.pause_asr_during_playback and self._on_playback_active is not None
        )
        if hold_capture_during_playback:
            self._on_playback_active(True)
        try:
            if self.config.backend == "piper":
                completed = self._run_piper_playback(request.text, sink_name=sink_name)
            elif self.config.backend == "espeak_ng":
                completed = self._run_espeak_ng_playback(request.text, sink_name=sink_name)
            else:
                executable = self._resolve_executable()
                if executable is None:
                    raise RuntimeError("tts_executable_not_found")
                command = self._build_spd_say_command(executable, request.text)
                command_env, sink_name = self._build_command_env()
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=command_env,
                    timeout=self.config.timeout_sec,
                    check=False,
                )
        finally:
            if hold_capture_during_playback:
                self._on_playback_active(False)

        stderr = (completed.stderr or "").strip()
        if completed.returncode != 0:
            raise RuntimeError(
                f"tts_exit_code_{completed.returncode}: {stderr or 'unknown error'}"
            )
        self.logger.info(
            "TTS 播报完成: status=%s sink=%s alsa_device=%s",
            request.status_label or "-",
            sink_name or "default",
            self.config.alsa_device or "-",
        )

    def _build_spd_say_command(self, executable: str, text: str):
        command = [
            executable,
            "-N",
            "rk3588-tracker",
            "-l",
            self.config.language,
            "-r",
            str(self.config.rate),
            "-p",
            str(self.config.pitch),
            "-i",
            str(self.config.volume),
            str(text or ""),
        ]
        if self.config.wait_until_done:
            command.insert(1, "-w")
        return command

    def _estimate_playback_sec(self, text: str) -> float:
        chars = max(1, len(str(text or "").strip()))
        estimated = chars / max(0.1, self.config.estimated_chars_per_sec)
        estimated = max(self.config.min_playback_sec, estimated)
        return min(self.config.max_playback_sec, estimated)

    def _resolve_executable(self) -> Optional[str]:
        if self.config.backend == "mock":
            return "mock"
        if self.config.backend == "piper":
            if self._can_import_piper():
                return sys.executable
            return None
        if self.config.backend == "espeak_ng":
            vendored = self._resolve_vendored_espeak_executable()
            if self.config.executable:
                candidate = Path(self.config.executable)
                if candidate.is_file():
                    return str(candidate)
            if vendored is not None:
                return vendored
            return shutil.which("espeak-ng")
        if self.config.executable:
            candidate = Path(self.config.executable)
            if candidate.is_file():
                return str(candidate)
        return shutil.which("spd-say")

    def _is_backend_available(self) -> bool:
        if not self.config.enabled:
            return False
        if self.config.backend == "mock":
            return True
        if self.config.backend == "piper":
            if not self._can_import_piper():
                return False
            if not self._resolve_piper_model_path():
                return False
            if self._resolve_player_executable() is None:
                return False
            if self.config.alsa_device:
                return True
            if self.config.preferred_sink and self.config.require_preferred_sink:
                return bool(self._resolve_preferred_sink())
            return True
        if self._resolve_executable() is None:
            return False
        if self.config.backend == "espeak_ng" and self._resolve_player_executable() is None:
            return False
        if self.config.backend == "espeak_ng" and self.config.alsa_device:
            return True
        if self.config.preferred_sink and self.config.require_preferred_sink:
            return bool(self._resolve_preferred_sink())
        return True

    def _build_command_env(self) -> Tuple[dict, str]:
        env = os.environ.copy()
        sink_name = self._resolve_preferred_sink()
        if sink_name:
            env["PULSE_SINK"] = sink_name
        elif self.config.preferred_sink and self.config.require_preferred_sink:
            raise RuntimeError(
                f"tts_preferred_sink_not_available:{self.config.preferred_sink}"
            )
        return env, sink_name

    def _resolve_preferred_sink(self) -> str:
        preferred = str(self.config.preferred_sink or "").strip()
        if not preferred:
            return ""

        sinks = self._list_pulse_sinks()
        if not sinks:
            self._warn_sink_unavailable_once(f"未检测到可用 Pulse sinks，preferred={preferred}")
            return ""

        exact_match = self._match_preferred_sink(sinks, preferred, exact=True)
        if exact_match:
            return exact_match

        fuzzy_match = self._match_preferred_sink(sinks, preferred, exact=False)
        if fuzzy_match:
            return fuzzy_match

        self._warn_sink_unavailable_once(
            "未找到期望的 Pulse sink: preferred=%s available=%s"
            % (preferred, ",".join(sinks))
        )
        return ""

    def _warn_sink_unavailable_once(self, message: str) -> None:
        if self._warned_sink_unavailable:
            return
        self._warned_sink_unavailable = True
        self.logger.warning("TTS 输出路由不可用: %s", message)

    def _prepare_preferred_sink(self, sink_name: str) -> None:
        if not sink_name:
            return
        self._set_sink_volume(sink_name, "100%")
        if "es8388" not in sink_name.lower():
            return
        self._set_sink_port(sink_name, "analog-output-speaker")
        self._prepare_es8388_output()

    def _prepare_es8388_output(self) -> None:
        self._run_best_effort(["amixer", "-c", "3", "set", "Speaker", "on"])
        self._run_best_effort(["amixer", "-c", "3", "set", "Headphone", "off"])
        self._run_best_effort(["amixer", "-c", "3", "set", "PCM", "100%"])
        self._run_best_effort(["amixer", "-c", "3", "set", "Output 1", "100%"])
        self._run_best_effort(["amixer", "-c", "3", "set", "Output 2", "100%"])

    def _set_sink_volume(self, sink_name: str, volume: str) -> None:
        pactl = shutil.which("pactl")
        if not pactl:
            return
        self._run_best_effort([pactl, "set-sink-volume", sink_name, volume])

    def _set_sink_port(self, sink_name: str, port_name: str) -> None:
        pactl = shutil.which("pactl")
        if not pactl:
            return
        self._run_best_effort([pactl, "set-sink-port", sink_name, port_name])

    def _run_best_effort(self, command) -> None:
        try:
            subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3.0,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return

    def _list_pulse_sinks(self) -> List[str]:
        pactl = shutil.which("pactl")
        if not pactl:
            return []
        try:
            completed = subprocess.run(
                [pactl, "list", "short", "sinks"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3.0,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        if completed.returncode != 0:
            return []
        return self._parse_pactl_sinks(completed.stdout)

    @staticmethod
    def _parse_pactl_sinks(output: str) -> List[str]:
        sinks: List[str] = []
        for line in str(output or "").splitlines():
            parts = line.strip().split("\t")
            if len(parts) >= 2 and parts[1].strip():
                sinks.append(parts[1].strip())
        return sinks

    @staticmethod
    def _match_preferred_sink(sinks: List[str], preferred: str, *, exact: bool) -> str:
        preferred_norm = str(preferred or "").strip().lower()
        if not preferred_norm:
            return ""
        for sink in sinks:
            sink_norm = sink.lower()
            if exact and sink_norm == preferred_norm:
                return sink
            if not exact and preferred_norm in sink_norm:
                return sink
        return ""

    def _resolve_player_executable(self) -> Optional[str]:
        if self.config.player_executable:
            candidate = Path(self.config.player_executable)
            if candidate.is_file():
                return str(candidate)
        if self.config.alsa_device:
            return shutil.which("aplay")
        return shutil.which("paplay")

    def _resolve_piper_model_path(self) -> Optional[str]:
        if not self.config.piper_model_path:
            return None
        candidate = Path(self.config.piper_model_path)
        if candidate.is_file():
            return str(candidate)
        return None

    def _resolve_piper_config_path(self) -> Optional[str]:
        if self.config.piper_config_path:
            candidate = Path(self.config.piper_config_path)
            if candidate.is_file():
                return str(candidate)
        model_path = self._resolve_piper_model_path()
        if not model_path:
            return None
        guessed = Path(f"{model_path}.json")
        if guessed.is_file():
            return str(guessed)
        return None

    def _can_import_piper(self) -> bool:
        try:
            importlib.import_module("piper")
            return True
        except Exception:
            return False

    def _load_piper_voice(self):
        with self._piper_lock:
            model_path = self._resolve_piper_model_path()
            if not model_path:
                raise RuntimeError("tts_piper_model_not_found")
            config_path = self._resolve_piper_config_path()
            model_key = f"{model_path}|{config_path or ''}"
            if self._piper_voice is not None and self._piper_model_key == model_key:
                return self._piper_module, self._piper_voice

            try:
                piper_module = importlib.import_module("piper")
            except Exception as exc:
                raise RuntimeError(
                    f"tts_piper_import_failed:{exc.__class__.__name__}"
                ) from exc

            try:
                voice = piper_module.PiperVoice.load(
                    model_path,
                    config_path=config_path,
                    use_cuda=self.config.piper_use_cuda,
                    download_dir=Path(model_path).resolve().parent,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"tts_piper_voice_load_failed:{exc.__class__.__name__}"
                ) from exc

            self._piper_module = piper_module
            self._piper_voice = voice
            self._piper_model_key = model_key
            return piper_module, voice

    def _resolve_pasuspender_executable(self) -> Optional[str]:
        return shutil.which("pasuspender")

    def _resolve_espeak_data_path(self) -> Optional[str]:
        if self.config.data_path:
            candidate = Path(self.config.data_path)
            if candidate.exists():
                return str(candidate)
        vendored = Path(self._resolve_vendored_root()) / "usr" / "lib" / "aarch64-linux-gnu" / "espeak-ng-data"
        if vendored.exists():
            return str(vendored)
        return None

    def _resolve_vendored_espeak_executable(self) -> Optional[str]:
        candidate = Path(self._resolve_vendored_root()) / "usr" / "bin" / "espeak-ng"
        if candidate.is_file():
            return str(candidate)
        return None

    def _resolve_vendored_root(self) -> Path:
        return Path(__file__).resolve().parents[2] / "vendor" / "espeak-ng"

    def _build_espeak_env(self) -> dict:
        env = os.environ.copy()
        vendored_lib = Path(self._resolve_vendored_root()) / "usr" / "lib" / "aarch64-linux-gnu"
        if vendored_lib.exists():
            env["LD_LIBRARY_PATH"] = (
                str(vendored_lib)
                + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
            )
        data_path = self._resolve_espeak_data_path()
        if data_path:
            env["ESPEAK_DATA_PATH"] = data_path
        return env

    def _build_espeak_command(self, executable: str, wav_path: str, text: str):
        voice_name = "zh" if self.config.language.lower().startswith("zh") else self.config.language
        amplitude = max(0, min(200, 100 + int(self.config.volume)))
        pitch = max(0, min(99, 50 + int(round(self.config.pitch * 0.49))))
        speed = max(80, min(360, 175 + int(round(self.config.rate * 1.2))))
        return [
            executable,
            "-w",
            wav_path,
            "-v",
            voice_name,
            "-a",
            str(amplitude),
            "-p",
            str(pitch),
            "-s",
            str(speed),
            str(text or ""),
        ]

    def _build_paplay_command(self, executable: str, wav_path: str, *, sink_name: str):
        command = [executable]
        if sink_name:
            command.extend(["-d", sink_name])
        command.append(wav_path)
        return command

    def _build_aplay_command(self, executable: str, wav_path: str, *, alsa_device: str):
        command = [executable]
        if alsa_device:
            command.extend(["-D", alsa_device])
        command.append(wav_path)
        pasuspender = self._resolve_pasuspender_executable()
        if pasuspender:
            return [pasuspender, "--", *command]
        return command

    def _prepare_wav_for_alsa_device(self, wav_path: str) -> str:
        import tempfile

        with wave.open(wav_path, "rb") as reader:
            nchannels = reader.getnchannels()
            sampwidth = reader.getsampwidth()
            framerate = reader.getframerate()
            frames = reader.readframes(reader.getnframes())

        if sampwidth != 2:
            raise RuntimeError(f"unsupported_tts_wav_width:{sampwidth}")
        if nchannels not in {1, 2}:
            raise RuntimeError(f"unsupported_tts_wav_channels:{nchannels}")

        src_samples = array.array("h")
        src_samples.frombytes(frames)
        frame_count = len(src_samples) // nchannels
        target_rate = 44100
        if frame_count <= 0:
            raise RuntimeError("empty_tts_wav_frames")

        target_frame_count = frame_count
        if framerate != target_rate:
            target_frame_count = max(1, int(round(frame_count * (target_rate / float(framerate)))))

        dst_samples = array.array("h")
        for out_index in range(target_frame_count):
            src_index = min(frame_count - 1, int(out_index * framerate / target_rate))
            if nchannels == 1:
                sample = src_samples[src_index]
                dst_samples.extend((sample, sample))
            else:
                base = src_index * 2
                dst_samples.extend((src_samples[base], src_samples[base + 1]))

        frames = dst_samples.tobytes()
        nchannels = 2
        framerate = target_rate

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as prepared:
            prepared_path = prepared.name

        with wave.open(prepared_path, "wb") as writer:
            writer.setnchannels(nchannels)
            writer.setsampwidth(sampwidth)
            writer.setframerate(framerate)
            writer.writeframes(frames)

        return prepared_path

    def _build_piper_synthesis_config(self, piper_module):
        return piper_module.SynthesisConfig(
            speaker_id=self.config.piper_speaker_id if self.config.piper_speaker_id >= 0 else None,
            length_scale=self.config.piper_length_scale,
            noise_scale=self.config.piper_noise_scale,
            noise_w_scale=self.config.piper_noise_w_scale,
            normalize_audio=True,
            volume=self.config.piper_volume,
        )

    def _write_piper_wav(self, voice, synthesis_config, text: str, wav_path: str) -> None:
        chunks = list(voice.synthesize(text, synthesis_config))
        if not chunks:
            raise RuntimeError("tts_piper_empty_audio")

        first = chunks[0]
        silence_bytes = b""
        if self.config.piper_sentence_silence_sec > 0.0:
            silence_bytes = bytes(
                int(
                    first.sample_rate
                    * self.config.piper_sentence_silence_sec
                    * first.sample_width
                    * first.sample_channels
                )
            )

        with wave.open(wav_path, "wb") as writer:
            writer.setframerate(first.sample_rate)
            writer.setsampwidth(first.sample_width)
            writer.setnchannels(first.sample_channels)
            for index, chunk in enumerate(chunks):
                if index > 0 and silence_bytes:
                    writer.writeframes(silence_bytes)
                writer.writeframes(chunk.audio_int16_bytes)

    def _run_espeak_ng_playback(self, text: str, *, sink_name: str):
        executable = self._resolve_executable()
        if executable is None:
            raise RuntimeError("tts_executable_not_found")
        player_executable = self._resolve_player_executable()
        if player_executable is None:
            raise RuntimeError("tts_player_executable_not_found")

        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_wav:
            wav_path = tmp_wav.name
        playback_wav_path = wav_path

        try:
            synth_env = self._build_espeak_env()
            synth_command = self._build_espeak_command(executable, wav_path, text)
            synth_completed = subprocess.run(
                synth_command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=synth_env,
                timeout=self.config.timeout_sec,
                check=False,
            )
            if synth_completed.returncode != 0:
                raise RuntimeError(
                    f"tts_espeak_exit_code_{synth_completed.returncode}: {(synth_completed.stderr or '').strip() or 'unknown error'}"
                )

            if self.config.alsa_device:
                playback_wav_path = self._prepare_wav_for_alsa_device(wav_path)
                play_command = self._build_aplay_command(
                    player_executable,
                    playback_wav_path,
                    alsa_device=self.config.alsa_device,
                )
            else:
                play_command = self._build_paplay_command(
                    player_executable,
                    wav_path,
                    sink_name=sink_name,
                )
            return subprocess.run(
                play_command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.config.timeout_sec,
                check=False,
            )
        finally:
            try:
                Path(wav_path).unlink(missing_ok=True)
            except OSError:
                pass
            if playback_wav_path != wav_path:
                try:
                    Path(playback_wav_path).unlink(missing_ok=True)
                except OSError:
                    pass

    def _run_piper_playback(self, text: str, *, sink_name: str):
        player_executable = self._resolve_player_executable()
        if player_executable is None:
            raise RuntimeError("tts_player_executable_not_found")

        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_wav:
            wav_path = tmp_wav.name
        playback_wav_path = wav_path

        try:
            piper_module, voice = self._load_piper_voice()
            synthesis_config = self._build_piper_synthesis_config(piper_module)
            self._write_piper_wav(voice, synthesis_config, text, wav_path)

            if self.config.alsa_device:
                playback_wav_path = self._prepare_wav_for_alsa_device(wav_path)
                play_command = self._build_aplay_command(
                    player_executable,
                    playback_wav_path,
                    alsa_device=self.config.alsa_device,
                )
            else:
                play_command = self._build_paplay_command(
                    player_executable,
                    wav_path,
                    sink_name=sink_name,
                )

            return subprocess.run(
                play_command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.config.timeout_sec,
                check=False,
            )
        finally:
            try:
                Path(wav_path).unlink(missing_ok=True)
            except OSError:
                pass
            if playback_wav_path != wav_path:
                try:
                    Path(playback_wav_path).unlink(missing_ok=True)
                except OSError:
                    pass


__all__ = [
    "VoiceTTSConfig",
    "VoiceTTSPlayer",
]
