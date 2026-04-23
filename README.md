# Gimbal-AI-Assistant

[![Platform](https://img.shields.io/badge/Platform-RK3588%20%7C%20STM32-blue)](https://www.rock-chips.com/)
[![Language](https://img.shields.io/badge/Language-Python%20%7C%20C-green)]()
[![License](https://img.shields.io/badge/License-MIT-orange)](LICENSE)

**基于 RK3588 + STM32 异构架构的桌面级嵌入式智能体**

一个能听懂人话、会看人脸的智能云台系统 —— 纯本地运行，无需联网。

---

## 📋 目录

- [项目简介](#项目简介)
- [功能特性](#功能特性)
- [运行模式对比](#运行模式对比)
- [系统架构](#系统架构)
- [硬件清单](#硬件清单)
- [快速开始](#快速开始)
- [仓库结构](#仓库结构)
- [独立验证工具](#独立验证工具)
- [常见问题](#常见问题)
- [文档导航](#文档导航)
- [未来规划](#未来规划)
- [许可证](#许可证)

---

## 项目简介

**当前版本：v5.0**

本项目是一个异构嵌入式智能体系统，以二自由度视觉云台为物理底座，实现视觉感知、语音交互、状态管理与本地语义理解的完整闭环。

### 核心能力

- 🎯 **视觉跟踪**：基于 RK3588 NPU 的人脸检测与实时跟踪
- 🎙️ **语音控制**：自然语言命令识别与执行
- 🧠 **本地语义**：RKLLM 大模型本地推理，无需联网
- 💬 **自由对话**：支持唤醒词触发的多轮对话
- 🔧 **异构协作**：RK3588 负责感知与决策，STM32 负责实时控制

### 硬件分工

| 模块 | 平台 | 核心职责 |
|-----|------|---------|
| **上位机** | RK3588 / OrangePi 5 Plus | 摄像头采集、目标检测、语音识别、语义解析、大模型推理、TTS 语音合成、GUI 显示、系统调度 |
| **下位机** | STM32F103VET6 | 协议解析、PID 控制、PWM 驱动、舵机执行、OLED 状态显示 |

---

## 功能特性

### 🎯 视觉跟踪

- **双检测器**：支持 `haar_face`（传统算法）和 `retinaface`（NPU 加速）
- **实时性能**：RetinaFace 基于 RK3588 NPU / RKNNLite，输入尺寸 320×320
- **跟踪模式**：
  - `track`：实时跟踪检测到的目标
  - `hold`：保持当前姿态
  - `scan`：左右扫描寻找目标
  - `return_home`：返回中心位置

### 🎙️ 语音交互

- **语音识别**：SenseVoice 离线识别 + Silero VAD 语音活动检测
- **语义理解**：RKLLM 本地大模型（Qwen1.5-0.5B-w8a8-rk3588.rkllm）
- **TTS 合成**：支持 Piper 中文语音合成
- **唤醒词**：可配置唤醒词（默认"小派"）

### 🔧 工程特性

- **NPU 调度器**：协调视觉检测与 LLM 推理的资源分配，避免 NPU 冲突
- **TTS 隔离**：播报期间暂停录音，避免"自我回听"
- **视觉冻结**：语音对话期间暂停视觉坐标下发，防止对话时云台被旧目标拖动
- **Y 轴防卡滞补偿**：自动检测并补偿俯仰舵机静摩擦带来的跟踪卡顿
- **异常恢复**：摄像头自动恢复、串口自动重连

### 🛡️ 安全设计

- **分层控制**：所有硬件动作必须经过 `SkillRouter → VoiceCommand → 主线程 → Serial → STM32`
- **LLM 限制**：大语言模型不允许直接控制底层舵机、PWM、PID 或串口参数
- **状态真实**：设备状态问答基于本地运行时快照，不允许模型虚构状态
- **超时保护**：
  - `FACE_TIMEOUT_MS=300`：目标丢失超时保护
  - `LINK_TIMEOUT_MS=1500`：通信链路超时保护
  - 异常时自动进入 `safe hold` 安全保持状态

---

## 性能指标

### 控制实时性

| 指标 | 设计值 | 说明 |
|-----|-------|------|
| **控制频率** | **25 Hz** | 40ms 周期，FreeRTOS 硬实时任务 |
| **PWM 更新周期** | **40 ms** | 与串口发送间隔同步（`send_interval=0.04s`） |
| **舵机角度范围** | **0° ~ 180°** | SG90 机械限位，PWM 500-2500μs |
| **坐标映射比例** | **2:1** | 640×480 摄像头 → 319×239 STM32 坐标系 |
| **GUI 刷新率** | **5 Hz** | OLED 状态显示任务（200ms 周期） |
| **串口波特率** | **115200 bps** | 与 STM32 USART1 通信 |

### 状态机响应

| 指标 | 设计值 | 说明 |
|-----|-------|------|
| **目标丢失确认** | **3 帧** | 连续 3 帧未检测到确认丢失 |
| **目标重捕获确认** | **3 帧** | 连续 3 帧检测到确认重捕获 |
| **目标丢失超时** | **0.5 s** | 超过 0.5s 未检测到目标触发保护 |
| **跟踪宽限期** | **0.6 s** | 重新进入 track 模式的保护时间 |
| **扫描等待时间** | **1.2 s** | hold 后进入 scan 的延迟 |
| **扫描周期** | **3.0 s** | 左右扫描一次的时间 |
| **扫描超时** | **6.0 s** | 扫描多久后返回 home 位置 |

### AI 推理性能

| 模块 | 指标 | 实测值 | 说明 |
|-----|------|--------|------|
| **视觉检测** | 检测帧率 | **29.4 FPS** | RetinaFace 实时 benchmark：平均单帧延迟 **20.34 ms**，P95 **28.49 ms** |
| **视觉检测** | NPU 占用率 | **100%@1000MHz** | GUI 混合测试中 `/sys/class/devfreq/fdab0000.npu/load` 读数持续满载 |
| **语音识别** | ASR 延迟 | **182 ms（语音） / 141 ms（对话）** | 平均值；P95 分别为 **269 ms / 165 ms** |
| **语义解析** | 解析延迟 | **0.6 ms（语音规则） / 3.41 s（对话 RKLLM）** | 语音控制以固定控制句直达为主；对话模式 RKLLM P95 为 **4.89 s** |
| **语义解析** | 端到端延迟 | **208 ms（控制） / 1.07 s（对话响应）** | 控制链路取 `end_to_apply`；对话链路取 `runtime_pipeline`，P95 为 **346 ms / 4.00 s** |
| **大模型** | 推理显存 | **≈2.40 GB** | 自由对话 GUI 实测主进程 RSS 峰值（含 RKLLM 加载） |

### 语音处理参数

| 参数 | 设计值 | 说明 |
|-----|-------|------|
| **VAD 阈值** | **0.16** | 语音活动检测灵敏度 |
| **最小语音段** | **0.16 s** | 低于此时长视为噪声 |
| **静音判定** | **0.20 s** | 超过此时长判定语音结束 |
| **最大语音段** | **4.0 s** | 单段语音最大时长 |
| **音频采集块** | **512 samples** | 约 32ms @ 16kHz |
| **语音冷却时间** | **1.5 s** | 防止命令重复触发 |
| **自动增益目标** | **0.08 RMS** | 输入增益目标值 |

### 通信协议

| 指标 | 设计值 | 说明 |
|-----|-------|------|
| **心跳间隔** | **1.0 s** | 链路保活心跳包发送间隔 |
| **模式命令间隔** | **0.5 s** | 模式切换命令重发间隔 |
| **无目标通知间隔** | **0.2 s** | 目标丢失状态通知间隔 |
| **串口重连间隔** | **2.0 s** | 连接断开后的重连尝试间隔 |
| **摄像头重连阈值** | **5 次** | 读取失败多少次后触发重连 |

### 系统资源

| 指标 | 实测值 | 说明 |
|-----|--------|------|
| **CPU 占用率** | **38.4%（语音） / 42.7%（对话）** | GUI 模式系统平均 CPU 占用 |
| **内存占用** | **3.27 GB（语音） / 4.96 GB（对话）** | 系统总内存平均占用，含模型加载 |
| **NPU 温度** | **56.0°C（语音） / 62.0°C（对话）** | 对话模式峰值达到 **67.5°C** |

### 本轮测试说明

- **测试日期**：2026-04-21
- **测试平台**：Orange Pi 5 Plus（RK3588）+ STM32F103VET6，GUI 模式
- **视觉 benchmark 样本**：`scripts/benchmark_retinaface_fps.py`，对应 `logs/profiles/retinaface_benchmark.csv`（612 帧 / 20.83 s）
- **语音控制样本**：`configs/runtime_voice.yaml`，对应 `logs/profiles/voice_gui_round1_20260421_164901_*`
- **自由对话样本**：`configs/runtime_voice_dialog.yaml`，对应 `logs/profiles/dialog_gui_round1_20260421_165432_*`
- **统计口径**：除特别说明外，表中实测值取该轮测试的平均值；延迟项补充 P95，资源项补充峰值

### 性能设计说明

**实时性保障**：
- 控制任务在 STM32 上以 25Hz 硬实时运行，不受 RK3588 AI 推理影响
- 串口通信严格限制发送频率（0.04s 间隔），避免数据拥塞
- 状态机去抖设计：连续 3 帧确认才切换状态，避免瞬时抖动

**NPU 资源调度**：
- 单核 NPU 被视觉检测和 LLM 推理共享
- 语音采集期间冻结视觉推理 0.45s，优先保证语音识别
- LLM 推理时跳过视觉帧，避免 NPU 冲突崩溃

**延迟权衡**：
- 纯视觉模式：**~40ms** 延迟（理想情况下）
- 语音控制模式：**~100-500ms** 延迟（含 ASR + 语义解析）
- 自由对话模式：**~1-3s** 延迟（含 LLM 推理 + TTS）

---

## 运行模式对比

项目提供三种运行配置，适用于不同场景：

| 配置 | 能力 | 延迟 | TTS | 适用场景 |
|-----|------|------|-----|---------|
| **`runtime_tracking`** | 纯视觉跟踪 | 低 | ❌ | 硬件验证、基础功能测试 |
| **`runtime_voice`** | 语音控制 + 状态问答 | 中 | 可选 | **日常使用、稳定演示** |
| **`runtime_voice_dialog`** | 唤醒词 + 自由对话 | 高 | ✅ | 功能演示、对话体验 |
| **`runtime_voice_rkllm_dev`** | RKLLM 开发调试 | 高 | ✅ | LLM 开发与测试 |

### 推荐语句示例

**控制指令**：
- "跟着我" / "不要跟着我了"
- "打开摄像头" / "关闭摄像头"
- "回家" / "回到中间"
- "扫描一下"

**状态查询**：
- "你现在在干嘛？"
- "现在是什么模式？"
- "摄像头开了吗？"

**自由对话**（需唤醒）：
- "你是谁？"
- "你能做什么？"
- "感觉怎么样？"

---

## 系统架构

### 硬件连接

```
┌─────────────────────────────────────────────────────────────────┐
│                      RK3588 (OrangePi 5 Plus)                  │
│                                                                  │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │ USB摄像头 │  │ USB麦克风 │  │Micro USB │  │HDMI显示器│       │
│  │/dev/video0│  │  PnP设备  │  │ttyUSB0  │  │  :0     │       │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘       │
│       │             │             │             │              │
│  ┌────┴─────────────┴─────────────┴─────────────┴─────┐       │
│  │              Python 主程序 (main.py)                │       │
│  │  ┌────────┐ ┌────────┐ ┌────────┐ ┌──────────────┐ │       │
│  │  │ 视觉检测 │ │ 语音识别 │ │ RKLLM  │ │ TTS 语音合成  │ │       │
│  │  └────────┘ └────────┘ └────────┘ └──────────────┘ │       │
│  └────────────────────────┬────────────────────────────┘       │
└───────────────────────────┬────────────────────────────────────┘
                            │ Micro USB 线（内置 CH340）
                            │ 波特率：115200
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│          野火指南者 STM32F103VET6 开发板（内置 CH340）           │
│                                                                  │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │ 串口协议  │  │ PID控制  │  │ PWM驱动  │  │ OLED显示 │       │
│  │USART1    │  │          │  │TIM2      │  │I2C       │       │
│  │PA9/PA10  │  │          │  │PA2/PA3   │  │PB8/PB9   │       │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘       │
│       │             │             │             │              │
│       └─────────────┴─────────────┴─────────────┘              │
│                           │                                     │
│                    SG90 舵机 × 2                               │
└─────────────────────────────────────────────────────────────────┘
```

### 数据流

**视觉链路**：
```
Camera → Detector (Haar/RetinaFace) → Target Center → Main Loop
  → Protocol Pack → Serial → STM32 → PID/PWM → Servo
```

**语音链路**：
```
Mic → VAD + ASR (SenseVoice) → InteractionResolver
  → [CONTROL | STATUS_QA | DIALOGUE | REJECTED]
  → [Main Loop / TTS / Serial]
```

**STM32 固件链路**：
```
USART ISR → Protocol Parser → xCmdQueue → Task_Control (25Hz)
  → PID/PWM → Servo
Task_GUI (5Hz) → OLED Display
```

---

## 硬件连接

### 硬件清单

| 模块 | 硬件型号/规格 | 功能角色 | 备注 |
|-----|--------------|---------|------|
| **上位机** | RK3588（Orange Pi 5 Plus） | 视觉处理、语音交互、系统调度 | 主频 2.4GHz，6 TOPS NPU |
| **下位机** | STM32F103VET6（野火指南者） | 模式执行、底层控制 | ARM Cortex-M3，72MHz |
| **视觉传感器** | USB 摄像头 | 图像采集 | 推荐 640×480@30fps |
| **执行器** | SG90 舵机 × 2 | 二自由度云台 | 水平 + 俯仰 |
| **显示模块** | 0.96 寸 OLED（SSD1306） | 下位机状态显示 | I2C 接口 |
| **通信链路** | UART / USB 转串口 | RK3588 与 STM32 通信 | 波特率 115200 |
| **音频输入** | USB 麦克风 | 语音采集 |  USB PnP Sound Device |
| **音频输出** | ES8388 音频芯片 | TTS 播报 | 外接扬声器 |

### 引脚分配表

#### STM32 引脚分配（野火指南者开发板）

| 功能 | 引脚 | 说明 | 连接对象 |
|-----|------|------|---------|
| **USART1_TX** | PA9 | 串口发送 | 内置 USB 转串口芯片 |
| **USART1_RX** | PA10 | 串口接收 | 内置 USB 转串口芯片 |
| **TIM2_CH3** | PA2 | PWM 输出（X轴/Yaw） | 水平舵机信号线（橙色/黄色） |
| **TIM2_CH4** | PA3 | PWM 输出（Y轴/Pitch） | 俯仰舵机信号线（橙色/黄色） |
| **I2C_SCL** | PB8 | I2C 时钟线 | OLED SCL |
| **I2C_SDA** | PB9 | I2C 数据线 | OLED SDA |
| **GND** | GND | 电源地 | 共地连接 |
| **3.3V** | 3.3V | 电源正 | OLED VCC |
| **5V** | 5V | 舵机电源 | 舵机 VCC（红色） |

#### RK3588 设备连接

| 设备类型 | 接口/设备文件 | 配置参数 | 说明 |
|---------|-------------|---------|------|
| **STM32 通信** | USB 接口 | `/dev/ttyUSB0` | Micro USB 线直连，内置 CH340 |
| **摄像头** | USB 接口 | `/dev/video0` | USB 摄像头，默认 index=0 |
| **麦克风** | USB 接口 | `USB PnP Sound Device` | USB 麦克风，用于语音输入 |
| **音频输出** | ES8388 | `plughw:CARD=rockchipes8388,DEV=0` | 板载音频芯片，用于 TTS 播报 |
| **显示器** | HDMI | `:0` | HDMI 显示输出，GUI 模式使用 |

### 硬件连接图

```
┌─────────────────────────────────────────────────────────────────┐
│                      RK3588 (OrangePi 5 Plus)                  │
│                                                                  │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │ USB摄像头 │  │ USB麦克风 │  │ Micro USB│  │HDMI显示器│       │
│  │/dev/video0│  │  PnP设备  │  │ttyUSB0  │  │  :0     │       │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘       │
│       │             │             │             │              │
│  ┌────┴─────────────┴─────────────┴─────────────┴─────┐       │
│  │                    RK3588 主板                      │       │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐        │       │
│  │  │ 视觉检测  │  │ 语音识别  │  │ RKLLM推理 │        │       │
│  │  │RetinaFace│  │SenseVoice│  │  0.5B    │        │       │
│  │  └──────────┘  └──────────┘  └──────────┘        │       │
│  └───────────────────────────────────────────────────┘       │
└─────────────────────────────┬─────────────────────────────────┘
                              │ Micro USB 数据线
                              │ （供电 + 串口通信）
                              │ 波特率：115200
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              野火指南者 STM32F103VET6 开发板                     │
│  ┌──────────────────────────────────────────────────────┐     │
│  │              内置 CH340 USB 转串口芯片                │     │
│  │         Micro USB 接口（供电 + 通信二合一）           │     │
│  └────────────────────────┬─────────────────────────────┘     │
│                           │                                    │
│  ┌────────────────────────┴─────────────────────────────┐     │
│  │                   STM32F103VET6 主控                  │     │
│  │                                                      │     │
│  │  引脚分配：                                          │     │
│  │  • PA9 (USART1_TX) ────────┐                        │     │
│  │  • PA10 (USART1_RX) ───────┤←── CH340 → USB        │     │
│  │                            │                        │     │
│  │  • PA2 (TIM2_CH3) ─────────┤──► PWM ───► 水平舵机   │     │
│  │  • PA3 (TIM2_CH4) ─────────┤──► PWM ───► 俯仰舵机   │     │
│  │                            │                        │     │
│  │  • PB8 (I2C_SCL) ──────────┤──► I2C ───► OLED SCL  │     │
│  │  • PB9 (I2C_SDA) ──────────┤──► I2C ───► OLED SDA  │     │
│  │                                                      │     │
│  │  板载电源：                                          │     │
│  │  • 5V 引脚 ────────────────┤──► 舵机电源 (4.8-6V)   │     │
│  │  • 3.3V 引脚 ──────────────┤──► OLED 电源 (3.3V)    │     │
│  │  • GND 引脚 ───────────────┤──► 共地               │     │
│  └────────────────────────┬─────────────────────────────┘     │
│                           │                                     │
│       ┌───────────────────┼───────────────────┐                │
│       │                   │                   │                │
│  ┌────┴────┐        ┌────┴────┐       ┌─────┴─────┐          │
│  │ 水平舵机 │        │ 俯仰舵机 │       │OLED显示屏 │          │
│  │ SG90    │        │ SG90    │       │128×64    │          │
│  │(X/Yaw)  │        │(Y/Pitch)│       │SSD1306   │          │
│  ├─────────┤        ├─────────┤       ├───────────┤          │
│  │红线: 5V │        │红线: 5V │       │VCC: 3.3V  │          │
│  │棕线: GND│        │棕线: GND│       │GND: GND   │          │
│  │橙线:PA2 │        │橙线:PA3 │       │SCL: PB8   │          │
│  └─────────┘        └─────────┘       │SDA: PB9   │          │
│                                       └──────────┘          │
└─────────────────────────────────────────────────────────────────┘
```

### 实物接线示意图

```
                    RK3588 (OrangePi 5 Plus)
                    ┌──────────────────────────┐
    USB 摄像头 ─────┤ USB 接口                  │
    USB 麦克风 ─────┤ USB 接口                  │
    HDMI 显示器 ────┤ HDMI 接口                 │
                    │                          │
    Micro USB 线 ───┤ USB 接口（连接 STM32）    │
           │        └──────────────────────────┘
           │
           │        一根线搞定：供电 + 串口通信
           │        设备名：/dev/ttyUSB0
           │        波特率：115200
           ▼

              野火指南者 STM32F103VET6 开发板
                    ┌──────────────────────────┐
                    │  Micro USB 接口（板载）   │
                    │   内置 CH340 转串口芯片   │
                    └───────────┬──────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        │                       │                       │
        ▼                       ▼                       ▼
   ┌─────────┐            ┌─────────┐            ┌──────────┐
   │ 水平舵机 │            │ 俯仰舵机 │            │ OLED屏幕 │
   │ SG90    │            │ SG90    │            │ SSD1306  │
   ├─────────┤            ├─────────┤            ├──────────┤
   │红线→5V  │            │红线→5V  │            │VCC→3.3V  │
   │棕线→GND │            │棕线→GND │            │GND→GND   │
   │橙线→PA2 │            │橙线→PA3 │            │SCL→PB8   │
   └─────────┘            └─────────┘            │SDA→PB9   │
                                                 └──────────┘

舵机接线说明（SG90）：
• 红线：电源正（5V）→ 开发板 5V 引脚
• 棕线/黑线：电源地（GND）→ 开发板 GND 引脚  
• 橙线/黄线：信号线（PWM）→ PA2（水平）/ PA3（俯仰）

OLED 接线说明（SSD1306）：
• VCC：电源正（3.3V）→ 开发板 3.3V 引脚
• GND：电源地（GND）→ 开发板 GND 引脚
• SCL：时钟线 → PB8 引脚
• SDA：数据线 → PB9 引脚
```

### 连接说明

**1. 上下位机通信连接（最简单方式）**

野火指南者开发板内置了 **CH340 USB 转串口芯片**，只需一根 **Micro USB 数据线**：
- 一端连接 STM32 的 Micro USB 接口
- 另一端连接 RK3588 的 USB 接口
- 自动识别为 `/dev/ttyUSB0`
- 波特率：**115200**
- 同时提供电源和串口通信，无需额外接线

**2. 舵机连接（SG90 × 2）**

使用开发板引脚供电（5V 引脚输出能力足够驱动 2 个 SG90）：

| 舵机 | 功能 | 信号线 | 电源线 | 地线 |
|-----|------|-------|-------|------|
| 舵机 1 | 水平（Yaw/X轴） | PA2 | 5V | GND |
| 舵机 2 | 俯仰（Pitch/Y轴） | PA3 | 5V | GND |

**3. OLED 显示屏连接（SSD1306）**

| OLED 引脚 | 功能 | 连接 |
|----------|------|------|
| VCC | 电源正 | 开发板 3.3V |
| GND | 电源地 | 开发板 GND |
| SCL | I2C 时钟 | PB8 |
| SDA | I2C 数据 | PB9 |
| I2C 地址 | 0x78 | 软件配置 |

### 注意事项

1. **一根线搞定通信**：野火开发板内置 USB 转串口芯片，Micro USB 线同时提供 **供电** 和 **串口通信**

2. **电源分配**：
   - **5V 引脚**：给两个 SG90 舵机供电（每个舵机工作时电流约 100-250mA）
   - **3.3V 引脚**：给 OLED 显示屏供电，**切勿接 5V**，否则会烧毁屏幕
   - **GND 引脚**：所有设备共地，确保连接稳定

3. **舵机方向**：SG90 舵机线序为 **红-电源、棕/黑-地、橙/黄-信号**，接线前请仔细核对

4. **I2C 上拉**：野火开发板的 PB8/PB9 引脚已内置上拉电阻，OLED 可直接连接，无需额外电阻

---

## 系统要求

- **操作系统**: Ubuntu 22.04 LTS (Orange Pi 官方镜像)
- **Python**: 3.8+
- **硬件**: 
  - RK3588 (Orange Pi 5 Plus) + 4GB+ RAM
  - STM32F103VET6 (野火指南者开发板)
- **依赖库**: RKNN Runtime、RKLLM Runtime (`/usr/lib/librkllmrt.so`)

---

## 快速开始

### 最短路径（3 步运行）

```bash
# 1. 克隆仓库并进入目录
git clone <your-repo-url> && cd Gimbal-AI-Assistant-private

# 2. 安装依赖（仅需一次）
cd Software_RK3588 && pip install -r requirements.txt

# 3. 启动系统（GUI 模式）
python main.py --gui --config configs/runtime_voice.yaml
```

### 详细部署步骤

#### 第一步：STM32 固件烧录

1. 使用 Keil uVision5 打开工程：`Hardware_STM32/Project/RVMDK（uv5）/Fire_FreeRTOS.uvprojx`
2. 编译并烧录到 STM32F103VET6 开发板
3. 连接硬件：
   - UART：RX/TX 交叉连接（RK3588 TX → STM32 RX，反之亦然）
   - 电源：共地连接
   - 舵机：SG90 × 2 连接到 PWM 输出引脚
   - OLED：I2C 接口连接

#### 第二步：RK3588 环境准备

```bash
# 安装系统依赖
sudo apt-get update
sudo apt-get install -y alsa-utils libsndfile1 pulseaudio-utils

# 安装 Python 依赖
cd Software_RK3588
pip install -r requirements.txt
```

**依赖说明**：
- `opencv-python`：视觉处理
- `pyserial`：串口通信
- `PyYAML`：配置管理
- `numpy`：数值计算
- `soundfile`：音频处理
- `sherpa-onnx`：语音识别（SenseVoice + Silero VAD）

#### 第三步：准备模型文件

模型文件需自行下载并放置到对应目录：

```
Software_RK3588/models/
├── retinaface/
│   └── RetinaFace_mobile320.rknn      # 人脸检测模型
├── asr/sherpa/
│   └── sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17/
│       ├── model.int8.onnx             # 语音识别模型
│       └── tokens.txt                  # 词表文件
├── rkllm/
│   └── Qwen1.5-0.5B-w8a8-rk3588.rkllm # 大语言模型
└── tts/piper/
    └── zh_CN-huayan-medium.onnx        # 中文 TTS 模型
```

**RKLLM Runtime**：
```bash
# 确保系统已安装 RKLLM Runtime
ls /usr/lib/librkllmrt.so
```

#### 第四步：设备确认

```bash
# 检查摄像头、串口、音频设备
bash Software_RK3588/scripts/find_devices.sh

# 检查语音设备
arecord -l
```

#### 第五步：启动系统

**纯视觉模式**：
```bash
python main.py --gui --config configs/runtime_tracking.yaml
```

**语音控制模式**：
```bash
python main.py --gui --config configs/runtime_voice.yaml
```

**对话模式**（含唤醒词 + TTS）：
```bash
RUN_CONFIG=configs/runtime_voice_dialog.yaml bash scripts/run_voice.sh
```

**无界面模式**：
```bash
bash scripts/run_headless.sh
```

**退出方式**：
- GUI 模式：按下 `q` 键
- Headless 模式：Ctrl+C

---

## 仓库结构

```
Gimbal-AI-Assistant/
├── Hardware_STM32/              # STM32 固件（C + FreeRTOS）
│   ├── Project/                 # Keil uVision5 工程
│   ├── User/
│   │   ├── APP/                 # 协议、PID、PWM、舵机、OLED
│   │   └── uart/                # 串口底层驱动
│   ├── FreeRTOS/                # RTOS 内核与移植
│   └── Libraries/               # STM32 标准库
│
├── Software_RK3588/             # RK3588 主程序（Python）
│   ├── app/
│   │   ├── detectors/           # 人脸检测器（Haar/RetinaFace）
│   │   ├── dialog/              # 对话管理、会话记忆、本地快答
│   │   ├── llm/                 # RKLLM / llama.cpp / mock 后端
│   │   ├── skills/              # 技能路由、受控动作
│   │   ├── voice/               # 语音采集、唤醒词、交互分流、TTS
│   │   ├── camera_manager.py    # 摄像头管理（自动恢复）
│   │   ├── serial_ctrl.py       # 串口控制与重连
│   │   ├── npu_scheduler.py     # NPU 资源调度
│   │   ├── axis_compensation.py # Y 轴防卡滞补偿
│   │   ├── settings.py          # 配置加载与校验
│   │   ├── config.py            # 主配置模块
│   │   ├── npu_lock.py          # NPU 锁机制
│   │   └── logging_setup.py     # 日志设置
│   ├── configs/                 # 运行时配置文件
│   │   ├── runtime_tracking.yaml
│   │   ├── runtime_voice.yaml
│   │   ├── runtime_voice_dialog.yaml
│   │   ├── runtime_voice_rkllm_dev.yaml
│   │   ├── default.yaml
│   │   └── v3_0.yaml
│   ├── models/                  # 模型目录（需自行下载）
│   ├── scripts/                 # 启动脚本与测试工具
│   ├── tools/                   # 独立验证工具
│   ├── tests/                   # 单元测试
│   ├── services/                # 系统服务配置
│   │   └── gimbal-ai.service    # systemd 服务文件
│   ├── vendor/                  # 第三方库
│   │   └── espeak-ng/           # 语音合成库
│   └── main.py                  # 主程序入口
│
├── docs/                        # 文档目录
│   ├── system_architecture.md
│   ├── deployment_orangepi.md
│   ├── communication_protocol.md
│   └── RELEASE_V5.md
│
├── CHANGELOG.md                 # 版本更新日志
└── README.md                    # 本文件
```

---

## 独立验证工具

项目提供多个独立验证工具，用于排障和开发：

### 视觉检测测试

```bash
# RetinaFace 单图测试
cd Software_RK3588
python scripts/test_retinaface_rknn.py --image /path/to/test.jpg

# 实时视觉预览测试
python tests/test_visual_preview.py

# RetinaFace 实时 FPS / 延迟 benchmark
python scripts/benchmark_retinaface_fps.py \
  --config configs/runtime_tracking.yaml \
  --duration 30 \
  --output logs/profiles/retinaface_benchmark.csv \
  --summary-output logs/profiles/retinaface_benchmark_summary.txt
```

### 语音链路测试

```bash
# 语音识别（ASR/VAD）独立测试
cd Software_RK3588 && python tools/voice_realtime_test.py --debug

# 语义控制测试
python tools/semantic_command_test.py

# 唤醒词测试
python tests/test_wake_word.py

# 快速 ASR 测试（一键验证）
bash scripts/quick_asr_test.sh
```

### LLM 后端测试

```bash
# RKLLM 运行时探测
python tools/rkllm_runtime_probe.py \
  --runtime-path /usr/lib/librkllmrt.so \
  --model-path Software_RK3588/models/rkllm/Qwen1.5-0.5B-w8a8-rk3588.rkllm \
  "跟着我"
```

### TTS 测试

```bash
# ES8388 扬声器测试
bash Software_RK3588/scripts/test_tts_es8388.sh

# TTS 功能测试
python tests/test_tts.py
```

### 系统测试

```bash
# NPU 调度器测试
python tests/test_npu_scheduler.py

# Y 轴补偿测试
python tests/test_axis_compensation.py

# 视觉冻结测试
python tests/test_visual_pause.py
```

### 系统服务管理

```bash
# 安装为 systemd 服务（开机自启）
bash Software_RK3588/scripts/install_service.sh

# 管理服务
sudo systemctl start gimbal-ai    # 启动
sudo systemctl stop gimbal-ai     # 停止
sudo systemctl status gimbal-ai   # 查看状态

# 卸载服务
bash Software_RK3588/scripts/uninstall_service.sh
```

### 性能监控

```bash
# 方式一：先启动主程序，再在另一个终端实时监控
python tools/system_perf_monitor.py --pid-pattern "main.py"

# 方式二：让监控脚本包着测试命令一起跑，并保存 CSV
python tools/system_perf_monitor.py \
  --interval 1 \
  --output logs/runtime_voice_perf.csv \
  --pid-pattern "main.py" \
  -- bash scripts/run_voice.sh --headless
```

默认会实时打印：
- 系统 CPU 占用率
- 系统内存占用率
- 目标进程 CPU / RSS / VMS
- NPU 负载 / 频率
- NPU 温度

### 性能汇总

```bash
# 汇总性能 CSV 中的平均值 / 峰值 / P95
python tools/perf_summary.py --csv logs/runtime_voice_perf.csv

# 汇总运行日志中的语音 / RKLLM / 动作延迟
python tools/perf_summary.py --log logs/rk3588_tracker.log

# 同时汇总 CSV 和日志，并只统计最后 500 条记录
python tools/perf_summary.py \
  --csv logs/runtime_voice_perf.csv \
  --log logs/rk3588_tracker.log \
  --tail 500
```

### 一键运行与分析

```bash
# 最短路径：启动 runtime_voice，实时监控，并在结束后自动生成 summary
bash scripts/run_and_profile.sh

# 无界面模式
bash scripts/run_and_profile.sh --headless

# 指定配置
bash scripts/run_and_profile.sh --config configs/runtime_voice_dialog.yaml

# 自定义采样间隔与标签
bash scripts/run_and_profile.sh --interval 0.5 --label voice_dialog --headless
```

脚本会自动生成：
- `logs/profiles/*.csv`
- `logs/profiles/*_session.log`
- `logs/profiles/*_summary.txt`

### 日志查看

```bash
# 实时查看系统日志
tail -f Software_RK3588/logs/rk3588_tracker.log
```

---

## 常见问题

### Q1: 摄像头无法打开？

**检查步骤**：
1. 确认摄像头已连接：`ls /dev/video*`
2. 检查权限：`sudo usermod -aG video $USER`
3. 运行设备发现脚本：`bash scripts/find_devices.sh`
4. 修改配置中的 `camera.index`（通常是 0 或 1）

### Q2: 串口连接失败？

**检查步骤**：
1. 确认串口设备：`ls /dev/ttyUSB*` 或 `ls /dev/ttyACM*`
2. 检查权限：`sudo usermod -aG dialout $USER`
3. 使用稳定路径：`/dev/serial/by-id/...`
4. 确认波特率：默认 115200

### Q3: 语音识别不准确？

**解决方案**：
1. 调整 `vad_threshold`：默认值 0.16，适当降低可提高灵敏度
2. 调整 `input_gain`：默认 8.0，根据麦克风增益调整
3. 使用 USB 麦克风：板载 MIC 噪声较大
4. 开启调试模式：`voice.debug: true` 查看实时日志

### Q4: RKLLM 加载失败？

**检查步骤**：
1. 确认 Runtime 存在：`ls /usr/lib/librkllmrt.so`
2. 确认模型路径正确
3. 检查模型文件完整性
4. 查看日志：`tail -f logs/rk3588_tracker.log | grep RKLLM`

### Q5: TTS 无声音？

**检查步骤**：
1. 确认音频输出设备：`aplay -l`
2. 测试扬声器：`speaker-test -t sine -f 1000`
3. 检查配置中的 `alsa_device` 是否正确
4. 运行 ES8388 测试脚本：`bash scripts/test_tts_es8388.sh`

### Q6: 视觉和语音同时使用卡顿？

**说明**：这是正常现象。`retinaface` 和 `rkllm` 共用 NPU，系统已通过 NPU 调度器缓解冲突。

**优化建议**：
1. 使用 `runtime_voice.yaml`（无对话）代替 `runtime_voice_dialog.yaml`
2. 关闭 GUI：`--headless` 模式
3. 调整 `num_npu_core`：如有多个 NPU 核心可用

---

## 文档导航

| 文档 | 内容 |
|-----|------|
| [系统架构说明](docs/system_architecture.md) | 系统整体架构、职责划分、运行链路、关键边界 |
| [部署与运行说明](docs/deployment_orangepi.md) | 详细部署步骤、配置说明、启动方式、故障排查 |
| [通信协议说明](docs/communication_protocol.md) | RK3588 ↔ STM32 串口协议规范、帧格式、命令定义 |
| [v5.0 发布说明](docs/RELEASE_V5.md) | 版本特性、核心链路、后端定位、推荐演示语句 |
| [更新日志](CHANGELOG.md) | v1.5 到 v5.0 的完整更新历史 |

---

## 第三方模型与来源

本项目集成以下第三方模型/库：

- **RetinaFace**：RKNN Model Zoo 示例链路
- **SenseVoice**：通过 sherpa-onnx 接入（阿里巴巴达摩院）
- **Silero VAD**：语音活动检测
- **Qwen**：通义千问大语言模型（阿里巴巴）
- **RKLLM**：瑞芯微 NPU 推理库
- **Piper**：文本转语音

模型文件不随仓库分发，请遵循上游项目许可证自行准备。

---

## 未来规划

- [ ] 持续优化 RK3588 板端自由对话响应时延
- [ ] 扩展更多设备状态理解、任务编排与多模态交互
- [ ] 完善下位机状态回传、ACK/重传机制
- [ ] 增加更多视觉检测器（如 YOLO、MobileNet）
- [ ] 支持更多 TTS 后端（如 edge-tts、azure-tts）

---

## 许可证

本项目遵循 [MIT License](LICENSE)。

Copyright (c) 2026 Z-Teddy

---

**感谢使用 Gimbal-AI-Assistant！如有问题，欢迎提交 Issue 或 PR。**
