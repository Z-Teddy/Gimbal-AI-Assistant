#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@File    : axis_compensation.py
@Author  : Z-Teddy
@Brief   : 云台轴向软件补偿，用于缓解 Y 轴舵机静摩擦/卡滞
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from __future__ import annotations

from dataclasses import dataclass


def _clamp(value: float, minimum: float, maximum: float) -> float:
    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value


@dataclass(frozen=True)
class YAxisCompensationConfig:
    enabled: bool = False
    persistent_error_px: float = 18.0
    persistent_frames: int = 4
    min_boost_px: float = 12.0
    max_boost_px: float = 36.0
    gain: float = 0.45
    soft_min_y_px: int = 0
    soft_max_y_px: int = 0

    @classmethod
    def from_serial_settings(
        cls,
        serial_settings,
        *,
        frame_height: int,
    ) -> "YAxisCompensationConfig":
        compensation = dict((serial_settings or {}).get("axis_compensation", {}) or {})
        y_axis = dict(compensation.get("y_axis", {}) or {})
        return cls(
            enabled=bool(y_axis.get("enabled", False)),
            persistent_error_px=max(0.0, float(y_axis.get("persistent_error_px", 18.0))),
            persistent_frames=max(1, int(y_axis.get("persistent_frames", 4))),
            min_boost_px=max(0.0, float(y_axis.get("min_boost_px", 12.0))),
            max_boost_px=max(0.0, float(y_axis.get("max_boost_px", 36.0))),
            gain=max(0.0, float(y_axis.get("gain", 0.45))),
            soft_min_y_px=max(0, int(y_axis.get("soft_min_y_px", 0))),
            soft_max_y_px=max(0, int(y_axis.get("soft_max_y_px", frame_height))),
        )


@dataclass(frozen=True)
class CompensationResult:
    x: int
    y: int
    original_y: int
    applied: bool
    boost_px: float
    persistent_frames: int


class YAxisCompensator:
    """只对 Y 轴做保守补偿，给下位机 PID 一个更有力的目标误差。"""

    def __init__(self, config: YAxisCompensationConfig, *, frame_height: int):
        self.config = config
        self.frame_height = max(1, int(frame_height))
        self.frame_center_y = self.frame_height / 2.0
        self._last_sign = 0
        self._same_dir_frames = 0

    def reset(self) -> None:
        self._last_sign = 0
        self._same_dir_frames = 0

    def apply(self, x: int, y: int, *, mode: str = "track") -> CompensationResult:
        soft_min = max(0.0, float(self.config.soft_min_y_px))
        soft_max = min(float(self.frame_height), float(self.config.soft_max_y_px or self.frame_height))
        if soft_max < soft_min:
            soft_min, soft_max = 0.0, float(self.frame_height)

        original_y = int(round(_clamp(float(y), soft_min, soft_max)))
        result = CompensationResult(
            x=int(x),
            y=original_y,
            original_y=original_y,
            applied=False,
            boost_px=0.0,
            persistent_frames=self._same_dir_frames,
        )

        if not self.config.enabled or str(mode or "").lower() != "track":
            self.reset()
            return result

        error = float(original_y) - self.frame_center_y
        if abs(error) < self.config.persistent_error_px:
            self.reset()
            return result

        sign = 1 if error > 0 else -1
        if sign == self._last_sign:
            self._same_dir_frames += 1
        else:
            self._last_sign = sign
            self._same_dir_frames = 1

        if self._same_dir_frames < self.config.persistent_frames:
            return CompensationResult(
                x=int(x),
                y=original_y,
                original_y=original_y,
                applied=False,
                boost_px=0.0,
                persistent_frames=self._same_dir_frames,
            )

        boost = max(self.config.min_boost_px, abs(error) * self.config.gain)
        boost = min(self.config.max_boost_px, boost)
        compensated_y = int(
            round(_clamp(float(original_y) + (sign * boost), soft_min, soft_max))
        )
        return CompensationResult(
            x=int(x),
            y=compensated_y,
            original_y=original_y,
            applied=(compensated_y != original_y),
            boost_px=float(compensated_y - original_y),
            persistent_frames=self._same_dir_frames,
        )


__all__ = [
    "CompensationResult",
    "YAxisCompensationConfig",
    "YAxisCompensator",
]
