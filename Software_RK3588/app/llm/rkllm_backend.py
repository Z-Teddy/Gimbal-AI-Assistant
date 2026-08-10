#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : rkllm_backend.py
@Author  : Z-Teddy
@Brief   : v5.0 RKLLM NPU 开发验证版语义后端
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import ctypes
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from app.dialog.state import DialogState
from app.llm.base import SemanticBackend, SemanticBackendOptions
from app.llm.json_parser import parse_semantic_json_output
from app.llm.mock_backend import MockSemanticBackend
from app.llm.prompt_profiles import (
    PROMPT_PROFILE_AUTO,
    normalize_prompt_profile,
    resolve_prompt_profile,
)
from app.llm.prompts import (
    PROMPT_VERSION,
    build_semantic_json_prompt,
    get_semantic_prompt_version,
)
from app.llm.schema import IntentType, SemanticIntent
from app.npu_scheduler import get_npu_scheduler


class _RKLLMToken(ctypes.Structure):
    _fields_ = [
        ("logprob", ctypes.c_float),
        ("id", ctypes.c_int),
    ]


class _RKLLMResult(ctypes.Structure):
    _fields_ = [
        ("text", ctypes.c_char_p),
        ("tokens", ctypes.POINTER(_RKLLMToken)),
        ("num", ctypes.c_int),
    ]


class _RKLLMParam(ctypes.Structure):
    _fields_ = [
        ("model_path", ctypes.c_char_p),
        ("num_npu_core", ctypes.c_int32),
        ("max_context_len", ctypes.c_int32),
        ("max_new_tokens", ctypes.c_int32),
        ("top_k", ctypes.c_int32),
        ("top_p", ctypes.c_float),
        ("temperature", ctypes.c_float),
        ("repeat_penalty", ctypes.c_float),
        ("frequency_penalty", ctypes.c_float),
        ("presence_penalty", ctypes.c_float),
        ("mirostat", ctypes.c_int32),
        ("mirostat_tau", ctypes.c_float),
        ("mirostat_eta", ctypes.c_float),
        ("logprobs", ctypes.c_bool),
        ("top_logprobs", ctypes.c_int32),
        ("use_gpu", ctypes.c_bool),
    ]


_RKLLMHandle = ctypes.c_void_p
_RKLLMCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.POINTER(_RKLLMResult),
    ctypes.c_void_p,
    ctypes.c_int,
)


@dataclass(frozen=True)
class RKLLMBackendConfig:
    enabled: bool = False
    runtime_path: str = ""
    model_path: str = ""
    prompt_profile: str = PROMPT_PROFILE_AUTO
    max_context_len: int = 2048
    max_new_tokens: int = 128
    top_k: int = 1
    top_p: float = 0.9
    temperature: float = 0.0
    repeat_penalty: float = 1.1
    frequency_penalty: float = 0.0
    presence_penalty: float = 0.0
    mirostat: int = 0
    mirostat_tau: float = 5.0
    mirostat_eta: float = 0.1
    logprobs: bool = False
    top_logprobs: int = 0
    use_gpu: bool = False
    num_npu_core: int = 3
    timeout_sec: float = 15.0
    fallback_to_mock: bool = True

    @classmethod
    def from_settings(cls, settings: Optional[Dict[str, object]]) -> "RKLLMBackendConfig":
        cfg = dict(settings or {})
        return cls(
            enabled=bool(cfg.get("enabled", False)),
            runtime_path=str(cfg.get("runtime_path", "")).strip(),
            model_path=str(cfg.get("model_path", "")).strip(),
            prompt_profile=normalize_prompt_profile(
                str(cfg.get("prompt_profile", PROMPT_PROFILE_AUTO))
            ),
            max_context_len=max(1, int(cfg.get("max_context_len", 2048))),
            max_new_tokens=max(1, int(cfg.get("max_new_tokens", 128))),
            top_k=max(1, int(cfg.get("top_k", 1))),
            top_p=max(0.0, float(cfg.get("top_p", 0.9))),
            temperature=max(0.0, float(cfg.get("temperature", 0.0))),
            repeat_penalty=max(0.0, float(cfg.get("repeat_penalty", 1.1))),
            frequency_penalty=float(cfg.get("frequency_penalty", 0.0)),
            presence_penalty=float(cfg.get("presence_penalty", 0.0)),
            mirostat=max(0, int(cfg.get("mirostat", 0))),
            mirostat_tau=max(0.0, float(cfg.get("mirostat_tau", 5.0))),
            mirostat_eta=max(0.0, float(cfg.get("mirostat_eta", 0.1))),
            logprobs=bool(cfg.get("logprobs", False)),
            top_logprobs=max(0, int(cfg.get("top_logprobs", 0))),
            use_gpu=bool(cfg.get("use_gpu", False)),
            num_npu_core=max(1, int(cfg.get("num_npu_core", 3))),
            timeout_sec=max(0.1, float(cfg.get("timeout_sec", 15.0))),
            fallback_to_mock=bool(cfg.get("fallback_to_mock", True)),
        )

    @property
    def resolved_prompt_profile(self) -> str:
        return resolve_prompt_profile(self.prompt_profile, self.model_path)


