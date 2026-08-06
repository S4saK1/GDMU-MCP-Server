"""Academic Copilot service - ADE Stage 5.5 (ADR-0030).

Routes a CopilotQuery to one fixed intent handler. The service owns no
business logic: graduation status comes from the AuditSnapshot, risk from
the RiskAssessment, what-if answers from the WhatIfSimulator, and recovery
plans from the RecoveryPlanner.
"""

from __future__ import annotations

from planner.models import RecoveryGoal
from planner.planner import RecoveryPlanner
from simulation.scenario import build_scenario, operation_from_dict
from simulation.simulator import SimulationContext, WhatIfSimulator

from .context import CopilotContextBuilder
from .explain import render_action, render_evidence_line, risk_label
from .intent import QueryIntent
from .response import CopilotResponse

_HANDLER_NAMES = {
    QueryIntent.GRADUATION_STATUS: "_handle_graduation_status",
    QueryIntent.RISK_EXPLANATION: "_handle_risk_explanation",
    QueryIntent.MISSING_REQUIREMENTS: "_handle_missing_requirements",
    QueryIntent.WHAT_IF_ANALYSIS: "_handle_what_if",
    QueryIntent.RECOVERY_PLAN: "_handle_recovery",
    QueryIntent.PROGRESS_SUMMARY: "_handle_progress_summary",
}

_MISSING_STATUSES = ("MISSING", "PARTIAL")


