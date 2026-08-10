# 常见问题与故障排查

## 快速采集信息

从仓库根目录执行：

```bash
bash Software_RK3588/scripts/find_devices.sh
arecord -l
aplay -l
tail -n 200 Software_RK3588/logs/rk3588_tracker.log
```

如果使用 systemd：

```bash
systemctl status gimbal-ai --no-pager
journalctl -u gimbal-ai -n 200 --no-pager
```

## 摄像头无法打开

1. 确认设备存在：`ls /dev/video*`。
2. 运行 `bash scripts/find_devices.sh`，确认实际摄像头索引。
3. 检查当前用户是否属于 `video` 组。
4. 修改配置中的 `camera.index`。
5. 确认没有其他进程独占摄像头。

设备编号可能随插拔顺序改变，不要默认每台机器都使用 `/dev/video0`。

## 串口连接失败

1. 检查 `/dev/ttyUSB*`、`/dev/ttyACM*` 和 `/dev/serial/by-id/*`。
2. 确认当前用户属于 `dialout` 组。
3. 优先在配置中使用 `/dev/serial/by-id/...` 稳定路径。
4. 确认 STM32 固件已烧录，通信波特率为 115200。
5. 检查 USB 数据线是否支持数据传输，而非仅供电。

## ASR 没有结果或识别不准

1. 运行 `arecord -l` 确认录音设备。
2. 使用 `python tools/voice_realtime_test.py --debug` 查看 RMS、VAD 和分段日志。
3. 核对 `vad_threshold`、`input_gain` 和配置中的设备选择。
4. 避免扬声器输出直接回灌麦克风。
5. 在噪声环境中优先使用独立 USB 麦克风并调整位置。

先确认音频确实被采集，再调识别参数；只降低 VAD 阈值可能同时引入更多噪声片段。

## 控制命令没有动作

依次确认：

1. ASR 输出是否为预期文本；
2. 日志中的 `InteractionResolver` 是否路由为 `CONTROL`；
3. `VoiceCommand` 是否进入主线程队列；
4. 串口是否在线；
5. STM32 当前模式和安全状态是否允许运动。

常用控制走本地规则，不需要等待 RKLLM。自由对话成功并不代表串口控制链已经连通。

## RKLLM 初始化失败或挂起

1. 确认 `/usr/lib/librkllmrt.so` 存在且版本与模型兼容。
2. 核对模型路径和 `SHA256SUMS`。
3. Qwen2 使用 `qwen2_chatml`，Qwen1.5 使用 `qwen15_plain`。
4. 在 Conda 环境中通过 `scripts/run_voice.sh` 或 `scripts/rkllm_runtime_env.sh` 启动，避免 C++ 运行库冲突。
5. 使用 `tools/rkllm_runtime_probe.py` 隔离验证 Runtime，而不是直接启动完整系统。

详细命令见[测试与诊断](testing.md#rkllm)。

## TTS 无声音

1. 运行 `aplay -l` 和 `pactl list short sinks` 检查输出设备。
2. 确认配置中的 `alsa_device` 或 PulseAudio sink。
3. 先运行 `speaker-test -t sine -f 1000` 验证基础音频输出。
4. 再运行 `bash scripts/test_tts_es8388.sh` 验证 TTS 完整链路。
5. 检查 Piper 模型和 `.onnx.json` 配置是否存在。

## 视觉与对话同时运行卡顿

RetinaFace 和 RKLLM 共享 NPU，实验性对话期间视觉推理会被调度器暂时让出。

优先尝试：

- 日常控制使用 `runtime_voice.yaml`；
- 不需要显示时启用 `--headless`；
- 使用性能工具确认瓶颈来自 CPU、内存还是 NPU；
- 不把 v5.0/Qwen1.5 对话数据直接当作 v5.1/Qwen2 基准。

## systemd 使用了错误配置

安装后的服务通过 `RUN_CONFIG` 选择配置。使用 drop-in 覆盖：

```ini
[Service]
Environment=RUN_CONFIG=configs/runtime_voice.yaml
```

然后执行：

```bash
sudo systemctl daemon-reload
sudo systemctl restart gimbal-ai
systemctl status gimbal-ai --no-pager
```

显式传给 `run_headless.sh` 的 `--config` 优先于 `RUN_CONFIG`。

## 日志位置

- 主程序日志：`Software_RK3588/logs/rk3588_tracker.log`。
- 性能记录：`Software_RK3588/logs/profiles/`。
- systemd：`journalctl -u gimbal-ai`。

仍无法定位时，请同时保留运行配置、完整启动命令、设备发现结果、Runtime/驱动版本和相关日志片段。
