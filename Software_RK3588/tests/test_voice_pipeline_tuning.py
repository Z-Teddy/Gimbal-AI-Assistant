#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_voice_pipeline_tuning.py
@Author  : Z-Teddy
@Brief   : 语音采集调优与播放保护回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import threading
import unittest
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.settings import load_settings
from app.voice.command_parser import VoiceCommand
from app.voice.realtime_listener import apply_audio_gain
from app.voice.realtime_listener import VoiceRecognitionResult, VoiceRealtimeListener
from app.voice.runtime_bridge import VoiceCommandBridge


class VoicePipelineTuningTest(unittest.TestCase):
    def test_runtime_voice_settings_accepts_new_audio_tuning_fields(self):
        settings = load_settings(ROOT / "configs" / "runtime_voice.yaml")
        voice = settings["voice"]
        self.assertEqual(voice["chunk_size"], 512)
        self.assertTrue(voice["auto_gain_enabled"])
        self.assertLess(voice["silence_sec"], 0.35)
        self.assertLess(voice["min_speech_sec"], 0.20)
        self.assertEqual(voice["tts"]["backend"], "spd_say")
        self.assertFalse(voice["tts"]["enabled"])
        self.assertFalse(voice["tts"]["wait_until_done"])
        self.assertIn("player_executable", voice["tts"])
        self.assertIn("data_path", voice["tts"])
        self.assertIn("alsa_device", voice["tts"])
        self.assertIn("piper_model_path", voice["tts"])
        self.assertIn("piper_length_scale", voice["tts"])
        self.assertIn("piper_sentence_silence_sec", voice["tts"])
        self.assertIn("preferred_sink", voice["tts"])
        self.assertIn("require_preferred_sink", voice["tts"])

    def test_apply_audio_gain_boosts_quiet_voice_but_not_near_silence(self):
        quiet_voice = (0.003 * np.sin(np.linspace(0.0, 12.0, 160))).astype(np.float32)
        boosted = apply_audio_gain(
            quiet_voice,
            input_gain=8.0,
            auto_gain_enabled=True,
            auto_gain_target_rms=0.08,
            auto_gain_max_boost=4.0,
            auto_gain_min_rms=0.0001,
        )
        self.assertGreater(float(np.max(np.abs(boosted))), float(np.max(np.abs(quiet_voice))))

        near_silence = np.zeros((160,), dtype=np.float32)
        stable = apply_audio_gain(
            near_silence,
            input_gain=8.0,
            auto_gain_enabled=True,
            auto_gain_target_rms=0.08,
            auto_gain_max_boost=4.0,
            auto_gain_min_rms=0.01,
        )
        self.assertLessEqual(float(np.max(np.abs(stable))), 1e-6)

    def test_runtime_bridge_preserves_voice_timing_metrics(self):
        bridge = VoiceCommandBridge()
        result = VoiceRecognitionResult(
            text="跟着我",
            command=VoiceCommand.TRACK,
            action="set_mode:TRACK",
            raw_action="set_mode:TRACK",
            speech_duration_sec=0.82,
            segment_ready_at_monotonic=10.0,
            recognized_at_monotonic=10.45,
            asr_latency_ms=120.0,
            resolve_latency_ms=210.0,
            pipeline_latency_ms=450.0,
        )

        self.assertTrue(bridge.enqueue_result(result))
        events = bridge.poll_voice_commands()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event.command, VoiceCommand.TRACK)
        self.assertEqual(event.segment_ready_at_monotonic, 10.0)
        self.assertEqual(event.recognized_at_monotonic, 10.45)
        self.assertEqual(event.asr_latency_ms, 120.0)
        self.assertEqual(event.resolve_latency_ms, 210.0)
        self.assertEqual(event.pipeline_latency_ms, 450.0)

    def test_capture_pause_requests_vad_reset_on_recorder_thread(self):
        listener = object.__new__(VoiceRealtimeListener)
        listener._pause_lock = threading.Lock()
        listener._capture_paused = False
        listener._capture_suspend_until = 0.0
        listener._capture_pause_reason = ""
        listener._vad_reset_requested = False
        reset_calls = []
        listener._reset_vad = lambda: reset_calls.append("reset")

        listener.set_capture_paused(True, reason="tts_playback")

        self.assertEqual(reset_calls, [])
        self.assertTrue(listener._vad_reset_requested)
        self.assertTrue(listener._apply_capture_control(now=1.0))
        self.assertEqual(reset_calls, ["reset"])
        self.assertFalse(listener._vad_reset_requested)

    def test_suspend_capture_for_defers_reset_until_apply_control(self):
        listener = object.__new__(VoiceRealtimeListener)
        listener._pause_lock = threading.Lock()
        listener._capture_paused = False
        listener._capture_suspend_until = 0.0
        listener._capture_pause_reason = ""
        listener._vad_reset_requested = False
        reset_calls = []
        listener._reset_vad = lambda: reset_calls.append("reset")

        listener.suspend_capture_for(2.0, reason="tts_guard")

        self.assertEqual(reset_calls, [])
        self.assertTrue(listener._vad_reset_requested)
        self.assertTrue(listener._apply_capture_control())
        self.assertEqual(reset_calls, ["reset"])
        self.assertFalse(listener._vad_reset_requested)


if __name__ == "__main__":
    unittest.main()