class AcademicCopilot:
    """Query -> Intent -> Domain Service."""

    VERSION = "1.0.0"

    def __init__(self, knowledge_repo, matcher_service, rules_json_path=None):
        self._knowledge_repo = knowledge_repo
        self._matcher_service = matcher_service
        self._rules_json_path = rules_json_path
        self._context_builder = CopilotContextBuilder(
            knowledge_repo, matcher_service, rules_json_path
        )

    def build_context(
        self,
        student_id,
        transcript,
        major="",
        grade="",
        program_id="",
        goal=None,
        include_plans=False,
    ):
        return self._context_builder.build(
            student_id,
            transcript,
            major=major,
            grade=grade,
            program_id=program_id,
            goal=goal,
            include_plans=include_plans,
        )

    def _simulator(self, context):
        return self.simulator_for(context)

    def simulator_for(self, context):
        """Public simulator factory bound to a context transcript."""
        return WhatIfSimulator(
            SimulationContext(
                transcript=context.transcript,
                knowledge_repo=self._knowledge_repo,
                matcher_service=self._matcher_service,
                rules_json_path=self._rules_json_path,
            )
        )

    def answer(self, query, context) -> CopilotResponse:
        handler_name = _HANDLER_NAMES.get(query.intent, "")
        handler = getattr(self, handler_name, None)
        if handler is None:
            raise ValueError(f"unsupported intent: {query.intent}")
        return handler(query, context)

    def _respond(
        self, query, summary, facts, evidence, actions, decision, sources
    ) -> CopilotResponse:
        return CopilotResponse(
            type=query.intent.value,
            summary=summary,
            facts=tuple(facts),
            evidence=tuple(evidence),
            actions=tuple(actions),
            sources=tuple(sources),
            decision=dict(decision),
            query_id=query.query_id,
        )

    def _handle_graduation_status(self, query, context) -> CopilotResponse:
        snapshot = context.snapshot
        status = snapshot.status
        summary = "当前可以毕业" if status == "PASS" else "当前无法毕业"
        facts = [f"毕业状态：{status}"]
        facts.extend(
            f"缺少：{item.name}"
            for item in snapshot.coverage.items
            if item.status in _MISSING_STATUSES
        )
        evidence = [
            {
                "type": "audit_status",
                "source": "audit_snapshot",
                "id": snapshot.snapshot_id,
                "detail": status,
            }
        ]
        evidence.extend(
            {
                "type": e.evidence_type,
                "source": "risk_assessment",
                "id": e.evidence_id,
                "detail": render_evidence_line(e),
            }
            for e in context.risk.reasons[:10]
        )
        decision = {
            "status": status,
            "snapshot_id": snapshot.snapshot_id,
            "risk_level": context.risk.risk_level.value,
        }
        sources = [
            {"kind": "audit_snapshot", "id": snapshot.snapshot_id},
            {"kind": "risk_assessment", "id": context.risk.assessment_id},
        ]
        return self._respond(query, summary, facts, evidence, [], decision, sources)

    def _handle_risk_explanation(self, query, context) -> CopilotResponse:
        risk = context.risk
        summary = f"当前风险等级：{risk_label(risk.risk_level.value)}"
        facts = [render_evidence_line(e) for e in risk.reasons]
        evidence = [
            {
                "type": "risk_assessment",
                "source": "risk_assessment",
                "id": risk.assessment_id,
                "detail": (
                    f"risk_level={risk.risk_level.value}, "
                    f"risk_score={risk.risk_score}"
                ),
            }
        ]
        evidence.extend(
            {
                "type": e.evidence_type,
                "source": "risk_assessment",
                "id": e.evidence_id,
                "detail": render_evidence_line(e),
                "weight": e.weight,
            }
            for e in risk.reasons
        )
        decision = {
            "risk_level": risk.risk_level.value,
            "risk_score": risk.risk_score,
            "assessment_id": risk.assessment_id,
            "snapshot_id": risk.snapshot_id,
        }
        sources = [
            {"kind": "risk_assessment", "id": risk.assessment_id},
            {"kind": "audit_snapshot", "id": context.snapshot.snapshot_id},
        ]
        return self._respond(query, summary, facts, evidence, [], decision, sources)

    def _handle_missing_requirements(self, query, context) -> CopilotResponse:
        progress = context.progress
        summary = (
            f"缺少课程 {len(progress.missing_courses)} 门、"
            f"要求 {len(progress.missing_requirements)} 项"
        )
        facts = [f"缺少课程：{c}" for c in progress.missing_courses]
        facts += [f"缺少要求：{r}" for r in progress.missing_requirements]
        evidence = [
            {
                "type": "coverage_gap",
                "source": "audit_snapshot",
                "id": context.snapshot.snapshot_id,
                "detail": f"{item.name}: gap {item.gap}",
            }
            for item in context.snapshot.coverage.items
            if item.status in _MISSING_STATUSES
        ]
        decision = {
            "missing_courses": len(progress.missing_courses),
            "missing_requirements": len(progress.missing_requirements),
            "snapshot_id": context.snapshot.snapshot_id,
        }
        sources = [{"kind": "audit_snapshot", "id": context.snapshot.snapshot_id}]
        return self._respond(query, summary, facts, evidence, [], decision, sources)

    def _handle_progress_summary(self, query, context) -> CopilotResponse:
        progress = context.progress
        summary = f"完成进度 {progress.completion_percentage}%"
        facts = [
            f"已修学分：{progress.completed}",
            f"总要求：{progress.total_required}",
            f"剩余学分：{progress.remaining}",
            f"完成比例：{progress.progress}",
        ]
        evidence = [
            {
                "type": "progress",
                "source": "academic_progress",
                "id": progress.digest(),
                "detail": summary,
            }
        ]
        decision = {
            "completed": progress.completed,
            "remaining": progress.remaining,
            "progress": progress.progress,
            "snapshot_id": context.snapshot.snapshot_id,
        }
        sources = [{"kind": "academic_progress", "id": progress.digest()}]
        return self._respond(query, summary, facts, evidence, [], decision, sources)

    def _handle_what_if(self, query, context) -> CopilotResponse:
        operations = query.parameters.get("operations", ())
        if not operations:
            return self._respond(
                query,
                "未提供模拟操作",
                ["请在 parameters.operations 中提供模拟操作"],
                [],
                [],
                {"status": "NO_OPERATIONS"},
                [],
            )
        scenario = build_scenario(
            context.snapshot.snapshot_id,
            [operation_from_dict(op) for op in operations],
        )
        result = self._simulator(context).simulate(context.snapshot, scenario)
        status_b = result.projected_snapshot.status
        risk_b = risk_label(result.projected_risk.risk_level.value)
        summary = f"模拟后状态：{status_b}，风险：{risk_b}"
        facts = [
            f"状态：{context.snapshot.status} -> {status_b}",
            f"风险：{risk_label(result.base_risk.risk_level.value)} -> {risk_b}",
            f"学分变化：{result.diff.credits_change:+.2f}",
        ]
        evidence = [
            {
                "type": "simulation",
                "source": "simulation_engine",
                "id": result.simulation_hash,
                "detail": f"simulation_hash={result.simulation_hash}",
            }
        ]
        evidence.extend(
            {
                "type": "replay_change",
                "source": "replay_engine",
                "id": result.diff.snapshot_b_id,
                "detail": f"{change.rule}: {change.status_a} -> {change.status_b}",
            }
            for change in result.diff.evidence_changes
        )
        decision = {
            "status": status_b,
            "snapshot_id": result.projected_snapshot.snapshot_id,
            "risk_level": result.projected_risk.risk_level.value,
        }
        sources = [
            {"kind": "audit_snapshot", "id": context.snapshot.snapshot_id},
            {"kind": "simulation", "id": result.simulation_hash},
        ]
        actions = [
            {"kind": op.get("type"), "course": op.get("course"), "credits": op.get("credits", 0)}
            for op in operations
        ]
        return self._respond(query, summary, facts, evidence, actions, decision, sources)

    def _handle_recovery(self, query, context) -> CopilotResponse:
        parameters = query.parameters
        goal = RecoveryGoal(
            target_status=parameters.get("target_status", "PASS"),
            deadline=parameters.get("deadline", ""),
            constraints=tuple(parameters.get("constraints", ())),
        )
        planner = RecoveryPlanner(self._simulator(context))
        result = planner.plan(context.snapshot, goal)
        if not result.plans:
            return self._respond(
                query,
                "当前约束下无可行方案",
                [f"outcome: {result.outcome}"],
                [
                    {
                        "type": "planner",
                        "source": "planner_engine",
                        "id": result.plan_hash,
                        "detail": result.outcome,
                    }
                ],
                [],
                {"status": "NO_FEASIBLE_PLAN", "plan_hash": result.plan_hash},
                [{"kind": "planner", "id": result.plan_hash}],
            )
        top = result.plans[0]
        summary = f"已找到 {len(result.plans)} 个补救方案"
        facts = [
            f"方案{i + 1}：{', '.join(render_action(a) for a in p.actions)}"
            f"（预计状态 {p.expected_result['status']}，"
            f"风险 {p.expected_result['risk_level']}）"
            for i, p in enumerate(result.plans[:3])
        ]
        evidence = [
            {
                "type": "planner",
                "source": "planner_engine",
                "id": result.plan_hash,
                "detail": f"plans={len(result.plans)}",
            }
        ]
        evidence.extend(dict(e) for e in top.evidence)
        decision = {
            "status": "PASS",
            "plan_hash": top.plan_hash,
            "simulation_hash": top.final_simulation_hash,
            "risk_level": top.expected_result["risk_level"],
        }
        sources = [
            {"kind": "planner", "id": result.plan_hash},
            {"kind": "simulation", "id": top.final_simulation_hash},
        ]
        return self._respond(
            query, summary, facts, evidence, [a.to_dict() for a in top.actions], decision, sources
        )
