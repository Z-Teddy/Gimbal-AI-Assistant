#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : chat_backend.py
@Author  : Z-Teddy
@Brief   : 自由对话 backend 抽象与实现
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import logging
import re
import shutil
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from app.dialog.profile import build_capability_reply, build_identity_reply
from app.llm.chat_prompts import (
    CHAT_PROMPT_VERSION,
    build_dialogue_prompt,
    get_dialogue_prompt_version,
)
from app.llm.llama_cpp_backend import LlamaCppBackendConfig
from app.llm.parser import normalize_text
from app.llm.rkllm_backend import RKLLMBackendConfig, RKLLMRuntimeSession


@dataclass(frozen=True)
class DialogueBackendResult:
    text: str
    source: str
    metadata: Dict[str, Any] = field(default_factory=dict)


class DialogueBackend(ABC):
    def __init__(self, *, backend_name: str):
        self.backend_name = backend_name

    @abstractmethod
    def generate_reply(
        self,
        text: str,
        *,
        history_turns: Iterable[Any],
        runtime_snapshot: Dict[str, Any],
    ) -> DialogueBackendResult:
        """生成对话回复。"""

    def prewarm(self) -> None:
        return None


def _strip_code_fence(text: str) -> str:
    stripped = str(text or "").strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def sanitize_dialogue_output(text: str) -> str:
    """尽量把模型的回答正文从 prompt echo 中剥离出来。"""

    candidate = _strip_code_fence(text)
    if not candidate:
        return ""

    turn_marker_pattern = re.compile(
        r"(?:^|[\r\n\t ]+)(?:用户|USER|User|输入|SOURCE_TEXT)\s*[:：]"
    )
    first_turn_marker = turn_marker_pattern.search(candidate)
    if first_turn_marker is not None and first_turn_marker.start() > 0:
        candidate = candidate[: first_turn_marker.start()]

    for marker in (
        "助手回复:",
        "助手回复：",
        "ASSISTANT_REPLY:",
        "助手:",
        "助手：",
        "Assistant:",
        "assistant:",
    ):
        if marker in candidate:
            candidate = candidate.rsplit(marker, 1)[-1]

    candidate = turn_marker_pattern.split(candidate, maxsplit=1)[0]

    candidate = (
        candidate.replace("\ufeff", "")
        .replace("\ufffd", "")
        .replace("\x00", "")
    )
    candidate = re.sub(r"[\r\n\t]+", " ", candidate)
    candidate = re.sub(r"\s{2,}", " ", candidate)
    candidate = candidate.strip().strip('"').strip("'").strip()
    candidate = candidate.lstrip(" ,，。:：;；!-_")
    return candidate


class MockDialogueBackend(DialogueBackend):
    """规则型 mock 对话 backend。"""

    def __init__(self):
        super().__init__(backend_name="mock")

    def generate_reply(
        self,
        text: str,
        *,
        history_turns: Iterable[Any],
        runtime_snapshot: Dict[str, Any],
    ) -> DialogueBackendResult:
        del history_turns
        normalized = normalize_text(text)
        snapshot = dict(runtime_snapshot or {})
        if not normalized:
            reply = "这句我没有听清，可以再说一遍。"
        elif "你是谁" in normalized or "介绍" in normalized:
            reply = build_identity_reply()
        elif any(phrase in normalized for phrase in ("你能做什么", "你会做什么", "你可以做什么", "你都会什么")):
            reply = build_capability_reply()
        elif "陪我聊聊" in normalized or "聊天" in normalized or "聊聊" in normalized:
            reply = "可以，我们先从简单一点的话题开始。你也可以直接问我现在的状态，或者给我一个控制指令。"
        elif "天气" in normalized:
            reply = "我目前这条本地对话链路还没有接入实时天气数据，不过我们可以继续聊设备状态或者控制动作。"
        elif "看到什么" in normalized:
            if snapshot.get("camera_enabled") is False:
                reply = "摄像头现在是关闭的，所以我暂时看不到画面内容。"
            elif snapshot.get("target_visible") is True:
                reply = "我当前检测到目标了，所以视觉链路是有结果的。"
            elif snapshot.get("target_visible") is False:
                reply = "摄像头虽然在工作，但我当前还没有稳定看到目标。"
            else:
                reply = "我现在还没有足够稳定的视觉结果，没法认真描述眼前内容。"
        elif "为什么" in normalized and "没动" in normalized:
            hold_reason = str(snapshot.get("hold_reason", "") or "").strip()
            mode = str(snapshot.get("mode", "") or "").strip().lower()
            if hold_reason:
                reply = hold_reason
            elif mode == "hold":
                reply = "我现在处于暂停待命状态，所以没有继续动作。"
            elif snapshot.get("camera_enabled") is False:
                reply = "摄像头当前是关闭的，这会影响我继续感知和动作。"
            else:
                reply = "我刚才没有动作，可能是因为当前没有触发新的控制意图，或者视觉链路没有稳定目标。"
        else:
            reply = "我已经进入自由对话实验路径了。现在这一版先提供安全的文本回复，不会直接把聊天内容变成硬件动作。"

        return DialogueBackendResult(
            text=reply,
            source="dialogue:mock",
            metadata={"backend": "mock"},
        )


