#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : router.py
@Author  : Z-Teddy
@Brief   : v5.0 skill router，将结构化 intent 映射为现有受控动作
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from app.llm.schema import CameraAction, IntentType, SemanticIntent, TargetMode
from app.skills.actions import SkillAction, SkillActionType, SkillRouteResult
from app.voice.command_parser import VoiceCommand
from app.voice.dispatcher import dispatch_command


class SkillRouter:
    """将 intent 收敛为当前主程序已支持的受控动作。"""

    _MODE_COMMAND_MAP = {
        TargetMode.TRACK: VoiceCommand.TRACK,
        TargetMode.HOLD: VoiceCommand.HOLD,
        TargetMode.SCAN: VoiceCommand.SCAN,
        TargetMode.RETURN_HOME: VoiceCommand.HOME,
    }

    _CAMERA_COMMAND_MAP = {
        CameraAction.OPEN: VoiceCommand.OPEN_CAMERA,
        CameraAction.CLOSE: VoiceCommand.CLOSE_CAMERA,
    }

    def route(self, intent: SemanticIntent) -> SkillRouteResult:
        if intent.intent_type == IntentType.SET_MODE:
            return self._route_mode(intent)

        if intent.intent_type == IntentType.CAMERA_CONTROL:
            return self._route_camera(intent)

        if intent.intent_type == IntentType.QUERY_STATUS:
            return SkillRouteResult(
                accepted=True,
                intent_type=intent.intent_type.value,
                action=SkillAction(
                    action_type=SkillActionType.QUERY_STATUS,
                    voice_command=None,
                    runtime_action="noop",
                    reply_text=intent.reply_text,
                    detail="query_status_placeholder_noop",
                    metadata={"placeholder": True},
                ),
                reason="query_status_placeholder_noop",
            )

        return SkillRouteResult(
            accepted=False,
            intent_type=intent.intent_type.value,
            action=SkillAction(
                action_type=SkillActionType.NOOP,
                runtime_action="noop",
                reply_text=intent.reply_text,
                detail=intent.rejection_reason or "no_routable_action",
            ),
            reason=intent.rejection_reason or "no_routable_action",
        )

    def _route_mode(self, intent: SemanticIntent) -> SkillRouteResult:
        voice_command = self._MODE_COMMAND_MAP.get(intent.target_mode)
        if voice_command is None:
            return SkillRouteResult(
                accepted=False,
                intent_type=intent.intent_type.value,
                action=SkillAction(
                    action_type=SkillActionType.NOOP,
                    runtime_action="noop",
                    reply_text=intent.reply_text,
                    detail="unsupported_target_mode",
                ),
                reason="unsupported_target_mode",
            )

        return SkillRouteResult(
            accepted=True,
            intent_type=intent.intent_type.value,
            action=SkillAction(
                action_type=SkillActionType.SET_MODE,
                voice_command=voice_command,
                runtime_action=dispatch_command(voice_command),
                reply_text=intent.reply_text,
                detail=f"route_mode:{intent.target_mode.value}",
                metadata={"target_mode": intent.target_mode.value},
            ),
            reason="mapped_to_existing_voice_mode_command",
        )

    def _route_camera(self, intent: SemanticIntent) -> SkillRouteResult:
        voice_command = self._CAMERA_COMMAND_MAP.get(intent.camera_action)
        if voice_command is None:
            return SkillRouteResult(
                accepted=False,
                intent_type=intent.intent_type.value,
                action=SkillAction(
                    action_type=SkillActionType.NOOP,
                    runtime_action="noop",
                    reply_text=intent.reply_text,
                    detail="unsupported_camera_action",
                ),
                reason="unsupported_camera_action",
            )

        return SkillRouteResult(
            accepted=True,
            intent_type=intent.intent_type.value,
            action=SkillAction(
                action_type=SkillActionType.CAMERA_CONTROL,
                voice_command=voice_command,
                runtime_action=dispatch_command(voice_command),
                reply_text=intent.reply_text,
                detail=f"route_camera:{intent.camera_action.value}",
                metadata={"camera_action": intent.camera_action.value},
            ),
            reason="mapped_to_existing_voice_camera_command",
        )
