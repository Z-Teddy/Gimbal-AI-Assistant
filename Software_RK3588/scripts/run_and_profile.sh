#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

if [[ -n "${PYTHON_BIN:-}" && -x "${PYTHON_BIN}" ]]; then
  PYTHON_BIN="${PYTHON_BIN}"
elif [[ -x "${PROJECT_DIR}/.venv/bin/python" ]]; then
  PYTHON_BIN="${PROJECT_DIR}/.venv/bin/python"
elif [[ -x "${PROJECT_DIR}/venv/bin/python" ]]; then
  PYTHON_BIN="${PROJECT_DIR}/venv/bin/python"
elif [[ -n "${CONDA_PREFIX:-}" && -x "${CONDA_PREFIX}/bin/python" ]]; then
  PYTHON_BIN="${CONDA_PREFIX}/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python)"
else
  echo "[run_and_profile] No suitable Python interpreter found." >&2
  echo "[run_and_profile] You can export PYTHON_BIN=/path/to/python before running." >&2
  exit 1
fi

# shellcheck source=./rkllm_runtime_env.sh
source "${SCRIPT_DIR}/rkllm_runtime_env.sh"
gimbal_prepare_rkllm_env "${PYTHON_BIN}"

usage() {
  cat <<'EOF'
用法：
  bash scripts/run_and_profile.sh [monitor options] [main.py args]
  bash scripts/run_and_profile.sh [monitor options] -- <custom command ...>

常用示例：
  bash scripts/run_and_profile.sh
  bash scripts/run_and_profile.sh --headless
  bash scripts/run_and_profile.sh --config configs/runtime_voice_dialog.yaml
  bash scripts/run_and_profile.sh --interval 0.5 --label voice_dialog --headless
  bash scripts/run_and_profile.sh --label asr_debug -- python tools/voice_realtime_test.py --debug

脚本会自动：
1. 启动被测命令
2. 实时记录系统性能到 CSV
3. 提取本次运行新增日志
4. 自动汇总平均值 / 峰值 / P95 到 summary.txt

监控参数：
  --interval SEC       采样间隔，默认 1
  --label NAME         本轮测试标签，默认 runtime_voice 或 custom_run
  --csv PATH           CSV 输出路径
  --summary PATH       summary.txt 输出路径
  --session-log PATH   本轮提取日志输出路径
  --log-path PATH      主日志路径，默认 logs/rk3588_tracker.log
  -h, --help           显示帮助
EOF
}

has_arg() {
  local expected="$1"
  shift
  local arg
  for arg in "$@"; do
    if [[ "${arg}" == "${expected}" ]]; then
      return 0
    fi
  done
  return 1
}