class RKLLMRuntimeSession:
    """
    RKLLM Runtime 的最小 ctypes 封装。

    这里刻意只依赖板端可见的基础 ABI：
    - rkllm_createDefaultParam
    - rkllm_init
    - rkllm_run
    - rkllm_abort
    - rkllm_destroy
    """

    def __init__(
        self,
        *,
        config: RKLLMBackendConfig,
        logger: Optional[logging.Logger] = None,
    ):
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self._runtime = None
        self._runtime_source = ""
        self._handle = _RKLLMHandle()
        self._initialized = False
        self._lock = threading.Lock()
        self._callback_lock = threading.Lock()
        self._latest_chunks = []
        self._callback_states = []
        self._callback = _RKLLMCallback(self._on_result)
        self._scheduler = get_npu_scheduler()

    @property
    def runtime_source(self) -> str:
        return self._runtime_source

    def close(self) -> None:
        if self._initialized and self._runtime is not None:
            try:
                self._runtime.rkllm_destroy(self._handle)
            except Exception:
                self.logger.debug("RKLLM destroy failed during cleanup", exc_info=True)
        self._handle = _RKLLMHandle()
        self._initialized = False

    def prewarm(self) -> str:
        with self._lock:
            with self._scheduler.hold_llm(owner="rkllm_prewarm", blocking=True):
                return self._ensure_initialized()

    def generate(self, prompt: str, *, prompt_version: str = PROMPT_VERSION) -> Tuple[str, str]:
        with self._lock:
            with self._scheduler.hold_llm(
                owner=f"rkllm:{prompt_version}",
                blocking=True,
            ):
                run_started_at = time.monotonic()
                init_error = self._ensure_initialized()
                if init_error:
                    return "", init_error

                self._reset_callback_buffer()
                prompt_bytes = prompt.encode("utf-8", errors="replace")
                done_event = threading.Event()
                run_result = {"code": None}

                def _runner():
                    try:
                        run_result["code"] = self._runtime.rkllm_run(
                            self._handle,
                            ctypes.c_char_p(prompt_bytes),
                            None,
                        )
                    finally:
                        done_event.set()

                run_thread = threading.Thread(target=_runner, daemon=True)
                run_thread.start()

                if not done_event.wait(timeout=self.config.timeout_sec):
                    elapsed_ms = max(0.0, (time.monotonic() - run_started_at) * 1000.0)
                    self.logger.warning("RKLLM run 超时，尝试 abort 当前推理 latency=%.1fms", elapsed_ms)
                    try:
                        self._runtime.rkllm_abort(self._handle)
                    except Exception:
                        self.logger.debug("RKLLM abort failed", exc_info=True)
                    done_event.wait(timeout=1.0)
                    if run_thread.is_alive():
                        self.close()
                    return "", "rkllm_timeout"

                run_thread.join(timeout=0.1)
                code = run_result["code"]
                if code is None:
                    return "", "rkllm_run_failed_without_status"
                if code != 0:
                    return self._collect_output(), f"rkllm_run_failed_{code}"

                output_text = self._collect_output()
                if not output_text.strip():
                    return "", "rkllm_empty_output"

                elapsed_ms = max(0.0, (time.monotonic() - run_started_at) * 1000.0)
                self.logger.info(
                    "RKLLM Runtime 推理成功: prompt_version=%s runtime=%s output_chars=%s latency=%.1fms",
                    prompt_version,
                    self._runtime_source or "-",
                    len(output_text),
                    elapsed_ms,
                )
                return output_text, ""

    def _ensure_initialized(self) -> str:
        if not self.config.enabled:
            return "rkllm_disabled"

        if self._initialized:
            return ""

        if not self.config.model_path:
            return "rkllm_model_path_missing"

        model_path = Path(self.config.model_path)
        if not model_path.exists():
            return "rkllm_model_path_not_found"

        runtime, runtime_source, runtime_error = self._load_runtime_library()
        if runtime is None:
            return runtime_error

        self._bind_runtime_functions(runtime)
        try:
            create_default = runtime.rkllm_createDefaultParam
            create_default.argtypes = []
            create_default.restype = _RKLLMParam
            params = create_default()
        except Exception as exc:
            self.logger.warning("RKLLM createDefaultParam 调用失败: %s", exc)
            return "rkllm_default_param_failed"

        params.model_path = str(model_path).encode("utf-8")
        params.num_npu_core = self.config.num_npu_core
        params.max_context_len = self.config.max_context_len
        params.max_new_tokens = self.config.max_new_tokens
        params.top_k = self.config.top_k
        params.top_p = self.config.top_p
        params.temperature = self.config.temperature
        params.repeat_penalty = self.config.repeat_penalty
        params.frequency_penalty = self.config.frequency_penalty
        params.presence_penalty = self.config.presence_penalty
        params.mirostat = self.config.mirostat
        params.mirostat_tau = self.config.mirostat_tau
        params.mirostat_eta = self.config.mirostat_eta
        params.logprobs = self.config.logprobs
        params.top_logprobs = self.config.top_logprobs
        params.use_gpu = self.config.use_gpu

        handle = _RKLLMHandle()
        try:
            ret = runtime.rkllm_init(ctypes.byref(handle), params, self._callback)
        except Exception as exc:
            self.logger.warning("RKLLM init 调用失败: %s", exc)
            return f"rkllm_init_exception:{exc.__class__.__name__}"

        if ret != 0:
            return f"rkllm_init_failed_{ret}"

        self._runtime = runtime
        self._runtime_source = runtime_source
        self._handle = handle
        self._initialized = True
        self.logger.info(
            "RKLLM Runtime 初始化成功: runtime=%s model=%s npu_core=%s max_ctx=%s max_new_tokens=%s",
            runtime_source,
            model_path,
            self.config.num_npu_core,
            self.config.max_context_len,
            self.config.max_new_tokens,
        )
        return ""

    def _load_runtime_library(self):
        candidates = []
        configured = self.config.runtime_path.strip()
        if configured:
            candidate_path = Path(configured)
            if candidate_path.is_dir():
                candidates.append(str(candidate_path / "librkllmrt.so"))
            candidates.append(configured)
        candidates.append("librkllmrt.so")

        seen = set()
        last_error = "rkllm_runtime_not_found"
        for candidate in candidates:
            normalized = candidate.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            try:
                runtime = ctypes.CDLL(normalized)
                return runtime, normalized, ""
            except OSError as exc:
                last_error = f"rkllm_runtime_load_failed:{exc.__class__.__name__}"
                self.logger.debug("加载 RKLLM runtime 失败: %s -> %s", normalized, exc)
        return None, "", last_error

    def _bind_runtime_functions(self, runtime) -> None:
        runtime.rkllm_init.argtypes = [ctypes.POINTER(_RKLLMHandle), _RKLLMParam, _RKLLMCallback]
        runtime.rkllm_init.restype = ctypes.c_int
        runtime.rkllm_run.argtypes = [_RKLLMHandle, ctypes.c_char_p, ctypes.c_void_p]
        runtime.rkllm_run.restype = ctypes.c_int
        runtime.rkllm_abort.argtypes = [_RKLLMHandle]
        runtime.rkllm_abort.restype = ctypes.c_int
        runtime.rkllm_destroy.argtypes = [_RKLLMHandle]
        runtime.rkllm_destroy.restype = ctypes.c_int

    def _reset_callback_buffer(self) -> None:
        with self._callback_lock:
            self._latest_chunks = []
            self._callback_states = []

    def _collect_output(self) -> str:
        with self._callback_lock:
            return "".join(self._latest_chunks)

    def _on_result(self, result_ptr, _userdata, state) -> None:
        text = ""
        if result_ptr:
            try:
                raw_text = result_ptr.contents.text
            except ValueError:
                raw_text = None
            if raw_text:
                text = raw_text.decode("utf-8", errors="replace")

        with self._callback_lock:
            self._callback_states.append(int(state))
            if text:
                if int(state) == 1 and self._latest_chunks and self._latest_chunks[-1] == text:
                    return
                self._latest_chunks.append(text)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


