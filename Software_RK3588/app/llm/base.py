#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : base.py
@Author  : Z-Teddy
@Brief   : v5.0 语义理解后端抽象基类
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from app.dialog.state import DialogState
from app.llm.schema import SemanticIntent


@dataclass(frozen=True)
class SemanticBackendOptions:
    """语义后端运行选项。"""

    allow_status_query: bool = False
    reject_unknown: bool = True


class SemanticBackend(ABC):
    """未来真实 LLM / mock 语义理解后端的统一抽象。"""

    def __init__(
        self,
        *,
        backend_name: str,
        options: Optional[SemanticBackendOptions] = None,
    ):
        self.backend_name = backend_name
        self.options = options or SemanticBackendOptions()

    @abstractmethod
    def infer_intent(
        self,
        text: str,
        *,
        dialog_state: Optional[DialogState] = None,
    ) -> SemanticIntent:
        """将输入文本收敛为受控结构化 intent。"""

    def prewarm(self) -> None:
        """可选预热钩子，默认不做任何事。"""
        return None
