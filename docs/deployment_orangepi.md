# OrangePi / RK3588 端部署与运行说明

## 1. 文档范围

本文档仅描述 `Software_RK3588/` 目录的部署、配置、启动和板端联调方法，不涉及 STM32 烧录流程。

文档对应 v5.1 的五个主要运行入口：

- `configs/runtime_tracking.yaml` —— 纯视觉闭环
- `configs/runtime_voice.yaml` —— 本地规则稳定语音控制 + Qwen2 语义验证配置
- `configs/runtime_voice_qwen15.yaml` —— 同一稳定控制链 + Qwen1.5 回滚验证配置
- `configs/runtime_voice_dialog.yaml` —— Qwen2 对话实验路径
- `configs/runtime_voice_dialog_qwen15.yaml` —— Qwen1.5 对话实验路径

---

## 2. 目录与关键入口

`Software_RK3588/` 目录下最常用的文件如下：

| 文件 | 说明 |
|-----|------|
| `main.py` | RK3588 主程序入口 |
| `configs/runtime_tracking.yaml` | 纯视觉闭环配置 |
| `configs/runtime_voice.yaml` | 本地规则稳定语音控制 + Qwen2 语义验证配置 |
| `configs/runtime_voice_qwen15.yaml` | 同一稳定控制链 + Qwen1.5 回滚验证配置 |
| `configs/runtime_voice_dialog.yaml` | Qwen2 对话实验配置 |
| `configs/runtime_voice_dialog_qwen15.yaml` | Qwen1.5 对话实验配置 |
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

如果使用 `gimbal` Conda 环境，请通过 `scripts/run_voice.sh`、`scripts/run_headless.sh` 或 `scripts/run_and_profile.sh` 启动。这些入口会自动处理 RKLLM Runtime 1.0.1 与 Conda C++ 运行库的兼容问题；不建议直接执行 `python main.py`。

### 3.2 系统依赖

首先安装必要的系统软件包：

```bash
sudo apt-get update
sudo apt-get install -y alsa-utils espeak-ng libsndfile1 pulseaudio-utils
```

然后安装 Python 依赖：

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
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
Software_RK3588/models/rkllm/Qwen2-0.5B-Instruct-w8a8-rk3588-v1.0.1.rkllm
```

**运行时库**：

```
/usr/lib/librkllmrt.so
```

Qwen1.5 保留为稳定兼容/回滚模型，当前默认配置使用 Qwen2。两者必须使用匹配的 Prompt profile，不能只替换 `model_path`：

| 模型 | `prompt_profile` | 语音配置 | 对话配置 |
|---|---|---|---|
| Qwen1.5-0.5B | `qwen15_plain` | `runtime_voice_qwen15.yaml` | `runtime_voice_dialog_qwen15.yaml` |
| Qwen2-0.5B-Instruct | `qwen2_chatml` | `runtime_voice.yaml` | `runtime_voice_dialog.yaml` |

`prompt_profile: auto` 可根据标准模型文件名自动识别；正式部署仍建议显式配置。检测到文件名和显式 profile 明显不匹配时，程序会拒绝初始化，避免把错误 Prompt 静默送入模型。Qwen2 当前使用 RKLLM Runtime 1.0.1，并已在 RKNPU 驱动 0.9.6 上完成兼容验证；自行转换时应使用与板端 Runtime 对应的 RKLLM Toolkit 版本。

模型上游来源、固定 revision、转换命令和已验证产物 SHA-256 见 [`model_assets.md`](model_assets.md)。模型文件不随 Git 仓库分发，部署前必须自行准备并完成摘要校验。

### 4.4 中文语音合成（TTS）

对话实验路径默认使用 Piper 中文 TTS，建议准备：

```
Software_RK3588/models/tts/piper/zh_CN-huayan-medium.onnx
```

如仅使用 `runtime_voice.yaml`，TTS 默认关闭，无需准备此模型。

`espeak_ng` 后端作为轻量备选方案，直接使用系统安装的 `espeak-ng`，仓库不分发其二进制或语音数据。

---

## 5. 设备发现与配置

### 5.1 自动发现设备

建议首先执行设备发现脚本：

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
bash scripts/find_devices.sh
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
- 离线 ASR + 本地受控规则的低延迟控制
- 基于本地运行时快照的状态问答
- Qwen2 RKLLM 独立语义验证配置（不位于实时控制快路径）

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

### 6.4 Qwen1.5 兼容配置

`runtime_voice_qwen15.yaml` 与 `runtime_voice_dialog_qwen15.yaml` 分别继承对应的 Qwen2 主配置，只覆盖语义/对话 RKLLM 的模型路径和 Prompt profile。公共控制链、严格解析、安全路由和外设配置保持一致，因此切换模型不需要修改 Python 代码。

---

## 7. 启动方式

### 7.1 纯视觉闭环

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
python main.py --gui --config configs/runtime_tracking.yaml
```

