#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : settings.py
@Author  : Z-Teddy
@Brief   : YAML 配置加载与基础校验
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from copy import deepcopy
from pathlib import Path
from typing import Any, Dict

import yaml

from app.llm.prompt_profiles import SUPPORTED_RKLLM_PROMPT_PROFILES


CONFIG_EXTENDS_KEY = "extends"


DEFAULT_SETTINGS: Dict[str, Dict[str, Any]] = {
    "camera": {
        "index": 0,
        "width": 640,
        "height": 480,
        "flip": 0,
        "max_read_failures": 5,
        "reconnect_interval_sec": 2.0,
    },
    "serial": {
        "port": "/dev/ttyUSB0",
        "baud_rate": 115200,
        "stm32_width": 319,
        "stm32_height": 239,
        "send_interval": 0.04,
        "reconnect_interval_sec": 2.0,
        "axis_compensation": {
            "y_axis": {
                "enabled": False,
                "persistent_error_px": 18.0,
                "persistent_frames": 4,
                "min_boost_px": 12.0,
                "max_boost_px": 36.0,
                "gain": 0.45,
                "soft_min_y_px": 0,
                "soft_max_y_px": 480,
            },
        },
    },
    "detector": {
        "type": "haar_face",
        "retinaface": {
            "rknn_log_level": 0,
        },
    },
    "protocol": {
        "heartbeat_enabled": False,
        "heartbeat_interval_sec": 1.0,
        "no_target_enabled": False,
        "no_target_interval_sec": 0.2,
        "mode_command_enabled": False,
        "mode_command_interval_sec": 0.5,
    },
    "control": {
        "default_mode": "track",
        "target_lost_timeout_sec": 0.3,
        "lost_confirm_frames": 2,
        "reacquire_confirm_frames": 2,
        "no_target_mode": "hold",
        "return_home_after_sec": 0.0,
        "home_x": 320,
        "home_y": 240,
        "scan_enabled": False,
        "scan_interval_sec": 1.0,
        "hold_before_scan_sec": 0.6,
        "scan_timeout_sec": 6.0,
        "return_home_hold_sec": 1.0,
        "scan_period_sec": 2.4,
        "scan_offset_px": 120,
    },
    "runtime": {
        "mode": "gui",
        "window_name": "RK3588 AI Tracker",
        "display": ":0",
    },
    "npu_scheduler": {
        "enabled": True,
        "voice_capture_hold_sec": 0.45,
    },
    "voice": {
        "enabled": False,
        "device_keyword": "USB PnP Sound Device",
        "cooldown_sec": 1.5,
        "debug": False,
        "max_speech_sec": 8.0,
        "chunk_size": 512,
        "vad_threshold": 0.35,
        "min_speech_sec": 0.3,
        "silence_sec": 0.6,
        "input_gain": 1.0,
        "auto_gain_enabled": True,
        "auto_gain_target_rms": 0.08,
        "auto_gain_max_boost": 4.0,
        "auto_gain_min_rms": 0.01,
        "activation": {
            "enabled": False,
            "keyword": "小派",
            "aliases": [],
            "active_window_sec": 10.0,
            "reply_when_woken": True,
            "wake_reply_text": "我在，你说。",
            "extend_on_each_accepted_utterance": True,
        },
        "tts": {
            "enabled": False,
            "backend": "spd_say",
            "executable": "",
            "player_executable": "",
            "data_path": "",
            "alsa_device": "",
            "piper_model_path": "",
            "piper_config_path": "",
            "piper_speaker_id": -1,
            "piper_length_scale": 1.0,
            "piper_noise_scale": 0.667,
            "piper_noise_w_scale": 0.8,
            "piper_sentence_silence_sec": 0.0,
            "piper_volume": 1.0,
            "piper_use_cuda": False,
            "language": "zh_CN",
            "rate": 0,
            "pitch": 0,
            "volume": 0,
            "wait_until_done": False,
            "timeout_sec": 20.0,
            "post_speech_cooldown_sec": 0.6,
            "estimated_chars_per_sec": 4.0,
            "min_playback_sec": 1.5,
            "max_playback_sec": 8.0,
            "speak_wake_reply": True,
            "speak_dialogue_reply": True,
            "speak_status_reply": True,
            "speak_rejected_reply": False,
            "pause_asr_during_playback": True,
            "preferred_sink": "",
            "require_preferred_sink": False,
        },
        "override": {
            "track_sec": 2.5,
            "hold_sec": 10.0,
            "scan_sec": 5.0,
            "home_sec": 3.0,
            "log_blocked_transitions": True,
        },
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
                "prompt_profile": "auto",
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
                "num_npu_core": 1,
                "timeout_sec": 15.0,
                "fallback_to_mock": True,
            },
        },
        "chat": {
            "enabled": False,
            "backend": "rkllm",
            "route_unknown_to_chat": True,
            "max_history_turns": 4,
            "history_ttl_sec": 180.0,
            "include_runtime_snapshot": True,
            "allow_open_dialogue": True,
            "reject_mixed_control_dialogue": True,
            "llama_cpp": {
                "enabled": False,
                "executable": "",
                "model_path": "",
                "max_tokens": 128,
                "temperature": 0.7,
                "timeout_sec": 30.0,
                "prompt_via_stdin": False,
                "extra_args": [],
                "fallback_to_mock": True,
            },
            "rkllm": {
                "enabled": False,
                "runtime_path": "",
                "model_path": "",
                "prompt_profile": "auto",
                "max_context_len": 2048,
                "max_new_tokens": 128,
                "top_k": 1,
                "top_p": 0.9,
                "temperature": 0.7,
                "repeat_penalty": 1.1,
                "frequency_penalty": 0.0,
                "presence_penalty": 0.0,
                "mirostat": 0,
                "mirostat_tau": 5.0,
                "mirostat_eta": 0.1,
                "logprobs": False,
                "top_logprobs": 0,
                "use_gpu": False,
                "num_npu_core": 1,
                "timeout_sec": 30.0,
                "fallback_to_mock": True,
            },
        },
    },
    "logging": {
        "level": "INFO",
        "log_dir": "logs",
        "file_name": "rk3588_tracker.log",
        "format": "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        "date_format": "%Y-%m-%d %H:%M:%S",
    },
}


