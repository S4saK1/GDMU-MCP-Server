"""测试：CLI 冒烟脚本（Commit 5 Task 5）。"""

import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "copilot_check.py"


def test_copilot_check_fixture_mode():
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), "--fixture"],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    for label in ("Student:", "Major:", "Courses:", "Credits:", "Decision:", "Risk:"):
        assert label in out, f"missing {label!r} in output:\n{out}"
    assert "护理学" in out
    assert "FAIL" in out or "PASS" in out


def test_academic_copilot_cli_status():
    """7.5：academic_copilot.py status 输出人类可读的六要素。"""
    proc = subprocess.run(
        [sys.executable, str(_REPO / "scripts" / "academic_copilot.py"), "status", "--fixture"],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    for label in ("毕业状态:", "完成度:", "风险:", "缺口:"):
        assert label in out, f"missing {label!r} in output:\n{out}"
    assert "❌" in out or "✅" in out
    assert "%" in out
