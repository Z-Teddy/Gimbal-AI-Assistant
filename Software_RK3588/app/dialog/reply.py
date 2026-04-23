#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : reply.py
@Author  : Z-Teddy
@Brief   : 自由对话回复对象
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass(frozen=True)
class DialogueReply:
    """统一封装 reply-only 对话输出。"""

    text: str
    source: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

