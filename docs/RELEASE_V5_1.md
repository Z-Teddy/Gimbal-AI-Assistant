# v5.1 发布说明

## 版本定位

v5.1 是 v5.0 本地受控语义链的部署与兼容性更新。它不改变 STM32 固件和串口协议，重点解决 Qwen2 在 RK3588 上的可重复部署、Qwen1.5 回滚兼容，以及 Conda 环境下 RKLLM Runtime 1.0.1 的动态库冲突。

## 核心变化

- 默认 RKLLM 对话/语义验证模型切换为 Qwen2-0.5B-Instruct W8A8
- 增加 `qwen2_chatml` 与 `qwen15_plain` Prompt profile
- 增加模型文件名自动识别和模型/profile 错配拒绝
- 增加 Qwen1.5 独立语音、对话回滚配置
- 增加 Qwen2 固定 revision 转换工具及产物 SHA-256
- 启动脚本自动处理 Conda `libstdc++`/`libgcc` 与 RKLLM Runtime 的兼容问题
- systemd/headless 入口支持 `RUN_CONFIG` 与 `--config` 配置选择
- 项目自带模型和 TTS 资源改用相对路径
- README 精简为快速入口，详细内容按硬件、架构、性能、测试和排障拆分
- eSpeak NG 后端改用系统软件包，仓库不再携带其运行时二进制和语音数据

## 运行边界

v5.1 将“快速控制”和“大模型交互”明确分开：

| 路径 | 实现 | 发布级别 |
|---|---|---|
| 常用语音控制 | 离线 ASR + 本地受控规则 | 稳定路径 |
| 状态问答 | 本地运行时快照 | 稳定路径 |
| Qwen2 自由对话 | RKLLM + 唤醒词 + TTS | 实验路径 |
| RKLLM `semantic_only` | 模型直接分类 | 开发验证路径 |

因此，性能文档中的 100–500 ms 语音控制延迟指离线 ASR、本地规则解析和动作入队，不包含 RKLLM 生成耗时。

## 配置矩阵

| 配置 | 模型 | Prompt profile | 用途 |
|---|---|---|---|
| `runtime_voice.yaml` | Qwen2 | `qwen2_chatml` | 稳定本地控制；附带 Qwen2 语义验证配置 |
| `runtime_voice_qwen15.yaml` | Qwen1.5 | `qwen15_plain` | 稳定控制链的回滚验证配置 |
| `runtime_voice_dialog.yaml` | Qwen2 | `qwen2_chatml` | 实验性自由对话 |
| `runtime_voice_dialog_qwen15.yaml` | Qwen1.5 | `qwen15_plain` | 实验性对话回滚 |

模型文件、来源、转换和 SHA-256 见 [`model_assets.md`](model_assets.md)。

## 兼容环境

- Orange Pi 5 Plus / RK3588
- Python 3.9（项目 `gimbal` Conda 环境实测）
- RKLLM Runtime 1.0.1
- RKNPU 驱动 0.9.6
- Qwen2/Qwen1.5 W8A8，单 NPU core，1024 context

## 已知限制

- `semantic_only` 不作为发布稳定路径，小模型对部分口语仍可能返回 `UNKNOWN` 或保守拒绝
- 自由对话仍是实验功能；较小的 `max_new_tokens` 可能截断较长回答
- 模型文件不随 Git 分发，首次部署必须自行准备并核对 SHA-256
- v5.0 的整机对话性能数据来自 Qwen1.5，不应作为 v5.1/Qwen2 的正式 benchmark

## 从 v5.0 升级

1. 准备 Qwen2 RKLLM 模型并核对 `SHA256SUMS`。
2. 确认 `/usr/lib/librkllmrt.so` 为 1.0.1，RKNPU 驱动为 0.9.6。
3. 从 `Software_RK3588/` 目录运行 `bash scripts/run_voice.sh`。
4. 如需回滚，使用 `RUN_CONFIG=configs/runtime_voice_qwen15.yaml bash scripts/run_voice.sh`。
5. 如使用 systemd，在安装后的 unit 中设置 `Environment=RUN_CONFIG=...`，然后 daemon-reload 并重启服务。