class LlamaCppDialogueBackend(DialogueBackend):
    """llama.cpp 对话 backend，只作为开发/测试选项。"""

    def __init__(
        self,
        *,
        config: LlamaCppBackendConfig,
        logger: Optional[logging.Logger] = None,
    ):
        super().__init__(backend_name="llama_cpp")
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.mock_fallback = MockDialogueBackend()

    def generate_reply(
        self,
        text: str,
        *,
        history_turns: Iterable[Any],
        runtime_snapshot: Dict[str, Any],
    ) -> DialogueBackendResult:
        prompt = build_dialogue_prompt(
            text,
            history_turns=history_turns,
            runtime_snapshot=runtime_snapshot,
        )
        output_text, error_reason = self._run_llama_cli(prompt)
        if error_reason:
            return self._handle_backend_failure(
                text=text,
                history_turns=history_turns,
                runtime_snapshot=runtime_snapshot,
                reason=error_reason,
                raw_output=output_text,
            )

        reply_text = sanitize_dialogue_output(output_text)
        if not reply_text:
            return self._handle_backend_failure(
                text=text,
                history_turns=history_turns,
                runtime_snapshot=runtime_snapshot,
                reason="llama_cpp_empty_reply",
                raw_output=output_text,
            )

        self.logger.info(
            "llama.cpp 对话 backend 调用成功: prompt_version=%s output_chars=%s",
            CHAT_PROMPT_VERSION,
            len(reply_text),
        )
        return DialogueBackendResult(
            text=reply_text,
            source="dialogue:llama_cpp",
            metadata={"backend": "llama_cpp"},
        )

    def _run_llama_cli(self, prompt: str):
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
                    "llama.cpp 对话 backend 返回非零退出码: code=%s stderr=%s",
                    completed.returncode,
                    stderr,
                )
            return stdout, f"llama_cpp_exit_code_{completed.returncode}"

        if not stdout:
            return "", "llama_cpp_empty_output"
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
        history_turns: Iterable[Any],
        runtime_snapshot: Dict[str, Any],
        reason: str,
        raw_output: str = "",
    ) -> DialogueBackendResult:
        self.logger.warning(
            "llama.cpp 对话 backend 不可用或输出非法: reason=%s fallback_to_mock=%s",
            reason,
            self.config.fallback_to_mock,
        )

        if self.config.fallback_to_mock:
            fallback_result = self.mock_fallback.generate_reply(
                text,
                history_turns=history_turns,
                runtime_snapshot=runtime_snapshot,
            )
            metadata = dict(fallback_result.metadata or {})
            metadata["backend_error_reason"] = reason
            if raw_output:
                metadata["llm_output_preview"] = raw_output[:200]
            return DialogueBackendResult(
                text=fallback_result.text,
                source="dialogue:llama_cpp(mock_fallback)",
                metadata=metadata,
            )

        metadata = {"backend": "llama_cpp", "backend_error_reason": reason}
        if raw_output:
            metadata["llm_output_preview"] = raw_output[:200]
        return DialogueBackendResult(
            text="我这边的本地对话后端暂时不可用，稍后再试一次会更稳妥。",
            source="dialogue:llama_cpp",
            metadata=metadata,
        )


