#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : __init__.py
@Author  : Z-Teddy
@Brief   : 语音模块导出入口
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from app.voice.command_parser import VoiceCommand, parse_command
from app.voice.config import (
    DEFAULT_CHANNELS,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_COOLDOWN_SEC,
    DEFAULT_MAX_SPEECH_SEC,
    DEFAULT_MIN_SPEECH_SEC,
    DEFAULT_RECORD_DEVICE_KEYWORD,
    DEFAULT_SAMPLE_RATE,
    DEFAULT_SILENCE_SEC,
    MODEL_DIR,
    MODEL_PATH,
    TOKENS_PATH,
    VAD_MODEL_PATH,
    VoiceRuntimeConfig,
)
from app.voice.dispatcher import dispatch_command

__all__ = [
    "DEFAULT_CHANNELS",
    "DEFAULT_CHUNK_SIZE",
    "DEFAULT_COOLDOWN_SEC",
    "DEFAULT_MAX_SPEECH_SEC",
    "DEFAULT_MIN_SPEECH_SEC",
    "DEFAULT_RECORD_DEVICE_KEYWORD",
    "DEFAULT_SAMPLE_RATE",
    "DEFAULT_SILENCE_SEC",
    "MODEL_DIR",
    "MODEL_PATH",
    "TOKENS_PATH",
    "VAD_MODEL_PATH",
    "VoiceCommand",
    "VoiceRuntimeConfig",
    "dispatch_command",
    "parse_command",
]

_LAZY_EXPORTS = {
    "decode_samples",
    "decode_wav",
    "AudioDeviceNotFoundError",
    "VoiceChatConfig",
    "RuntimeBridgeResult",
    "VoiceCommandResolution",
    "apply_voice_command_to_runtime",
    "VoiceCommandBridge",
    "VoiceInteractionResolver",
    "VoiceOverrideController",
    "VoiceOverrideSnapshot",
    "VoiceRecognitionResult",
    "VoiceCommandResolver",
    "VoiceSemanticConfig",
    "VoiceSemanticMode",
    "VoiceTTSConfig",
    "VoiceTTSPlayer",
    "WakeWordConfig",
    "WakeWordDecision",
    "WakeWordGate",
    "WakeWordSessionSnapshot",
    "VoiceRuntimeContext",
    "VoiceRuntimeEvent",
    "VoiceRealtimeListener",
    "VoiceRuntimeBridge",
}

__all__.extend(sorted(_LAZY_EXPORTS))


def __getattr__(name):
    if name in {"decode_samples", "decode_wav"}:
        from app.voice.asr_runner import decode_samples, decode_wav

        return {
            "decode_samples": decode_samples,
            "decode_wav": decode_wav,
        }[name]

    if name in {"AudioDeviceNotFoundError", "VoiceRecognitionResult", "VoiceRealtimeListener"}:
        from app.voice.realtime_listener import (
            AudioDeviceNotFoundError,
            VoiceRecognitionResult,
            VoiceRealtimeListener,
        )

        return {
            "AudioDeviceNotFoundError": AudioDeviceNotFoundError,
            "VoiceRecognitionResult": VoiceRecognitionResult,
            "VoiceRealtimeListener": VoiceRealtimeListener,
        }[name]

    if name in {"VoiceOverrideController", "VoiceOverrideSnapshot"}:
        from app.voice.override_state import VoiceOverrideController, VoiceOverrideSnapshot

        return {
            "VoiceOverrideController": VoiceOverrideController,
            "VoiceOverrideSnapshot": VoiceOverrideSnapshot,
        }[name]

    if name in {"WakeWordConfig", "WakeWordDecision", "WakeWordGate", "WakeWordSessionSnapshot"}:
        from app.voice.wake_word import (
            WakeWordConfig,
            WakeWordDecision,
            WakeWordGate,
            WakeWordSessionSnapshot,
        )

        return {
            "WakeWordConfig": WakeWordConfig,
            "WakeWordDecision": WakeWordDecision,
            "WakeWordGate": WakeWordGate,
            "WakeWordSessionSnapshot": WakeWordSessionSnapshot,
        }[name]

    if name in {"VoiceTTSConfig", "VoiceTTSPlayer"}:
        from app.voice.tts import VoiceTTSConfig, VoiceTTSPlayer

        return {
            "VoiceTTSConfig": VoiceTTSConfig,
            "VoiceTTSPlayer": VoiceTTSPlayer,
        }[name]

    if name in {
        "VoiceChatConfig",
        "VoiceCommandResolution",
        "VoiceCommandResolver",
        "VoiceInteractionResolver",
        "VoiceSemanticConfig",
        "VoiceSemanticMode",
    }:
        from app.voice.interaction_resolver import VoiceChatConfig, VoiceInteractionResolver
        from app.voice.semantic_resolver import (
            VoiceCommandResolution,
            VoiceCommandResolver,
            VoiceSemanticConfig,
            VoiceSemanticMode,
        )

        return {
            "VoiceChatConfig": VoiceChatConfig,
            "VoiceCommandResolution": VoiceCommandResolution,
            "VoiceCommandResolver": VoiceCommandResolver,
            "VoiceInteractionResolver": VoiceInteractionResolver,
            "VoiceSemanticConfig": VoiceSemanticConfig,
            "VoiceSemanticMode": VoiceSemanticMode,
        }[name]

    if name in {
        "RuntimeBridgeResult",
        "VoiceCommandBridge",
        "VoiceRuntimeBridge",
        "VoiceRuntimeContext",
        "VoiceRuntimeEvent",
        "apply_voice_command_to_runtime",
    }:
        from app.voice.runtime_bridge import (
            RuntimeBridgeResult,
            VoiceCommandBridge,
            VoiceRuntimeBridge,
            VoiceRuntimeContext,
            VoiceRuntimeEvent,
            apply_voice_command_to_runtime,
        )

        return {
            "RuntimeBridgeResult": RuntimeBridgeResult,
            "VoiceCommandBridge": VoiceCommandBridge,
            "VoiceRuntimeContext": VoiceRuntimeContext,
            "VoiceRuntimeEvent": VoiceRuntimeEvent,
            "VoiceRuntimeBridge": VoiceRuntimeBridge,
            "apply_voice_command_to_runtime": apply_voice_command_to_runtime,
        }[name]

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
