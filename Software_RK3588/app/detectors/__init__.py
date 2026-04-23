"""
@File    : __init__.py
@Author  : Z-Teddy
@Brief   : detector 工厂与导出入口
@Repo    : https://github.com/Z-Teddy/Gimbal-AI-Assistant
"""

from app.detectors.base import BaseDetector, DetectionResult
from app.detectors.haar_detector import HaarFaceDetector


def create_detector(settings) -> BaseDetector:
    detector_cfg = settings.get("detector", {})
    detector_type = str(detector_cfg.get("type", "haar_face")).strip()

    if detector_type == "haar_face":
        return HaarFaceDetector()
    if detector_type == "retinaface":
        from app.detectors.rknn_retinaface import RetinaFaceRKNNDetector

        return RetinaFaceRKNNDetector(settings)

    raise ValueError(f"不支持的 detector.type: {detector_type}")


__all__ = [
    "BaseDetector",
    "DetectionResult",
    "HaarFaceDetector",
    "create_detector",
]
