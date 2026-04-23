#!/usr/bin/env bash
set -euo pipefail

SINK_NAME="${1:-alsa_output.platform-es8388-sound.stereo-fallback}"
TEXT="${2:-这是 ES8388 语音输出测试。}"
ALSA_DEVICE="${3:-plughw:CARD=rockchipes8388,DEV=0}"
ROOT_DIR="/home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588"
GIMBAL_PYTHON="/home/orangepi/miniconda3/envs/gimbal/bin/python"
PIPER_MODEL="$ROOT_DIR/models/tts/piper/zh_CN-huayan-medium.onnx"
PIPER_CONFIG="${PIPER_MODEL}.json"
VENDORED_ESPEAK="$ROOT_DIR/vendor/espeak-ng/usr/bin/espeak-ng"
VENDORED_LIBDIR="$ROOT_DIR/vendor/espeak-ng/usr/lib/aarch64-linux-gnu"
VENDORED_DATADIR="$VENDORED_LIBDIR/espeak-ng-data"

if ! command -v pactl >/dev/null 2>&1; then
  echo "未找到 pactl，无法检查 Pulse sink。"
  exit 1
fi

if ! command -v paplay >/dev/null 2>&1; then
  echo "未找到 paplay，无法执行 TTS 测试。"
  exit 1
fi

echo "== Pulse sinks =="
pactl list short sinks
echo

if ! pactl list short sinks | awk '{print $2}' | grep -Fqx "$SINK_NAME"; then
  echo "未找到指定 sink: $SINK_NAME"
  exit 2
fi

echo "== Default sink =="
pactl info | sed -n 's/^Default Sink: /Default Sink: /p'
echo

echo "== Speaking via sink =="
echo "SINK: $SINK_NAME"
echo "TEXT: $TEXT"

pactl set-sink-volume "$SINK_NAME" 100% >/dev/null 2>&1 || true
pactl set-sink-port "$SINK_NAME" analog-output-speaker >/dev/null 2>&1 || true
amixer -c 3 set Speaker on >/dev/null 2>&1 || true
amixer -c 3 set Headphone off >/dev/null 2>&1 || true
amixer -c 3 set PCM 100% >/dev/null 2>&1 || true
amixer -c 3 set 'Output 1' 100% >/dev/null 2>&1 || true
amixer -c 3 set 'Output 2' 100% >/dev/null 2>&1 || true

TMP_WAV="$(mktemp --suffix=.wav)"
TMP_ALSA_WAV="$(mktemp --suffix=.wav)"
TMP_RAW="$(mktemp --suffix=.raw)"
trap 'rm -f "$TMP_WAV" "$TMP_ALSA_WAV" "$TMP_RAW"' EXIT

MONITOR_NAME="${SINK_NAME}.monitor"
MONITOR_CAPTURED=0
if ! command -v aplay >/dev/null 2>&1 && command -v parec >/dev/null 2>&1 && pactl list short sources | awk '{print $2}' | grep -Fqx "$MONITOR_NAME"; then
  timeout 4s parec -d "$MONITOR_NAME" --channels=2 --rate=44100 --format=s16le >"$TMP_RAW" 2>/dev/null &
  MONITOR_PID=$!
  MONITOR_CAPTURED=1
  sleep 0.2
fi

if [[ -x "$GIMBAL_PYTHON" && -f "$PIPER_MODEL" ]]; then
  echo "Using Piper voice: $PIPER_MODEL"
  "$GIMBAL_PYTHON" - "$TEXT" "$PIPER_MODEL" "$PIPER_CONFIG" "$TMP_WAV" <<'PY'
import sys
from pathlib import Path

from piper import PiperVoice, SynthesisConfig

text, model_path, config_path, wav_path = sys.argv[1:5]
config_arg = config_path if Path(config_path).is_file() else None
voice = PiperVoice.load(
    model_path,
    config_path=config_arg,
    use_cuda=False,
    download_dir=Path(model_path).resolve().parent,
)
chunks = list(
    voice.synthesize(
        text,
        SynthesisConfig(
            length_scale=1.08,
            noise_scale=0.6,
            noise_w_scale=0.75,
            normalize_audio=True,
            volume=1.1,
        ),
    )
)
if not chunks:
    raise SystemExit("piper returned no audio")

import wave

