# RK3588 <-> STM32 通信协议说明

## 1. 文档范围

本文描述 RK3588 与 STM32 之间的串口通信协议规范。

协议服务于 v5.1 的运行配置：

- `configs/runtime_tracking.yaml`
- `configs/runtime_voice.yaml`
- `configs/runtime_voice_qwen15.yaml`
- `configs/runtime_voice_dialog.yaml`
- `configs/runtime_voice_dialog_qwen15.yaml`
- `configs/runtime_voice_rkllm_dev.yaml`

**重要说明**：

- 协议为单向主链路，主要由 RK3588 向 STM32 下发目标和模式信息
- 唤醒词、自由对话、TTS 等功能不会新增串口命令
- 即使在对话实验路径中，最终能触发硬件动作的仍是既有受控命令

---

## 2. 协议定位

### 2.1 协议承担的职责

- 发送目标坐标（人脸位置）
- 同步运行模式：`track`、`hold`、`return_home`、`scan`
- 链路保活（heartbeat）
- 显式通知目标丢失（no-target）
- 保留绝对角度控制和表情接口

### 2.2 协议未提供的功能

- 下位机状态回传
- ACK 确认或序列号重传
- CRC16 / CRC32 校验
- 复杂流控机制

---

## 3. 帧格式

数据帧格式由 `Software_RK3588/app/protocol.py` 与 `Hardware_STM32/User/APP/protocol.c` 共同定义：

```
[HEAD1][HEAD2][CMD][LEN][PAYLOAD...][CHECKSUM]
```

### 字段说明

| 字段 | 长度 | 说明 |
|-----|------|------|
| `HEAD1` | 1 byte | 固定为 `0xAA` |
| `HEAD2` | 1 byte | 固定为 `0x55` |
| `CMD` | 1 byte | 命令字 |
| `LEN` | 1 byte | Payload 数据长度 |
| `PAYLOAD` | `LEN` bytes | 载荷数据 |
| `CHECKSUM` | 1 byte | 校验和：`(CMD + LEN + sum(PAYLOAD)) & 0xFF` |

### 补充说明

- 多字节整型和浮点数按小端序（Little-Endian）发送
- STM32 只接受 `LEN` 在 `1..30` 范围内的帧
- Heartbeat 使用固定 2 字节 Payload，而非空载荷

---

## 4. 命令字列表

| 代码 | 名称 | 功能 |
|-----|------|------|
| `0x01` | `CMD_HEARTBEAT` | 链路保活 |
| `0x02` | `CMD_TRACK_FACE` | 下发目标坐标 |
| `0x03` | `CMD_SET_ANGLE` | 下发绝对角度 |
| `0x04` | `CMD_SET_EXPRESSION` | 表情/保留接口 |
| `0x05` | `CMD_NO_TARGET` | 显式通知无目标 |
| `0x06` | `CMD_SET_MODE` | 同步自动模式 |

---

## 5. Payload 详细定义

### 5.1 `CMD_HEARTBEAT`（`0x01`）

**Payload 结构**：

```
[seq(uint8)][status_flags(uint8)]
```

**字段说明**：

- `seq`：心跳序号，按 `uint8` 循环递增（0-255）
- `status_flags`：保留字段，默认发送 `0`

**STM32 处理逻辑**：

1. 校验 `LEN == 2`
2. 刷新链路超时计时器 `g_last_link_tick`
3. 清除 `safe_hold` 安全保持状态

---

### 5.2 `CMD_TRACK_FACE`（`0x02`）

**Payload 结构**：

```
[x(int16_le)][y(int16_le)]
```

**字段说明**：

- `x`、`y`：目标在 STM32 控制坐标系中的位置
- `track` 和 `scan` 模式都复用此命令

**STM32 处理逻辑**：

1. 校验 `LEN == 4`
2. 更新目标坐标 `target_x`、`target_y`
3. 在自动模式下进入 PID 控制链
4. 刷新目标超时计时器 `g_last_face_tick`
5. 刷新链路超时计时器 `g_last_link_tick`

---

### 5.3 `CMD_SET_ANGLE`（`0x03`）

**Payload 结构**：

```
[yaw(float_le)][pitch(float_le)]
```

**说明**：

- 保留的强控接口，用于直接设置舵机角度
- RK3588 主流程通常不使用此命令

**STM32 处理逻辑**：

1. 校验 `LEN == 8`
2. 切换到 `MODE_MANUAL_CMD` 手动模式
3. 按目标角度换算 PWM 输出

---

### 5.4 `CMD_SET_EXPRESSION`（`0x04`）

**Payload 结构**：

```
[face_id(uint8)]
```

**说明**：

- 主要作为保留接口
- RK3588 主流程暂未使用

---

### 5.5 `CMD_NO_TARGET`（`0x05`）

**Payload 结构**：

```
[reason(uint8)]
```

**Reason 定义**：

