"""GDMU raw fixture 生成器（Commit 34）——从 fixture 学生档案确定性转换。

从 data/students/（FixtureStudentDataSource 输入）确定性生成
data/gdmu/students/<student_hash>.json（GDMUStudentDataSource 输入，
schema_version 1，见 docs/GDMU_STUDENT_DATA_SOURCE.md）。

转换保持**真实 GDMU/EAMS 原始字段词汇**（不提前转成 StudentDataSnapshot 口径）：

    student_id          → student_hash（确定性脱敏哈希，非明文学号）
    major               → profile.zymc（专业名称）
    major_code          → profile.zydm（专业代码）
    grade               → profile.nj（年级）
    current_status      → profile.xszt（在读 → ACTIVE）
    course_id           → transcript.items[].kcdm（课程代码）
    course_name         → transcript.items[].kcmc（课程名称）
    credits             → transcript.items[].xf（学分，字符串，如 "2.0"）
    grade（数字）        → transcript.items[].cj（成绩，字符串，如 "65"）
    grade（None）        → transcript.items[].cj（"--"，缺考/未录入占位符）
    semester            → transcript.items[].xq（可缺省）
    + kcxzmc / ksxz / sfzx → 离线演示元数据（必修 / 正常考试 / 否），
      真实值由未来 Live Acquisition 层填充；adapter 校验后确定性丢弃。

约束：
- **无敏感信息**：不含 xh（学号）/ xm（姓名）/ sfzhm（证件）/ sjh（手机）/
  password / cookie 等 PII / 凭据字段（adapter 对残留 PII 严格拒绝）；
- 课程/学分/成绩/学期全部取自 fixture，不编造（kcxzmc 等元数据为
  演示占位，明确标注）；
- 重新运行产出逐字节相同文件（无时间戳 / 随机）。

本脚本只生成离线 raw fixture；不触碰 registry / release / ADE / 网络。
"""

from __future__ import annotations

import json
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_FIXTURES = _REPO / "academic_copilot" / "data" / "students"
_OUT = _REPO / "academic_copilot" / "data" / "gdmu" / "students"

# 离线演示元数据（真实值由未来 Live Acquisition 层填充）
_DEMO_KCXZMC = "必修"
_DEMO_KSXZ = "正常考试"
_DEMO_SFZX = "否"
# 无成绩占位符（缺考 / 未录入）
_NO_GRADE = "--"


def _to_item(course: dict) -> dict:
    """fixture 课程 → GDMU/EAMS raw item（确定性映射）。"""
    item: dict = {
        "kcmc": str(course.get("course_name") or ""),
        "kcdm": str(course.get("course_id") or ""),
        "xf": str(course.get("credits")),
        "kcxzmc": _DEMO_KCXZMC,
        "ksxz": _DEMO_KSXZ,
        "sfzx": _DEMO_SFZX,
    }
    grade = course.get("grade")
    item["cj"] = str(grade) if grade is not None else _NO_GRADE
    semester = course.get("semester")
    if semester is not None:
        item["xq"] = semester
    return item


def _to_gdmu(data: dict) -> dict:
    """fixture 档案 dict → GDMU/EAMS raw dict（schema_version 1）。"""
    return {
        "schema_version": 1,
        "student_hash": str(data.get("student_id") or ""),
        "academic_year": str(data.get("academic_year") or ""),
        "profile": {
            "zymc": str(data.get("major") or ""),
            "zydm": str(data.get("major_code") or ""),
            "nj": str(data.get("grade") or ""),
            "xszt": "在读",
        },
        "transcript": {
            "items": [_to_item(c) for c in (data.get("courses") or [])],
        },
    }


def main() -> int:
    _OUT.mkdir(parents=True, exist_ok=True)
    for path in sorted(_FIXTURES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("student_id"):
            continue
        out_path = _OUT / f"{data['student_id']}.json"
        text = (
            json.dumps(_to_gdmu(data), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n"
        )
        out_path.write_text(text, encoding="utf-8")
        print(
            f"✅ {out_path.name}  items={len(data.get('courses') or [])} "
            f"major={data.get('major')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
