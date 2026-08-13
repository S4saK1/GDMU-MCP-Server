"""Academic 决策工具 MCP 层 — student_hash 输入 → CopilotKernel → {ok, data}。

暴露 30 个工具（覆盖用户故事六要素 + 语义层 + 对账 + 评估 + 接入状态 + 发布 + 闸门 + 审计 + 溯源 + 学业智能 + 专业知识展示 + Academic View + 学生学业进度 + 学生学业画像 + Academic Copilot Context + Academic Planning + Academic Explanation + Academic Dashboard + Snapshot History + Academic Timeline）：
  academic.get_status         — 毕业状态 + 缺失项 + 证据链
  academic.check_risk         — 风险等级 + 评分 + 证据原因
  academic.plan_recovery      — 补救行动
  academic.get_profile        — 学生画像快照
  academic.explain_decision   — 毕业解释
  academic.get_curriculum     — 培养方案语义视图
  academic.get_attribution    — 成绩归属报告
  academic.get_knowledge_gap  — 培养方案知识缺口
  academic.get_reconciliation — 毕业审核对账（Copilot vs 教务人工录入）
  academic.get_accuracy_report — Golden Dataset 准确率报告（只读，无需 student_hash）
  academic.get_knowledge_pipeline_status — 培养方案接入状态（只读，无需 student_hash）
  academic.get_knowledge_registry — 知识资产注册表（只读，无需 student_hash）
  academic.get_knowledge_release — 知识发布视图（只读，无需 student_hash）
  academic.check_knowledge_gate — 知识编译闸门（只读，需 major/version）
  academic.enforce_knowledge_gate — 强制知识闸门（Runtime 强制边界，需 major/version）
  academic.get_knowledge_audit — 知识审计日志（Gate/Accuracy/Release 事件，只读，无需 student_hash）
  academic.get_knowledge_provenance — 知识溯源图（审计事件流只读聚合 + 确定性 provenance_hash，需 major/version）
  academic.analyze_academic_state — 学业智能分析（GPA + 毕业风险 + 建议，确定性 insight_hash）
  academic.get_student_profile — 学生学业画像（Transcript + Knowledge Dataset →
                Academic Profile + Academic Insight；查询接口，非 Agent，只读）
  academic.get_academic_context — 学业上下文（Student Profile + Academic Knowledge
                + Academic Intelligence → 单一确定性 context_hash；查询接口，非 Agent）
  academic.get_academic_plan — 学业规划（Context → AcademicPlan：学分缺口 + 缺失
                课程 + 风险分级 + 建议，确定性 plan_hash；查询接口，非 Agent）
  academic.get_academic_explanation — 学业解释（Plan → AcademicExplanation：
                结构化解释项 + summary，确定性 explanation_hash；查询接口，非 Agent）
  academic.get_dashboard — 学业总览（Context + Plan + Explanation → AcademicDashboard：
                学分 + GPA + 风险 + 问题 + 建议，确定性 dashboard_hash；查询接口，非 Agent）
  academic.get_snapshot_history — 不可变快照历史（Commit 38：capture order ASC，
                只读展示，含 digest / session_id / derived hashes）
  academic.get_snapshot_diff — 快照差异（Commit 38：added/removed/changed courses +
                学分/状态/专业变化，纯数据层比较，确定性 diff_hash）
  academic.get_academic_timeline — 学业时间线（Commit 39：Snapshot History →
                Timeline Events，7 种数据层事件 + 确定性 timeline_hash；
                可选 limit 返回最近 N 条；只读派生视图，无 Intelligence）

**不暴露 refresh / source switching / write action**：refresh 是状态变更
操作（写入历史），MCP 默认只读展示（Kernel / CLI 提供显式 refresh）。

本层只做参数解析与结果包装；不包含任何毕业判定逻辑，不修改 CopilotResponse。
"""

from __future__ import annotations

from typing import Any

from copilot.response import CopilotResponse

from academic_copilot.kernel import CopilotKernel
from academic_copilot.knowledge_dataset import DatasetLoadError
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.snapshot_history import SnapshotHistoryError
from academic_copilot.student_profile import StudentNotFoundError
from academic_copilot.timeline import TimelineError
from academic_copilot.validation import ProfileValidationError

