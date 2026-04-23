#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : mock_backend.py
@Author  : Z-Teddy
@Brief   : v5.0 第一阶段 mock / rule-based 语义理解后端
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from dataclasses import dataclass
from typing import Dict, List, Optional

from app.dialog.state import DialogState
from app.llm.base import SemanticBackend, SemanticBackendOptions
from app.llm.parser import find_matches, normalize_text
from app.llm.schema import CameraAction, IntentType, SemanticIntent, TargetMode


@dataclass(frozen=True)
class _IntentCandidate:
    intent_type: IntentType
    target_mode: Optional[TargetMode] = None
    camera_action: Optional[CameraAction] = None
    confidence: float = 0.0
    matched_phrases: tuple = ()
    reply_text: str = ""
    metadata: Optional[Dict[str, object]] = None


class MockSemanticBackend(SemanticBackend):
    """
    使用规则与模板完成第一阶段语义映射。

    设计上刻意偏保守：
    - 更优先覆盖“自然语言短句”，而不是穷举复刻旧命令词
    - 过短、过泛的 legacy 关键词尽量留给 strict/fallback 路径
    - 冲突输入宁可 REJECTED，也不冒险执行
    """

    _OPEN_CAMERA_PHRASES = (
        "打开摄像头",
        "开启摄像头",
        "把摄像头打开",
        "把摄像头开启",
        "把摄像头开了",
    )
    _CLOSE_CAMERA_PHRASES = (
        "关闭摄像头",
        "关掉摄像头",
        "把摄像头关闭",
        "把摄像头关掉",
        "把摄像头关了",
    )
    _TRACK_PHRASES = (
        "你看着我",
        "看着我",
        "跟着我",
        "开始跟着我",
        "跟住我",
        "盯着我",
        "开始跟踪",
        "开始追踪",
        "跟踪目标",
    )
    _NEGATIVE_TRACK_PHRASES = (
        "不要跟着我",
        "不要跟着我了",
        "不要跟着我们",
        "不要跟着我们了",
        "不要再跟着我",
        "不要再跟着我们",
        "别跟着我",
        "别跟着我了",
        "别跟着我们",
        "别跟着我们了",
        "先别跟着我",
        "先别跟着我们",
        "先别跟着了",
        "不要再跟踪",
        "不要再跟踪了",
        "不要再追踪",
        "不要再追踪了",
        "别再跟踪",
        "别再跟踪了",
        "别再追踪",
        "别再追踪了",
        "停止跟踪",
        "停止追踪",
    )
    _TRACK_NEGATION_PREFIXES = (
        "不",
        "别",
        "先别",
        "不要",
        "先不要",
        "不要再",
        "别再",
        "停止",
    )
    _HOLD_PHRASES = (
        *_NEGATIVE_TRACK_PHRASES,
        "别跟着了",
        "先别跟了",
        "别跟了",
        "先停一下",
        "停一下",
        "停一停",
        "别动了",
        "不要动了",
        "原地待着",
    )
    _SCAN_PHRASES = (
        "找不到人的话就扫描",
        "开始找人",
        "找人",
        "开始扫描",
        "搜索目标",
    )
    _RETURN_HOME_PHRASES = (
        "回到中间待着",
        "回到中间位置",
        "回到中间",
        "回中间",
        "回到中位",
        "回到原位",
    )
    _STATUS_ACTIVITY_PHRASES = (
        "你现在在干嘛",
        "现在在干嘛",
        "你现在在干什么",
        "现在在干什么",
        "你现在在做什么",
        "现在在做什么",
        "你在干什么",
        "你现在在忙什么",
        "现在在忙什么",
    )
    _STATUS_MODE_PHRASES = (
        "现在是什么模式",
        "当前是什么模式",
        "现在什么模式",
        "当前模式",
        "现在是跟随模式吗",
    )
    _STATUS_CAMERA_PHRASES = (
        "摄像头开了吗",
        "摄像头打开了吗",
        "摄像头开着吗",
        "相机开了吗",
        "相机开着吗",
    )
    _STATUS_TARGET_PHRASES = (
        "你有看到我吗",
        "看到我了吗",
        "现在看到我了吗",
        "有看到目标吗",
        "看到目标了吗",
    )
    _STATUS_HOLD_REASON_PHRASES = (
        "你为什么停下来了",
        "为什么停下来了",
        "为什么不跟着我了",
        "为什么停住了",
        "为什么不动了",
    )
    _STATUS_OVERVIEW_PHRASES = (
        "现在什么状态",
        "当前什么状态",
        "你现在什么状态",
    )

    def __init__(self, *, options: Optional[SemanticBackendOptions] = None):
        super().__init__(backend_name="mock", options=options)

    def infer_intent(
        self,
        text: str,
        *,
        dialog_state: Optional[DialogState] = None,
    ) -> SemanticIntent:
        normalized = normalize_text(text)
        if len(normalized) < 2:
            return self._unknown_intent(text, normalized)

        direct_intent = self._match_explicit_return_home_wait(text, normalized)
        if direct_intent is not None:
            return direct_intent

        candidates: List[_IntentCandidate] = []
        candidates.extend(self._match_camera_candidates(normalized))
        candidates.extend(self._match_mode_candidates(normalized))
        candidates.extend(self._match_status_candidates(normalized))

        if not candidates:
            return self._unknown_intent(text, normalized)

        distinct_actions = {
            (
                candidate.intent_type,
                candidate.target_mode,
                candidate.camera_action,
            )
            for candidate in candidates
        }
        if len(distinct_actions) > 1:
            return self._rejected_intent(
                text,
                normalized,
                reason="multiple_conflicting_candidates",
                candidates=candidates,
            )

        best = max(candidates, key=lambda item: item.confidence)
        metadata = dict(best.metadata or {})
        metadata["matched_phrases"] = list(best.matched_phrases)
        if dialog_state is not None and dialog_state.last_text:
            metadata["previous_text"] = dialog_state.last_text

        return SemanticIntent(
            intent_type=best.intent_type,
            target_mode=best.target_mode,
            camera_action=best.camera_action,
            reply_text=best.reply_text,
            confidence=best.confidence,
            source_text=text,
            metadata=metadata,
            backend=self.backend_name,
        )

    def _match_explicit_return_home_wait(
        self,
        text: str,
        normalized: str,
    ) -> Optional[SemanticIntent]:
        if "回到中间待着" not in normalized:
            return None

        return SemanticIntent(
            intent_type=IntentType.SET_MODE,
            target_mode=TargetMode.RETURN_HOME,
            reply_text="收到，回到中间位置待命。",
            confidence=0.97,
            source_text=text,
            metadata={
                "matched_phrases": ["回到中间待着"],
                "wait_after_home": True,
            },
            backend=self.backend_name,
        )

    def _match_camera_candidates(self, normalized: str) -> List[_IntentCandidate]:
        candidates: List[_IntentCandidate] = []
        close_matches = find_matches(normalized, self._CLOSE_CAMERA_PHRASES)
        open_matches = find_matches(normalized, self._OPEN_CAMERA_PHRASES)

        if "摄像头" in normalized and not close_matches and ("关闭" in normalized or "关掉" in normalized):
            close_matches = ("摄像头+关闭",)
        if "摄像头" in normalized and not open_matches and ("打开" in normalized or "开启" in normalized):
            open_matches = ("摄像头+打开",)

        if close_matches:
            candidates.append(
                _IntentCandidate(
                    intent_type=IntentType.CAMERA_CONTROL,
                    camera_action=CameraAction.CLOSE,
                    confidence=0.96,
                    matched_phrases=close_matches,
                    reply_text="收到，关闭摄像头。",
                )
            )
        if open_matches:
            candidates.append(
                _IntentCandidate(
                    intent_type=IntentType.CAMERA_CONTROL,
                    camera_action=CameraAction.OPEN,
                    confidence=0.96,
                    matched_phrases=open_matches,
                    reply_text="收到，打开摄像头。",
                )
            )
        return candidates

    def _match_mode_candidates(self, normalized: str) -> List[_IntentCandidate]:
        candidates: List[_IntentCandidate] = []

        hold_matches = find_matches(normalized, self._HOLD_PHRASES)
        if hold_matches:
            candidates.append(
                _IntentCandidate(
                    intent_type=IntentType.SET_MODE,
                    target_mode=TargetMode.HOLD,
                    confidence=0.92,
                    matched_phrases=hold_matches,
                    reply_text="收到，先停在当前状态。",
                )
            )

        scan_matches = find_matches(normalized, self._SCAN_PHRASES)
        if scan_matches:
            metadata = {}
            if "找不到人" in normalized:
                metadata["conditional"] = "if_no_target"
            candidates.append(
                _IntentCandidate(
                    intent_type=IntentType.SET_MODE,
                    target_mode=TargetMode.SCAN,
                    confidence=0.90,
                    matched_phrases=scan_matches,
                    reply_text="收到，切到扫描模式。",
                    metadata=metadata,
                )
            )

        home_matches = find_matches(normalized, self._RETURN_HOME_PHRASES)
        if home_matches:
            candidates.append(
                _IntentCandidate(
                    intent_type=IntentType.SET_MODE,
                    target_mode=TargetMode.RETURN_HOME,
                    confidence=0.93,
                    matched_phrases=home_matches,
                    reply_text="收到，回到中间位置。",
                )
            )

        conservative_track_matches = find_matches(
            normalized,
            self._TRACK_PHRASES,
            forbidden_prefixes=self._TRACK_NEGATION_PREFIXES,
            forbidden_following_chars="们",
        )
        if conservative_track_matches:
            candidates.append(
                _IntentCandidate(
                    intent_type=IntentType.SET_MODE,
                    target_mode=TargetMode.TRACK,
                    confidence=0.90,
                    matched_phrases=conservative_track_matches,
                    reply_text="收到，开始跟随目标。",
                )
            )

        return candidates

    def _match_status_candidates(self, normalized: str) -> List[_IntentCandidate]:
        if not self.options.allow_status_query:
            return []

        query_specs = (
            ("activity", self._STATUS_ACTIVITY_PHRASES, 0.78),
            ("mode", self._STATUS_MODE_PHRASES, 0.80),
            ("camera", self._STATUS_CAMERA_PHRASES, 0.80),
            ("target_visibility", self._STATUS_TARGET_PHRASES, 0.76),
            ("hold_reason", self._STATUS_HOLD_REASON_PHRASES, 0.76),
            ("overview", self._STATUS_OVERVIEW_PHRASES, 0.72),
        )

        candidates: List[_IntentCandidate] = []
        for query_target, phrases, confidence in query_specs:
            matches = find_matches(normalized, phrases)
            if not matches:
                continue
            candidates.append(
                _IntentCandidate(
                    intent_type=IntentType.QUERY_STATUS,
                    confidence=confidence,
                    matched_phrases=matches,
                    reply_text="",
                    metadata={"query_target": query_target},
                )
            )
        return candidates

    def _unknown_intent(self, text: str, normalized: str) -> SemanticIntent:
        return SemanticIntent(
            intent_type=IntentType.UNKNOWN,
            reply_text="未识别到可执行控制意图，本次不执行动作。",
            confidence=0.0,
            source_text=text,
            metadata={"normalized_text": normalized},
            backend=self.backend_name,
        )

    def _rejected_intent(
        self,
        text: str,
        normalized: str,
        *,
        reason: str,
        candidates: List[_IntentCandidate],
    ) -> SemanticIntent:
        intent_type = IntentType.REJECTED if self.options.reject_unknown else IntentType.UNKNOWN
        return SemanticIntent(
            intent_type=intent_type,
            reply_text="检测到冲突或不安全语义，本次不执行动作。",
            confidence=0.0,
            source_text=text,
            metadata={
                "normalized_text": normalized,
                "candidates": [
                    {
                        "intent_type": candidate.intent_type.value,
                        "target_mode": candidate.target_mode.value if candidate.target_mode else "",
                        "camera_action": candidate.camera_action.value if candidate.camera_action else "",
                        "matched_phrases": list(candidate.matched_phrases),
                    }
                    for candidate in candidates
                ],
            },
            backend=self.backend_name,
            rejection_reason=reason,
        )
