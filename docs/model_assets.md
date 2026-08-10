# 模型资源与校验说明

## 适用版本

本文档对应 Gimbal-AI-Assistant v5.1。模型文件体积较大，不随 Git 仓库分发；配置中的相对路径均以 `Software_RK3588/` 为运行目录。

## RKLLM 模型矩阵

| 用途 | 文件名 | Prompt profile | 状态 |
|---|---|---|---|
| 默认对话/语义验证 | `Qwen2-0.5B-Instruct-w8a8-rk3588-v1.0.1.rkllm` | `qwen2_chatml` | v5.1 默认 |
| 兼容回滚 | `Qwen1.5-0.5B-w8a8-rk3588.rkllm` | `qwen15_plain` | v5.0 板端资产 |

放置目录：

```text
Software_RK3588/models/rkllm/
```

## 上游来源

- Qwen2：[`Qwen/Qwen2-0.5B-Instruct`](https://huggingface.co/Qwen/Qwen2-0.5B-Instruct)，项目转换脚本固定 revision `c540970f9e29518b1d8f06ab8b24cba66ad77b6d`。该模型页面标注 Apache-2.0 许可证。
- Qwen1.5：[`Qwen/Qwen1.5-0.5B-Chat`](https://huggingface.co/Qwen/Qwen1.5-0.5B-Chat)，作为 v5.0 兼容资产保留；使用前应查看其模型页当前许可证条款。
- RKLLM：[`airockchip/rknn-llm`](https://github.com/airockchip/rknn-llm)。官方流程是在 PC 上用 RKLLM-Toolkit 转换/量化，再在板端通过 RKLLM Runtime C API 推理。

仓库许可证不替代模型和工具链各自的许可证。分发或商用模型产物前，应分别确认 Qwen 与 Rockchip 的许可条件。

## Qwen2 转换

v5.1 的 Qwen2 产物使用 RKLLM Toolkit 1.0.1、`w8a8`、optimization level 1 和 RK3588 目标平台。转换应在装有对应 Toolkit 的 PC/x86 环境完成：

```bash
cd Software_RK3588
python tools/convert_qwen2_rkllm_v101.py \
  --model-dir /path/to/Qwen2-0.5B-Instruct \
  --output models/rkllm/Qwen2-0.5B-Instruct-w8a8-rk3588-v1.0.1.rkllm
```

脚本会拒绝覆盖已有输出，并校验：

- 模型架构：`Qwen2ForCausalLM`
- 模型类型：`qwen2`
- 源 revision：`c540970f9e29518b1d8f06ab8b24cba66ad77b6d`
- 源 `model.safetensors` SHA-256：`130282af0dfa9fe5840737cc49a0d339d06075f83c5a315c3372c9a0740d0b96`

Qwen1.5 是可选回滚资产；v5.1 不提供其重新转换脚本，应从已验证的 v5.0 部署资产迁移并核对下方产物摘要。

## 已验证产物 SHA-256

```text
7c01dbce3d1371ed33e2fd4194806b2abb37d015dcec6224017c4355a511fdf2  Qwen2-0.5B-Instruct-w8a8-rk3588-v1.0.1.rkllm
f7f16e28c0e6f88d8afd54a4e38057caf8b5b676f6b0c4848ade7d8ac077448f  Qwen1.5-0.5B-w8a8-rk3588.rkllm
```

校验命令：

```bash
cd Software_RK3588/models/rkllm
sha256sum -c SHA256SUMS
```

摘要匹配只说明文件与本项目验证资产一致，不替代上游签名或许可证要求。

## 板端验证

```bash
cd Software_RK3588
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

Qwen1.5 复测时必须同时替换模型路径和 `--prompt-profile qwen15_plain`。