class RKLLMSemanticBackend(SemanticBackend):
    """
    通过 RKLLM Runtime C API 做最小 NPU backend 验证。

    设计目标:
    - 仍然只输出受控 SemanticIntent
    - 不绕过 SkillRouter / VoiceCommand / 主线程边界
    - 板端优先使用官方 Runtime C API，而不是私有魔改协议
    """

    def __init__(
        self,
        *,
        config: RKLLMBackendConfig,
        options: Optional[SemanticBackendOptions] = None,
        logger: Optional[logging.Logger] = None,
    ):
        super().__init__(backend_name="rkllm", options=options)
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.prompt_profile = config.resolved_prompt_profile
        self.prompt_version = get_semantic_prompt_version(self.prompt_profile)
        self.mock_fallback = MockSemanticBackend(options=options)
        self.runtime = RKLLMRuntimeSession(config=config, logger=self.logger)

    def infer_intent(
        self,
        text: str,
        *,
        dialog_state: Optional[DialogState] = None,
    ) -> SemanticIntent:
        prompt = build_semantic_json_prompt(
            text,
            allow_status_query=self.options.allow_status_query,
            prompt_profile=self.prompt_profile,
        )
        output_text, error_reason = self.runtime.generate(
            prompt,
            prompt_version=self.prompt_version,
        )

        if error_reason:
            return self._handle_backend_failure(
                text=text,
                dialog_state=dialog_state,
                reason=error_reason,
                raw_output=output_text,
            )

        intent, parse_error = parse_semantic_json_output(
            output_text,
            source_text=text,
            backend_name=self.backend_name,
            allow_status_query=self.options.allow_status_query,
        )
        if intent is None:
            return self._handle_backend_failure(
                text=text,
                dialog_state=dialog_state,
                reason=f"rkllm_output_parse_failed:{parse_error}",
                raw_output=output_text,
            )

        intent.metadata["prompt_profile"] = self.prompt_profile
        intent.metadata["prompt_version"] = self.prompt_version
        if self.runtime.runtime_source:
            intent.metadata["rkllm_runtime"] = self.runtime.runtime_source

        if intent.intent_type in {IntentType.UNKNOWN, IntentType.REJECTED}:
            self.logger.info(
                "RKLLM backend 返回受控非执行意图: type=%s reason=%s",
                intent.intent_type.value,
                intent.rejection_reason or intent.metadata.get("downgraded_intent_type", "-"),
            )
        return intent

    def probe_prompt(self, prompt: str) -> Tuple[str, str]:
        return self.runtime.generate(prompt, prompt_version=self.prompt_version)

    def prewarm(self) -> None:
        reason = self.runtime.prewarm()
        if reason:
            self.logger.warning(
                "RKLLM backend 预热失败: reason=%s fallback_to_mock=%s",
                reason,
                self.config.fallback_to_mock,
            )
        else:
            self.logger.info("RKLLM backend 预热完成")

    def close(self) -> None:
        self.runtime.close()

    def _handle_backend_failure(
        self,
        *,
        text: str,
        dialog_state: Optional[DialogState],
        reason: str,
        raw_output: str = "",
    ) -> SemanticIntent:
        self.logger.warning(
            "RKLLM backend 不可用或输出非法: reason=%s fallback_to_mock=%s",
            reason,
            self.config.fallback_to_mock,
        )

        if self.config.fallback_to_mock:
            fallback_intent = self.mock_fallback.infer_intent(text, dialog_state=dialog_state)
            return self._wrap_mock_fallback_intent(
                fallback_intent,
                reason=reason,
                raw_output=raw_output,
            )

        metadata = {
            "backend_error_reason": reason,
            "prompt_profile": self.prompt_profile,
            "prompt_version": self.prompt_version,
        }
        if self.runtime.runtime_source:
            metadata["rkllm_runtime"] = self.runtime.runtime_source
        if raw_output:
            metadata["llm_output_preview"] = raw_output[:200]
        return SemanticIntent(
            intent_type=IntentType.UNKNOWN,
            confidence=0.0,
            source_text=text,
            metadata=metadata,
            backend=self.backend_name,
        )

    def _wrap_mock_fallback_intent(
        self,
        fallback_intent: SemanticIntent,
        *,
        reason: str,
        raw_output: str,
    ) -> SemanticIntent:
        metadata = dict(fallback_intent.metadata or {})
        metadata["backend_error_reason"] = reason
        metadata["backend_fallback"] = "mock"
        metadata["prompt_profile"] = self.prompt_profile
        metadata["prompt_version"] = self.prompt_version
        if self.runtime.runtime_source:
            metadata["rkllm_runtime"] = self.runtime.runtime_source
        if raw_output:
            metadata["llm_output_preview"] = raw_output[:200]
        return SemanticIntent(
            intent_type=fallback_intent.intent_type,
            target_mode=fallback_intent.target_mode,
            camera_action=fallback_intent.camera_action,
            reply_text=fallback_intent.reply_text,
            confidence=fallback_intent.confidence,
            source_text=fallback_intent.source_text,
            metadata=metadata,
            backend="rkllm(mock_fallback)",
            rejection_reason=fallback_intent.rejection_reason,
        )