find_arg_value() {
  local expected="$1"
  shift
  local arg
  while [[ $# -gt 0 ]]; do
    arg="$1"
    shift
    if [[ "${arg}" == "${expected}" ]]; then
      if [[ $# -gt 0 ]]; then
        printf "%s\n" "$1"
      fi
      return 0
    fi
  done
  return 1
}

resolve_path() {
  local raw_path="$1"
  if [[ "${raw_path}" = /* ]]; then
    printf "%s\n" "${raw_path}"
  else
    printf "%s\n" "${PROJECT_DIR}/${raw_path}"
  fi
}

PROFILE_INTERVAL="${PROFILE_INTERVAL:-1}"
PROFILE_LABEL="${PROFILE_LABEL:-}"
CSV_PATH=""
SUMMARY_PATH=""
SESSION_LOG_PATH=""
LOG_PATH="${PROFILE_LOG_PATH:-logs/rk3588_tracker.log}"
CUSTOM_CMD=()
MAIN_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --interval)
      [[ $# -ge 2 ]] || { echo "[run_and_profile] --interval 需要参数" >&2; exit 2; }
      PROFILE_INTERVAL="$2"
      shift 2
      ;;
    --label)
      [[ $# -ge 2 ]] || { echo "[run_and_profile] --label 需要参数" >&2; exit 2; }
      PROFILE_LABEL="$2"
      shift 2
      ;;
    --csv)
      [[ $# -ge 2 ]] || { echo "[run_and_profile] --csv 需要参数" >&2; exit 2; }
      CSV_PATH="$2"
      shift 2
      ;;
    --summary)
      [[ $# -ge 2 ]] || { echo "[run_and_profile] --summary 需要参数" >&2; exit 2; }
      SUMMARY_PATH="$2"
      shift 2
      ;;
    --session-log)
      [[ $# -ge 2 ]] || { echo "[run_and_profile] --session-log 需要参数" >&2; exit 2; }
      SESSION_LOG_PATH="$2"
      shift 2
      ;;
    --log-path)
      [[ $# -ge 2 ]] || { echo "[run_and_profile] --log-path 需要参数" >&2; exit 2; }
      LOG_PATH="$2"
      shift 2
      ;;
    --)
      shift
      CUSTOM_CMD=("$@")
      break
      ;;
    *)
      MAIN_ARGS+=("$1")
      shift
      ;;
  esac
done

TIMESTAMP="$(date '+%Y%m%d_%H%M%S')"
PROFILE_DIR="${PROJECT_DIR}/logs/profiles"
mkdir -p "${PROFILE_DIR}"

LOG_PATH="$(resolve_path "${LOG_PATH}")"

if [[ ${#CUSTOM_CMD[@]} -gt 0 ]]; then
  RUN_CMD=("${CUSTOM_CMD[@]}")
  if [[ -z "${PROFILE_LABEL}" ]]; then
    PROFILE_LABEL="custom_run"
  fi
else
  CONFIG_PATH="${RUN_CONFIG:-configs/runtime_voice.yaml}"
  if USER_CONFIG_PATH="$(find_arg_value "--config" "${MAIN_ARGS[@]}")"; then
    CONFIG_PATH="${USER_CONFIG_PATH}"
  fi
  RUN_CMD=("${PYTHON_BIN}" "main.py")
  if ! has_arg "--gui" "${MAIN_ARGS[@]}" && ! has_arg "--headless" "${MAIN_ARGS[@]}"; then
    RUN_CMD+=("--gui")
  fi
  if ! has_arg "--config" "${MAIN_ARGS[@]}"; then
    RUN_CMD+=("--config" "${CONFIG_PATH}")
  fi
  RUN_CMD+=("${MAIN_ARGS[@]}")

  if [[ -z "${PROFILE_LABEL}" ]]; then
    CONFIG_BASENAME="$(basename -- "${CONFIG_PATH}")"
    PROFILE_LABEL="${CONFIG_BASENAME%.yaml}"
  fi
fi

CSV_PATH="${CSV_PATH:-logs/profiles/${PROFILE_LABEL}_${TIMESTAMP}.csv}"
SUMMARY_PATH="${SUMMARY_PATH:-logs/profiles/${PROFILE_LABEL}_${TIMESTAMP}_summary.txt}"
SESSION_LOG_PATH="${SESSION_LOG_PATH:-logs/profiles/${PROFILE_LABEL}_${TIMESTAMP}_session.log}"

CSV_PATH="$(resolve_path "${CSV_PATH}")"
SUMMARY_PATH="$(resolve_path "${SUMMARY_PATH}")"
SESSION_LOG_PATH="$(resolve_path "${SESSION_LOG_PATH}")"

mkdir -p "$(dirname -- "${CSV_PATH}")"
mkdir -p "$(dirname -- "${SUMMARY_PATH}")"
mkdir -p "$(dirname -- "${SESSION_LOG_PATH}")"

LOG_LINES_BEFORE=0
if [[ -f "${LOG_PATH}" ]]; then
  LOG_LINES_BEFORE="$(wc -l < "${LOG_PATH}" | tr -d '[:space:]')"
fi

echo "[run_and_profile] Python: ${PYTHON_BIN}"
echo "[run_and_profile] Label: ${PROFILE_LABEL}"
echo "[run_and_profile] CSV: ${CSV_PATH}"
echo "[run_and_profile] Summary: ${SUMMARY_PATH}"
echo "[run_and_profile] Session log: ${SESSION_LOG_PATH}"
echo "[run_and_profile] Runtime log: ${LOG_PATH}"
echo "[run_and_profile] Command: ${RUN_CMD[*]}"

cd "${PROJECT_DIR}"

set +e
"${PYTHON_BIN}" tools/system_perf_monitor.py \
  --interval "${PROFILE_INTERVAL}" \
  --output "${CSV_PATH}" \
  -- "${RUN_CMD[@]}"
RUN_RC=$?
set -e

LOG_LINES_AFTER=0
if [[ -f "${LOG_PATH}" ]]; then
  LOG_LINES_AFTER="$(wc -l < "${LOG_PATH}" | tr -d '[:space:]')"
fi

if [[ -f "${LOG_PATH}" ]]; then
  if (( LOG_LINES_AFTER >= LOG_LINES_BEFORE )); then
    START_LINE=$((LOG_LINES_BEFORE + 1))
    if (( START_LINE <= LOG_LINES_AFTER )); then
      sed -n "${START_LINE},${LOG_LINES_AFTER}p" "${LOG_PATH}" > "${SESSION_LOG_PATH}"
    else
      : > "${SESSION_LOG_PATH}"
    fi
  else
    cp "${LOG_PATH}" "${SESSION_LOG_PATH}"
  fi
else
  : > "${SESSION_LOG_PATH}"
fi

SUMMARY_CMD=("${PYTHON_BIN}" "tools/perf_summary.py" "--csv" "${CSV_PATH}")
if [[ -s "${SESSION_LOG_PATH}" ]]; then
  SUMMARY_CMD+=("--log" "${SESSION_LOG_PATH}")
else
  echo "[run_and_profile] 本轮未提取到新增日志，将只汇总 CSV。"
fi

echo "[run_and_profile] 开始生成汇总..."
set +e
("${SUMMARY_CMD[@]}" | tee "${SUMMARY_PATH}")
SUMMARY_RC=$?
set -e

echo
echo "[run_and_profile] 本轮测试已完成"
echo "[run_and_profile] CSV: ${CSV_PATH}"
echo "[run_and_profile] Session log: ${SESSION_LOG_PATH}"
echo "[run_and_profile] Summary: ${SUMMARY_PATH}"

if [[ ${RUN_RC} -ne 0 ]]; then
  echo "[run_and_profile] 被测命令退出码: ${RUN_RC}" >&2
fi
if [[ ${SUMMARY_RC} -ne 0 ]]; then
  echo "[run_and_profile] 汇总脚本退出码: ${SUMMARY_RC}" >&2
fi

if [[ ${RUN_RC} -ne 0 ]]; then
  exit "${RUN_RC}"
fi
exit "${SUMMARY_RC}"
