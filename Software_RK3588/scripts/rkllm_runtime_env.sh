#!/usr/bin/env bash

# RKLLM Runtime 1.0.1 在 RK3588 上应使用系统 C++ 运行库。部分 Conda
# Python 自带 RPATH，会优先加载 Conda 的 libstdc++/libgcc；这会导致
# rkllm_init 在当前 gimbal 环境中无错误信息地挂起。

gimbal_prepare_rkllm_env() {
  local python_bin="$1"
  local mode="${GIMBAL_RKLLM_SYSTEM_CXX:-auto}"
  local machine
  local python_prefix
  local system_lib_dir="/usr/lib/aarch64-linux-gnu"
  local system_cxx="${system_lib_dir}/libstdc++.so.6"
  local system_gcc="${system_lib_dir}/libgcc_s.so.1"

  case "${mode,,}" in
    0|false|no|off|disabled)
      return 0
      ;;
    auto|1|true|yes|on|force)
      ;;
    *)
      echo "[rkllm_env] Invalid GIMBAL_RKLLM_SYSTEM_CXX=${mode}; expected auto/on/off." >&2
      return 2
      ;;
  esac

  machine="$(uname -m)"
  if [[ "${machine}" != "aarch64" ]]; then
    return 0
  fi
  if [[ ! -r "${system_cxx}" || ! -r "${system_gcc}" ]]; then
    echo "[rkllm_env] System C++ runtime is incomplete under ${system_lib_dir}." >&2
    return 1
  fi

  if [[ "${mode,,}" == "auto" ]]; then
    python_prefix="$("${python_bin}" -c 'import sys; print(sys.prefix)' 2>/dev/null || true)"
    case "${python_prefix}" in
      *conda*|*miniconda*|*miniforge*|*mambaforge*)
        ;;
      *)
        return 0
        ;;
    esac
  fi

  local preload="${system_cxx}:${system_gcc}"
  if [[ -n "${LD_PRELOAD:-}" ]]; then
    preload="${preload}:${LD_PRELOAD}"
  fi
  export LD_PRELOAD="${preload}"
  echo "[rkllm_env] Using RK3588 system libstdc++/libgcc for RKLLM compatibility."
}
