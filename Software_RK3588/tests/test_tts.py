#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
@File    : test_tts.py
@Author  : Z-Teddy
@Brief   : 本地 TTS 播报链路回归测试
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.voice.tts import TTSRequest, VoiceTTSConfig, VoiceTTSPlayer


class VoiceTTSPlayerTest(unittest.TestCase):
    def test_should_speak_status_respects_config(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="mock",
                speak_wake_reply=True,
                speak_dialogue_reply=True,
                speak_status_reply=False,
                speak_rejected_reply=False,
            )
        )
        self.assertTrue(player.should_speak_status("WAKE_READY"))
        self.assertTrue(player.should_speak_status("DIALOGUE"))
        self.assertFalse(player.should_speak_status("QUERY_STATUS"))
        self.assertFalse(player.should_speak_status("REJECTED"))

    def test_maybe_speak_result_rejects_empty_reply(self):
        player = VoiceTTSPlayer(VoiceTTSConfig(enabled=True, backend="mock"))
        result = SimpleNamespace(reply_text="", status_label="DIALOGUE", reply_source="dialogue:mock")
        self.assertFalse(player.maybe_speak_result(result))

    def test_build_spd_say_command_uses_expected_flags(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="spd_say",
                language="zh_CN",
                rate=10,
                pitch=-5,
                volume=20,
            )
        )
        command = player._build_spd_say_command("/usr/bin/spd-say", "我在，你说。")
        self.assertEqual(command[0], "/usr/bin/spd-say")
        self.assertNotIn("-w", command)
        self.assertIn("zh_CN", command)
        self.assertEqual(command[-1], "我在，你说。")

    def test_build_spd_say_command_can_enable_wait_mode(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="spd_say",
                wait_until_done=True,
            )
        )
        command = player._build_spd_say_command("/usr/bin/spd-say", "测试")
        self.assertIn("-w", command)

    def test_pause_capture_callback_is_held_for_entire_blocking_playback(self):
        events = []
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="piper",
                pause_asr_during_playback=True,
            ),
            on_playback_active=lambda active, reason="": events.append(active),
        )
        player._resolve_preferred_sink = lambda: ""
        player._prepare_preferred_sink = lambda sink_name: None
        player._resolve_player_executable = lambda: "/usr/bin/aplay"
        player._run_piper_playback = lambda text, sink_name="": SimpleNamespace(returncode=0, stderr="")

        player._speak_blocking(TTSRequest(text="测试。", status_label="DIALOGUE", source="dialogue:test"))
        self.assertEqual(events, [True, False])

    def test_estimate_playback_sec_respects_bounds(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="mock",
                estimated_chars_per_sec=4.0,
                min_playback_sec=1.5,
                max_playback_sec=3.0,
            )
        )
        self.assertEqual(player._estimate_playback_sec("短句"), 1.5)
        self.assertEqual(player._estimate_playback_sec("这是一句明显更长一些的测试文本"), 3.0)

    def test_normalize_text_for_tts_cleans_markup_and_newlines(self):
        normalized = VoiceTTSPlayer._normalize_text_for_tts("**你好**\n我是 `小派`!")
        self.assertEqual(normalized, "你好，我是小派。")

    def test_parse_pactl_sinks_extracts_sink_names(self):
        output = (
            "0\talsa_output.platform-dp0-sound.stereo-fallback\tmodule-alsa-card.c\ts16le 2ch 44100Hz\tSUSPENDED\n"
            "1\talsa_output.platform-es8388-sound.stereo-fallback\tmodule-alsa-card.c\ts16le 2ch 44100Hz\tRUNNING\n"
        )
        self.assertEqual(
            VoiceTTSPlayer._parse_pactl_sinks(output),
            [
                "alsa_output.platform-dp0-sound.stereo-fallback",
                "alsa_output.platform-es8388-sound.stereo-fallback",
            ],
        )

    def test_match_preferred_sink_supports_exact_and_contains(self):
        sinks = [
            "alsa_output.platform-dp0-sound.stereo-fallback",
            "alsa_output.platform-es8388-sound.stereo-fallback",
        ]
        self.assertEqual(
            VoiceTTSPlayer._match_preferred_sink(
                sinks,
                "alsa_output.platform-es8388-sound.stereo-fallback",
                exact=True,
            ),
            "alsa_output.platform-es8388-sound.stereo-fallback",
        )
        self.assertEqual(
            VoiceTTSPlayer._match_preferred_sink(sinks, "es8388", exact=False),
            "alsa_output.platform-es8388-sound.stereo-fallback",
        )

    def test_build_command_env_injects_pulse_sink(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="spd_say",
                preferred_sink="es8388",
                require_preferred_sink=True,
            )
        )
        player._resolve_preferred_sink = lambda: "alsa_output.platform-es8388-sound.stereo-fallback"
        env, sink_name = player._build_command_env()
        self.assertEqual(sink_name, "alsa_output.platform-es8388-sound.stereo-fallback")
        self.assertEqual(env["PULSE_SINK"], "alsa_output.platform-es8388-sound.stereo-fallback")

    def test_build_command_env_can_fail_closed_when_required_sink_missing(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="spd_say",
                preferred_sink="es8388",
                require_preferred_sink=True,
            )
        )
        player._resolve_preferred_sink = lambda: ""
        with self.assertRaises(RuntimeError):
            player._build_command_env()

    def test_build_espeak_command_maps_voice_parameters(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="espeak_ng",
                language="zh_CN",
                rate=20,
                pitch=10,
                volume=80,
            )
        )
        command = player._build_espeak_command("/tmp/espeak-ng", "/tmp/test.wav", "测试")
        self.assertEqual(command[:2], ["/tmp/espeak-ng", "-w"])
        self.assertIn("zh", command)
        self.assertIn("/tmp/test.wav", command)
        self.assertIn("测试", command)

    @patch("app.voice.tts.shutil.which", return_value="/usr/bin/espeak-ng")
    def test_espeak_backend_uses_system_executable(self, mocked_which):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(enabled=True, backend="espeak_ng")
        )

        self.assertEqual(player._resolve_executable(), "/usr/bin/espeak-ng")
        mocked_which.assert_called_once_with("espeak-ng")

    def test_build_paplay_command_can_target_specific_sink(self):
        player = VoiceTTSPlayer(VoiceTTSConfig(enabled=True, backend="espeak_ng"))
        command = player._build_paplay_command(
            "/usr/bin/paplay",
            "/tmp/test.wav",
            sink_name="alsa_output.platform-es8388-sound.stereo-fallback",
        )
        self.assertEqual(
            command,
            [
                "/usr/bin/paplay",
                "-d",
                "alsa_output.platform-es8388-sound.stereo-fallback",
                "/tmp/test.wav",
            ],
        )

    def test_build_aplay_command_can_target_specific_alsa_device(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="espeak_ng",
                alsa_device="plughw:CARD=rockchipes8388,DEV=0",
            )
        )
        player._resolve_pasuspender_executable = lambda: "/usr/bin/pasuspender"
        command = player._build_aplay_command(
            "/usr/bin/aplay",
            "/tmp/test.wav",
            alsa_device="plughw:CARD=rockchipes8388,DEV=0",
        )
        self.assertEqual(
            command,
            [
                "/usr/bin/pasuspender",
                "--",
                "/usr/bin/aplay",
                "-D",
                "plughw:CARD=rockchipes8388,DEV=0",
                "/tmp/test.wav",
            ],
        )

    def test_backend_available_for_piper_requires_model_and_player(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="piper",
                piper_model_path="/tmp/piper.onnx",
                alsa_device="plughw:CARD=rockchipes8388,DEV=0",
            )
        )
        player._can_import_piper = lambda: True
        player._resolve_piper_model_path = lambda: "/tmp/piper.onnx"
        player._resolve_player_executable = lambda: "/usr/bin/aplay"
        self.assertTrue(player._is_backend_available())

        player._resolve_player_executable = lambda: None
        self.assertFalse(player._is_backend_available())

    def test_build_piper_synthesis_config_uses_voice_tuning(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="piper",
                piper_speaker_id=2,
                piper_length_scale=1.12,
                piper_noise_scale=0.55,
                piper_noise_w_scale=0.72,
                piper_volume=1.15,
            )
        )

        class FakePiperModule:
            class SynthesisConfig:
                def __init__(self, **kwargs):
                    self.kwargs = kwargs

        config = player._build_piper_synthesis_config(FakePiperModule)
        self.assertEqual(config.kwargs["speaker_id"], 2)
        self.assertEqual(config.kwargs["length_scale"], 1.12)
        self.assertEqual(config.kwargs["noise_scale"], 0.55)
        self.assertEqual(config.kwargs["noise_w_scale"], 0.72)
        self.assertTrue(config.kwargs["normalize_audio"])
        self.assertEqual(config.kwargs["volume"], 1.15)

    def test_write_piper_wav_inserts_sentence_silence(self):
        player = VoiceTTSPlayer(
            VoiceTTSConfig(
                enabled=True,
                backend="piper",
                piper_sentence_silence_sec=0.1,
            )
        )

        chunk = SimpleNamespace(
            sample_rate=100,
            sample_width=2,
            sample_channels=1,
            audio_int16_bytes=b"\x01\x00\x02\x00",
        )
        voice = SimpleNamespace(synthesize=lambda text, cfg: [chunk, chunk])

        import wave
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir) / "test_piper.wav"
            player._write_piper_wav(voice, object(), "测试", str(temp_path))

            with wave.open(str(temp_path), "rb") as reader:
                self.assertEqual(reader.getframerate(), 100)
                self.assertEqual(reader.getnchannels(), 1)
                frames = reader.readframes(reader.getnframes())
        self.assertEqual(len(frames), 28)

    def test_prepare_preferred_sink_enables_es8388_speaker_path(self):
        player = VoiceTTSPlayer(VoiceTTSConfig(enabled=True, backend="espeak_ng"))
        calls = []
        player._set_sink_volume = lambda sink_name, volume: calls.append(
            ("volume", sink_name, volume)
        )
        player._set_sink_port = lambda sink_name, port_name: calls.append(
            ("port", sink_name, port_name)
        )
        player._run_best_effort = lambda command: calls.append(("cmd", tuple(command)))

        player._prepare_preferred_sink(
            "alsa_output.platform-es8388-sound.stereo-fallback"
        )

        self.assertIn(
            (
                "port",
                "alsa_output.platform-es8388-sound.stereo-fallback",
                "analog-output-speaker",
            ),
            calls,
        )
        self.assertIn(
            ("cmd", ("amixer", "-c", "3", "set", "Speaker", "on")),
            calls,
        )


if __name__ == "__main__":
    unittest.main()
