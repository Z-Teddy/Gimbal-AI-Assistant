# 更新日志

## v5.1 —— Qwen2 板端部署与双模型兼容版

### 新增功能

- 新增 `qwen2_chatml` 与 `qwen15_plain` 两套 RKLLM Prompt profile
- 新增模型文件名自动识别、显式 profile 校验及模型/profile 错配拒绝
- 新增 Qwen1.5 语音与对话回滚配置
- 新增 Qwen2 固定版本转换工具和 RKLLM Runtime 探测参数
- 新增 Conda 环境下优先使用系统 `libstdc++`/`libgcc` 的 RKLLM 兼容入口

### 改进优化

- 默认 RKLLM 验证与对话模型切换为 Qwen2-0.5B-Instruct W8A8
- RKLLM 语义和对话结果增加 `prompt_profile`、`prompt_version` 与 Runtime 元数据
- 对话输出清理支持中文全角角色标记和模型续写用户轮次截断
- 对话模块改为按需导入，避免基础状态类型触发完整 LLM 导入链
- 项目自带模型和 TTS 路径改为相对 `Software_RK3588/` 的可移植路径
- systemd/headless 启动支持通过 `RUN_CONFIG` 或 `--config` 选择配置
- README 精简为快速入口，硬件、性能、测试和排障内容拆分为模块化文档
- eSpeak NG 后端改用系统软件包，不再随仓库分发第三方运行时二进制

### 兼容性与边界

- 日常语音控制继续使用离线 ASR + 本地受控规则，不依赖 LLM 推理延迟
- Qwen2 主要用于自由对话和独立语义验证；`semantic_only` 仍不是正式稳定路径
- Qwen1.5 保留为回滚验证路径，不改变 v5.0 的硬件控制协议
- `.rkllm` 模型不随 Git 仓库分发，来源、转换和校验方式见 `docs/model_assets.md`

---

## v5.0 —— 本地受控语义与状态问答稳定版

### 新增功能

- 引入 `SemanticIntent -> SkillRouter -> VoiceCommand` 受控语义链
- 增加 RKLLM、llama.cpp 与 mock 三类语义后端
- 增加本地运行时状态问答、自由对话实验链和会话记忆
- 增加 Piper 中文 TTS、唤醒词、NPU 调度及语音播报隔离

### 版本定位

v5.0 将默认发布路径固定为 `RKLLM + semantic_fallback`，同时保留本地命令词安全回退；详细说明见 `docs/RELEASE_V5.md`。

---

## v4.0 —— 实时语音命令主程序集成版

### 新增功能

- 新增 `Software_RK3588/app/voice/` 模块，包含：
  - SenseVoice 离线识别封装
  - Silero VAD 语音活动检测
  - 命令词解析
  - 运行时桥接与 override 控制
- 新增本地实时语音输入链路：`USB 麦克风 -> VAD -> ASR -> VoiceCommand -> 主线程队列 -> 现有运行时`
- 新增 `Software_RK3588/tools/voice_realtime_test.py`，用于语音链路独立排障与联调
- 新增 `Software_RK3588/scripts/run_voice.sh`，作为语音 + 视觉主程序集成入口
- 新增 `Software_RK3588/configs/runtime_voice.yaml`，用于 v4.0 GUI/headless 联调与演示

### 改进优化

- 语音线程已接入 `main.py` 主运行时，GUI 和无界面两种模式均可使用
- 语音命令通过线程安全队列交回主线程消费，不再维护第二套平行运行时
- 新增 `voice override` 机制，避免 `TRACK`/`HOLD`/`SCAN`/`HOME` 被自动状态机立即抢回
- 修复语音监听退出竞态，Ctrl+C 后不再残留 `arecord` 进程或出现 `NoneType.poll` 报错
- 增加语音联调能力：chunk/RMS/VAD 状态日志、segment 调试落盘、GUI 中的 Voice 状态显示
- 配置结构升级为"基础配置 + 场景配置"，主推荐入口改为：
  - `configs/runtime_tracking.yaml`
  - `configs/runtime_voice.yaml`

### 兼容性

- 保留 `configs/v3_0.yaml` 作为兼容别名，内部转发到 `configs/runtime_voice.yaml`
- 保留 `scripts/decode_wav.py`、`scripts/quick_asr_test.sh`、`tools/voice_realtime_test.py` 作为独立验证入口
- 语音输入未引入新的串口协议，仍复用既有 `CMD_SET_MODE`/`send_mode()` 主链路