def _deep_merge(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    merged = deepcopy(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _require_dict(settings: Dict[str, Any], key: str) -> Dict[str, Any]:
    value = settings.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"配置项 '{key}' 必须是对象")
    return value


def _require_int(section: Dict[str, Any], key: str, *, minimum: int = None) -> int:
    value = section.get(key)
    if not isinstance(value, int):
        raise ValueError(f"配置项 '{key}' 必须是整数")
    if minimum is not None and value < minimum:
        raise ValueError(f"配置项 '{key}' 必须大于等于 {minimum}")
    return value


def _require_number(section: Dict[str, Any], key: str, *, minimum: float = None) -> float:
    value = section.get(key)
    if not isinstance(value, (int, float)):
        raise ValueError(f"配置项 '{key}' 必须是数字")
    value = float(value)
    if minimum is not None and value < minimum:
        raise ValueError(f"配置项 '{key}' 必须大于等于 {minimum}")
    return value


def _require_str(section: Dict[str, Any], key: str) -> str:
    value = section.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"配置项 '{key}' 必须是非空字符串")
    return value


def _require_positive_number(section: Dict[str, Any], key: str) -> float:
    value = section.get(key)
    if not isinstance(value, (int, float)):
        raise ValueError(f"配置项 '{key}' 必须是数字")
    value = float(value)
    if value <= 0:
        raise ValueError(f"配置项 '{key}' 必须大于 0")
    return value


def _require_bool(section: Dict[str, Any], key: str) -> bool:
    value = section.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"配置项 '{key}' 必须是布尔值")
    return value


def _require_optional_str(section: Dict[str, Any], key: str) -> str:
    value = section.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"配置项 '{key}' 必须是字符串")
    return value.strip()


def _require_str_list(section: Dict[str, Any], key: str) -> None:
    value = section.get(key)
    if not isinstance(value, list):
        raise ValueError(f"配置项 '{key}' 必须是字符串列表")
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"配置项 '{key}' 中的元素必须是字符串")