ACADEMIC_TOOL_SPECS = (
    {
        "name": "academic.get_status",
        "description": "查询当前毕业状态（PASS/FAIL + 缺失项 + 证据链）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.check_risk",
        "description": "解释当前学业风险（风险等级 + 评分 + 证据原因）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.plan_recovery",
        "description": "生成补救行动（约束搜索，确定性）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_profile",
        "description": "学生画像快照（snapshot + 学生信息 + 学业状态）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.explain_decision",
        "description": "毕业解释（为什么不能毕业：原因 + 缺失项 + 建议行动）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_curriculum",
        "description": "培养方案语义视图（模块类型 + 要求学分 + 完成学分）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_attribution",
        "description": "成绩归属报告（课程 → 语义模块 / 未归属 + 覆盖率）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_knowledge_gap",
        "description": "培养方案知识缺口（未覆盖课程 + 类别建议，人工确认后补方案）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_reconciliation",
        "description": "毕业审核对账（Copilot 预测 vs 教务人工录入 → MATCH/DIFFERENT/PENDING）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_accuracy_report",
        "description": "Golden Dataset 准确率报告（total_cases + agreement_rate + 差异分布；只读，无需 student_hash）",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "academic.get_knowledge_pipeline_status",
        "description": "培养方案接入状态（majors 专业列表 + versions 方案版本 + coverage 语义元数据覆盖率；只读，无需 student_hash）",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "academic.get_knowledge_registry",
        "description": "知识资产注册表（artifact 版本/状态/哈希 + 按专业与状态分组；只读，无需 student_hash）",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "academic.get_knowledge_release",
        "description": "知识发布视图（release 记录 + 最新生效发布 + 统计；可选 release_id/major/version 过滤；只读，无需 student_hash）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "release_id": {"type": "string"},
                "major": {"type": "string"},
                "version": {"type": "string"},
            },
        },
    },
    {
        "name": "academic.check_knowledge_gate",
        "description": "知识编译闸门（校验 major:version 的发布可消费性：release 存在 + RELEASED + 必需资产齐全 + 资产 APPROVED + 哈希一致；只读，无需 student_hash）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "major": {"type": "string"},
                "version": {"type": "string"},
                "release_id": {"type": "string"},
            },
            "required": ["major", "version"],
        },
    },
    {
        "name": "academic.enforce_knowledge_gate",
        "description": "强制知识编译闸门（Runtime 强制边界：未通过 Gate 的知识版本不允许加载；fail-fast，未通过返回结构化错误；检查接口，非修改接口）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "major": {"type": "string"},
                "version": {"type": "string"},
                "release_id": {"type": "string"},
            },
            "required": ["major", "version"],
        },
    },
    {
        "name": "academic.get_knowledge_audit",
        "description": "知识审计日志（不可变事件：GATE_CHECK / ACCURACY_EVALUATION / RELEASE_PUBLISH；可选按 major/version/release_id 过滤；只读，无需 student_hash）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "major": {"type": "string"},
                "version": {"type": "string"},
                "release_id": {"type": "string"},
            },
        },
    },
    {
        "name": "academic.get_knowledge_provenance",
        "description": "知识溯源图（审计事件流只读聚合：release + artifacts + gate + compile + load + accuracy + 确定性 provenance_hash；需 major/version；只读，无需 student_hash）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "major": {"type": "string"},
                "version": {"type": "string"},
                "release_id": {"type": "string"},
            },
            "required": ["major", "version"],
        },
    },
    {
        "name": "academic.get_major_knowledge",
        "description": "专业知识展示（查询接口，非 Agent）：major + version → {major, college, degree, total_credit, modules, course_count, graduation_requirements}；只读数据集，无 LLM / 无 Agent",
        "inputSchema": {
            "type": "object",
            "properties": {
                "major": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["major", "version"],
        },
    },
    {
        "name": "academic.get_major_profile",
        "description": "专业概览（Academic View，Commit 24）：major + version → {profile: 专业/学院/学位/总学分/模块摘要/课程数/毕业要求, release: 只读发布状态}；查询接口，非 Agent",
        "inputSchema": {
            "type": "object",
            "properties": {
                "major": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["major", "version"],
        },
    },
    {
        "name": "academic.list_courses",
        "description": "课程列表（Academic View，Commit 24）：major + version + 可选 module（模块标识或显示名）→ 课程清单 {courses, count}；查询接口，非 Agent",
        "inputSchema": {
            "type": "object",
            "properties": {
                "major": {"type": "string"},
                "module": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["major", "version"],
        },
    },
    {
        "name": "academic.get_student_progress",
        "description": "学生学业进度（Personal Academic Knowledge，Commit 25）：student（fixture 标识）+ 可选 major/version → {major, credits, progress, missing, completed}；只读，无 Agent / 无 LLM",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student": {"type": "string"},
                "major": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["student"],
        },
    },
    {
        "name": "academic.get_academic_context",
        "description": "学生学业上下文（Academic Copilot Context Layer）：student（fixture 标识）+ 可选 major/version → {student, knowledge, intelligence, created_at, context_hash}；Student Profile + Academic Knowledge + Academic Intelligence 单一确定性上下文；查询接口，非 Agent，只读",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student": {"type": "string"},
                "major": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["student"],
        },
    },
    {
        "name": "academic.get_academic_plan",
        "description": "学业规划（Academic Planning Layer，Commit 26）：student_hash → {student_hash, major, completed_credits, required_credits, remaining_credits, missing_courses, risk_level, recommended_actions, plan_hash}；Context → AcademicPlan 确定性规则装配，只读建议（不自动选课）；查询接口，非 Agent",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_academic_explanation",
        "description": "学业解释（Academic Explanation Layer，Commit 27）：student_hash → {student_hash, major, risk_level, explanations, summary, explanation_hash}；Plan → AcademicExplanation 确定性结构化解释（每条含 type/title/description/evidence/rule）；查询接口，非 Agent，只读",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_dashboard",
        "description": "学业总览（Academic Dashboard View Layer，Commit 28）：student_hash + 可选 version → {major, credits, gpa, risk, summary, recommendations}；Context + Plan + Explanation 组合的学生视角综合展示，确定性 dashboard_hash；查询接口，非 Agent，只读",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.analyze_academic_state",
        "description": "学业智能分析（GPA + 学分进度 + 毕业风险 + 建议；确定性 insight_hash；只读）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_student_profile",
        "description": "学生学业画像（Student Academic Profile Layer，Commit 24）：student_hash → {student, major, progress, gpa, risk, insight}；Transcript + Knowledge Dataset → Academic Profile + Academic Insight；查询接口，非 Agent，只读",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "refresh": {"type": "boolean", "default": False},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_snapshot_history",
        "description": "快照历史（Snapshot History Layer，Commit 38）：student_hash → {count, snapshots:[{snapshot_digest, session_id, source_name, captured_at, seq, academic_snapshot, profile_hash, ...}]}；不可变 capture order，只读",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_snapshot_diff",
        "description": "快照差异（Snapshot History Layer，Commit 38）：student_hash + 可选 before_digest/after_digest → {added_courses, removed_courses, changed_courses, credits_before/after/delta, status_before/after, major_before/after, snapshot_changed, diff_hash}；纯数据层比较（不重算 GPA/风险/毕业/规划），只读",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "before_digest": {"type": "string"},
                "after_digest": {"type": "string"},
            },
            "required": ["student_hash"],
        },
    },
    {
        "name": "academic.get_academic_timeline",
        "description": "学业时间线（Timeline Layer，Commit 39）：student_hash + 可选 limit → {event_count, events:[{event_type, title, summary, details, seq, snapshot_digest, event_hash, ...}], timeline_hash}；Snapshot History → Timeline Events（SNAPSHOT_CAPTURED/COURSE_ADDED/COURSE_REMOVED/COURSE_CHANGED/CREDIT_CHANGED/STATUS_CHANGED/MAJOR_CHANGED）；只读派生视图，无 Intelligence / 无 refresh / 无 write",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_hash": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["student_hash"],
        },
    },
)

