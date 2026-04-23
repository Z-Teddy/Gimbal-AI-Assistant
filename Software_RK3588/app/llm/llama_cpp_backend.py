#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : llama_cpp_backend.py
@Author  : Z-Teddy
@Brief   : v5.0 llama.cpp 开发验证版语义后端
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from app.dialog.state import DialogState
from app.llm.base import SemanticBackend, SemanticBackendOptions
from app.llm.json_parser import parse_semantic_json_output
from app.llm.mock_backend import MockSemanticBackend
from app.llm.prompts import PROMPT_VERSION, build_semantic_json_prompt
from app.llm.schema import IntentType, SemanticIntent


@dataclass(frozen=True)
class LlamaCppBackendConfig:
    enabled: bool = False
    executable: str = ""
    model_path: str = ""
    max_tokens: int = 96
    temperature: float = 0.0
    timeout_sec: float = 8.0
    prompt_via_stdin: bool = False
    extra_args: Tuple[str, ...] = ()
    fallback_to_mock: bool = True

    @classmethod
    def from_settings(cls, settings: Optional[Dict[str, object]]) -> "LlamaCppBackendConfig":
        cfg = dict(settings or {})
        extra_args = cfg.get("extra_args", [])
        if not isinstance(extra_args, list):
            extra_args = []
        return cls(
            enabled=bool(cfg.get("enabled", False)),
            executable=str(cfg.get("executable", "")).strip(),
            model_path=str(cfg.get("model_path", "")).strip(),
            max_tokens=max(1, int(cfg.get("max_tokens", 96))),
            temperature=max(0.0, float(cfg.get("temperature", 0.0))),
            timeout_sec=max(0.1, float(cfg.get("timeout_sec", 8.0))),
            prompt_via_stdin=bool(cfg.get("prompt_via_stdin", False)),
            extra_args=tuple(str(item) for item in extra_args if str(item).strip()),
            fallback_to_mock=bool(cfg.get("fallback_to_mock", True)),
        )


class LlamaCppSemanticBackend(SemanticBackend):
    """
    通过 llama.cpp CLI 做最小真实 backend 验证。

    设计目标:
    - 继续只输出受控 SemanticIntent
    - 不允许绕过 schema / router / 旧主线程执行路径
    - llama.cpp 不可用或输出非法时，可显式记录并按配置退回 mock backend
    """

    def __init__(
        self,
        *,
        config: LlamaCppBackendConfig,
        options: Optional[SemanticBackendOptions] = None,
        logger: Optional[logging.Logger] = None,
    ):
        super().__init__(backend_name="llama_cpp", options=options)
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.mock_fallback = MockSemanticBackend(options=options)

    def infer_intent(
        self,
        text: str,
        *,
        dialog_state: Optional[DialogState] = None,
    ) -> SemanticIntent:
        prompt = build_semantic_json_prompt(
            text,
            allow_status_query=self.options.allow_status_query,
        )
        output_text, error_reason = self._run_llama_cli(prompt)

        if error_reason:
            return self._handle_backend_failure(
                text=text,
                dialog_state=dialog_state,
                reason=error_reason,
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
                reason=f"llama_cpp_output_parse_failed:{parse_error}",
                raw_output=output_text,
            )

        if intent.intent_type in {IntentType.UNKNOWN, IntentType.REJECTED}:
            self.logger.info(
                "llama.cpp backend 返回受控非执行意图: type=%s reason=%s",
                intent.intent_type.value,
                intent.rejection_reason or intent.metadata.get("downgraded_intent_type", "-"),
            )
        return intent

    def _run_llama_cli(self, prompt: str) -> Tuple[str, str]:
        if not self.config.enabled:
            return "", "llama_cpp_disabled"

        executable = self._resolve_executable(self.config.executable)
        if executable is None:
            return "", "llama_cpp_executable_not_found"

        if not self.config.model_path:
            return "", "llama_cpp_model_path_missing"

        model_path = Path(self.config.model_path)
        if not model_path.exists():
            return "", "llama_cpp_model_path_not_found"

        command = [
            executable,
            "-m",
            str(model_path),
            "-n",
            str(self.config.max_tokens),
            "--temp",
            f"{self.config.temperature:.3f}",
            *self.config.extra_args,
        ]

        run_kwargs = {
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "capture_output": True,
            "timeout": self.config.timeout_sec,
            "check": False,
        }
        if self.config.prompt_via_stdin:
            run_kwargs["input"] = prompt
        else:
            command.extend(["-p", prompt])

        try:
            completed = subprocess.run(command, **run_kwargs)
        except subprocess.TimeoutExpired:
            return "", "llama_cpp_timeout"
        except OSError as exc:
            return "", f"llama_cpp_launch_failed:{exc.__class__.__name__}"

        stdout = (completed.stdout or "").strip()
        stderr = (completed.stderr or "").strip()

        if completed.returncode != 0:
            if stderr:
                self.logger.warning(
                    "llama.cpp CLI 返回非零退出码: code=%s stderr=%s",
                    completed.returncode,
                    stderr,
                )
            return stdout, f"llama_cpp_exit_code_{completed.returncode}"

        if not stdout:
            return "", "llama_cpp_empty_output"

        self.logger.info(
            "llama.cpp CLI 调用成功: prompt_version=%s output_chars=%s",
            PROMPT_VERSION,
            len(stdout),
        )
        return stdout, ""

    def _resolve_executable(self, executable: str) -> Optional[str]:
        if not executable:
            return None

        candidate = Path(executable)
        if candidate.is_file():
            return str(candidate)

        return shutil.which(executable)

    def _handle_backend_failure(
        self,
        *,
        text: str,
        dialog_state: Optional[DialogState],
        reason: str,
        raw_output: str = "",
    ) -> SemanticIntent:
        self.logger.warning(
            "llama.cpp backend 不可用或输出非法: reason=%s fallback_to_mock=%s",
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
            "prompt_version": PROMPT_VERSION,
        }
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
        metadata["prompt_version"] = PROMPT_VERSION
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
            backend="llama_cpp(mock_fallback)",
            rejection_reason=fallback_intent.rejection_reason,
        )