class RKLLMDialogueBackend(DialogueBackend):
    """RKLLM 对话 backend，作为自由对话的最终板端目标。"""

    def __init__(
        self,
        *,
        config: RKLLMBackendConfig,
        logger: Optional[logging.Logger] = None,
    ):
        super().__init__(backend_name="rkllm")
        self.config = config
        self.logger = logger or logging.getLogger(__name__)
        self.prompt_profile = config.resolved_prompt_profile
        self.prompt_version = get_dialogue_prompt_version(self.prompt_profile)
        self.mock_fallback = MockDialogueBackend()
        self.runtime = RKLLMRuntimeSession(config=config, logger=self.logger)

    def generate_reply(
        self,
        text: str,
        *,
        history_turns: Iterable[Any],
        runtime_snapshot: Dict[str, Any],
    ) -> DialogueBackendResult:
        prompt = build_dialogue_prompt(
            text,
            history_turns=history_turns,
            runtime_snapshot=runtime_snapshot,
            prompt_profile=self.prompt_profile,
        )
        output_text, error_reason = self.runtime.generate(
            prompt,
            prompt_version=self.prompt_version,
        )
        if error_reason:
            return self._handle_backend_failure(
                text=text,
                history_turns=history_turns,
                runtime_snapshot=runtime_snapshot,
                reason=error_reason,
                raw_output=output_text,
            )

        reply_text = sanitize_dialogue_output(output_text)
        if not reply_text:
            return self._handle_backend_failure(
                text=text,
                history_turns=history_turns,
                runtime_snapshot=runtime_snapshot,
                reason="rkllm_empty_reply",
                raw_output=output_text,
            )

        return DialogueBackendResult(
            text=reply_text,
            source="dialogue:rkllm",
            metadata={
                "backend": "rkllm",
                "prompt_profile": self.prompt_profile,
                "prompt_version": self.prompt_version,
            },
        )

    def prewarm(self) -> None:
        reason = self.runtime.prewarm()
        if reason:
            self.logger.warning(
                "RKLLM 对话 backend 预热失败: reason=%s fallback_to_mock=%s",
                reason,
                self.config.fallback_to_mock,
            )
        else:
            self.logger.info("RKLLM 对话 backend 预热完成")

    def close(self) -> None:
        self.runtime.close()

    def _handle_backend_failure(
        self,
        *,
        text: str,
        history_turns: Iterable[Any],
        runtime_snapshot: Dict[str, Any],
        reason: str,
        raw_output: str = "",
    ) -> DialogueBackendResult:
        self.logger.warning(
            "RKLLM 对话 backend 不可用或输出非法: reason=%s fallback_to_mock=%s",
            reason,
            self.config.fallback_to_mock,
        )

        if self.config.fallback_to_mock:
            fallback_result = self.mock_fallback.generate_reply(
                text,
                history_turns=history_turns,
                runtime_snapshot=runtime_snapshot,
            )
            metadata = dict(fallback_result.metadata or {})
            metadata["backend_error_reason"] = reason
            metadata["prompt_profile"] = self.prompt_profile
            metadata["prompt_version"] = self.prompt_version
            if self.runtime.runtime_source:
                metadata["rkllm_runtime"] = self.runtime.runtime_source
            if raw_output:
                metadata["llm_output_preview"] = raw_output[:200]
            return DialogueBackendResult(
                text=fallback_result.text,
                source="dialogue:rkllm(mock_fallback)",
                metadata=metadata,
            )

        metadata = {
            "backend": "rkllm",
            "backend_error_reason": reason,
            "prompt_profile": self.prompt_profile,
            "prompt_version": self.prompt_version,
        }
        if self.runtime.runtime_source:
            metadata["rkllm_runtime"] = self.runtime.runtime_source
        if raw_output:
            metadata["llm_output_preview"] = raw_output[:200]
        return DialogueBackendResult(
            text="我这边的本地 RKLLM 对话后端暂时不可用，现在还不能稳定回复这一句。",
            source="dialogue:rkllm",
            metadata=metadata,
        )