_ACADEMIC_NAMES = frozenset(spec["name"] for spec in ACADEMIC_TOOL_SPECS)


def _as_bool(value: Any) -> bool:
    """宽松布尔解析：JSON 可能传 bool 或字符串。"""
    return value in (True, "true", "1", 1)


def _wrap(response: CopilotResponse) -> dict:
    """CopilotResponse → {ok, data}，保留全部现有字段，不改动 response 本身。"""
    return {
        "ok": True,
        "data": {
            "summary": response.summary,
            "facts": list(response.facts),
            "evidence": list(response.evidence),
            "actions": list(response.actions),
            "decision": dict(response.decision),
            "hash": response.response_hash,
        },
    }


class AcademicToolHandler:
    """academic.* 工具处理器：student_hash → CopilotKernel → {ok, data}。"""

    def __init__(self, kernel: CopilotKernel):
        self._kernel = kernel

    def call(self, name: str, arguments: dict, session: Any = None) -> dict:
        """按工具名分发（MCP call_tool 入口）。

        get_accuracy_report 是数据集级只读报告，不要求 student_hash。
        """
        if name == "academic.get_accuracy_report":
            return self.get_accuracy_report()
        if name == "academic.get_knowledge_pipeline_status":
            return self.get_knowledge_pipeline_status()
        if name == "academic.get_knowledge_registry":
            return self.get_knowledge_registry()
        if name == "academic.get_knowledge_release":
            return self.get_knowledge_release(
                str(arguments.get("release_id", "")),
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
            )
        if name == "academic.check_knowledge_gate":
            return self.check_knowledge_gate(
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
                str(arguments.get("release_id", "")),
            )
        if name == "academic.enforce_knowledge_gate":
            return self.enforce_knowledge_gate(
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
                str(arguments.get("release_id", "")),
            )
        if name == "academic.get_knowledge_audit":
            return self.get_knowledge_audit(
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
                str(arguments.get("release_id", "")),
            )
        if name == "academic.get_knowledge_provenance":
            return self.get_knowledge_provenance(
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
                str(arguments.get("release_id", "")),
            )
        if name == "academic.get_major_knowledge":
            return self.get_major_knowledge(
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
            )
        if name == "academic.get_major_profile":
            return self.get_major_profile(
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
            )
        if name == "academic.list_courses":
            return self.list_courses(
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
                str(arguments.get("module", "")),
            )
        if name == "academic.get_student_progress":
            return self.get_student_progress(
                str(arguments.get("student", "")),
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
            )
        if name == "academic.get_academic_context":
            return self.get_academic_context(
                str(arguments.get("student", "")),
                str(arguments.get("major", "")),
                str(arguments.get("version", "")),
            )
        student_hash = str(arguments.get("student_hash", "")).strip()
        if not student_hash:
            return {"ok": False, "error": "missing required argument: student_hash"}
        refresh = _as_bool(arguments.get("refresh", False))
        try:
            if name == "academic.get_status":
                return self.get_status(student_hash, refresh=refresh, session=session)
            if name == "academic.check_risk":
                return self.check_risk(student_hash, refresh=refresh, session=session)
            if name == "academic.plan_recovery":
                return self.plan_recovery(student_hash, refresh=refresh, session=session)
            if name == "academic.get_profile":
                return self.get_profile(student_hash, refresh=refresh, session=session)
            if name == "academic.explain_decision":
                return self.explain_decision(student_hash, refresh=refresh, session=session)
            if name == "academic.get_curriculum":
                return self.get_curriculum(student_hash, refresh=refresh, session=session)
            if name == "academic.get_attribution":
                return self.get_attribution(student_hash, refresh=refresh, session=session)
            if name == "academic.get_knowledge_gap":
                return self.get_knowledge_gap(student_hash, refresh=refresh, session=session)
            if name == "academic.get_reconciliation":
                return self.get_reconciliation(student_hash, refresh=refresh, session=session)
            if name == "academic.analyze_academic_state":
                return self.analyze_academic_state(
                    student_hash, refresh=refresh, session=session
                )
            if name == "academic.get_student_profile":
                return self.get_student_profile(
                    student_hash, refresh=refresh, session=session
                )
            if name == "academic.get_academic_plan":
                return self.get_academic_plan(student_hash)
            if name == "academic.get_academic_explanation":
                return self.get_academic_explanation(student_hash)
            if name == "academic.get_dashboard":
                return self.get_dashboard(
                    student_hash, str(arguments.get("version", ""))
                )
            if name == "academic.get_snapshot_history":
                return self.get_snapshot_history(student_hash)
            if name == "academic.get_snapshot_diff":
                return self.get_snapshot_diff(
                    student_hash,
                    str(arguments.get("before_digest", "")),
                    str(arguments.get("after_digest", "")),
                )
            if name == "academic.get_academic_timeline":
                return self.get_academic_timeline(
                    student_hash, arguments.get("limit")
                )
        except ProfileValidationError as e:
            # 数据质量不合格：统一错误契约 {ok:false, error:{code, detail}}
            return {"ok": False, "error": e.to_dict()}
        except SnapshotHistoryError as e:
            # 快照历史错误（未知 digest / 无历史）：统一错误契约
            return {"ok": False, "error": e.to_dict()}
        except TimelineError as e:
            # Timeline 错误（非法 limit / start/end）：统一错误契约
            return {"ok": False, "error": e.to_dict()}
        except ValueError as e:
            if "training program not found" in str(e):
                # 专业未接入 ADE 知识库：干净拒绝，不做任何推测性判定
                return {
                    "ok": False,
                    "error": {"code": "PROGRAM_NOT_FOUND", "detail": str(e)},
                }
            raise
        return {"ok": False, "error": f"unknown academic tool: {name}"}

    def get_status(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        response = self._kernel.get_status(student_hash, refresh=refresh, session=session)
        return _wrap(response)

    def check_risk(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        result = self._kernel.check_risk(student_hash, refresh=refresh, session=session)
        return {
            "ok": True,
            "data": {
                "risk_level": result["risk_level"],
                "risk_score": result["risk_score"],
                "evidence": list(result.get("evidence", ())),
            },
        }

    def plan_recovery(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        actions = self._kernel.plan_recovery(student_hash, refresh=refresh, session=session)
        return {"ok": True, "data": {"actions": list(actions)}}

    def get_profile(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        return {"ok": True, "data": self._kernel.get_profile(student_hash, refresh=refresh, session=session)}

    def explain_decision(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        return {"ok": True, "data": self._kernel.explain_decision(student_hash, refresh=refresh, session=session)}

    def get_curriculum(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        return {"ok": True, "data": self._kernel.get_curriculum(student_hash, refresh=refresh, session=session)}

    def get_attribution(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        return {"ok": True, "data": self._kernel.get_attribution(student_hash, refresh=refresh, session=session)}

    def get_knowledge_gap(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        return {"ok": True, "data": self._kernel.get_knowledge_gap(student_hash, refresh=refresh, session=session)}

    def get_reconciliation(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """毕业审核对账：{copilot, official, comparison}（Commit 10 Step 5）。

        只读对账结果；不修改任何判定。
        """
        return {
            "ok": True,
            "data": self._kernel.get_audit_reconciliation(
                student_hash, refresh=refresh, session=session
            ),
        }

    def get_accuracy_report(self) -> dict:
        """Golden Dataset 准确率报告（Commit 11 Step 6）。

        {total_cases, agreement_rate, differences}；只读评估仓库，无副作用。
        """
        report = self._kernel.get_accuracy_report()
        return {
            "ok": True,
            "data": {
                "total_cases": report["total_cases"],
                "agreement_rate": report["agreement_rate"],
                "differences": report["difference_distribution"],
            },
        }

    def get_knowledge_pipeline_status(self) -> dict:
        """培养方案接入状态（Commit 12 Step 5 / 12.4）。

        {majors, versions, coverage, program_count, programs:[...]}：
        - majors：已接入专业列表（确定性排序）
        - versions：major → 方案版本（grade）
        - coverage：major → 语义元数据覆盖率
        只读 plan 文件元数据，无副作用，不参与任何毕业判断。
        """
        status = self._kernel.get_pipeline_status()
        return {"ok": True, "data": status}

    def get_knowledge_registry(self) -> dict:
        """知识资产注册表（Commit 13 Step 7）。

        {stats, artifacts, by_major, by_status}；只读 registry sqlite，
        无副作用，不参与任何毕业判断。
        """
        registry = self._kernel.get_knowledge_registry()
        return {"ok": True, "data": registry}

    def get_knowledge_release(
        self, release_id: str = "", major: str = "", version: str = ""
    ) -> dict:
        """知识发布视图（Commit 14 Step 7）。

        {releases, latest, stats}（release_id 给定 → {release, latest, stats}）；
        只读 release sqlite，无副作用，不参与任何毕业判断。
        """
        view = self._kernel.get_knowledge_release(release_id, major, version)
        return {"ok": True, "data": view}

    def check_knowledge_gate(
        self, major: str, version: str, release_id: str = ""
    ) -> dict:
        """知识编译闸门（Commit 16 Step 6）。

        输入 major/version（必填）+ 可选 release_id，输出 GateResult
        {ok, release_id, release_status, checks, gate_hash}。

        只读校验；data.ok = 闸门是否通过（MCP 层 ok 恒 True = 调用成功）。
        """
        if not major or not version:
            return {
                "ok": False,
                "error": "missing required argument: major/version",
            }
        result = self._kernel.get_knowledge_gate(major, version, release_id)
        return {"ok": True, "data": result}

    def enforce_knowledge_gate(
        self, major: str, version: str, release_id: str = ""
    ) -> dict:
        """强制知识闸门（Commit 17 Step 5，检查接口，非修改接口）。

        输入 major/version（必填）+ 可选 release_id；通过 → GateResult；
        未通过 → 结构化错误（KNOWLEDGE_GATE_FAILED + 完整 GateResult），
        **不吞异常**：非闸门异常原样抛出。
        """
        if not major or not version:
            return {
                "ok": False,
                "error": "missing required argument: major/version",
            }
        try:
            result = self._kernel.enforce_knowledge_gate(major, version, release_id)
        except KnowledgeGateError as e:
            # 结构化失败契约：未通过闸门 = 明确的错误，不吞
            return {"ok": False, "error": e.to_dict()}
        return {"ok": True, "data": result}

    def get_knowledge_audit(
        self, major: str = "", version: str = "", release_id: str = ""
    ) -> dict:
        """知识审计日志（Commit 18 Step 9）。

        {release_id, events:[...]}；可选按 major/version/release_id 过滤；
        只读 audit sqlite，无副作用，不参与任何毕业判断。
        """
        view = self._kernel.get_knowledge_audit(release_id, major, version)
        return {"ok": True, "data": view}

    def get_knowledge_provenance(
        self, major: str = "", version: str = "", release_id: str = ""
    ) -> dict:
        """知识溯源图（Commit 22 Step 6）。

        {major, version, release_id, release, artifacts, gate, compile,
         load, accuracy, provenance_hash}；需 major/version；
        只读 audit/registry/release 三层（零写入），无副作用，
        不参与任何毕业判断。
        """
        if not major or not version:
            return {
                "ok": False,
                "error": "missing required argument: major/version",
            }
        view = self._kernel.get_knowledge_provenance(major, version, release_id)
        return {"ok": True, "data": view}

    def get_major_knowledge(self, major: str, version: str) -> dict:
        """专业知识展示（Commit 23 修正 Step 8）——**查询接口，非 Agent**。

        major + version → {major, major_code, college, degree, duration,
        total_credit, version, academic_year, source_type, modules,
        course_count, graduation_requirements}。

        只读 data/knowledge 数据集（零写入、零状态流转），无 LLM / 无 Agent，
        不参与任何毕业判断。
        """
        if not major or not version:
            return {
                "ok": False,
                "error": "missing required argument: major/version",
            }
        try:
            data = self._kernel.get_major_knowledge(major, version)
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        return {"ok": True, "data": data}

    def get_major_profile(self, major: str, version: str) -> dict:
        """专业概览（Academic View，Commit 24 Step 7）——**查询接口，非 Agent**。

        {profile: AcademicProfile, release: 只读发布状态}。
        只读数据集 + 只读 release 反射；零写入、零状态流转。
        """
        if not major or not version:
            return {
                "ok": False,
                "error": "missing required argument: major/version",
            }
        try:
            view = self._kernel.get_academic_view(major, version)
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        return {
            "ok": True,
            "data": {
                "profile": view["profile"],
                "release": view["release"],
            },
        }

    def list_courses(
        self, major: str, version: str, module: str = ""
    ) -> dict:
        """课程列表（Academic View，Commit 24 Step 7）——**查询接口，非 Agent**。

        {courses: [CourseView], count, module}；module 可选（标识或显示名）。
        只读数据集；零写入、零状态流转。
        """
        if not major or not version:
            return {
                "ok": False,
                "error": "missing required argument: major/version",
            }
        try:
            data = self._kernel.get_academic_courses(major, version, module)
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        return {"ok": True, "data": data}

    def get_student_progress(
        self, student: str, major: str = "", version: str = ""
    ) -> dict:
        """学生学业进度（Commit 25 Step 8）——**查询接口，非 Agent**。

        {major, credits(已获学分), progress(完成率), missing(缺口要求),
         completed(已修课程), profile}；只读 fixture 数据。
        """
        if not student:
            return {
                "ok": False,
                "error": "missing required argument: student",
            }
        try:
            view = self._kernel.get_student_academic_view(student, major, version)
        except StudentNotFoundError as e:
            return {
                "ok": False,
                "error": {"code": "STUDENT_NOT_FOUND", "detail": str(e)},
            }
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        progress = view["progress"]
        return {
            "ok": True,
            "data": {
                "major": progress["major"],
                "credits": progress["earned_credit"],
                "progress": progress["completion_rate"],
                "missing": progress["missing_requirements"],
                "completed": view["completed_courses"],
                "profile": view["profile"],
            },
        }

    def get_academic_context(
        self, student: str, major: str = "", version: str = ""
    ) -> dict:
        """学生学业上下文（Academic Copilot Context Layer）——**查询接口，非 Agent**。

        {student, knowledge, intelligence, created_at, context_hash}：
        Student Profile + Academic Knowledge + Academic Intelligence
        单一确定性上下文（context_hash 时间无关、可复现）。

        只读 fixture 数据 + 知识数据集；零写入、零状态流转；
        无 Agent / 无 LLM；不参与任何毕业判断。
        """
        if not student:
            return {
                "ok": False,
                "error": "missing required argument: student",
            }
        try:
            context = self._kernel.get_academic_context(student, major, version)
        except StudentNotFoundError as e:
            return {
                "ok": False,
                "error": {"code": "STUDENT_NOT_FOUND", "detail": str(e)},
            }
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        return {"ok": True, "data": context}

    def get_academic_plan(self, student_hash: str) -> dict:
        """学业规划（Commit 26 Step 7）——**查询接口，非 Agent**。

        {student_hash, major, completed_credits, required_credits,
         remaining_credits, missing_courses, risk_level,
         recommended_actions, plan_hash}；
        Context → AcademicPlan 确定性规则装配；只读建议（不自动选课）；
        零写入、零状态流转；不参与任何毕业判断。
        """
        try:
            plan = self._kernel.get_academic_plan(student_hash)
        except StudentNotFoundError as e:
            return {
                "ok": False,
                "error": {"code": "STUDENT_NOT_FOUND", "detail": str(e)},
            }
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        return {"ok": True, "data": plan}

    def get_academic_explanation(self, student_hash: str) -> dict:
        """学业解释（Commit 27 Step 7）——**查询接口，非 Agent**。

        {student_hash, major, risk_level, explanations, summary,
         explanation_hash}；Plan → AcademicExplanation 确定性结构化解释；
        只读 fixture + 知识数据集；零写入、零状态流转；不参与任何毕业判断。
        """
        try:
            explanation = self._kernel.get_academic_explanation(student_hash)
        except StudentNotFoundError as e:
            return {
                "ok": False,
                "error": {"code": "STUDENT_NOT_FOUND", "detail": str(e)},
            }
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        return {"ok": True, "data": explanation}

    def get_dashboard(self, student_hash: str, version: str = "") -> dict:
        """学业总览（Commit 28 Step 6）——**查询接口，非 Agent**。

        {major, credits, gpa, risk, summary, recommendations}：
        Context + Plan + Explanation 组合的学生视角综合展示
        （确定性 dashboard_hash 保证同输入同输出）。

        只读 fixture + 知识数据集；零写入、零状态流转；
        不参与任何毕业判断。
        """
        try:
            dashboard = self._kernel.get_academic_dashboard(
                student_hash, version=version
            )
        except StudentNotFoundError as e:
            return {
                "ok": False,
                "error": {"code": "STUDENT_NOT_FOUND", "detail": str(e)},
            }
        except DatasetLoadError as e:
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }
        return {
            "ok": True,
            "data": {
                "major": dashboard["major"],
                "credits": dashboard["credits"],
                "gpa": dashboard["gpa"],
                "risk": dashboard["risk_level"],
                "summary": dashboard["risk_summary"],
                "recommendations": dashboard["recommendations"],
            },
        }

    def analyze_academic_state(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """学业智能分析（Commit 23 Step 5）。

        {student_hash, gpa, gpa_class, credit_progress, graduation_status,
         risks, recommendations, risk_level, insight_hash}；
        只读（零写入、零状态流转），无副作用，不参与任何毕业判断。
        """
        return {
            "ok": True,
            "data": self._kernel.analyze_academic_state(
                student_hash, refresh=refresh, session=session
            ),
        }

    def get_student_profile(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """学生学业画像（Commit 24 Step 6）——**查询接口，非 Agent**。

        {student, major, progress, gpa, risk, insight}；
        Transcript + Knowledge Dataset → Academic Profile + Academic Insight；
        只读（零写入、零状态流转），无 LLM / 无自动决策。
        """
        try:
            return {
                "ok": True,
                "data": self._kernel.get_student_profile(
                    student_hash, refresh=refresh, session=session
                ),
            }
        except DatasetLoadError as e:
            # 知识数据集未收录该专业/版本：干净拒绝（不臆造画像）
            return {
                "ok": False,
                "error": {"code": "MAJOR_NOT_FOUND", "detail": str(e)},
            }

    def get_snapshot_history(self, student_hash: str) -> dict:
        """快照历史（Commit 38 Step 9）——**只读**。

        {student_hash, count, snapshots:[{snapshot_digest, session_id,
        source_name, captured_at, seq, academic_snapshot, profile_hash,
        context_hash, plan_hash, explanation_hash, dashboard_hash}]}。

        capture order ASC（不可变历史）；无历史学生 → count=0（不是错误）。
        只读展示；MCP 不提供 refresh（状态变更操作，默认只读）。
        """
        return {
            "ok": True,
            "data": self._kernel.get_snapshot_history(student_hash),
        }

    def get_snapshot_diff(
        self,
        student_hash: str,
        before_digest: str = "",
        after_digest: str = "",
    ) -> dict:
        """快照差异（Commit 38 Step 9）——**只读**。

        {student_hash, added_courses, removed_courses, changed_courses,
        credits_before/after/delta, status_before/after, major_before/after,
        snapshot_changed, diff_hash}。

        纯数据层比较（不重算 GPA / 风险 / 毕业 / 规划）；diff_hash
        确定性、时间无关；未知 digest → {ok:false, SNAPSHOT_NOT_FOUND}。
        """
        return {
            "ok": True,
            "data": self._kernel.get_snapshot_diff(
                student_hash, before_digest, after_digest
            ),
        }

    def get_academic_timeline(self, student_hash: str, limit: Any = None) -> dict:
        """学业时间线（Commit 39 Step 7）——**只读**。

        {student_hash, event_count, events:[...], timeline_hash}；
        limit 缺省 → 完整 Timeline；limit 给定 → 最近 N 条事件
        （limit 非法：非正整数 → {ok:false, INVALID_TIMELINE}，不静默）。

        只读派生视图：无 refresh / 无 source switching / 无 write action；
        事件只有 7 种数据层类型，无 GPA/风险/趋势/推荐。
        """
        if limit is None:
            data = self._kernel.get_academic_timeline(student_hash)
        else:
            data = self._kernel.get_recent_academic_events(
                student_hash, limit=int(limit)
            )
        return {"ok": True, "data": data}