with wave.open(wav_path, "wb") as writer:
    writer.setframerate(chunks[0].sample_rate)
    writer.setsampwidth(chunks[0].sample_width)
    writer.setnchannels(chunks[0].sample_channels)
    for index, chunk in enumerate(chunks):
        if index > 0:
            writer.writeframes(bytes(int(chunk.sample_rate * 0.12 * chunk.sample_width * chunk.sample_channels)))
        writer.writeframes(chunk.audio_int16_bytes)
PY
elif [[ -x "$VENDORED_ESPEAK" ]]; then
  echo "Using vendored espeak-ng: $VENDORED_ESPEAK"
  LD_LIBRARY_PATH="$VENDORED_LIBDIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
  ESPEAK_DATA_PATH="$VENDORED_DATADIR" \
  "$VENDORED_ESPEAK" -w "$TMP_WAV" -v zh -a 180 "$TEXT"
  python - "$TMP_WAV" "$TMP_ALSA_WAV" <<'PY'
import array
import sys
import wave

src_path, dst_path = sys.argv[1], sys.argv[2]
with wave.open(src_path, "rb") as reader:
    channels = reader.getnchannels()
    sampwidth = reader.getsampwidth()
    framerate = reader.getframerate()
    frames = reader.readframes(reader.getnframes())

if sampwidth != 2:
    raise SystemExit(f"unsupported sample width: {sampwidth}")
if channels not in (1, 2):
    raise SystemExit(f"unsupported channels: {channels}")

src_samples = array.array("h")
src_samples.frombytes(frames)
frame_count = len(src_samples) // channels
target_rate = 44100
target_frame_count = frame_count if framerate == target_rate else max(
    1, int(round(frame_count * (target_rate / float(framerate))))
)

dst_samples = array.array("h")
for out_index in range(target_frame_count):
    src_index = min(frame_count - 1, int(out_index * framerate / target_rate))
    if channels == 1:
        sample = src_samples[src_index]
        dst_samples.extend((sample, sample))
    else:
        base = src_index * 2
        dst_samples.extend((src_samples[base], src_samples[base + 1]))

frames = dst_samples.tobytes()
channels = 2
framerate = target_rate

with wave.open(dst_path, "wb") as writer:
    writer.setnchannels(channels)
    writer.setsampwidth(sampwidth)
    writer.setframerate(framerate)
    writer.writeframes(frames)
PY
  if command -v pasuspender >/dev/null 2>&1 && command -v aplay >/dev/null 2>&1; then
    echo "Using direct ALSA playback: $ALSA_DEVICE"
    pasuspender -- aplay -D "$ALSA_DEVICE" "$TMP_ALSA_WAV"
  else
    echo "Direct ALSA playback 不可用，回退到 paplay sink 输出"
    paplay -d "$SINK_NAME" "$TMP_WAV"
  fi
else
  if ! command -v spd-say >/dev/null 2>&1; then
    echo "未找到 vendored espeak-ng，也未找到 spd-say。"
    exit 1
  fi
  echo "Vendored espeak-ng 不存在，回退到 spd-say"
  PULSE_SINK="$SINK_NAME" spd-say -N rk3588-es8388-test -l zh_CN -i 100 "$TEXT"
fi

if [[ "$MONITOR_CAPTURED" == "1" ]]; then
  wait "$MONITOR_PID" 2>/dev/null || true
  echo
  echo "== Sink monitor level =="
  python - "$TMP_RAW" <<'PY'
import array
import math
import os
import sys

path = sys.argv[1]
if not os.path.exists(path):
    print("未生成 monitor 捕获文件。")
    raise SystemExit(0)

with open(path, "rb") as fh:
    data = fh.read()

samples = array.array("h")
samples.frombytes(data[: min(len(data), 44100 * 2 * 2 * 3)])
if not samples:
    print("monitor 未捕获到数据。")
    raise SystemExit(0)

peak = max(abs(v) for v in samples)
rms = math.sqrt(sum(v * v for v in samples) / len(samples))
print(f"bytes={len(data)} peak={peak} rms={rms:.2f}")
if peak > 1000 and rms > 100.0:
    print("判定: 音频已经送达 ES8388 的 Pulse sink。")
else:
    print("判定: sink monitor 音量很低，软件播放链路可能仍有问题。")
PY
  echo "如果这里显示“音频已经送达 ES8388 的 Pulse sink”但你仍然听不到声音，问题大概率在板级外放链路、功放或喇叭连接。"
fi

echo "测试命令已执行。"
