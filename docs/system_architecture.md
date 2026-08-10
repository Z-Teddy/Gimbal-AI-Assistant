# 系统架构说明

## 1. 文档范围

本文面向项目的真实实现，描述 v5.1 的系统架构、职责划分、运行链路和关键边界。

**项目定位**：

面向本地感知、自然交互与物理行动的桌面智能体

RK3588 + STM32 是智能体的异构计算与实时控制底座，二自由度桌面视觉云台是当前物理载体。项目能力已从单纯的视觉跟踪扩展至：

- 视觉感知与云台控制
- 本地语音命令与状态问答
- 唤醒后自由对话实验
- 本地 TTS 语音回复

---

## 2. 异构职责划分

### 2.1 RK3588 / OrangePi 5 Plus

RK3588 作为上位机，负责上层感知、交互和运行管理：

- 摄像头采集与 GUI/无界面运行
- 视觉检测：`haar_face` 或 `retinaface`
- 目标中心提取与状态机管理（`track`、`hold`、`scan`、`return_home`）
- 串口链路管理、协议打包、自动重连与日志记录
- USB 麦克风采集、VAD 语音活动检测、ASR 语音识别、唤醒词识别
- 受控语义解析、状态问答与自由对话实验
- TTS 语音合成与 ES8388 扬声器输出
- NPU 资源调度、语音期间视觉冻结、Y 轴防卡滞补偿

### 2.2 STM32

STM32 作为下位机，负责实时控制与安全执行：

- 串口协议解析
- 消费命令：`heartbeat`、`track_face`、`set_angle`、`no_target`、`set_mode`
- 模式切换：`MODE_AUTO_TRACKING`（自动跟踪）与 `MODE_MANUAL_CMD`（手动命令）
- 子状态执行：`track`、`hold`、`return_home`、`scan`
- PID 控制、PWM 驱动、舵机执行
- OLED 状态显示
- 超时保护：`FACE_TIMEOUT_MS=300` 与 `LINK_TIMEOUT_MS=1500`

**设计原则**：STM32 不承担自然语言理解和自由对话逻辑，仅执行 RK3588 下发的控制指令。

---

## 3. 运行路径

### 3.1 `configs/runtime_tracking.yaml`

**纯视觉闭环入口**，适合验证以下功能：

- 摄像头采集
- 人脸检测
- 串口数据下发
- `track`、`hold`、`scan`、`return_home` 四种模式
- 协议保活与目标丢失处理
- Y 轴防卡滞补偿

### 3.2 `configs/runtime_voice.yaml`

**稳定路径**，适合演示以下功能：

- 视觉闭环
- 本地固定命令词
- `semantic_fallback` 语义回退
- 受控状态问答

此路径以"受控动作映射"为主，TTS 默认关闭。

### 3.3 `configs/runtime_voice_dialog.yaml`

**对话实验路径**，适合验证以下功能：

- 唤醒词"小派"
- 未唤醒时仅接受本地控制指令
- 唤醒后默认聊天优先，明显控制句继续走本地控制
- RKLLM 自由对话
- Piper 中文 TTS
- ES8388 扬声器输出

---

## 4. 主链路

### 4.1 视觉链路

```
Camera
  -> Detector (haar_face / retinaface)
  -> Target Center
  -> Main Loop
  -> Protocol Pack
  -> Serial
  -> STM32
  -> PID / PWM / Servo
```

**说明**：

- `retinaface` 使用 RK3588 NPU / RKNNLite 加速
- `scan` 扫描轨迹由 RK3588 生成，通过坐标链路发送
- `return_home` 的物理回中动作由 STM32 本地执行

### 4.2 稳定语音控制链路

```
Mic
  -> VAD + ASR
  -> InteractionResolver
  -> CONTROL / STATUS_QA
  -> SemanticResolver / SkillRouter
  -> VoiceCommand
  -> Main Thread
  -> Serial
  -> STM32
```

**说明**：

- 未唤醒时，控制优先走本地命令词，不依赖开放对话
- `allow_status_query=true` 时，状态问答基于本地运行时快照，不允许模型虚构设备状态

### 4.3 对话实验链路

```
Mic
  -> VAD + ASR
  -> Wake Word (小派)
  -> InteractionResolver
  -> DIALOGUE
  -> DialogueManager
  -> RKLLM
  -> TTS (Piper)
  -> ES8388
```

**说明**：

- 对话链路只负责生成回复，不允许直接操纵底层硬件
- 明显的控制句仍会回到既有控制链路，而非由 LLM 直接执行

### 4.4 STM32 固件链路

```
USART 中断
  -> Protocol Parser
  -> xCmdQueue
  -> Task_Control (25Hz)
  -> PID / PWM / Servo

Task_GUI (5Hz)
  -> OLED 状态显示
```

**说明**：

- 串口在中断中解析数据帧
- 控制任务统一消费消息队列，避免在 ISR 内执行复杂逻辑
- GUI 任务显示当前模式、目标坐标与状态（`OK`/`LOST`/`SAFE`）

---

## 5. 运行时关键机制

### 5.1 NPU 调度器（NPU Scheduler）

`retinaface` 与 `rkllm` 都会占用 RK3588 NPU，因此加入运行时调度层：

**核心目标**：

- 平时优先保证视觉闭环流畅
- 语音采集阶段冻结视觉丢目标推进
- LLM 回复阶段暂停视觉坐标下发
- 避免 `retinaface` 与 `rkllm` 并发抢占 NPU 导致崩溃

### 5.2 TTS 与 ASR 隔离

TTS 播报期间会暂停录音，避免将自己的回复重新识别为输入，形成"自我回听"死循环。

### 5.3 Y 轴防卡滞补偿

为缓解俯仰舵机静摩擦和重力影响，`runtime_tracking.yaml` 默认启用 `serial.axis_compensation.y_axis`：

- 连续多帧同向误差才触发补偿
- 补偿只在合理的软限位范围内生效
- 语音状态下会复位补偿状态，避免对话期间摄像头继续向下拖动

---

## 6. 核心边界

为确保系统安全与可靠性，遵循以下核心边界：

1. **分层控制**：所有硬件动作必须经过 `SkillRouter -> VoiceCommand -> Main Thread -> Serial -> STM32` 完整链路
2. **LLM 限制**：大语言模型不允许直接控制舵机、PWM、PID 或串口参数
3. **实验性质**：自由对话目前仍为实验能力，不提供低延迟、全开放、无限多轮的正式产品体验
4. **开发验证**：`llama.cpp` 仅用于开发验证，不作为 v5.1 板端默认方案

---

## 7. 已知限制

1. **性能限制**：`RKLLM + RK3588` 的自由对话响应速度明显慢于固定控制链路
2. **资源冲突**：`retinaface` 与 `rkllm` 共享 NPU，语音对话期间视觉性能会短时下降
3. **通信限制**：串口协议为 `RK3588 -> STM32` 单向主链路，无状态回传、ACK 确认或重传机制

---

## 参考文档

- 硬件清单与接线：[hardware_setup.md](hardware_setup.md)
- 串口协议规范：[communication_protocol.md](communication_protocol.md)
- 部署与运行说明：[deployment_orangepi.md](deployment_orangepi.md)
- 性能指标与测量：[performance.md](performance.md)
- 测试与诊断：[testing.md](testing.md)