### 版本定位

v4.0 在 v3.0 视觉模式闭环与主动搜索基础上，将系统推进到"视觉 + 本地实时语音命令双输入"的异构嵌入式交互原型阶段。

---

## v3.0 —— 模式闭环与主动搜索原型

### 新增功能

- 补齐 `track`、`hold`、`scan`、`return_home` 四种模式的最小 mode command 闭环
- RK3588 在主循环内实现真实的 `scan` 行为，按时间生成左右往返扫描目标点
- `return_home` 从一次性发送 home 坐标升级为短时持续发送 home 坐标
- 新增 `configs/v3_0.yaml`，用于 v3.0 联调与演示

### 改进优化

- RK3588 保持 `read -> detect -> send -> display` 主链不变，只在现有状态机基础上扩展主动搜索链路
- STM32 新增最小 auto mode 消费：`TRACK`、`HOLD`、`SCAN`、`HOME`
- OLED 显示新增状态：`TRK`、`HOLD`、`SCAN`、`HOME`、`VOICE`、`SAFE`
- `HOLD` 获得真实语义：停止 PID 推进并保持当前姿态
- 串口重连后可通过 mode 周期重发完成最小状态重同步

### 版本定位

v3.0 在现有 `haar_face`/`retinaface`/`RKNNLite`/NPU 感知基础上，将系统从"最小异构视觉云台"推进到"具备模式闭环和主动搜索行为的异构嵌入式系统原型"。

---

## v2.5 —— RetinaFace 检测器接入

### 新增功能

- 新增 `retinaface` 检测器，支持与 `haar_face` 通过 `detector.type` 切换
- 接入基于 RK3588 NPU / RKNNLite 的 `RetinaFace_mobile320.rknn` 模型
- 新增 RetinaFace 后处理模块
- 新增单图 smoke test 脚本

### 改进优化

- 感知层从单一 Haar 检测器扩展为双检测器配置
- 保持现有 GUI/headless 主程序入口兼容
- 保持状态机与串口主链路兼容

---

## v2.0 —— 最小状态化异构系统原型与第一轮收口

### 新增功能

- 增加 `detector`/`protocol`/`control` 配置骨架
- 增加 heartbeat/no-target 协议封装与发送入口
- 增加主循环最小模式状态机：`track`、`hold`、`return_home`
- 增加主循环去抖/滞回机制，降低瞬时漏检导致的模式抖动
- 完成检测器模块化第一轮：
  - 新增 `app/detectors/` 目录
  - 新增 `DetectionResult` 统一结果结构
- STM32 增加 heartbeat/no-target/link-timeout safe hold 的最小协议接线
- 新增脚本与服务：
  - `scripts/install_service.sh`
  - `scripts/uninstall_service.sh`
  - `scripts/find_devices.sh`
  - `docs/communication_protocol.md`

### 改进优化

- `main.py` 不再直接硬耦合 Haar 实现，默认仍通过 `detector.type = "haar_face"` 保持兼容
- RK3588 与 STM32 已形成最小双端状态闭环
- README、deployment、architecture 文档已同步到真实代码状态

### 版本定位

v2.0 已推进到具备最小状态、模式、保护和检测器扩展骨架的第一轮原型。默认行为兼容 v1.5，但已具备向更完整嵌入式智能体形态演进的工程底座。

---

## v1.5 —— RK3588 Linux 侧第一轮工程化基线

### 新增功能

- 支持 YAML 配置加载
- 增加 logging（控制台 + 文件）
- 支持 GUI/headless 双模式运行
- 增加 camera recovery（摄像头自动恢复）
- 增加 serial reconnect（串口自动重连）
- 新增 `scripts/run_headless.sh`
- 新增 `services/gimbal-ai.service` 模板
- 新增 `docs/system_architecture.md`
- 新增 `docs/deployment_orangepi.md`

### 改进优化

- 将 recovery 配置正式纳入 `settings.py` 校验链
- README 重构，明确项目长期目标与当前阶段定位

### 版本定位

v1.5 聚焦 RK3588 Linux 侧第一轮工程化能力建设，为后续更强感知、交互与桌面级嵌入式智能体扩展奠定基础。