def _validate_settings(settings: Dict[str, Any]) -> None:
    camera = _require_dict(settings, "camera")
    serial = _require_dict(settings, "serial")
    detector = _require_dict(settings, "detector")
    protocol = _require_dict(settings, "protocol")
    control = _require_dict(settings, "control")
    runtime = _require_dict(settings, "runtime")
    npu_scheduler = _require_dict(settings, "npu_scheduler")
    voice = _require_dict(settings, "voice")
    logging_cfg = _require_dict(settings, "logging")

    _require_int(camera, "index", minimum=0)
    _require_int(camera, "width", minimum=1)
    _require_int(camera, "height", minimum=1)
    if camera.get("flip") not in (-1, 0, 1, None):
        raise ValueError("配置项 'camera.flip' 必须是 -1、0、1 或 null")
    _require_int(camera, "max_read_failures", minimum=1)
    _require_positive_number(camera, "reconnect_interval_sec")

    _require_str(serial, "port")
    _require_int(serial, "baud_rate", minimum=1)
    _require_int(serial, "stm32_width", minimum=1)
    _require_int(serial, "stm32_height", minimum=1)
    _require_number(serial, "send_interval", minimum=0.0)
    _require_positive_number(serial, "reconnect_interval_sec")
    serial_axis_compensation = _require_dict(serial, "axis_compensation")
    serial_y_axis = _require_dict(serial_axis_compensation, "y_axis")
    _require_bool(serial_y_axis, "enabled")
    _require_number(serial_y_axis, "persistent_error_px", minimum=0.0)
    _require_int(serial_y_axis, "persistent_frames", minimum=1)
    _require_number(serial_y_axis, "min_boost_px", minimum=0.0)
    _require_number(serial_y_axis, "max_boost_px", minimum=0.0)
    if float(serial_y_axis.get("max_boost_px")) < float(serial_y_axis.get("min_boost_px")):
        raise ValueError("配置项 'serial.axis_compensation.y_axis.max_boost_px' 必须大于等于 'min_boost_px'")
    _require_number(serial_y_axis, "gain", minimum=0.0)
    _require_int(serial_y_axis, "soft_min_y_px", minimum=0)
    _require_int(serial_y_axis, "soft_max_y_px", minimum=0)
    if int(serial_y_axis.get("soft_max_y_px")) < int(serial_y_axis.get("soft_min_y_px")):
        raise ValueError("配置项 'serial.axis_compensation.y_axis.soft_max_y_px' 必须大于等于 'soft_min_y_px'")

    _require_str(detector, "type")
    retinaface_cfg = detector.get("retinaface", {})
    if retinaface_cfg is not None and not isinstance(retinaface_cfg, dict):
        raise ValueError("配置项 'detector.retinaface' 必须是对象")
    if isinstance(retinaface_cfg, dict):
        _require_int(retinaface_cfg, "rknn_log_level", minimum=0)

    _require_bool(protocol, "heartbeat_enabled")
    _require_positive_number(protocol, "heartbeat_interval_sec")
    _require_bool(protocol, "no_target_enabled")
    _require_positive_number(protocol, "no_target_interval_sec")
    _require_bool(protocol, "mode_command_enabled")
    _require_positive_number(protocol, "mode_command_interval_sec")

    if control.get("default_mode") not in {"track", "hold", "return_home", "scan"}:
        raise ValueError(
            "配置项 'control.default_mode' 仅支持 'track'、'hold'、'return_home' 或 'scan'"
        )
    _require_number(control, "target_lost_timeout_sec", minimum=0.0)
    _require_int(control, "lost_confirm_frames", minimum=1)
    _require_int(control, "reacquire_confirm_frames", minimum=1)
    if control.get("no_target_mode") not in {"hold", "return_home", "scan"}:
        raise ValueError(
            "配置项 'control.no_target_mode' 仅支持 'hold'、'return_home' 或 'scan'"
        )
    _require_number(control, "return_home_after_sec", minimum=0.0)
    _require_int(control, "home_x", minimum=0)
    _require_int(control, "home_y", minimum=0)
    _require_bool(control, "scan_enabled")
    _require_positive_number(control, "scan_interval_sec")
    _require_number(control, "hold_before_scan_sec", minimum=0.0)
    _require_positive_number(control, "scan_timeout_sec")
    _require_positive_number(control, "return_home_hold_sec")
    _require_positive_number(control, "scan_period_sec")
    _require_int(control, "scan_offset_px", minimum=0)

    if runtime.get("mode") not in {"gui", "headless"}:
        raise ValueError("配置项 'runtime.mode' 仅支持 'gui' 或 'headless'")
    _require_str(runtime, "window_name")
    display = runtime.get("display")
    if display is not None and not isinstance(display, str):
        raise ValueError("配置项 'runtime.display' 必须是字符串或 null")

    _require_bool(npu_scheduler, "enabled")
    _require_number(npu_scheduler, "voice_capture_hold_sec", minimum=0.0)

    _require_bool(voice, "enabled")
    _require_str(voice, "device_keyword")
    _require_number(voice, "cooldown_sec", minimum=0.0)
    _require_bool(voice, "debug")
    _require_positive_number(voice, "max_speech_sec")
    _require_int(voice, "chunk_size", minimum=128)
    _require_number(voice, "vad_threshold", minimum=0.0)
    if float(voice.get("vad_threshold")) >= 1.0:
        raise ValueError("配置项 'voice.vad_threshold' 必须小于 1")
    _require_number(voice, "min_speech_sec", minimum=0.0)
    _require_number(voice, "silence_sec", minimum=0.0)
    if float(voice.get("max_speech_sec")) <= float(voice.get("min_speech_sec")):
        raise ValueError("配置项 'voice.max_speech_sec' 必须大于 'voice.min_speech_sec'")
    _require_positive_number(voice, "input_gain")
    _require_bool(voice, "auto_gain_enabled")
    _require_positive_number(voice, "auto_gain_target_rms")
    _require_positive_number(voice, "auto_gain_max_boost")
    _require_number(voice, "auto_gain_min_rms", minimum=0.0)
    voice_activation = _require_dict(voice, "activation")
    _require_bool(voice_activation, "enabled")
    _require_str(voice_activation, "keyword")
    _require_str_list(voice_activation, "aliases")
    _require_positive_number(voice_activation, "active_window_sec")
    _require_bool(voice_activation, "reply_when_woken")
    _require_str(voice_activation, "wake_reply_text")
    _require_bool(voice_activation, "extend_on_each_accepted_utterance")
    voice_tts = _require_dict(voice, "tts")
    _require_bool(voice_tts, "enabled")
    if voice_tts.get("backend") not in {"mock", "spd_say", "espeak_ng", "piper"}:
        raise ValueError("配置项 'voice.tts.backend' 仅支持 'mock'、'spd_say'、'espeak_ng' 或 'piper'")
    _require_optional_str(voice_tts, "executable")
    _require_optional_str(voice_tts, "player_executable")
    _require_optional_str(voice_tts, "data_path")
    _require_optional_str(voice_tts, "alsa_device")
    _require_optional_str(voice_tts, "piper_model_path")
    _require_optional_str(voice_tts, "piper_config_path")
    _require_int(voice_tts, "piper_speaker_id", minimum=-1)
    _require_positive_number(voice_tts, "piper_length_scale")
    _require_number(voice_tts, "piper_noise_scale", minimum=0.0)
    _require_number(voice_tts, "piper_noise_w_scale", minimum=0.0)
    _require_number(voice_tts, "piper_sentence_silence_sec", minimum=0.0)
    _require_positive_number(voice_tts, "piper_volume")
    _require_bool(voice_tts, "piper_use_cuda")
    _require_str(voice_tts, "language")
    _require_number(voice_tts, "rate", minimum=-100.0)
    if float(voice_tts.get("rate")) > 100.0:
        raise ValueError("配置项 'voice.tts.rate' 必须小于等于 100")
    _require_number(voice_tts, "pitch", minimum=-100.0)
    if float(voice_tts.get("pitch")) > 100.0:
        raise ValueError("配置项 'voice.tts.pitch' 必须小于等于 100")
    _require_number(voice_tts, "volume", minimum=-100.0)
    if float(voice_tts.get("volume")) > 100.0:
        raise ValueError("配置项 'voice.tts.volume' 必须小于等于 100")
    _require_bool(voice_tts, "wait_until_done")
    _require_positive_number(voice_tts, "timeout_sec")
    _require_number(voice_tts, "post_speech_cooldown_sec", minimum=0.0)
    _require_positive_number(voice_tts, "estimated_chars_per_sec")
    _require_positive_number(voice_tts, "min_playback_sec")
    _require_positive_number(voice_tts, "max_playback_sec")
    if float(voice_tts.get("max_playback_sec")) < float(voice_tts.get("min_playback_sec")):
        raise ValueError("配置项 'voice.tts.max_playback_sec' 必须大于等于 'voice.tts.min_playback_sec'")
    _require_bool(voice_tts, "speak_wake_reply")
    _require_bool(voice_tts, "speak_dialogue_reply")
    _require_bool(voice_tts, "speak_status_reply")
    _require_bool(voice_tts, "speak_rejected_reply")
    _require_bool(voice_tts, "pause_asr_during_playback")
    _require_optional_str(voice_tts, "preferred_sink")
    _require_bool(voice_tts, "require_preferred_sink")
    voice_override = _require_dict(voice, "override")
    _require_number(voice_override, "track_sec", minimum=0.0)
    _require_number(voice_override, "hold_sec", minimum=0.0)
    _require_number(voice_override, "scan_sec", minimum=0.0)
    _require_number(voice_override, "home_sec", minimum=0.0)
    _require_bool(voice_override, "log_blocked_transitions")
    voice_semantic = _require_dict(voice, "semantic")
    _require_bool(voice_semantic, "enabled")
    if voice_semantic.get("mode") not in {"strict_command", "semantic_fallback", "semantic_only"}:
        raise ValueError(
            "配置项 'voice.semantic.mode' 仅支持 'strict_command'、'semantic_fallback' 或 'semantic_only'"
        )
    if voice_semantic.get("backend") not in {"mock", "llama_cpp", "rkllm"}:
        raise ValueError("配置项 'voice.semantic.backend' 仅支持 'mock'、'llama_cpp' 或 'rkllm'")
    _require_bool(voice_semantic, "allow_status_query")
    _require_bool(voice_semantic, "reject_unknown")
    _require_bool(voice_semantic, "log_intents")
    voice_semantic_llama = _require_dict(voice_semantic, "llama_cpp")
    _require_bool(voice_semantic_llama, "enabled")
    _require_optional_str(voice_semantic_llama, "executable")
    _require_optional_str(voice_semantic_llama, "model_path")
    _require_int(voice_semantic_llama, "max_tokens", minimum=1)
    _require_number(voice_semantic_llama, "temperature", minimum=0.0)
    _require_positive_number(voice_semantic_llama, "timeout_sec")
    _require_bool(voice_semantic_llama, "prompt_via_stdin")
    _require_str_list(voice_semantic_llama, "extra_args")
    _require_bool(voice_semantic_llama, "fallback_to_mock")
    voice_semantic_rkllm = _require_dict(voice_semantic, "rkllm")
    _require_bool(voice_semantic_rkllm, "enabled")
    _require_optional_str(voice_semantic_rkllm, "runtime_path")
    _require_optional_str(voice_semantic_rkllm, "model_path")
    if _require_str(voice_semantic_rkllm, "prompt_profile") not in SUPPORTED_RKLLM_PROMPT_PROFILES:
        raise ValueError(
            "配置项 'voice.semantic.rkllm.prompt_profile' 仅支持 "
            f"{sorted(SUPPORTED_RKLLM_PROMPT_PROFILES)}"
        )
    _require_int(voice_semantic_rkllm, "max_context_len", minimum=1)
    _require_int(voice_semantic_rkllm, "max_new_tokens", minimum=1)
    _require_int(voice_semantic_rkllm, "top_k", minimum=1)
    _require_number(voice_semantic_rkllm, "top_p", minimum=0.0)
    _require_number(voice_semantic_rkllm, "temperature", minimum=0.0)
    _require_number(voice_semantic_rkllm, "repeat_penalty", minimum=0.0)
    _require_number(voice_semantic_rkllm, "frequency_penalty")
    _require_number(voice_semantic_rkllm, "presence_penalty")
    _require_int(voice_semantic_rkllm, "mirostat", minimum=0)
    _require_number(voice_semantic_rkllm, "mirostat_tau", minimum=0.0)
    _require_number(voice_semantic_rkllm, "mirostat_eta", minimum=0.0)
    _require_bool(voice_semantic_rkllm, "logprobs")
    _require_int(voice_semantic_rkllm, "top_logprobs", minimum=0)
    _require_bool(voice_semantic_rkllm, "use_gpu")
    _require_int(voice_semantic_rkllm, "num_npu_core", minimum=1)
    _require_positive_number(voice_semantic_rkllm, "timeout_sec")
    _require_bool(voice_semantic_rkllm, "fallback_to_mock")
    voice_chat = _require_dict(voice, "chat")
    _require_bool(voice_chat, "enabled")
    if voice_chat.get("backend") not in {"mock", "llama_cpp", "rkllm"}:
        raise ValueError("配置项 'voice.chat.backend' 仅支持 'mock'、'llama_cpp' 或 'rkllm'")
    _require_bool(voice_chat, "route_unknown_to_chat")
    _require_int(voice_chat, "max_history_turns", minimum=1)
    _require_positive_number(voice_chat, "history_ttl_sec")
    _require_bool(voice_chat, "include_runtime_snapshot")
    _require_bool(voice_chat, "allow_open_dialogue")
    _require_bool(voice_chat, "reject_mixed_control_dialogue")
    voice_chat_llama = _require_dict(voice_chat, "llama_cpp")
    _require_bool(voice_chat_llama, "enabled")
    _require_optional_str(voice_chat_llama, "executable")
    _require_optional_str(voice_chat_llama, "model_path")
    _require_int(voice_chat_llama, "max_tokens", minimum=1)
    _require_number(voice_chat_llama, "temperature", minimum=0.0)
    _require_positive_number(voice_chat_llama, "timeout_sec")
    _require_bool(voice_chat_llama, "prompt_via_stdin")
    _require_str_list(voice_chat_llama, "extra_args")
    _require_bool(voice_chat_llama, "fallback_to_mock")
    voice_chat_rkllm = _require_dict(voice_chat, "rkllm")
    _require_bool(voice_chat_rkllm, "enabled")
    _require_optional_str(voice_chat_rkllm, "runtime_path")
    _require_optional_str(voice_chat_rkllm, "model_path")
    if _require_str(voice_chat_rkllm, "prompt_profile") not in SUPPORTED_RKLLM_PROMPT_PROFILES:
        raise ValueError(
            "配置项 'voice.chat.rkllm.prompt_profile' 仅支持 "
            f"{sorted(SUPPORTED_RKLLM_PROMPT_PROFILES)}"
        )
    _require_int(voice_chat_rkllm, "max_context_len", minimum=1)
    _require_int(voice_chat_rkllm, "max_new_tokens", minimum=1)
    _require_int(voice_chat_rkllm, "top_k", minimum=1)
    _require_number(voice_chat_rkllm, "top_p", minimum=0.0)
    _require_number(voice_chat_rkllm, "temperature", minimum=0.0)
    _require_number(voice_chat_rkllm, "repeat_penalty", minimum=0.0)
    _require_number(voice_chat_rkllm, "frequency_penalty")
    _require_number(voice_chat_rkllm, "presence_penalty")
    _require_int(voice_chat_rkllm, "mirostat", minimum=0)
    _require_number(voice_chat_rkllm, "mirostat_tau", minimum=0.0)
    _require_number(voice_chat_rkllm, "mirostat_eta", minimum=0.0)
    _require_bool(voice_chat_rkllm, "logprobs")
    _require_int(voice_chat_rkllm, "top_logprobs", minimum=0)
    _require_bool(voice_chat_rkllm, "use_gpu")
    _require_int(voice_chat_rkllm, "num_npu_core", minimum=1)
    _require_positive_number(voice_chat_rkllm, "timeout_sec")
    _require_bool(voice_chat_rkllm, "fallback_to_mock")

    _require_str(logging_cfg, "level")
    _require_str(logging_cfg, "log_dir")
    _require_str(logging_cfg, "file_name")
    _require_str(logging_cfg, "format")
    _require_str(logging_cfg, "date_format")