### 7.2 稳定语音路径（推荐）

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
bash scripts/run_voice.sh
```

### 7.3 对话实验路径

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
RUN_CONFIG=configs/runtime_voice_dialog.yaml bash scripts/run_voice.sh
```

### 7.4 切换到 Qwen1.5

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588

# 稳定语音控制
RUN_CONFIG=configs/runtime_voice_qwen15.yaml bash scripts/run_voice.sh

# 对话兼容路径
RUN_CONFIG=configs/runtime_voice_dialog_qwen15.yaml bash scripts/run_voice.sh
```

### 7.5 无界面模式

**方式一**：使用 headless 脚本

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
bash scripts/run_headless.sh

# 指定无界面运行配置
RUN_CONFIG=configs/runtime_voice.yaml bash scripts/run_headless.sh
```

**方式二**：语音模式 + 无界面

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
bash scripts/run_voice.sh --headless
```

---

## 8. 独立验证入口

### 8.1 RetinaFace 视觉检测

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
python scripts/test_retinaface_rknn.py
```

### 8.2 语音识别（ASR / VAD）

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
python tools/voice_realtime_test.py --debug
```

### 8.3 语义控制

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
python tools/semantic_command_test.py
```

### 8.4 RKLLM 运行时

```bash
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
conda activate gimbal
RKLLM_PYTHON="$CONDA_PREFIX/bin/python"
source scripts/rkllm_runtime_env.sh
gimbal_prepare_rkllm_env "$RKLLM_PYTHON"
"$RKLLM_PYTHON" tools/rkllm_runtime_probe.py \
  --runtime-path /usr/lib/librkllmrt.so \
  --model-path models/rkllm/Qwen2-0.5B-Instruct-w8a8-rk3588-v1.0.1.rkllm \
  --prompt-profile qwen2_chatml \
  --max-context-len 1024 --max-new-tokens 48 --num-npu-core 1 \
  --allow-status-query "跟着我"
```

Qwen1.5 复测时，将模型路径换为 `models/rkllm/Qwen1.5-0.5B-w8a8-rk3588.rkllm`，并同时指定 `--prompt-profile qwen15_plain`。

### 8.5 ES8388 扬声器

```bash
cd /path/to/Gimbal-AI-Assistant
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
cd /path/to/Gimbal-AI-Assistant/Software_RK3588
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

- 模板通过 `scripts/run_headless.sh` 启动，`RUN_CONFIG` 默认是 `configs/default.yaml`
- 服务通过 `scripts/run_headless.sh` 启动，并继承安装时选定的 Python，因此同样应用 RKLLM/Conda 兼容设置
- `run_headless.sh` 支持 `RUN_CONFIG` 和显式 `--config`；显式命令行参数优先
- 如需开机自动运行稳定语音路径，可使用 systemd drop-in 覆盖 `RUN_CONFIG`：

```bash
sudo systemctl edit gimbal-ai.service
```

在编辑器中写入：

```ini
[Service]
Environment=RUN_CONFIG=configs/runtime_voice.yaml
```

保存后重新加载并重启：

```bash
sudo systemctl daemon-reload
sudo systemctl restart gimbal-ai.service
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

- 硬件清单与接线：[hardware_setup.md](hardware_setup.md)
- 系统整体架构：[system_architecture.md](system_architecture.md)
- 串口通信协议：[communication_protocol.md](communication_protocol.md)
- 模型资源与校验：[model_assets.md](model_assets.md)
- 测试与诊断：[testing.md](testing.md)
- 常见问题：[troubleshooting.md](troubleshooting.md)
