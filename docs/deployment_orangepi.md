# OrangePi / RK3588 端部署与运行说明

## 1. 文档范围

本文档仅描述 `Software_RK3588/` 目录的部署、配置、启动和板端联调方法，不涉及 STM32 烧录流程。

文档对应 v5.0 的三个运行入口：

- `configs/runtime_tracking.yaml` —— 纯视觉闭环
- `configs/runtime_voice.yaml` —— 稳定语音控制
- `configs/runtime_voice_dialog.yaml` —— 对话实验路径

---

## 2. 目录与关键入口

`Software_RK3588/` 目录下最常用的文件如下：

| 文件 | 说明 |
|-----|------|
| `main.py` | RK3588 主程序入口 |
| `configs/runtime_tracking.yaml` | 纯视觉闭环配置 |
| `configs/runtime_voice.yaml` | 稳定语音控制配置 |
| `configs/runtime_voice_dialog.yaml` | 对话实验配置 |
| `scripts/run_headless.sh` | 无界面模式启动脚本 |
| `scripts/run_voice.sh` | 语音/对话模式启动脚本 |
| `scripts/find_devices.sh` | 摄像头、串口、音频设备自动发现 |
| `scripts/test_tts_es8388.sh` | ES8388 扬声器自测 |
| `tools/semantic_command_test.py` | 语义控制独立测试 |
| `tools/rkllm_runtime_probe.py` | RKLLM 运行时探测 |
| `tools/voice_realtime_test.py` | ASR/VAD 独立测试 |

---

## 3. 环境准备

### 3.1 Python 环境

建议使用独立环境运行本项目，可选方案：

- 创建 conda 环境（如名为 `gimbal`）
- 使用项目本地 `.venv` 虚拟环境

### 3.2 系统依赖

首先安装必要的系统软件包：

```bash
sudo apt-get update
sudo apt-get install -y alsa-utils libsndfile1 pulseaudio-utils
```

