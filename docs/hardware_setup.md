# 硬件清单与接线说明

## 文档范围

本文档说明 Gimbal-AI-Assistant v5.1 的硬件组成、STM32 引脚、RK3588 外设连接、固件烧录和上电前检查。软件环境和启动方式见[部署与运行说明](deployment_orangepi.md)，串口帧定义见[通信协议说明](communication_protocol.md)。

## 硬件清单

| 模块 | 硬件型号或规格 | 功能 |
|---|---|---|
| 上位机 | RK3588 / Orange Pi 5 Plus，建议 4 GB 以上内存 | 视觉、语音、RKLLM 与系统调度 |
| 下位机 | STM32F103VET6（野火指南者） | 实时控制、PWM、OLED 与安全保护 |
| 视觉传感器 | USB 摄像头，推荐 640×480@30fps | 图像采集 |
| 执行器 | SG90 舵机 × 2 | 水平和俯仰运动 |
| 显示模块 | SSD1306 OLED，128×64 | 下位机状态显示 |
| 通信链路 | USB 转串口 / UART，115200 bps | RK3588 ↔ STM32 |
| 音频输入 | USB 麦克风 | 离线 ASR |
| 音频输出 | ES8388 + 扬声器 | TTS 播报 |

## 系统连接概览

```text
USB 摄像头 ─┐
USB 麦克风 ─┼─> Orange Pi 5 Plus / RK3588
ES8388 ─────┘          │
                       │ USB 转串口，115200 bps
                       ▼
             STM32F103VET6
              ├─ PA2  ─> 水平舵机 PWM
              ├─ PA3  ─> 俯仰舵机 PWM
              ├─ PB8  ─> OLED SCL
              └─ PB9  ─> OLED SDA
```

## STM32 引脚分配

| 功能 | 引脚 | 连接对象 |
|---|---|---|
| `USART1_TX` | PA9 | 板载 USB 转串口芯片 |
| `USART1_RX` | PA10 | 板载 USB 转串口芯片 |
| `TIM2_CH3` | PA2 | 水平舵机信号线 |
| `TIM2_CH4` | PA3 | 俯仰舵机信号线 |
| `I2C_SCL` | PB8 | OLED SCL |
| `I2C_SDA` | PB9 | OLED SDA |
| 3.3V | 3.3V | OLED VCC |
| 5V | 5V | 舵机电源；使用前确认供电能力 |
| GND | GND | 所有模块共地 |

### SG90 舵机

| 舵机 | 信号线 | 电源线 | 地线 |
|---|---|---|---|
| 水平 / Yaw | PA2 | 5V | GND |
| 俯仰 / Pitch | PA3 | 5V | GND |

常见线色为红色接电源、棕色或黑色接地、橙色或黄色接 PWM。不同批次可能不同，接线前应核对舵机标识。

### SSD1306 OLED

| OLED 引脚 | 连接 |
|---|---|
| VCC | 3.3V |
| GND | GND |
| SCL | PB8 |
| SDA | PB9 |

项目固件使用的 OLED 地址按现有驱动配置；如果屏幕无显示，应先核对模块地址和供电电压。

## RK3588 外设

| 设备 | 常见系统入口 | 项目用途 |
|---|---|---|
| STM32 | `/dev/ttyUSB0`、`/dev/ttyACM0` 或 `/dev/serial/by-id/...` | 控制通信 |
| USB 摄像头 | `/dev/video0` | 视觉输入 |
| USB 麦克风 | `arecord -l` 中的 USB PnP 设备 | 语音输入 |
| ES8388 | `plughw:CARD=rockchipes8388,DEV=0` | TTS 输出 |
| HDMI 显示器 | `DISPLAY=:0` | GUI 模式 |

设备编号会随插拔顺序变化。串口优先使用 `/dev/serial/by-id/...`，摄像头应通过设备发现结果确认实际索引。

## STM32 固件烧录

1. 使用 Keil uVision5 打开：
   `Hardware_STM32/Project/RVMDK（uv5）/Fire_FreeRTOS.uvprojx`。
2. 编译并烧录至 STM32F103VET6。
3. 断电后连接舵机、OLED 和 USB 通信线。
4. 确认云台周围没有障碍物，再重新上电。

## 上电前检查

- 两个舵机的信号线分别连接 PA2、PA3。
- OLED 使用 3.3V 供电，不要误接舵机电源。
- RK3588、STM32、舵机电源共地。
- 供电能力满足两个舵机的启动和堵转瞬态需求；出现复位或抖动时停止运行并检查供电。
- 首次测试前确保云台机械活动范围内没有线缆、手指或其他障碍物。
- 不确定舵机初始角度时，先断开舵机连杆或使用安全支架完成空载验证。

## 设备检查

```bash
bash Software_RK3588/scripts/find_devices.sh
arecord -l
aplay -l
```

检查结果应与所用配置中的 `camera.index`、`serial.port`、麦克风和 TTS 输出设备一致。详细配置说明见[部署与运行说明](deployment_orangepi.md#5-设备发现与配置)。

## 首次联调顺序

1. 不接舵机负载，确认 STM32 固件和 OLED 正常启动。
2. 验证串口设备存在且波特率为 115200。
3. 使用 `runtime_tracking.yaml` 验证摄像头和检测器。
4. 在确保机械安全后连接舵机，分别验证 `hold`、`return_home` 和 `track`。
5. 最后接入麦克风和扬声器，验证语音控制与 TTS。

验证命令见[测试与诊断](testing.md)。