def _load_yaml_object(config_path: Path) -> Dict[str, Any]:
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")

    with config_path.open("r", encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle) or {}

    if not isinstance(loaded, dict):
        raise ValueError("YAML 根节点必须是对象")
    return loaded


def _resolve_extends_path(config_path: Path, extends_value: str) -> Path:
    path = Path(extends_value)
    if path.is_absolute():
        return path
    return (config_path.parent / path).resolve()


def _load_settings_overrides(config_path: Path, visited=None) -> Dict[str, Any]:
    config_path = Path(config_path).resolve()
    if visited is None:
        visited = set()
    if config_path in visited:
        cycle = " -> ".join(str(path) for path in [*visited, config_path])
        raise ValueError(f"检测到循环配置继承: {cycle}")

    loaded = _load_yaml_object(config_path)
    extends_value = loaded.pop(CONFIG_EXTENDS_KEY, None)
    if extends_value is None:
        return loaded
    if not isinstance(extends_value, str) or not extends_value.strip():
        raise ValueError(f"配置项 '{CONFIG_EXTENDS_KEY}' 必须是非空字符串")

    base_path = _resolve_extends_path(config_path, extends_value)
    base_settings = _load_settings_overrides(base_path, visited | {config_path})
    return _deep_merge(base_settings, loaded)


def load_settings(config_path: Path) -> Dict[str, Any]:
    config_path = Path(config_path)
    loaded = _load_settings_overrides(config_path)
    settings = _deep_merge(DEFAULT_SETTINGS, loaded)
    _validate_settings(settings)
    settings["_meta"] = {
        "config_path": str(config_path.resolve()),
    }
    return settings