然后安装 Python 依赖：

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
python3 -m pip install -r requirements.txt
```

### 3.3 硬件要求

至少需要准备以下设备：

- 可正常工作的 USB 摄像头
- 可被 `arecord` 命令识别的 USB 麦克风
- 与 STM32 相连的串口设备
- ES8388 音频输出链路（用于 TTS 播报）

---

## 4. 模型与运行时资源

### 4.1 视觉模型

**RetinaFace**：

```
Software_RK3588/models/retinaface/RetinaFace_mobile320.rknn
```

如未准备 `.rknn` 模型，可先使用 `haar_face` 作为兼容方案。

### 4.2 语音识别（ASR / VAD）

**SenseVoice**：

```
Software_RK3588/models/asr/sherpa/...
```

**Silero VAD**：

```
Software_RK3588/models/asr/sherpa/silero_vad.onnx
```

### 4.3 大语言模型（RKLLM）

**模型文件**：

```
Software_RK3588/models/rkllm/Qwen1.5-0.5B-w8a8-rk3588.rkllm
```

**运行时库**：

```
/usr/lib/librkllmrt.so
```

### 4.4 中文语音合成（TTS）

对话实验路径默认使用 Piper 中文 TTS，建议准备：

```
Software_RK3588/models/tts/piper/zh_CN-huayan-medium.onnx
```

如仅使用 `runtime_voice.yaml`，TTS 默认关闭，无需准备此模型。

---

## 5. 设备发现与配置

### 5.1 自动发现设备

建议首先执行设备发现脚本：

```bash
bash /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588/scripts/find_devices.sh
```

### 5.2 检查语音设备

```bash
arecord -l
```

### 5.3 配置建议

- `camera.index`：使用数值索引（如 `0`、`1`）
- `serial.port`：优先使用 `/dev/serial/by-id/*` 路径，避免设备名变动
- `voice.device_keyword`：默认可保留 `USB PnP Sound Device`

---

## 6. 配置文件说明

### 6.1 `runtime_tracking.yaml`

**用途**：纯视觉闭环验证

**包含功能**：

- 摄像头采集与实时显示
- 协议保活（heartbeat）
- 目标丢失处理（no-target）
- 四种模式：track、hold、scan、return_home
- Y 轴防卡滞补偿

### 6.2 `runtime_voice.yaml`

**用途**：视觉闭环 + 稳定语音控制（推荐日常使用）

**包含功能**：

- 视觉闭环全部功能
- 语义理解与回退（`semantic_fallback`）
- RKLLM 语义解析
- 受控状态问答

**关键参数**：

- `activation.enabled=false` —— 关闭唤醒词
- `tts.enabled=false` —— 关闭语音合成
- `npu_scheduler.enabled=true` —— 启用 NPU 调度

### 6.3 `runtime_voice_dialog.yaml`

**用途**：唤醒词 + 自由对话实验

**包含功能**：

- 唤醒词"小派"
- 自由对话实验
- Piper 中文 TTS
- ES8388 扬声器输出

**关键参数**：

| 参数 | 值 | 说明 |
|-----|---|------|
| `voice.activation.enabled` | `true` | 启用唤醒词 |
| `voice.activation.keyword` | `小派` | 唤醒词内容 |
| `voice.activation.active_window_sec` | `24.0` | 唤醒后有效时间（秒） |
| `voice.tts.backend` | `piper` | TTS 引擎 |
| `voice.tts.alsa_device` | `plughw:CARD=rockchipes8388,DEV=0` | 音频输出设备 |
| `voice.chat.backend` | `rkllm` | 对话后端 |
| `voice.chat.max_history_turns` | `2` | 最大历史对话轮数 |
| `voice.chat.include_runtime_snapshot` | `true` | 包含运行时状态快照 |

---

## 7. 启动方式

### 7.1 纯视觉闭环

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
python main.py --gui --config configs/runtime_tracking.yaml
```

### 7.2 稳定语音路径（推荐）

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
python main.py --gui --config configs/runtime_voice.yaml
```

### 7.3 对话实验路径

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
RUN_CONFIG=configs/runtime_voice_dialog.yaml bash scripts/run_voice.sh
```

### 7.4 无界面模式

**方式一**：使用 headless 脚本

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
bash scripts/run_headless.sh
```

**方式二**：语音模式 + 无界面

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
bash scripts/run_voice.sh --headless
```

---

## 8. 独立验证入口

### 8.1 RetinaFace 视觉检测

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
python scripts/test_retinaface_rknn.py
```

### 8.2 语音识别（ASR / VAD）

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
python tools/voice_realtime_test.py --debug
```

### 8.3 语义控制

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
python tools/semantic_command_test.py
```

### 8.4 RKLLM 运行时

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
python tools/rkllm_runtime_probe.py
```

### 8.5 ES8388 扬声器

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private
bash Software_RK3588/scripts/test_tts_es8388.sh
```

---

## 9. 日志与故障排查

### 9.1 日志位置

默认日志文件：

```
Software_RK3588/logs/rk3588_tracker.log
```

### 9.2 实时查看日志

```bash
cd /home/orangepi/Project/Gimbal-AI-Assistant-private/Software_RK3588
tail -f logs/rk3588_tracker.log
```

### 9.3 对话联调关键日志

重点关注以下日志信息：

| 日志内容 | 含义 |
|---------|------|
| `RKLLM Runtime 初始化成功` | 大语言模型加载完成 |
| `RKLLM Runtime 推理成功` | 模型推理正常 |
| `语音结果: ... ROUTE=...` | 语音识别结果及路由决策 |
| `TTS 播报开始 / 完成` | 语音合成状态 |
| `语音期间暂停下发视觉坐标` | 视觉冻结机制触发 |

---

## 10. systemd 服务配置

系统服务模板位于：

```
Software_RK3588/services/gimbal-ai.service
```

**注意事项**：

- 模板默认 `ExecStart` 指向 `configs/default.yaml`
- 如需开机自动运行 v5.0 稳定路径或对话路径，请修改服务文件中的配置路径
- 修改后需重新加载 systemd 配置：

```bash
sudo systemctl daemon-reload
sudo systemctl enable gimbal-ai.service
```

---

## 11. 已知限制

### 性能限制

- `runtime_voice_dialog.yaml` 的自由对话响应速度仍明显慢于稳定控制链路
- `retinaface` 与 `rkllm` 共用 NPU，对话时视觉性能会短时下降

### 适用场景

- 本系统更适合板端联调和功能演示
- 尚未达到低延迟量产产品的性能标准

---

## 参考文档

- 系统整体架构：[system_architecture.md](system_architecture.md)
- 串口通信协议：[communication_protocol.md](communication_protocol.md)
