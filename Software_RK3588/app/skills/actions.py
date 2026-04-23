#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : actions.py
@Author  : Z-Teddy
@Brief   : v5.0 受控 skill action schema
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional

from app.voice.command_parser import VoiceCommand


class SkillActionType(str, Enum):
    SET_MODE = "SET_MODE"
    CAMERA_CONTROL = "CAMERA_CONTROL"
    QUERY_STATUS = "QUERY_STATUS"
    NOOP = "NOOP"


@dataclass(frozen=True)
class SkillAction:
    action_type: SkillActionType = SkillActionType.NOOP
    voice_command: Optional[VoiceCommand] = None
    runtime_action: str = "noop"
    reply_text: str = ""
    detail: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        command_value = self.voice_command.value if self.voice_command is not None else "-"
        return (
            "SkillAction("
            f"type={self.action_type.value}, "
            f"voice_command={command_value}, "
            f"runtime_action={self.runtime_action}, "
            f"detail={self.detail!r}"
            ")"
        )


@dataclass(frozen=True)
class SkillRouteResult:
    accepted: bool = False
    intent_type: str = ""
    action: SkillAction = field(default_factory=SkillAction)
    reason: str = ""

    def __str__(self) -> str:
        return (
            "SkillRouteResult("
            f"accepted={self.accepted}, "
            f"intent_type={self.intent_type}, "
            f"reason={self.reason!r}, "
            f"action={self.action}"
            ")"
        )