| 值 | 名称 | 含义 |
|---|------|------|
| `0x00` | `NO_TARGET_REASON_LOST` | 正常检测丢失 |
| `0x01` | `NO_TARGET_REASON_CAMERA` | 摄像头异常（预留） |
| `0x02` | `NO_TARGET_REASON_DETECTOR` | 检测器异常（预留） |

**STM32 处理逻辑**：

1. 校验 `LEN == 1`
2. 设置 `g_target_available = 0`（标记目标不可用）
3. 记录最近一次 no-target 原因
4. 将自动模式切换到 `AUTO_MODE_HOLD`
5. 刷新链路超时计时器 `g_last_link_tick`

---

### 5.6 `CMD_SET_MODE`（`0x06`）

**Payload 结构**：

```
[mode(uint8)]
```

**Mode 枚举**：

| 值 | 模式名称 | 说明 |
|---|---------|------|
| `0x00` | `track` | 跟踪目标 |
| `0x01` | `hold` | 保持当前姿态 |
| `0x02` | `return_home` | 返回中心位置 |
| `0x03` | `scan` | 扫描搜索 |

**STM32 处理逻辑**：

1. 校验 `LEN == 1`
2. 更新 `g_AutoMode` 全局模式变量
3. `hold` 和 `return_home` 模式会清空目标有效位

---

## 6. RK3588 发送策略

发送行为由 `Software_RK3588/main.py` 与 `Software_RK3588/app/serial_ctrl.py` 控制。

### 6.1 `CMD_TRACK_FACE`

- `track` 模式：发送实时检测到的目标坐标
- `scan` 模式：发送扫描轨迹点
- 语音对话期间可暂停发送，避免旧目标拖动云台

### 6.2 `CMD_HEARTBEAT`

- 当 `protocol.heartbeat_enabled=true` 时，按 `heartbeat_interval_sec` 间隔发送
- `runtime_tracking.yaml`、`runtime_voice.yaml`、`runtime_voice_dialog.yaml` 默认均开启

### 6.3 `CMD_NO_TARGET`

- 当 `protocol.no_target_enabled=true` 时发送
- 用于显式通知 STM32 当前目标已丢失

### 6.4 `CMD_SET_MODE`

- 模式变化时立即发送
- 按 `mode_command_interval_sec` 间隔保守重发，确保下位机收到

### 6.5 语音/对话与协议的关系

- **稳定语音路径**：控制命令最终映射为既有模式或摄像头行为
- **对话实验路径**：只有明显的控制语句才会下发协议帧
- 唤醒词、状态问答、自由聊天、TTS 回复本身不会向 STM32 发送新的协议定义

---

## 7. STM32 消费语义

消费行为由 `Hardware_STM32/User/main.c` 与 `Hardware_STM32/User/APP/protocol.c` 实现。

### 7.1 FreeRTOS 处理链路

```
USART 中断
  -> Protocol_ParseByte_ISR()    // 中断中解析单字节
  -> xCmdQueue                   // 放入消息队列
  -> Task_Control                // 控制任务消费处理
```

**分工说明**：

- **中断服务程序（ISR）**：仅负责解析和投递，不做复杂处理
- **Task_Control**：负责实际控制逻辑消费
- **Task_GUI**：负责 OLED 显示更新

### 7.2 模式语义

| 模式 | 行为 |
|-----|------|
| `TRACK` | 正常消费 RK3588 下发的实时坐标，执行 PID 跟踪 |
| `HOLD` | 保持当前姿态，停止 PID 推进 |
| `SCAN` | 消费 RK3588 生成的扫描坐标，STM32 不自主生成扫描轨迹 |
| `RETURN_HOME` | STM32 本地执行 `PID_Move_Towards_Center()` 回中 |

### 7.3 安全保护机制

STM32 设有两层超时保护：

| 超时参数 | 数值 | 触发条件 | 保护行为 |
|---------|------|---------|---------|
| `FACE_TIMEOUT_MS` | 300ms | 长时间未收到新的目标坐标 | 停止使用旧目标推进 |
| `LINK_TIMEOUT_MS` | 1500ms | 长时间未收到任何合法链路数据 | 进入 `safe hold` |

**`safe hold` 行为**：

- 停止 PID 控制
- 保持当前舵机姿态
- OLED 显示 `SAFE` 状态

---

## 8. 协议限制

1. **单向通信**：STM32 侧没有状态回传，RK3588 的状态问答基于本地运行时推断，而非下位机遥测
2. **简单校验**：协议使用简单累加校验和，未采用更强的 CRC 算法
3. **无确认机制**：没有 ACK/重传机制，链路可靠性主要依赖 heartbeat 和 safe hold 兜底保护

---

## 参考文档

- 硬件清单与接线：[hardware_setup.md](hardware_setup.md)
- 系统整体架构：[system_architecture.md](system_architecture.md)
- 部署与运行说明：[deployment_orangepi.md](deployment_orangepi.md)
- 测试与诊断：[testing.md](testing.md)
