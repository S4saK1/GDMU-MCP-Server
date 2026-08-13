"""Imported transcript 生成器（Commit 32）——从 fixture 学生档案确定性转换。

从 data/students/（FixtureStudentDataSource 输入）确定性生成
data/imports/students/<student_hash>.json（ImportedTranscriptDataSource 输入，
schema_version 1，见 docs/IMPORTED_TRANSCRIPT_SOURCE.md）：

    student_id          → student_hash
    courses             → completed_courses（字段逐字保留，顺序不变）
    + schema_version    → 1
    + credits_earned    → PASSED 课程学分之和（与快照推导同口径）
    + current_status    → ACTIVE

约束：
- **无敏感信息**：student_hash 为确定性脱敏哈希；不含姓名/明文学号；
- 课程/学分/成绩/学期全部取自 fixture，不编造；
- 重新运行产出逐字节相同的文件（无时间戳/随机）。

本脚本只生成导入数据文件；不触碰 registry / release / ADE。
"""

from __future__ import annotations

import json
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_FIXTURES = _REPO / "academic_copilot" / "data" / "students"
_OUT = _REPO / "academic_copilot" / "data" / "imports" / "students"


def _to_import(data: dict) -> dict:
    """fixture 档案 dict → schema v1 导入 dict（确定性映射）。"""
    courses = data.get("courses") or []
    return {
        "schema_version": 1,
        "student_hash": str(data.get("student_id") or ""),
        "major": str(data.get("major") or ""),
        "major_code": str(data.get("major_code") or ""),
        "grade": str(data.get("grade") or ""),
        "academic_year": str(data.get("academic_year") or ""),
        "credits_earned": round(
            sum(c["credits"] for c in courses if c.get("status") == "PASSED"), 2
        ),
        "current_status": "ACTIVE",
        "completed_courses": [
            {
                "course_id": str(c.get("course_id") or ""),
                "course_name": str(c.get("course_name") or ""),
                "credits": float(c.get("credits") or 0.0),
                "grade": c.get("grade"),
                "semester": c.get("semester"),
                "status": str(c.get("status") or "PASSED"),
            }
            for c in courses
        ],
    }


def main() -> int:
    _OUT.mkdir(parents=True, exist_ok=True)
    for path in sorted(_FIXTURES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("student_id"):
            continue
        out_path = _OUT / f"{data['student_id']}.json"
        text = (
            json.dumps(_to_import(data), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n"
        )
        out_path.write_text(text, encoding="utf-8")
        print(
            f"✅ {out_path.name}  courses={len(data.get('courses') or [])} "
            f"earned={_to_import(data)['credits_earned']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
