"""Dashboard API View Model — 只读组合 + 错误契约（Commit 29 Step 8）。

把 CopilotKernel.get_academic_dashboard 输出组合为**公开 Dashboard
View Model**（扁平 dict，Web UI 唯一消费契约）：

    kernel.get_academic_dashboard(student, version)      ← dashboard 11 字段
      + AcademicViewService.get_major_profile(major, v)  ← identity（知识数据集回声）
      + fixture 学生清单（list_student_fixtures）        ← demo 模式
      ▼
    {student_hash, version, major, major_code, college, degree,
     course_count, total_credit, academic_status, credits, gpa,
     gpa_level, completion_rate, risk_level, risk_summary,
     plan_summary, explanations, recommendations, dashboard_hash}

设计原则（与既有层同风格）：
- **只组合不重算**：GPA / 风险 / 学分 / 规划 / 解释全部回声
  AcademicDashboard；identity 回声知识数据集（major_code / college /
  degree / course_count / total_credit）——本层不计算任何指标；
- **零副作用**：只读 fixture + 知识数据集，不写任何仓库 / sqlite；
- **确定性**：同输入同输出（dashboard_hash 可复现）；
- **无敏感信息**：student_hash 为确定性脱敏哈希；不返回姓名 / 学号 /
  身份证 / 手机号 / cookie / 数据库路径；
- 无 Agent / 无 LLM / 无 RAG；不参与任何毕业判定。

错误契约：DashboardAPIError{code, detail, http_status}——
STUDENT_NOT_FOUND(404) / MAJOR_NOT_FOUND(404) / MISSING_STUDENT(400) /
INVALID_REQUEST(400) / INTERNAL_ERROR(500)。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.academic_view import AcademicViewService
from academic_copilot.kernel import CopilotKernel
from academic_copilot.knowledge_dataset.loader import DatasetLoadError
from academic_copilot.student_profile import StudentNotFoundError
from academic_copilot.student_profile.service import DEFAULT_VERSION
from academic_copilot.student_source.errors import SourceUnavailableError

__all__ = [
    "VIEW_MODEL_FIELDS",
    "DashboardAPIError",
    "build_course_view_model",
    "build_courses_view_model",
    "build_dashboard_view_model",
    "build_graduation_view_model",
    "build_profile_view_model",
    "build_system_view_model",
    "list_student_fixtures",
]

# 公开 View Model 顶层字段（确定性顺序，测试契约）
VIEW_MODEL_FIELDS = (
    "student_hash",
    "version",
    "major",
    "major_code",
    "college",
    "degree",
    "course_count",
    "total_credit",
    "academic_status",
    "credits",
    "gpa",
    "gpa_level",
    "completion_rate",
    "risk_level",
    "risk_summary",
    "plan_summary",
    "explanations",
    "recommendations",
    "dashboard_hash",
    "source_name",
)

# View Model 中的敏感字段黑名单（断言性安全契约）
_FORBIDDEN_KEYS = (
    "student_id",
    "name",
    "phone",
    "id_card",
    "password",
    "cookie",
    "session",
    "sqlite",
    "db_path",
    "file",
)


class DashboardAPIError(Exception):
    """Dashboard API 错误契约：{code, detail, http_status}。"""

    def __init__(self, code: str, detail: str, http_status: int = 400):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.http_status = http_status

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


def _student_meta_from_context(context: dict) -> dict:
    """gpa_level / completion_rate 回声 context.student（只组合不重算）。

    - gpa_level：GPA 四档分类（excellent/good/normal/risk/unknown，
      Commit 23 规则引擎 classify_gpa 输出）；
    - completion_rate：毕业进度 0-1（graduation_progress 回声；缺省 None）。
    """
    student = context.get("student") or {}
    return {
        "gpa_level": str(student.get("gpa_level") or ""),
        "completion_rate": student.get("graduation_progress"),
    }


def _identity_from_dashboard(dashboard: dict, version: str) -> dict:
    """identity 回声知识数据集（只读；不参与任何判定）。

    以 dashboard.major（专业名）+ 生效版本加载知识包，投影
    major_code / college / degree / course_count / total_credit。
    """
    service = AcademicViewService()
    profile = service.get_major_profile(
        str(dashboard.get("major", "") or ""), version
    )
    return {
        "major_code": str(profile.get("major_code", "") or ""),
        "college": str(profile.get("college", "") or ""),
        "degree": str(profile.get("degree", "") or ""),
        "course_count": int(profile.get("course_count", 0) or 0),
        "total_credit": float(profile.get("total_credit", 0.0) or 0.0),
    }


def build_dashboard_view_model(
    kernel: CopilotKernel,
    student: str,
    version: str = "",
    source: str = "",
) -> dict:
    """学生 → 公开 Dashboard View Model（只读组合）。

    - student：学生标识（student_hash 或 fixture stem）；
    - version：知识数据集版本（缺省 DEFAULT_VERSION=2025，透传 kernel）；
    - source：数据源名称（Commit 33，缺省 → 默认 source；可选 fixture /
      imported；未知 → INVALID_REQUEST 400）；
    - 响应含 source_name（回声实际使用的数据源名称；**不参与
      dashboard_hash**——等价数据跨 source 的 dashboard_hash 完全一致）；
    - 学生不存在 → STUDENT_NOT_FOUND；专业/版本未收录 → MAJOR_NOT_FOUND；
    - 前端零计算：全部指标回声 dashboard；identity 回声知识数据集。

    注：?source= 的 HTTP 接线在 server.py（受保护文件）——当前为
    视图层内部能力，直接调用本函数可指定 source。
    """
    key = str(student or "").strip()
    if not key:
        raise DashboardAPIError(
            "MISSING_STUDENT",
            "missing required query parameter: student",
            http_status=400,
        )
    resolved_version = str(version or "").strip() or DEFAULT_VERSION
    source_name = _resolve_source_name(kernel, source)
    try:
        dashboard = kernel.get_academic_dashboard(
            key, version=resolved_version, source=source_name
        )
    except StudentNotFoundError as e:
        raise DashboardAPIError(
            "STUDENT_NOT_FOUND", str(e), http_status=404
        ) from e
    except DatasetLoadError as e:
        raise DashboardAPIError(
            "MAJOR_NOT_FOUND", str(e), http_status=404
        ) from e
    except SourceUnavailableError as e:
        raise DashboardAPIError(
            "INTERNAL_ERROR", str(e), http_status=500
        ) from e
    except ValueError as e:
        raise DashboardAPIError(
            "INVALID_REQUEST", str(e), http_status=400
        ) from e

    data = dict(dashboard)
    try:
        identity = _identity_from_dashboard(data, resolved_version)
        context = kernel.get_academic_context(
            key, version=resolved_version, source=source_name
        )
    except DatasetLoadError as e:
        raise DashboardAPIError(
            "MAJOR_NOT_FOUND", str(e), http_status=404
        ) from e
    except SourceUnavailableError as e:
        raise DashboardAPIError(
            "INTERNAL_ERROR", str(e), http_status=500
        ) from e
    except (StudentNotFoundError, ValueError) as e:
        raise DashboardAPIError(
            "INVALID_REQUEST", str(e), http_status=400
        ) from e
    meta = _student_meta_from_context(context)

    return {
        "student_hash": str(data.get("student_hash", "") or ""),
        "version": resolved_version,
        "major": str(data.get("major", "") or ""),
        "major_code": identity["major_code"],
        "college": identity["college"],
        "degree": identity["degree"],
        "course_count": identity["course_count"],
        "total_credit": identity["total_credit"],
        "academic_status": str(data.get("academic_status", "") or ""),
        "credits": dict(data.get("credits") or {}),
        "gpa": data.get("gpa"),
        "gpa_level": meta["gpa_level"],
        "completion_rate": meta["completion_rate"],
        "risk_level": str(data.get("risk_level", "") or ""),
        "risk_summary": str(data.get("risk_summary", "") or ""),
        "plan_summary": str(data.get("plan_summary", "") or ""),
        "explanations": [dict(e) for e in (data.get("explanations") or ())],
        "recommendations": [
            dict(a) for a in (data.get("recommendations") or ())
        ],
        "dashboard_hash": str(data.get("dashboard_hash", "") or ""),
        "source_name": source_name,
    }


def _resolve_source_name(kernel: CopilotKernel, source: str) -> str:
    """source 参数 → 实际数据源名称（Commit 33，内部能力）。

    - 空 → 默认 source 名称（registry.default_name()）；
    - 指定 → 校验存在（kernel.get_student_source，未知 →
      SourceRegistryError → INVALID_REQUEST 400）。
    """
    from academic_copilot.student_source import SourceRegistryError

    name = str(source or "").strip()
    if not name:
        return kernel.student_source_registry.default_name()
    try:
        kernel.get_student_source(name)
    except SourceRegistryError as e:
        raise DashboardAPIError(
            "INVALID_REQUEST", str(e), http_status=400
        ) from e
    return name


def list_student_fixtures(service: Any = None) -> list[dict]:
    """fixture 学生清单（demo 模式；只读元数据，确定性排序）。

    经 StudentDataSource（FixtureStudentDataSource，Commit 31）读取；
    只暴露 student_hash / major / major_code / label（fixture 展示名），
    不返回文件路径或任何真实个人信息。
    """
    from academic_copilot.student_source import FixtureStudentDataSource

    source = service or FixtureStudentDataSource()
    rows = []
    for item in source.list_students():
        rows.append(
            {
                "student_hash": str(
                    item.get("student_hash") or item.get("student_id") or ""
                ),
                "major": str(item.get("major", "") or ""),
                "major_code": str(item.get("major_code", "") or ""),
                "label": str(item.get("name", "") or ""),
            }
        )
    return sorted(rows, key=lambda r: (r["major_code"], r["student_hash"]))


# ═══ Commit 30 — Web Application 只读视图模型 ═════════════

# 课程视图模型单条字段（确定性顺序，测试契约）
COURSE_VIEW_FIELDS = ("id", "name", "credits", "semester", "type", "module")

# 毕业模块视图字段（确定性顺序）
GRADUATION_MODULE_FIELDS = (
    "module", "name", "type", "required_credits", "course_count",
)


def _require_student(student: str) -> str:
    """student 必填校验（与 dashboard 同契约：MISSING_STUDENT 400）。"""
    key = str(student or "").strip()
    if not key:
        raise DashboardAPIError(
            "MISSING_STUDENT",
            "missing required query parameter: student",
            http_status=400,
        )
    return key


def _resolve_student_major(
    kernel: CopilotKernel, student: str, source: str = ""
) -> str:
    """学生 → 专业代码（知识数据集口径；只读，无敏感信息）。

    经 Kernel → StudentDataSource（registry 按名调度，Commit 33）同一边界
    查找（缺省默认 source；可指定 fixture / imported 等）；
    学生不存在 → STUDENT_NOT_FOUND(404)；标识非法 → INVALID_REQUEST(400)；
    数据源损坏 → INTERNAL_ERROR(500)；未知 source → INVALID_REQUEST(400)。
    """
    from academic_copilot.student_source import SourceRegistryError
    from academic_copilot.student_source.errors import (
        InvalidStudentHashError,
        StudentNotFoundError,
    )

    key = _require_student(student)
    try:
        snapshot = kernel.get_student_source(
            str(source or "").strip() or None
        ).get_snapshot(key)
    except SourceRegistryError as e:
        raise DashboardAPIError(
            "INVALID_REQUEST", str(e), http_status=400
        ) from e
    except StudentNotFoundError as e:
        raise DashboardAPIError(
            "STUDENT_NOT_FOUND", str(e), http_status=404
        ) from e
    except InvalidStudentHashError as e:
        raise DashboardAPIError(
            "INVALID_REQUEST", str(e), http_status=400
        ) from e
    except SourceUnavailableError as e:
        raise DashboardAPIError(
            "INTERNAL_ERROR", str(e), http_status=500
        ) from e
    return str(snapshot.major_code or "")


def _load_profile(major: str, version: str) -> dict:
    """专业概览（AcademicProfile.to_dict 回声；未收录 → MAJOR_NOT_FOUND）。"""
    try:
        return AcademicViewService().get_major_profile(major, version)
    except DatasetLoadError as e:
        raise DashboardAPIError(
            "MAJOR_NOT_FOUND", str(e), http_status=404
        ) from e


def _profile_modules(profile: dict) -> list[dict]:
    """模块摘要投影（模块 / 名称 / 语义类型 / 要求学分 / 课程数）。"""
    modules = []
    for m in profile.get("modules") or ():
        modules.append(
            {
                "module": str(m.get("module", "") or ""),
                "name": str(m.get("name", "") or ""),
                "type": str(m.get("type", "") or ""),
                "required_credits": float(m.get("credits", 0.0) or 0.0),
                "course_count": int(m.get("course_count", 0) or 0),
            }
        )
    return modules


def build_profile_view_model(
    kernel: CopilotKernel,
    student: str,
    version: str = "",
    source: str = "",
) -> dict:
    """专业信息视图（Commit 30 /api/profile）——只读回声知识数据集。

    {major, major_code, college, degree, duration, version, academic_year,
     total_credit, course_count, source_type, source_note, modules[], requirements}
    - modules：培养模块（模块/类型/要求学分/课程数，真实数据集）；
    - requirements：graduation.json requirements 回声；
    - source：数据源名称（Commit 33，缺省默认；未知 → INVALID_REQUEST 400）；
    - 前端零计算：全部字段回声知识数据集，不生成模块 / 课程。
    """
    key = _require_student(student)
    resolved_version = str(version or "").strip() or DEFAULT_VERSION
    major_code = _resolve_student_major(kernel, key, source=source)
    profile = _load_profile(major_code, resolved_version)
    return {
        "student_hash": _student_hash_for(kernel, key, source=source),
        "major": str(profile.get("major", "") or ""),
        "major_code": str(profile.get("major_code", "") or ""),
        "college": str(profile.get("college", "") or ""),
        "degree": str(profile.get("degree", "") or ""),
        "duration": int(profile.get("duration", 0) or 0),
        "version": resolved_version,
        "academic_year": str(profile.get("academic_year", "") or ""),
        "total_credit": float(profile.get("total_credit", 0.0) or 0.0),
        "course_count": int(profile.get("course_count", 0) or 0),
        "source_type": str(profile.get("source_type", "") or ""),
        "source_note": str(profile.get("source_note", "") or ""),
        "modules": _profile_modules(profile),
        "requirements": dict(profile.get("graduation_requirements") or {}),
    }


def build_courses_view_model(
    kernel: CopilotKernel,
    student: str,
    version: str = "",
    source: str = "",
) -> dict:
    """课程列表视图（Commit 30 /api/courses）——只读回声知识数据集。

    {major, major_code, version, count, courses[{id, name, credits, semester,
     type, module}]}
    - 课程全部来自 Academic Knowledge Dataset（真实 109 门，确定性按 id 排序）；
    - **前端只做展示过滤**：本层不接收搜索 / 过滤参数；
    - source：数据源名称（Commit 33，缺省默认；未知 → INVALID_REQUEST 400）；
    - 不修改数据、不产生写入；字段缺失如实保留（semester 可为 null）。
    """
    key = _require_student(student)
    resolved_version = str(version or "").strip() or DEFAULT_VERSION
    major_code = _resolve_student_major(kernel, key, source=source)
    profile = _load_profile(major_code, resolved_version)
    service = AcademicViewService()
    try:
        courses = service.get_courses(major_code, resolved_version)
    except DatasetLoadError as e:
        raise DashboardAPIError(
            "MAJOR_NOT_FOUND", str(e), http_status=404
        ) from e
    mapped = [
        {
            "id": str(c.get("course_id", "") or ""),
            "name": str(c.get("course_name", "") or ""),
            "credits": float(c.get("credits", 0.0) or 0.0),
            "semester": c.get("semester"),
            "type": str(c.get("course_type", "") or ""),
            "module": str(c.get("module_name") or c.get("module") or ""),
        }
        for c in courses
    ]
    return {
        "major": str(profile.get("major", "") or ""),
        "major_code": major_code,
        "version": resolved_version,
        "count": len(mapped),
        "courses": mapped,
    }


def build_course_view_model(
    kernel: CopilotKernel,
    student: str,
    version: str = "",
    course_id: str = "",
    source: str = "",
) -> dict:
    """单门课程视图（Commit 30 /api/course）——只读回声。

    {course}；course_id 不存在 → COURSE_NOT_FOUND(404)；
    source：数据源名称（Commit 33，缺省默认）；
    字段缺失如实保留（semester=null → 前端显示「暂无数据」，不猜测）。
    """
    cid = str(course_id or "").strip()
    if not cid:
        raise DashboardAPIError(
            "INVALID_REQUEST", "missing required query parameter: id", http_status=400
        )
    list_model = build_courses_view_model(
        kernel, student, version=version, source=source
    )
    for course in list_model["courses"]:
        if course["id"] == cid:
            return {"course": course}
    raise DashboardAPIError(
        "COURSE_NOT_FOUND",
        f"course not found in dataset: {cid}",
        http_status=404,
    )


def build_graduation_view_model(
    kernel: CopilotKernel,
    student: str,
    version: str = "",
    source: str = "",
) -> dict:
    """毕业要求视图（Commit 30 /api/graduation）——只读回声知识数据集。

    {major, major_code, version, total_credit, requirements, modules[],
     student{completed/required/remaining}|None}
    - requirements：graduation.json requirements 回声（必修/选修/实践/论文）；
    - modules：毕业模块（模块/类型/要求学分/课程数）；
    - student 段：**回声 dashboard credits**（只组合不重算）；
    - source：数据源名称（Commit 33，缺省默认；未知 → INVALID_REQUEST 400）；
    - 数据集缺失细粒度字段 → 如实保留空（前端显示「暂无结构化数据」）。
    """
    key = _require_student(student)
    resolved_version = str(version or "").strip() or DEFAULT_VERSION
    major_code = _resolve_student_major(kernel, key, source=source)
    service = AcademicViewService()
    try:
        summary = service.get_graduation_summary(major_code, resolved_version)
    except DatasetLoadError as e:
        raise DashboardAPIError(
            "MAJOR_NOT_FOUND", str(e), http_status=404
        ) from e
    dashboard = kernel.get_academic_dashboard(
        key, version=resolved_version, source=str(source or "").strip() or None
    )
    credits = dict(dashboard.get("credits") or {})
    return {
        "major": str(summary.get("major", "") or ""),
        "major_code": str(summary.get("major_code", "") or ""),
        "version": resolved_version,
        "total_credit": float(summary.get("total_credit", 0.0) or 0.0),
        "source_type": str(summary.get("source_type", "") or ""),
        "requirements": dict(summary.get("requirements") or {}),
        "modules": [
            {
                "module": str(m.get("module", "") or ""),
                "name": str(m.get("name", "") or ""),
                "type": str(m.get("type", "") or ""),
                "required_credits": float(m.get("credits", 0.0) or 0.0),
                "course_count": int(m.get("course_count", 0) or 0),
            }
            for m in (summary.get("modules") or ())
        ],
        "student": {
            "completed_credits": float(credits.get("completed_credits", 0.0) or 0.0),
            "required_credits": float(credits.get("required_credits", 0.0) or 0.0),
            "remaining_credits": float(credits.get("remaining_credits", 0.0) or 0.0),
        },
    }


def build_system_view_model() -> dict:
    """系统视图（Commit 30 /api/system）——只读元数据，无内部治理暴露。

    {service, version, academic_year, source_type, source_note, mode,
     agent, llm, rag, vector_db, majors[{major_code, major_name, version}]}

    - majors：DatasetLoader.list_majors()（只读数据集目录，不暴露文件路径）；
    - **不包含** registry / release / audit / gate 任何内容（安全边界）；
    - mode=READ ONLY；AI Agent / LLM / RAG / Vector DB 全部 DISABLED——
      如实反映「Structured Academic Knowledge System，非 AI Agent 系统」。
    """
    from academic_copilot.knowledge_dataset.loader import DatasetLoader

    loader = DatasetLoader()
    majors = loader.list_majors()
    meta = {
        "academic_year": DEFAULT_VERSION,
        "source_type": "",
        "source_note": "",
    }
    for item in majors:  # 第一个专业（确定性排序）的源信息
        try:
            package = loader.load_major_any(
                str(item.get("major_name") or ""), str(item.get("version") or "")
            )
        except DatasetLoadError:
            continue
        meta = {
            "academic_year": str(package.academic_year or ""),
            "source_type": str(package.source_type or ""),
            "source_note": str(package.source_note or ""),
        }
        break
    return {
        "service": "academic-copilot-webui",
        "version": DEFAULT_VERSION,
        "academic_year": meta["academic_year"],
        "source_type": meta["source_type"],
        "source_note": meta["source_note"],
        "mode": "READ ONLY",
        "agent": "DISABLED",
        "llm": "DISABLED",
        "rag": "DISABLED",
        "vector_db": "DISABLED",
        "majors": [
            {
                "major_code": str(item.get("major_code", "") or ""),
                "major_name": str(item.get("major_name", "") or ""),
                "version": str(item.get("version", "") or ""),
            }
            for item in majors
        ],
    }


def _student_hash_for(
    kernel: CopilotKernel, student: str, source: str = ""
) -> str:
    """student 标识 → student_hash（Kernel 数据源确定性哈希；未知 → ""）。

    只用于展示回声；不存在学生档案时返回空串，不臆造。
    """
    from academic_copilot.student_source import SourceRegistryError
    from academic_copilot.student_source.errors import StudentSourceError

    try:
        snapshot = kernel.get_student_source(
            str(source or "").strip() or None
        ).get_snapshot(str(student or "").strip())
    except (StudentSourceError, SourceRegistryError):
        return ""
    return str(snapshot.student_hash or "")
