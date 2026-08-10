#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证发布启动脚本与 systemd 模板的配置透传行为。"""

import os
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUN_HEADLESS = ROOT / "scripts" / "run_headless.sh"
SERVICE_TEMPLATE = ROOT / "services" / "gimbal-ai.service"


class LaunchScriptsTest(unittest.TestCase):
    def _run_headless(self, *args: str, run_config: str = "") -> list[str]:
        env = dict(os.environ)
        env["PYTHON_BIN"] = "/bin/echo"
        env["GIMBAL_RKLLM_SYSTEM_CXX"] = "off"
        if run_config:
            env["RUN_CONFIG"] = run_config
        else:
            env.pop("RUN_CONFIG", None)
        completed = subprocess.run(
            ["bash", str(RUN_HEADLESS), *args],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        return completed.stdout.strip().split()

    def test_run_headless_uses_safe_default_config(self):
        self.assertEqual(
            self._run_headless(),
            ["main.py", "--headless", "--config", "configs/default.yaml"],
        )

    def test_run_headless_accepts_run_config_and_runtime_override(self):
        self.assertEqual(
            self._run_headless("--gui", run_config="configs/runtime_voice.yaml"),
            ["main.py", "--config", "configs/runtime_voice.yaml", "--gui"],
        )

    def test_explicit_config_wins_over_run_config(self):
        self.assertEqual(
            self._run_headless(
                "--config",
                "configs/runtime_tracking.yaml",
                run_config="configs/runtime_voice.yaml",
            ),
            [
                "main.py",
                "--headless",
                "--config",
                "configs/runtime_tracking.yaml",
            ],
        )

    def test_explicit_equals_config_wins_over_run_config(self):
        self.assertEqual(
            self._run_headless(
                "--config=configs/runtime_tracking.yaml",
                run_config="configs/runtime_voice.yaml",
            ),
            [
                "main.py",
                "--headless",
                "--config=configs/runtime_tracking.yaml",
            ],
        )

    def test_systemd_template_exposes_run_config(self):
        template = SERVICE_TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("Environment=RUN_CONFIG=configs/default.yaml", template)
        self.assertIn("scripts/run_headless.sh", template)


if __name__ == "__main__":
    unittest.main()
