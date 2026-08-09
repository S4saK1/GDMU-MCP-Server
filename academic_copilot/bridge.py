"""Data Bridge — 把 gdmu_agent 抓取的原始教务数据转换为 ADE 标准学生模型。

只做「抓取 + 转换 + 组装」，不包含任何判定逻辑：

    raw 正方成绩/学籍 JSON → ADE CourseRecord[]/TranscriptSnapshot/StudentProfile

字段映射：
    成绩：kcmc→course_name, kcdm→course_code, xf→credits, cj→grade/grade_level,
          xq→semester, kcxzmc→course_type
    学籍：xh→student_id（ADE 侧自动哈希）, zymc→major（MAJOR_ALIASES 归一化）,
          nj→grade
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from academic_copilot.paths import install

install()  # 使 ADE 扁平包（student/copilot/…）可导入

from student.models import CourseRecord, TranscriptSnapshot  # noqa: E402
from student.profile import StudentProfile  # noqa: E402

# 非数字成绩的通过等级；其余非数字成绩视为未通过（is_passed=False）
_PASSING_LEVELS = frozenset({"优秀", "良好", "中等", "及格", "合格"})

# 教务系统“无成绩”占位符（缺考/未录入）：不产生 grade/grade_level，is_passed=False
_SCORE_PLACEHOLDERS = frozenset({"--", "—", "缺考", "/"})

# 学分占位符 → 0.0
_CREDIT_PLACEHOLDERS = frozenset({"--", "—"})

# 正方专业名 → ADE 知识库专业名；默认恒等映射（后续多专业按需补充）
MAJOR_ALIASES: dict[str, str] = {}

# grxx_tool 真实返回为「中文标签 → 值」的键值对列表，映射为标准字段名
_GRXX_LABEL_MAP = {
    "学号": "xh",
    "姓名": "xm",
    "性别": "xb",
    "出生日期": "csrq",
    "民族": "mz",
    "政治面貌": "zzmm",
    "入学日期": "rxrq",
    "户口所在地": "hkszd",
    "生源地": "syd",
    "年级": "nj",
    "学院名称": "jgmc",
    "专业名称": "zymc",
    "专业方向": "zyfx",
    "班级名称": "bjmc",
    "学制": "xz",
    "学籍状态": "xszt",
    "学历层次": "cc",
    "培养层次": "pycc",
    "学生类别": "xslb",
    "所属学院": "ssxy",
    "证件号码": "sfzhm",
    "手机号码": "sjh",
    "考生号": "ksh",
    "准考证号": "zkzh",
    "入学总分": "rxzf",
    "考生类别": "kslb",
}


def _parse_grade(value: Any) -> tuple[float | None, str | None, bool]:
    """成绩解析（真实正方数据边界形态稳定处理）。

    数字 85 / 字符串 "85"  → (85.0, None, True)
    等级 "优秀"             → (None, "优秀", True)
    占位符 "--" / 缺失     → (None, None, False)
    其他字符串              → (None, text, text 是否在通过等级)
    """
    if value is None:
        return None, None, False
    text = str(value).strip()
    if not text or text in _SCORE_PLACEHOLDERS:
        return None, None, False
    try:
        grade = float(text)
        return grade, None, grade >= 60
    except ValueError:
        return None, text, text in _PASSING_LEVELS


def _parse_credit(value: Any) -> float:
    """学分统一转 float：3 / "3" / "3.0" → 3.0；占位符/缺失 → 0.0。"""
    if value is None:
        return 0.0
    text = str(value).strip()
    if text in _CREDIT_PLACEHOLDERS:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _parse_semester(value: Any) -> str:
    """学期归一化为 "YYYY-YYYY-T"（统一去重键，避免同一学期两种写法）。

    "2024-2025-1" / "2024-2025-2" → 原样
    "2024-20251"                   → "2024-2025-1"
    "20241" / "20242"             → "2024-2025-1" / "2024-2025-2"
    "2023-1"                       → "2023-2024-1"
    其他未知格式                    → 原样透传（不破坏数据）
    """
    text = str(value or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"\d{4}-\d{4}-\d{1,2}", text):
        return text  # 已是规范格式
    m = re.fullmatch(r"(\d{4})-(\d{4})(\d{1,2})", text)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.fullmatch(r"(\d{4})(\d{1,2})", text)
    if m and int(m.group(2)) in (1, 2):
        year = int(m.group(1))
        return f"{year}-{year + 1}-{m.group(2)}"
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", text)
    if m and int(m.group(2)) in (1, 2):
        year = int(m.group(1))
        return f"{year}-{year + 1}-{m.group(2)}"
    return text


def _semester_from(raw: dict) -> str:
    """学期解析：优先 xq 字段；真实正方响应无 xq 时由 xnm+xqm 推导。

    xnm=2025, xqm=3  → "2025-2026-1"（3=第一学期）
    xnm=2025, xqm=12 → "2025-2026-2"（12=第二学期）
    """
    xq = raw.get("xq")
    if xq:
        return _parse_semester(xq)
    xnm = raw.get("xnm")
    xqm = raw.get("xqm")
    if xnm is None or xqm is None:
        return ""
    try:
        year = int(str(xnm).strip())
        xqm_text = str(xqm).strip()
        if xqm_text == "3":
            term = 1
        elif xqm_text == "12":
            term = 2
        elif xqm_text in ("1", "2"):
            term = int(xqm_text)
        else:
            return ""
        if year < 2000 or year > 2100:
            return ""
        return f"{year}-{year + 1}-{term}"
    except ValueError:
        return ""


def _convert_items(raw: dict) -> CourseRecord:
    """单条正方成绩 → ADE CourseRecord（真实边界形态稳定处理）。"""
    grade, grade_level, is_passed = _parse_grade(raw.get("cj"))
    return CourseRecord(
        course_name=str(raw.get("kcmc", "") or "").strip(),
        course_code=str(raw.get("kcdm") or raw.get("kch") or "").strip(),
        credits=_parse_credit(raw.get("xf")),
        grade=grade,
        grade_level=grade_level,
        semester=_semester_from(raw),
        course_type=str(raw.get("kcxzmc", "") or "").strip(),
        is_passed=is_passed,
        source="gdmu",
    )


def _rank(course: CourseRecord) -> tuple:
    """去重排序键：数字成绩优先且高分胜出；等级课按是否通过。"""
    if course.grade is not None:
        return (1, course.grade)
    return (0, 1 if course.is_passed else 0)


def dedupe_courses(courses: list[CourseRecord]) -> list[CourseRecord]:
    """去重：同 (course_name, semester) 保留最高成绩。"""
    best: dict[tuple[str, str], CourseRecord] = {}
    for course in courses:
        key = (course.course_name, course.semester)
        if key not in best or _rank(course) > _rank(best[key]):
            best[key] = course
    return list(best.values())


class CjDataSource:
    """成绩数据来源：按学期列表循环调用 CjTool，空结果跳过，合并全部课程。"""

    def __init__(self, tool: Any = None, cookie_path: str | None = None):
        self._tool = tool
        self._cookie_path = cookie_path
        self._loaded = False

    def _tool_instance(self) -> Any:
        if not self._loaded:
            if self._tool is None:
                from gdmu_agent.config import Config as AgentConfig
                from gdmu_agent.tools.cj_tool import CjTool

                self._tool = CjTool(config=AgentConfig(cookie_path=self._cookie_path))
            self._loaded = True
        return self._tool

    def fetch(self, session: Any, semesters: list[tuple[int, int]]) -> list[dict]:
        """抓取指定学期列表的成绩，返回合并后的原始课程列表（未转换）。"""
        items: list[dict] = []
        for xnm, xqm in semesters:
            result = self._tool_instance().execute(session=session, xnm=xnm, xqm=xqm)
            data = result.get("data") if isinstance(result, dict) else None
            if isinstance(data, dict):
                items.extend(data.get("items") or [])
        return items


class GrxxDataSource:
    """学籍数据来源：调用 GrxxTool，返回标准字段 dict（xh/zymc/nj/…）。

    真实 grxx_tool 返回结构为 [["学号", "…"], ["专业名称", "…"], …] 的中文标签
    键值对列表，这里统一转为标准字段 dict（未知标签原样保留）。
    """

    def __init__(self, tool: Any = None, cookie_path: str | None = None):
        self._tool = tool
        self._cookie_path = cookie_path
        self._loaded = False

    def _tool_instance(self) -> Any:
        if not self._loaded:
            if self._tool is None:
                from gdmu_agent.config import Config as AgentConfig
                from gdmu_agent.tools.grxx_tool import GrxxTool

                self._tool = GrxxTool(config=AgentConfig(cookie_path=self._cookie_path))
            self._loaded = True
        return self._tool

    def fetch(self, session: Any) -> dict:
        """返回标准字段学籍 dict（xh/zymc/nj/…）。"""
        result = self._tool_instance().execute(session=session)
        data = result.get("data") if isinstance(result, dict) else None
        if isinstance(data, list):
            data = {str(k): v for k, v in data if isinstance(v, str)}
        if not isinstance(data, dict):
            raise RuntimeError("grxx_tool 返回结构异常")
        return _normalize_grxx(data)


def _normalize_grxx(data: dict) -> dict:
    """把 grxx 数据归一化为标准字段：中文标签 → xh/zymc/nj/…；标准字段原样保留。"""
    normalized = {}
    for key, value in data.items():
        std = _GRXX_LABEL_MAP.get(key)
        normalized[std or key] = value
    return normalized


def build_semester_list(
    grade_year: str | int, current_year: int | None = None
) -> list[tuple[int, int]]:
    """年级 → (xnm, xqm) 学期列表；xqm: 3=第一学期, 12=第二学期。

    从入学学年到当前学年，每学年两学期，升序排列。
    """
    start = int(str(grade_year).strip()[:4])
    end = current_year if current_year is not None else datetime.now().year
    return [(year, xqm) for year in range(start, end + 1) for xqm in (3, 12)]


def fetch_transcript(
    session: Any,
    grade_year: str | int,
    source: CjDataSource | None = None,
    current_year: int | None = None,
) -> list[dict]:
    """根据年级生成学期列表，循环抓取并合并全部课程（返回原始列表）。

    空结果学期自动跳过。
    """
    semesters = build_semester_list(grade_year, current_year)
    source = source or CjDataSource()
    return source.fetch(session, semesters)


def build_student_profile(courses: list[dict], grxx: dict) -> StudentProfile:
    """原始课程列表 + 学籍信息 → ADE StudentProfile。

    - courses：未转换的原始课程条目（经 _convert_items + 去重后进入快照）；
    - grxx：至少含 xh（学号）、zymc（专业名）、nj（年级）。
    学号经 ADE 侧 hash_student_id 哈希，StudentProfile 不保留明文学号。
    """
    records = dedupe_courses([_convert_items(course) for course in courses])
    student_id = str(grxx.get("xh", "") or "").strip()
    major = str(grxx.get("zymc", "") or "").strip()
    grade = str(grxx.get("nj", "") or "").strip()
    transcript = TranscriptSnapshot(student_id=student_id, courses=records)
    return StudentProfile.from_transcript(
        student_id,
        transcript,
        major=MAJOR_ALIASES.get(major, major),
        grade=grade,
    )
