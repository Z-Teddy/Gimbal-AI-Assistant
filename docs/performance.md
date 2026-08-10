# 性能指标与测量说明

## 文档范围

本文档集中记录控制周期、状态机参数、AI 推理数据、系统资源和测量工具。除特别说明外，整机实测数据来自 v5.0/Qwen1.5 基线；v5.1 保持离线控制快路径不变，但 Qwen2 对话数据需要单独重新 benchmark。

## 控制实时性

| 指标 | 设计值 | 说明 |
|---|---|---|
| 控制频率 | 25 Hz | STM32 FreeRTOS 任务，40 ms 周期 |
| PWM 更新周期 | 40 ms | 与串口发送间隔同步 |
| 舵机角度范围 | 0°–180° | 受机械限位和 PWM 配置约束 |
| 坐标映射比例 | 2:1 | 640×480 图像映射至 STM32 坐标系 |
| OLED 刷新率 | 5 Hz | 200 ms 周期 |
| 串口波特率 | 115200 bps | RK3588 ↔ STM32 |

## 状态机响应

| 指标 | 设计值 | 说明 |
|---|---|---|
| 目标丢失确认 | 3 帧 | 连续未检测到后确认丢失 |
| 目标重捕获确认 | 3 帧 | 连续检测到后确认重捕获 |
| 目标丢失超时 | 0.5 s | 超时后触发保护 |
| 跟踪宽限期 | 0.6 s | 重新进入 `track` 的保护时间 |
| 扫描等待时间 | 1.2 s | `hold` 后进入扫描的延迟 |
| 扫描周期 | 3.0 s | 左右扫描一次 |
| 扫描超时 | 6.0 s | 超时后返回中心位置 |

## AI 推理性能

| 模块 | 指标 | 实测值 | 说明 |
|---|---|---|---|
| 视觉检测 | 检测帧率 | 29.4 FPS | RetinaFace 平均 20.34 ms，P95 28.49 ms |
| 视觉检测 | NPU 占用率 | 100%@1000MHz | GUI 混合测试中的 NPU 读数 |
| 语音识别 | ASR 延迟 | 182 ms（语音）/ 141 ms（对话） | P95 分别为 269 ms / 165 ms |
| 语义解析 | 解析延迟 | 0.6 ms（本地规则）/ 3.41 s（RKLLM） | 对话 RKLLM P95 4.89 s |
| 端到端 | 控制/对话 | 208 ms / 1.07 s | P95 分别为 346 ms / 4.00 s |
| 大模型 | 主进程 RSS 峰值 | 约 2.40 GB | 含 RKLLM 加载 |

README 和发布说明中的 **100–500 ms 控制延迟**特指：

```text
离线 ASR → 本地受控规则 → 动作入队
```

它不包含 RKLLM 自由对话生成时间。Qwen2 对话属于实验路径，不使用这个延迟指标。

## 语音处理参数

| 参数 | 设计值 |
|---|---|
| VAD 阈值 | 0.16 |
| 最小语音段 | 0.16 s |
| 静音判定 | 0.20 s |
| 最大语音段 | 4.0 s |
| 音频采集块 | 512 samples，约 32 ms@16 kHz |
| 语音冷却时间 | 1.5 s |
| 自动增益目标 | 0.08 RMS |

## 通信与恢复参数

| 指标 | 设计值 |
|---|---|
| 心跳间隔 | 1.0 s |
| 模式命令间隔 | 0.5 s |
| 无目标通知间隔 | 0.2 s |
| 串口重连间隔 | 2.0 s |
| 摄像头重连阈值 | 5 次读取失败 |

## 系统资源基线

| 指标 | 实测值 | 说明 |
|---|---|---|
| CPU 占用率 | 38.4%（语音）/ 42.7%（对话） | GUI 模式系统平均值 |
| 内存占用 | 3.27 GB（语音）/ 4.96 GB（对话） | 系统总内存平均值 |
| NPU 温度 | 56.0°C（语音）/ 62.0°C（对话） | 对话峰值 67.5°C |

## 基线测试口径

- 测试日期：2026-04-21。
- 平台：Orange Pi 5 Plus（RK3588）+ STM32F103VET6，GUI 模式。
- 视觉样本：`logs/profiles/retinaface_benchmark.csv`，612 帧 / 20.83 s。
- 语音控制样本：`logs/profiles/voice_gui_round1_20260421_164901_*`。
- 自由对话样本：`logs/profiles/dialog_gui_round1_20260421_165432_*`。
- 表中通常取平均值，延迟补充 P95，资源补充峰值。
- 整机数据是 v5.0/Qwen1.5 基线；v5.1 仅可直接沿用未改变的本地控制链数据。

## 设计说明

- STM32 控制任务以 25 Hz 独立运行，不依赖 RK3588 AI 推理完成实时闭环。
- 串口发送间隔限制为 40 ms，减少拥塞。
- 目标状态使用连续帧确认，避免瞬时检测抖动。
- RetinaFace 与 RKLLM 共享 NPU，通过调度器错开视觉和 LLM 推理。
- 语音采集期间冻结视觉推理窗口，TTS 播放期间暂停录音，避免资源冲突和自我回听。

## 采集性能数据

实时监控现有主程序：

```bash
cd Software_RK3588
python tools/system_perf_monitor.py --pid-pattern "main.py"
```

由监控工具启动被测程序并保存 CSV：

```bash
python tools/system_perf_monitor.py \
  --interval 1 \
  --output logs/runtime_voice_perf.csv \
  --pid-pattern "main.py" \
  -- bash scripts/run_voice.sh --headless
```

汇总 CSV 和运行日志：

```bash
python tools/perf_summary.py --csv logs/runtime_voice_perf.csv
python tools/perf_summary.py --log logs/rk3588_tracker.log
python tools/perf_summary.py \
  --csv logs/runtime_voice_perf.csv \
  --log logs/rk3588_tracker.log \
  --tail 500
```

一键运行、采样并生成汇总：

```bash
bash scripts/run_and_profile.sh
bash scripts/run_and_profile.sh --headless
bash scripts/run_and_profile.sh --config configs/runtime_voice_dialog.yaml
bash scripts/run_and_profile.sh --interval 0.5 --label voice_dialog --headless
```

输出位于 `Software_RK3588/logs/profiles/`。
