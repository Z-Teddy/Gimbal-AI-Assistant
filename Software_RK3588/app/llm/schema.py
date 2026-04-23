#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : schema.py
@Author  : Z-Teddy
@Brief   : v5.0 结构化 intent schema
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class IntentType(str, Enum):
    SET_MODE = "SET_MODE"
    CAMERA_CONTROL = "CAMERA_CONTROL"
    QUERY_STATUS = "QUERY_STATUS"
    UNKNOWN = "UNKNOWN"
    REJECTED = "REJECTED"


class TargetMode(str, Enum):
    TRACK = "TRACK"
    HOLD = "HOLD"
    SCAN = "SCAN"
    RETURN_HOME = "RETURN_HOME"


class CameraAction(str, Enum):
    OPEN = "OPEN"
    CLOSE = "CLOSE"


@dataclass(frozen=True)
class SemanticIntent:
    """语义层统一输出对象。"""

    intent_type: IntentType = IntentType.UNKNOWN
    target_mode: Optional[TargetMode] = None
    camera_action: Optional[CameraAction] = None
    reply_text: str = ""
    confidence: float = 0.0
    source_text: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    backend: str = ""
    rejection_reason: str = ""

    def summary(self) -> str:
        parts = [f"type={self.intent_type.value}"]
        if self.target_mode is not None:
            parts.append(f"target_mode={self.target_mode.value}")
        if self.camera_action is not None:
            parts.append(f"camera_action={self.camera_action.value}")
        if self.reply_text:
            parts.append(f"reply={self.reply_text!r}")
        parts.append(f"confidence={self.confidence:.2f}")
        if self.backend:
            parts.append(f"backend={self.backend}")
        if self.rejection_reason:
            parts.append(f"reject={self.rejection_reason!r}")
        if self.metadata:
            parts.append(f"metadata={self.metadata}")
        return "SemanticIntent(" + ", ".join(parts) + ")"

    def __str__(self) -> str:
        return self.summary()
