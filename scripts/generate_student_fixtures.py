"""Student fixture 生成器（Commit 25 Step 9）——只允许 fixture，禁止真实学生信息。

从真实英语数据集（050201 英语 2025）确定性生成 data/students/ 学生档案：

    student_demo.json      部分完成（~70%，有缺口课程/学分）
    student_complete.json  高完成度（必修课全部修读通过）

约束：
- **无敏感信息**：student_id = SHA256(major_code:name:fixture)[:16]（确定性哈希）；
  姓名使用演示占位（演示学生 / 完成度示例学生）；
- 课程/学分/学期全部取自数据集（course_id/name/credits 与培养方案一致），
  不编造课程；额外加 1 门未匹配课程（大学英语，模拟成绩单含非方案课程）；
- 状态覆盖 PASSED / FAILED / IN_PROGRESS（校验器/分析器口径）；
- 重新运行产出逐字节相同的文件（无时间戳）。

本脚本只生成 fixture 数据文件；不触碰 registry / release / ADE。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_DATASET = _REPO / "academic_copilot" / "data" / "knowledge" / "050201_英语" / "2025"
_OUT = _REPO / "academic_copilot" / "data" / "students"


def _student_id(major_code: str, name: str) -> str:
    return hashlib.sha256(f"{major_code}:{name}:fixture".encode("utf-8")).hexdigest()[:16]


def _course_index() -> dict[str, dict]:
    """数据集课程：课程名 → 课程（id/credits/semester 以数据集为准）。"""
    data = json.loads((_DATASET / "courses.json").read_text(encoding="utf-8"))
    return {c["name"]: c for c in data["courses"]}


def _build(
    *,
    name: str,
    major: str,
    major_code: str,
    grade: str,
    academic_year: str,
    passed: list[str],
    failed: list[str],
    in_progress: list[str],
    extra_passed: list[tuple[str, float]],
    index: dict[str, dict],
) -> dict:
    """按数据集课程名构造学生档案（确定性）。"""
    courses: list[dict] = []
    seen: set[str] = set()

    def add(course: dict, status: str, grade_value: float | None) -> None:
        key = (course["name"], status)
        if key in seen:
            return
        seen.add(key)
        courses.append(
            {
                "course_id": course["id"],
                "course_name": course["name"],
                "credits": course["credits"],
                "grade": grade_value,
                "semester": course.get("semester"),
                "status": status,
            }
        )

    for seq, cname in enumerate(passed, start=1):
        grade_value = round(62 + (seq * 37) % 34, 0)  # 62-95 确定性伪成绩
        add(index[cname], "PASSED", grade_value)
    for seq, cname in enumerate(failed, start=1):
        add(index[cname], "FAILED", round(40 + seq * 8, 0))
    for cname in in_progress:
        add(index[cname], "IN_PROGRESS", None)
    for cname, credits in extra_passed:
        courses.append(
            {
                "course_id": "EXT001" if cname == "大学英语" else "EXT002",
                "course_name": cname,
                "credits": credits,
                "grade": 88.0,
                "semester": 1,
                "status": "PASSED",
            }
        )

    return {
        "schema_version": "1.0",
        "student_id": _student_id(major_code, name),
        "name": name,
        "major": major,
        "major_code": major_code,
        "grade": grade,
        "academic_year": academic_year,
        "courses": courses,
    }


def main() -> int:
    index = _course_index()

    demo = _build(
        name="演示学生",
        major="英语",
        major_code="050201",
        grade="2023",
        academic_year="2025",
        passed=[
            # 必修课 26 门（跳过 7 门 + 1 门不及格）
            "中国文化概要", "中国近现代史纲要", "体育", "信息技术基础", "劳动教育",
            "基础英语写作（Ⅰ）", "基础英语写作（Ⅱ）", "大学生心理健康", "形势与政策",
            "思想政治实践", "思想道德与法治", "日语（Ⅰ）", "日语（Ⅱ）", "日语（Ⅲ）",
            "研究方法与学术写作", "综合英语（Ⅰ）", "综合英语（Ⅱ）", "综合英语（Ⅲ）",
            "综合英语（Ⅳ）", "英汉/汉英口译", "英汉/汉英笔译（Ⅰ）", "英汉/汉英笔译（Ⅱ）",
            "英语口语", "英语文学导论", "英语演讲与辩论", "英语视听说（Ⅰ）",
            # 选修课 8 门
            "中国文学经典导读", "文学翻译", "英语词汇学", "英语语音学", "美国文学史",
            "英国文学史", "英语国家社会与文化", "高级英语听力",
            # 实践 2 门
            "实践内容 军事训练 军事训练", "社会与科学实践",
        ],
        failed=["英语语法"],
        in_progress=["毕业论文（设计）"],
        extra_passed=[("大学英语", 4.0)],
        index=index,
    )

    complete = _build(
        name="完成度示例学生",
        major="英语",
        major_code="050201",
        grade="2022",
        academic_year="2025",
        passed=[
            # 必修课全部 34 门
            "中国文化概要", "中国近现代史纲要", "体育", "信息技术基础", "劳动教育",
            "基础英语写作（Ⅰ）", "基础英语写作（Ⅱ）", "大学生心理健康", "形势与政策",
            "思想政治实践", "思想道德与法治", "日语（Ⅰ）", "日语（Ⅱ）", "日语（Ⅲ）",
            "研究方法与学术写作", "综合英语（Ⅰ）", "综合英语（Ⅱ）", "综合英语（Ⅲ）",
            "综合英语（Ⅳ）", "英汉/汉英口译", "英汉/汉英口译（Ⅱ）", "英汉/汉英笔译（Ⅰ）",
            "英汉/汉英笔译（Ⅱ）", "英语口语", "英语文学导论", "英语演讲与辩论",
            "英语视听说（Ⅰ）", "英语视听说（Ⅱ）", "英语语法", "英语阅读（Ⅱ）",
            "西方文明史", "语言学导论", "跨文化交际", "高级英语写作",
            # 选修课 12 门
            "中国文化经典导读", "中国文学经典导读", "典籍翻译", "文学翻译", "英语词汇学",
            "英语语音学", "英语句法学", "美国文学史", "英国文学史",
            "英语国家社会与文化", "高级英语听力", "应用文写作",
            # 实践 3 门
            "实践内容 军事训练 军事训练", "社会与科学实践", "毕业实习",
        ],
        failed=[],
        in_progress=[],
        extra_passed=[],
        index=index,
    )

    _OUT.mkdir(parents=True, exist_ok=True)
    for stem, doc in (("student_demo", demo), ("student_complete", complete)):
        path = _OUT / f"{stem}.json"
        text = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        path.write_text(text, encoding="utf-8")
        earned = round(
            sum(c["credits"] for c in doc["courses"] if c["status"] == "PASSED"), 2
        )
        print(
            f"✅ {stem}.json  {doc['name']}（{doc['major_code']}）"
            f" courses={len(doc['courses'])} earned={earned}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
