#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : state.py
@Author  : Z-Teddy
@Brief   : v5.0 第一阶段极简对话状态
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

import time
from dataclasses import dataclass
from typing import Optional

from app.llm.schema import SemanticIntent


@dataclass
class DialogState:
    """只保留最近一条输入与解析结果，为未来多轮语境预留接口。"""

    last_text: str = ""
    last_intent: Optional[SemanticIntent] = None
    last_updated_at: float = 0.0

    def remember(
        self,
        text: str,
        intent: Optional[SemanticIntent],
        *,
        updated_at: float = None,
    ) -> None:
        self.last_text = text
        self.last_intent = intent
        self.last_updated_at = time.monotonic() if updated_at is None else float(updated_at)
