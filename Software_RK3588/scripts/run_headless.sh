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
  echo "[run_headless] No suitable Python interpreter found." >&2
  echo "[run_headless] You can export PYTHON_BIN=/path/to/python before running." >&2
  exit 1
fi

# shellcheck source=./rkllm_runtime_env.sh
source "${SCRIPT_DIR}/rkllm_runtime_env.sh"
gimbal_prepare_rkllm_env "${PYTHON_BIN}"

has_arg() {
  local expected="$1"
  shift
  local arg
  for arg in "$@"; do
    if [[ "${arg}" == "${expected}" || "${arg}" == "${expected}="* ]]; then
      return 0
    fi
  done
  return 1
}

CONFIG_PATH="${RUN_CONFIG:-configs/default.yaml}"
CMD=(main.py)

if ! has_arg "--gui" "$@" && ! has_arg "--headless" "$@"; then
  CMD+=("--headless")
fi

if ! has_arg "--config" "$@"; then
  CMD+=("--config" "${CONFIG_PATH}")
fi

CMD+=("$@")

cd "${PROJECT_DIR}"
exec "${PYTHON_BIN}" "${CMD[@]}"
