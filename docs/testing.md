# 测试与诊断

## 文档范围

本文档汇总 v5.1 的自动测试、硬件模块验证和性能工具。除明确标注外，命令都从 `Software_RK3588/` 目录运行。

```bash
cd Software_RK3588
```

## 自动测试

运行全部 Python 单元测试：

```bash
python -m unittest discover -s tests -v
```

按模块运行：

```bash
python tests/test_semantic_resolver.py
python tests/test_voice_interaction_resolver.py
python tests/test_npu_scheduler.py
python tests/test_axis_compensation.py
python tests/test_visual_pause.py
python tests/test_tts.py
python tests/test_launch_scripts.py
```

编译和 Shell 语法检查：

```bash
python -m compileall -q app main.py config.py tools

for script in scripts/*.sh; do
  bash -n "$script"
done
```

## 视觉链路

RetinaFace 单图 smoke test：

```bash
python scripts/test_retinaface_rknn.py --image /path/to/test.jpg
```

预览逻辑测试：

```bash
python tests/test_visual_preview.py
```

摄像头实时 FPS / 延迟测试：

```bash
python scripts/benchmark_retinaface_fps.py \
  --config configs/runtime_tracking.yaml \
  --duration 30 \
  --output logs/profiles/retinaface_benchmark.csv \
  --summary-output logs/profiles/retinaface_benchmark_summary.txt
```

该命令会访问摄像头和 NPU，但不应作为无人值守的机械运动测试。连接舵机前先阅读[硬件接线与安全说明](hardware_setup.md)。

## ASR、唤醒词与控制解析

离线 ASR / VAD 调试：

```bash
python tools/voice_realtime_test.py --debug
```

默认只打印识别和解析结果；只有显式启用工具的真实桥接选项时，才会把命令送入摄像头或串口控制链。

语义控制和唤醒词：

```bash
python tools/semantic_command_test.py
python tests/test_wake_word.py
bash scripts/quick_asr_test.sh
```

日常控制语句应走本地受控规则。`semantic_only` 是开发验证路径，不作为 v5.1 稳定发布链路。

## RKLLM

Qwen2 最小板端推理：

```bash
conda activate gimbal
RKLLM_PYTHON="$CONDA_PREFIX/bin/python"
source scripts/rkllm_runtime_env.sh
gimbal_prepare_rkllm_env "$RKLLM_PYTHON"
"$RKLLM_PYTHON" tools/rkllm_runtime_probe.py \
  --runtime-path /usr/lib/librkllmrt.so \
  --model-path models/rkllm/Qwen2-0.5B-Instruct-w8a8-rk3588-v1.0.1.rkllm \
  --prompt-profile qwen2_chatml \
  --max-context-len 1024 \
  --max-new-tokens 48 \
  --num-npu-core 1 \
  --allow-status-query \
  "跟着我"
```

Qwen1.5 验证必须成对替换：

```text
--model-path models/rkllm/Qwen1.5-0.5B-w8a8-rk3588.rkllm
--prompt-profile qwen15_plain
```

模型来源、转换方式和摘要见[模型资源与校验说明](model_assets.md)。

## TTS

从仓库根目录运行 ES8388 扬声器测试：

```bash
bash Software_RK3588/scripts/test_tts_es8388.sh
```

只验证 TTS 逻辑：

```bash
cd Software_RK3588
python tests/test_tts.py
```

## 性能测试

```bash
bash scripts/run_and_profile.sh --headless
```

完整参数、统计口径和历史基线见[性能指标与测量说明](performance.md)。
