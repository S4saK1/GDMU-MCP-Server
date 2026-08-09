"""CopilotKernel 组合根 — 只接线，不判断。

组合：Data Bridge（gdmu_agent 工具）+ ADE KnowledgeRepository + AcademicCopilotApplication。

重要约束：Kernel 自身不计算学分、不判定 PASS/FAIL、不计算风险、不生成建议——
全部委托 ADE（context_for → answer 的现有 handler）。

装配参考：packages/ade/tests/test_mcp_adapter.py（build_projection + KnowledgeRepository
+ OntologyRepository + OntologyMatcherService + AcademicCopilotApplication）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from academic_copilot.paths import install

install()

from application.academic_service import AcademicCopilotApplication
from copilot.context import CopilotContext
from copilot.intent import QueryIntent, build_query
from copilot.response import CopilotResponse
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.hash import projection_hash
from knowledge.ontology.normalizer import normalize_course_name
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from student.models import CourseRecord
from student.profile import StudentProfile, StudentStatus

from academic_copilot.bridge import (
    CjDataSource,
    GrxxDataSource,
    build_student_profile,
    fetch_transcript,
)
from academic_copilot.curriculum.attribution import build_attribution_report
from academic_copilot.curriculum.gap_analyzer import build_gap_report
from academic_copilot.curriculum.model import CurriculumModel
from academic_copilot.evaluation.repository import EvaluationRepository
from academic_copilot.evaluation.service import AccuracyService
from academic_copilot.intelligence.analyzer import AcademicAnalyzer, KnowledgeContext
from academic_copilot.knowledge_audit.provenance import KnowledgeProvenanceService
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.knowledge_gate.checker import KnowledgeGateChecker
from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_pipeline.compile import compile_knowledge
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.repository import KnowledgeRegistryRepository
from academic_copilot.reconciliation.model import ComparisonStatus, GraduationAuditRecord
from academic_copilot.reconciliation.repository import ReconciliationRepository
from academic_copilot.reconciliation.service import (
    compare,
    extract_copilot_payload,
    normalize_official_record,
)
from academic_copilot.snapshot import StudentSnapshot
from academic_copilot.state import StateRepository, StudentState
from academic_copilot.validation import ProfileValidationError, validate_profile

_ACF_ROOT = Path(__file__).resolve().parents[1] / "academic-copilot-framework"
_ADE_ROOT = _ACF_ROOT / "packages" / "ade"


def _response_from_dict(data: dict) -> CopilotResponse:
    """从 CopilotResponse.to_dict() 反序列化（response 缓存命中路径）。"""
    return CopilotResponse(
        type=data.get("type", ""),
        summary=data.get("summary", ""),
        facts=tuple(data.get("facts", ())),
        evidence=tuple(data.get("evidence", ())),
        actions=tuple(data.get("actions", ())),
        sources=tuple(data.get("sources", ())),
        decision=dict(data.get("decision", {})),
        query_id=data.get("query_id", ""),
    )


def _profile_from_dict(data: dict) -> StudentProfile:
    """从 StudentProfile.to_dict() 反序列化（state 缓存命中路径）。"""
    courses = tuple(
        CourseRecord(
            course_name=c["course_name"],
            course_code=c.get("course_code", ""),
            credits=c.get("credits", 0.0),
            grade=c.get("grade"),
            grade_level=c.get("grade_level"),
            semester=c.get("semester", ""),
            course_type=c.get("course_type", ""),
            is_passed=c.get("is_passed", True),
            source=c.get("source", ""),
        )
        for c in data.get("completed_courses", ())
    )
    return StudentProfile(
        student_id_hash=data["student_id_hash"],
        major=data["major"],
        grade=data["grade"],
        completed_courses=courses,
        credits_earned=data.get("credits_earned", 0.0),
        current_status=StudentStatus(data.get("current_status", "ACTIVE")),
    )


def _resolve_plan_context(plans_dir: Path) -> tuple[str, str]:
    """从培养方案 JSON 解析闸门上下文（major, version）。

    与 get_pipeline_status 同口径：major 支持 dict（{name}）与字符串两种形态；
    grade 作为版本（如 2023）。解析失败抛 KnowledgeGateError（fail-fast）。
    """
    plan_json = min(plans_dir.glob("*.json"))
    try:
        plan = json.loads(plan_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise KnowledgeGateError(
            f"knowledge release cannot be loaded: 无法读取培养方案 {plan_json}"
        ) from exc
    major_raw = plan.get("major", {}) if isinstance(plan, dict) else {}
    major = (
        major_raw.get("name", "") if isinstance(major_raw, dict) else str(major_raw or "")
    )
    version = str(plan.get("grade") or "") if isinstance(plan, dict) else ""
    if not major or not version:
        raise KnowledgeGateError(
            f"knowledge release cannot be loaded: 培养方案缺少 major/grade "
            f"（{plan_json}）"
        )
    return major, version


def _enforce_build_gate(
    plans_dir: Path,
    registry_repo: KnowledgeRegistryRepository,
    release_repo: KnowledgeReleaseRepository,
    enforce: bool,
    audit_service: KnowledgeAuditService | None = None,
) -> dict:
    """build() 知识闸门：加载知识前强制执行（Commit 17 Step 3）。

    - enforce=True（默认）：解析 major/version → enforcer.enforce()
      （fail-fast，未通过抛 KnowledgeGateError）→ 记录 gate_status；
      每次执行都落 GATE_CHECK 审计事件（Commit 18，审计观察者）；
    - enforce=False：跳过（显式关闭，供聚焦其他层的单元测试）；
      gate_status.enforced=False，gate_ok=True（未观察到失败），gate_hash=""。
    """
    if not enforce:
        return {
            "major": "",
            "version": "",
            "release_id": "",
            "gate_ok": True,
            "gate_hash": "",
            "enforced": False,
        }
    major, version = _resolve_plan_context(plans_dir)
    enforcer = KnowledgeGateEnforcer(
        registry_repository=registry_repo,
        release_repository=release_repo,
        audit_service=audit_service,
    )
    result = enforcer.enforce(major, version)
    return {
        "major": major,
        "version": version,
        "release_id": result.release_id,
        "gate_ok": result.ok,
        "gate_hash": result.gate_hash,
        "enforced": True,
    }


def _record_knowledge_load_audit(
    audit_service: KnowledgeAuditService | None,
    db: Path,
    gate_status: dict,
    plans_dir: Path,
) -> None:
    """KNOWLEDGE_LOAD 审计（Commit 21 Step 3）：知识加载成功后记录。

    - 只在**实际加载成功**（KnowledgeRepository 构造后）调用——加载失败
      （compile / build_projection 抛错）时不会抵达 → 失败不记录；
    - **审计是观察者**：审计失败（含 projection_hash 计算异常）被吞掉，
      绝不反向影响知识加载（无 bypass / 无降级 / 无重试）；
    - major / version / release_id 取自闸门上下文（gate_status）；
      闸门显式关闭（单元测试路径）时从培养方案解析 major/version，
      release_id 留空 = 未治理加载，如实留痕。
    """
    if audit_service is None:
        return
    try:
        major = gate_status.get("major") or ""
        version = gate_status.get("version") or ""
        if not major or not version:
            major, version = _resolve_plan_context(plans_dir)
        audit_service.record_knowledge_load(
            major=major,
            version=version,
            release_id=str(gate_status.get("release_id") or ""),
            artifact_db=str(db),
            projection_hash=projection_hash(db),
        )
    except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响知识加载
        pass


class CopilotKernel:
    """Academic Copilot Kernel v0.1 组合根。"""

    def __init__(
        self,
        application: AcademicCopilotApplication,
        state_repo: StateRepository,
        cj_source: CjDataSource,
        grxx_source: GrxxDataSource,
        semantic_modules: tuple = (),
        course_aliases: dict | None = None,
        reconciliation_repo: ReconciliationRepository | None = None,
        evaluation_repo: EvaluationRepository | None = None,
        registry_repo: KnowledgeRegistryRepository | None = None,
        release_repo: KnowledgeReleaseRepository | None = None,
        audit_repo: AuditRepository | None = None,
        gate_status: dict | None = None,
        plans_dir: str = "",
    ):
        self._application = application
        self._state_repo = state_repo
        self._cj_source = cj_source
        self._grxx_source = grxx_source
        self._semantic_modules = tuple(semantic_modules)  # {name,type,credits,courses}（plan metadata）
        self._course_aliases = dict(course_aliases or {})  # alias → canonical（L3 归属）
        # 对账记录仓库（Commit 10）：独立存储，不触碰 state/ADE 判定链路
        self._reconciliation_repo = reconciliation_repo or ReconciliationRepository()
        # Golden Dataset 仓库（Commit 11）：只读评估数据，零判定影响
        self._evaluation_repo = evaluation_repo or EvaluationRepository()
        # 知识资产注册表（Commit 13）：只读治理视图，零判定影响
        self._registry_repo = registry_repo or KnowledgeRegistryRepository()
        # 知识发布库（Commit 14）：只读发布视图，零判定影响
        self._release_repo = release_repo or KnowledgeReleaseRepository()
        # 知识审计库（Commit 18）：不可变事件日志；观察者 + 只读查询视图
        self._audit_repo = audit_repo or AuditRepository()
        self._audit_service = KnowledgeAuditService(self._audit_repo)
        # 知识溯源（Commit 22）：只读聚合 audit + registry + release（零写入）
        self._provenance_service = KnowledgeProvenanceService(
            audit_repository=self._audit_repo,
            registry_repository=self._registry_repo,
            release_repository=self._release_repo,
        )
        # 知识闸门状态（Commit 17）：build 时强制校验结果；只读视图
        self._gate_status = dict(gate_status or {})
        # 培养方案目录（Commit 12）：pipeline status 只读扫描，不参与判定
        self._plans_dir = plans_dir

    # ── 组合根 ─────────────────────────────────────────────

    @classmethod
    def build(
        cls,
        plans_dir: str | Path | None = None,
        knowledge_db: str | Path | None = None,
        ontology_seed: str | Path | None = None,
        rules_json_path: str | Path | None = None,
        state_db: str | Path | None = None,
        reconciliation_db: str | Path | None = None,
        evaluation_db: str | Path | None = None,
        registry_db: str | Path | None = None,
        release_db: str | Path | None = None,
        audit_db: str | Path | None = None,
        cj_tool: Any = None,
        grxx_tool: Any = None,
        enforce_knowledge_gate: bool = True,
    ) -> CopilotKernel:
        """装配：知识闸门（Commit 17，默认开启）→ 知识库 → 本体 → 匹配器 → Application → State。

        - plans_dir：培养方案 plan JSON 目录（默认 gdmru 护理学）；
        - knowledge_db：ADE 知识库 sqlite（不存在则用 build_projection 从 plans_dir 生成）；
        - ontology_seed：课程本体 seed（默认 nursing_seed.json）；
        - rules_json_path：毕业规则 JSON（None 则用引擎默认 totalCredits 规则）；
        - cj_tool / grxx_tool：可注入的 gdmu_agent 工具实例（测试传 stub，缺省懒加载真实工具）；
        - audit_db：知识审计库（Commit 18，缺省 data/knowledge_audit.sqlite；
          闸门执行 / 准确率评估 / 知识加载（Commit 21）自动落审计事件，
          只读查询视图可用）；
        - enforce_knowledge_gate：**默认 True**——加载知识前强制 Knowledge Gate
          （release 存在 / RELEASED / 必需资产齐全 / APPROVED / 哈希一致）；
          未通过 → KnowledgeGateError（"knowledge release cannot be loaded"），
          内核初始化失败（fail-fast，禁止 bypass）。
        """
        plans_dir = Path(plans_dir or _ADE_ROOT / "data" / "plans" / "gdmru")
        seed = Path(
            ontology_seed
            or _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"
        )
        db = Path(knowledge_db or _ACF_ROOT / "data" / "ade.sqlite")

        # 知识审计库（Commit 18）：观察者，先于闸门装配（闸门执行即落账）
        audit_repo = AuditRepository(audit_db)
        audit_service = KnowledgeAuditService(audit_repo)

        # 知识闸门（Commit 17）：先于一切知识加载执行（fail-fast）
        registry_repo = KnowledgeRegistryRepository(registry_db)
        release_repo = KnowledgeReleaseRepository(release_db)
        gate_status = _enforce_build_gate(
            plans_dir,
            registry_repo,
            release_repo,
            enforce_knowledge_gate,
            audit_service=audit_service,
        )

        # 知识编译（Commit 19）：gate 开启时走 canonical compile 边界
        # （Compile Gate → build_projection，COMPILE_GATE 落审计）；
        # gate 显式关闭（enforce_knowledge_gate=False，聚焦其他层的单元测试）
        # 时保持原 compile 直调（Commit 17 既有语义，无静默 bypass）。
        if not db.exists():
            if enforce_knowledge_gate:
                compile_knowledge(
                    plans_dir=str(plans_dir),
                    db_path=str(db),
                    registry_repository=registry_repo,
                    release_repository=release_repo,
                    audit_repository=audit_repo,
                )
            else:
                build_projection(str(plans_dir), db_path=str(db))
        knowledge_repo = KnowledgeRepository(str(db))
        # Commit 21：知识加载成功后记录 KNOWLEDGE_LOAD（观察者；失败不影响加载，
        # 加载失败时本行不会执行 → 失败不记录）
        _record_knowledge_load_audit(audit_service, db, gate_status, plans_dir)

        plan_json = min(plans_dir.glob("*.json"))
        ontology = OntologyRepository.from_compiled_json(
            plan_json, seed if seed.exists() else None
        )
        matcher = OntologyMatcherService(ontology)

        # 语义层：plan metadata.modules（{name,type,credits,courses}）；缺失则空
        try:
            plan_data = json.loads(Path(plan_json).read_text(encoding="utf-8"))
            semantic_modules = tuple(
                plan_data.get("metadata", {}).get("modules", []) or ()
            )
        except (OSError, json.JSONDecodeError):
            semantic_modules = ()

        # L3 归属别名：seed aliases（alias → canonical_course）
        course_aliases = {}
        if seed.exists():
            try:
                seed_data = json.loads(seed.read_text(encoding="utf-8"))
                course_aliases = {
                    str(a.get("alias", "")): str(a.get("canonical_course", ""))
                    for a in seed_data.get("aliases", [])
                    if a.get("alias") and a.get("canonical_course")
                }
            except (OSError, json.JSONDecodeError):
                course_aliases = {}

        application = AcademicCopilotApplication(
            knowledge_repo, matcher, rules_json_path=rules_json_path
        )
        return cls(
            application=application,
            state_repo=StateRepository(state_db),
            cj_source=CjDataSource(tool=cj_tool),
            grxx_source=GrxxDataSource(tool=grxx_tool),
            semantic_modules=semantic_modules,
            course_aliases=course_aliases,
            reconciliation_repo=ReconciliationRepository(reconciliation_db),
            evaluation_repo=EvaluationRepository(evaluation_db),
            registry_repo=registry_repo,
            release_repo=release_repo,
            audit_repo=audit_repo,
            gate_status=gate_status,
            plans_dir=str(plans_dir),
        )

    # ── 状态解析（缓存优先；refresh 强制重抓）───────────────

    def _resolve_profile(
        self, student_hash: str, refresh: bool, session: Any = None
    ) -> StudentProfile:
        if not refresh:
            cached = self._state_repo.get(student_hash)
            if cached is not None:
                profile = _profile_from_dict(json.loads(cached.profile_json))
                self._ensure_valid(profile)
                return profile
        profile = self._fetch_profile(session)
        self._ensure_valid(profile)
        return profile

    def _ensure_valid(self, profile: StudentProfile) -> None:
        """数据质量检查（进入 ADE 前）；失败抛 ProfileValidationError。"""
        report = validate_profile(profile)
        if not report.ok:
            raise ProfileValidationError("；".join(report.errors))

    def _fetch_profile(self, session: Any = None) -> StudentProfile:
        """bridge：GrxxDataSource + CjDataSource 多学期抓取 → ADE StudentProfile。"""
        grxx = self._grxx_source.fetch(session)
        courses = fetch_transcript(
            session, grade_year=grxx.get("nj", ""), source=self._cj_source
        )
        return build_student_profile(courses, grxx)

    def _save_state(
        self, profile: StudentProfile, context: CopilotContext, response=None
    ) -> None:
        self._state_repo.upsert(
            StudentState(
                student_hash=profile.student_id_hash,
                profile_json=json.dumps(profile.to_dict(), ensure_ascii=False),
                context_hash=context.context_hash,
                snapshot_id=context.snapshot.snapshot_id,
                updated_at=datetime.now(timezone.utc).isoformat(),
                response_json=(
                    json.dumps(response.to_dict(), ensure_ascii=False)
                    if response is not None
                    else ""
                ),
            )
        )

    # ── 业务入口（全部委托 ADE，Kernel 零判定逻辑）─────────

    def get_status(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> CopilotResponse:
        """毕业状态：response 缓存 →（未命中）bridge 抓取 → context_for → answer。"""
        if not refresh:
            cached = self._state_repo.get(student_hash)
            if cached is not None and cached.response_json:
                return _response_from_dict(json.loads(cached.response_json))
        profile = self._resolve_profile(student_hash, refresh, session)
        context = self._application.context_for(profile)
        query = build_query(
            f"kernel-{context.context_hash[:8]}",
            student_hash,
            text="我还能不能按时毕业",
        )
        response = self._application.answer(query, context)
        self._save_state(profile, context, response)
        return response

    def check_risk(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """风险解释（委托 ADE RISK_EXPLANATION handler），返回 risk_level/risk_score。"""
        profile = self._resolve_profile(student_hash, refresh, session)
        context = self._application.context_for(profile)
        query = build_query(
            f"kernel-{context.context_hash[:8]}",
            student_hash,
            intent=QueryIntent.RISK_EXPLANATION,
        )
        response = self._application.answer(query, context)
        return {
            "risk_level": response.decision.get("risk_level"),
            "risk_score": response.decision.get("risk_score"),
            "evidence": list(response.evidence),
        }

    def plan_recovery(
        self,
        student_hash: str,
        goal: dict | None = None,
        refresh: bool = False,
        session: Any = None,
    ) -> list:
        """补救计划（委托 ADE RECOVERY_PLAN handler），返回 actions 列表。"""
        profile = self._resolve_profile(student_hash, refresh, session)
        context = self._application.context_for(profile)
        query = build_query(
            f"kernel-{context.context_hash[:8]}",
            student_hash,
            intent=QueryIntent.RECOVERY_PLAN,
            parameters={"target_status": "PASS", **(goal or {})},
        )
        response = self._application.answer(query, context)
        return list(response.actions)

    def get_profile(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """学生画像：snapshot + student + academic_status。

        复用 response/state 缓存，不重复查询教务；snapshot 由 ADE 输出组装。
        """
        response = self.get_status(student_hash, refresh=refresh, session=session)
        profile = self._resolve_profile(student_hash, refresh=False, session=session)
        context = self._application.context_for(profile)
        snapshot = StudentSnapshot.from_context(context)
        return {
            "snapshot": snapshot.to_dict(),
            "student": {
                "student_id_hash": profile.student_id_hash,
                "major": profile.major,
                "grade": profile.grade,
                "credits_earned": profile.credits_earned,
                "current_status": profile.current_status.value,
            },
            "academic_status": {
                "status": response.decision.get("status"),
                "risk_level": response.decision.get("risk_level"),
                "facts": list(response.facts),
            },
        }

    def explain_decision(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """毕业解释（"为什么不能毕业"）：只重新组织 ADE 输出，不做任何分析。

        reasons/missing_items 来自现有 response.facts（缺少：…）与 evidence；
        suggested_actions 来自现有 ADE RECOVERY_PLAN handler。
        """
        response = self.get_status(student_hash, refresh=refresh, session=session)
        missing_items = [str(f) for f in response.facts if str(f).startswith("缺少")]
        reasons = []
        for item in missing_items:
            reasons.append(
                {
                    "type": "missing_requirement",
                    "description": item,
                    "evidence": [
                        dict(e)
                        for e in response.evidence
                        if e.get("type") in ("audit_status", "coverage_gap")
                    ],
                }
            )
        actions = self.plan_recovery(student_hash, refresh=False, session=session)

        # 语义模块缺口（Commit 7.2 Step 5）：有声明学分且未满足 → 结构化原因
        module_reasons = []
        if self._semantic_modules:
            profile = self._resolve_profile(student_hash, refresh=False, session=session)
            completion = self._semantic_completion(profile)
            for mod in self._semantic_modules:
                required = float(mod.get("credits") or 0.0)
                if required <= 0:
                    continue  # 无声明要求（方向/实践/证书），不推测缺口
                missing = round(required - completion.get(mod.get("name", ""), 0.0), 2)
                if missing > 0.005:
                    module_reasons.append(
                        {
                            "type": mod.get("type", "UNKNOWN"),
                            "reason": f"{mod.get('name', '')} 模块未满足",
                            "missing_credit": missing,
                        }
                    )
        else:
            module_reasons.append(
                {
                    "type": "UNKNOWN",
                    "reason": "方案无语义元数据，无法定位模块缺口",
                    "missing_credit": None,
                }
            )

        return {
            "status": response.decision.get("status"),
            "reasons": reasons,
            "missing_items": missing_items,
            "suggested_actions": list(actions),
            "module_reasons": module_reasons,
        }

    def get_audit_reconciliation(
        self,
        student_hash: str,
        official_record: dict | None = None,
        refresh: bool = False,
        session: Any = None,
    ) -> dict:
        """毕业审核对账（Commit 10 Step 4）：Copilot 结果 vs 人工 record → compare。

        - copilot 侧：复用 get_status（response 缓存命中则零 ADE/教务调用）；
        - official 侧：优先调用方传入的人工录入（模板 dict），否则读对账仓库；
        - 只「读取 + 比较 + 持久化对账记录」；**绝不修改任何判定**
          （get_status 链路不受影响，本方法独立存储对账记录）。

        返回 {copilot, official, comparison}；comparison 含
        {status_match, differences, confidence, comparison_status, record_hash}。
        """
        response = self.get_status(student_hash, refresh=refresh, session=session)
        profile = self._resolve_profile(student_hash, refresh=False, session=session)
        copilot = extract_copilot_payload(response)

        stored = self._reconciliation_repo.get(student_hash)
        if official_record is not None:
            official = normalize_official_record(official_record)
        elif stored is not None:
            official = stored.official_payload()
        else:
            official = {}

        comparison = compare(copilot, official)
        if not official:
            comparison_status = ComparisonStatus.PENDING
        elif comparison["status_match"] and not comparison["differences"]:
            comparison_status = ComparisonStatus.MATCH
        else:
            comparison_status = ComparisonStatus.DIFFERENT

        record = GraduationAuditRecord(
            student_hash=student_hash,
            major=profile.major,
            grade=profile.grade,
            copilot_status=copilot["status"],
            copilot_missing_credits=copilot["missing_credits"],
            copilot_evidence_hash=copilot["evidence_hash"],
            official_status=official.get("status", ""),
            official_missing_items=tuple(official.get("missing_items", ())),
            official_source=official.get("source", ""),
            comparison_status=comparison_status,
        )
        self._reconciliation_repo.upsert(record)

        return {
            "copilot": copilot,
            "official": official,
            "comparison": {
                **comparison,
                "comparison_status": comparison_status.value,
                "record_hash": record.record_hash,
            },
        }

    # ── Golden Dataset（Commit 11）：只读评估数据 ──────────

    def get_accuracy_report(self, release_id: str | None = None) -> dict:
        """Golden Dataset 准确率报告（Commit 11 Step 5 / Commit 14 Step 8）。

        只读 evaluation repository（golden_cases），输出
        {total_cases, match_count, different_count, pending_count,
         agreement_rate, difference_distribution, errors, release_ids}。

        - release_id 可选：仅统计绑定该发布的黄金样本（Commit 14 Step 8）；
        - release_ids：样本中出现的发布标识集合（确定性排序，空集合表示未绑定）。

        不触碰 state / ADE / reconciliation 链路，get_status 完全不受影响。

        Commit 18：每次评估完成后自动登记 ACCURACY_EVALUATION 审计事件
        （审计是观察者，失败不影响评估结果）。
        """
        return AccuracyService(
            self._evaluation_repo, audit_repository=self._audit_repo
        ).evaluate(release_id=release_id)

    # ── Knowledge Pipeline（Commit 12）：只读 artifact 元数据 ──

    def get_pipeline_status(self) -> dict:
        """培养方案接入状态（Commit 12 Step 4 / 12.4 聚合视图）。

        只读 plans_dir 下所有 plan JSON 的 artifact metadata
        （major/grade/total_credits/课程数/semantic_version/语义元数据覆盖率）；
        不接入业务：get_status 链路完全不受影响。

        metadata_coverage = Σ(metadata.modules.credits) / total_credits
        （语义元数据覆盖的总学分比例；无 metadata 的 plan 为 None）。

        返回（12.4 新增聚合视图，program_count/programs 向后兼容）：
        - majors：已接入专业名列表（确定性排序）
        - versions：major → 方案版本（grade，如 2023）
        - coverage：major → 语义元数据覆盖率（metadata_coverage）
        """
        plans_dir = Path(self._plans_dir) if self._plans_dir else None
        programs = []
        if plans_dir is not None and plans_dir.exists():
            for plan_file in sorted(plans_dir.rglob("*.json")):
                try:
                    plan = json.loads(plan_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(plan, dict) or "major" not in plan:
                    continue
                major = plan.get("major", {})
                major_name = (
                    major.get("name", "") if isinstance(major, dict) else str(major)
                )
                if not major_name:
                    continue
                modules = plan.get("module_groups", [])
                course_count = sum(
                    len(m.get("courses", []))
                    for mg in modules
                    for m in mg.get("modules", [])
                )
                metadata = plan.get("metadata", {}) if isinstance(plan, dict) else {}
                semantic_modules = metadata.get("modules", []) if metadata else []
                total_credits = float(plan.get("total_credits") or 0.0)
                semantic_credits = sum(
                    float(m.get("credits") or 0.0) for m in semantic_modules
                )
                programs.append(
                    {
                        "major": major_name,
                        "grade": str(plan.get("grade") or ""),
                        "total_credits": total_credits,
                        "course_count": course_count,
                        "module_count": len(modules),
                        "semantic_version": (
                            str(metadata.get("semantic_version") or "")
                            if metadata
                            else ""
                        ),
                        "semantic_module_count": len(semantic_modules),
                        "metadata_coverage": (
                            round(semantic_credits / total_credits, 4)
                            if total_credits > 0 and semantic_credits > 0
                            else None
                        ),
                        "source_file": str(
                            (plan.get("meta") or {}).get("source_file") or ""
                        ),
                    }
                )
        # 12.4：聚合视图（只读 artifact metadata，不参与任何判定）
        majors = sorted(p["major"] for p in programs)
        return {
            "program_count": len(programs),
            "programs": programs,
            "majors": majors,
            "versions": {p["major"]: p["grade"] for p in programs},
            "coverage": {p["major"]: p["metadata_coverage"] for p in programs},
        }

    # ── 知识资产注册表（Commit 13）：只读治理视图 ──────────

    def get_knowledge_registry(self) -> dict:
        """知识资产注册表只读视图（Commit 13 Step 6）。

        读取 knowledge_registry.sqlite：
        {stats, artifacts:[{artifact_id, major, version, artifact_type, path,
         source_hash, generated_at, status}], by_major, by_status}。

        只读治理数据；不修改注册表、不参与任何毕业判定。
        """
        artifacts = self._registry_repo.list()
        by_major: dict[str, list[dict]] = {}
        by_status: dict[str, list[dict]] = {}
        for artifact in artifacts:
            d = artifact.to_dict()
            by_major.setdefault(d["major"], []).append(d)
            by_status.setdefault(d["status"], []).append(d)
        return {
            "stats": self._registry_repo.stats(),
            "artifacts": [a.to_dict() for a in artifacts],
            "by_major": by_major,
            "by_status": by_status,
        }

    # ── 知识发布（Commit 14）：只读发布视图 ───────────────

    def get_knowledge_release(
        self,
        release_id: str = "",
        major: str = "",
        version: str = "",
    ) -> dict:
        """知识发布只读视图（Commit 14 Step 6）。

        读取 knowledge_release.sqlite：
        - release_id 给定 → {release, latest, stats}（单条详情）；
        - 否则 → {releases, latest, stats}（可选 major/version 过滤）。

        latest = 当前生效发布（status=RELEASED 中最新；已回滚不参与）。

        只读发布数据；不修改发布库、不参与任何毕业判定。
        """
        latest = self._release_repo.latest(major=major or None, version=version or None)
        if release_id:
            release = self._release_repo.get(release_id)
            return {
                "release": release.to_dict() if release else None,
                "latest": latest.to_dict() if latest else None,
                "stats": self._release_repo.stats(),
            }
        releases = (
            self._release_repo.list_by_major(major, version or None)
            if major
            else self._release_repo.list()
        )
        return {
            "releases": [r.to_dict() for r in releases],
            "latest": latest.to_dict() if latest else None,
            "stats": self._release_repo.stats(),
        }

    # ── 知识闸门（Commit 16/17）：只读编译闸门 + 强制边界 ──

    def get_knowledge_gate_status(self) -> dict:
        """知识闸门状态视图（Commit 17 Step 4，只读）。

        返回 build 时闸门的上下文与结果：
        {major, version, release_id, gate_ok, gate_hash, enforced}。

        - enforced=True：build 时已强制执行，gate_ok=通过结果、gate_hash=结果哈希；
        - enforced=False：闸门显式关闭（gate_ok=True 表示未观察到失败，
          gate_hash=""）。只读；不触发任何校验或状态流转。
        """
        return dict(self._gate_status)

    def enforce_knowledge_gate(
        self, major: str, version: str, release_id: str = ""
    ) -> dict:
        """运行期强制闸门（Commit 17 Step 5，检查接口，非修改接口）。

        用 kernel 装配的 registry + release 仓库强制执行五项检查；
        未通过 → 抛 KnowledgeGateError（"knowledge release cannot be loaded"，
        携带 GateResult）；通过 → 返回 GateResult dict。

        只读校验；不自动修复 / 不自动发布 / 不降级 / 无 bypass。
        """
        enforcer = KnowledgeGateEnforcer(
            registry_repository=self._registry_repo,
            release_repository=self._release_repo,
            audit_service=self._audit_service,
        )
        return enforcer.enforce(major, version, release_id=release_id).to_dict()

    def get_knowledge_gate(
        self, major: str, version: str, release_id: str = ""
    ) -> dict:
        """知识编译闸门只读视图（Commit 16 Step 5）。

        校验该 major:version 的当前生效发布（或指定 release_id）是否可消费：
        {ok, release_id, release_status, checks, gate_hash}。

        只读 registry + release 两层状态；零判定影响（get_status 链路不受影响）。
        """
        checker = KnowledgeGateChecker(
            registry_repository=self._registry_repo,
            release_repository=self._release_repo,
        )
        return checker.validate_knowledge_release(
            major, version, release_id=release_id
        ).to_dict()

    # ── 专业知识展示（Commit 23 修正 Step 8）：只读数据集查询 ──

    def get_major_knowledge(self, major: str, version: str) -> dict:
        """专业知识展示视图（Commit 23 修正 Step 8）——**查询接口，非 Agent**。

        major 支持专业名（如 医学影像技术）、专业代码（如 101003）、
        注册表字符串（如 医学影像技术(101003)）三种形态；加载数据集 →
        RuntimeKnowledgeQuery（plan + package）→

        {major, major_code, college, degree, duration, total_credit,
         version, academic_year, source_type, modules, course_count,
         graduation_requirements}

        只读 data/knowledge 数据集（零写入、零状态流转）；无 Agent / 无 LLM；
        不参与任何毕业判定（get_status 链路完全不受影响）。
        """
        from academic_copilot.knowledge_dataset import (
            DatasetLoader,
            DatasetValidator,
            RuntimeKnowledgeQuery,
        )

        loader = DatasetLoader()
        package = loader.load_major_any(major, version)
        plan = package.to_plan_dict()
        query = RuntimeKnowledgeQuery(plan, package=package)
        info = query.get_major_info()
        validation = DatasetValidator().validate(package)
        return {
            "major": package.name,
            "major_code": package.major_code,
            "college": package.college,
            "degree": package.degree,
            "duration": package.duration,
            "version": package.version,
            "academic_year": package.academic_year,
            "total_credit": package.total_credits,
            "source_type": package.source_type,
            "modules": info["module_count"],
            "course_count": info["course_count"],
            "validation_ok": validation.ok,
            "graduation_requirements": query.get_graduation_requirement(),
        }

    # ── Academic View（Commit 24）：只读知识展示层 ────────

    def get_academic_view(self, major: str, version: str) -> dict:
        """Academic View 展示查询（Commit 24 Step 6）——**只读**。

        AcademicViewService（数据集原生读模型）→
        {profile: AcademicProfile, courses, graduation, release}：

        - profile：专业概览（major/college/degree/total_credit/modules/course_count/
          graduation_requirements）；
        - courses：课程列表（CourseView：course_id/name/credits/semester/type/module）；
        - graduation：毕业要求摘要；
        - release：该 major:version 的**只读**发布状态（latest；未发布为 None）——
          只反映治理状态，不绕过 release、不触发任何状态流转。

        零写入：不修改 registry / release / audit（只读 latest 查询）、
        不触碰 ADE；无 Agent / 无 LLM；不参与任何毕业判定。
        """
        from academic_copilot.academic_view import AcademicViewService

        service = AcademicViewService()
        profile = service.get_major_profile(major, version)
        courses = service.get_courses(major, version)
        graduation = service.get_graduation_summary(major, version)
        # 只读发布状态反射（latest；不发布 / 不审批 / 不回滚）
        release = None
        try:
            record = self._release_repo.latest(
                major=profile["major_display"], version=version
            )
        except Exception:  # noqa: BLE001 — 只读反射失败不影响展示
            record = None
        if record is not None:
            release = {
                "release_id": record.release_id,
                "status": record.status.value,
                "released": record.status.value == "RELEASED",
                "released_at": record.released_at,
                "artifact_types": sorted(record.artifact_hashes),
            }
        return {
            "major": profile["major"],
            "major_code": profile["major_code"],
            "version": version,
            "profile": profile,
            "courses": courses,
            "graduation": graduation,
            "release": release,
        }

    def get_academic_courses(
        self, major: str, version: str, module: str = ""
    ) -> dict:
        """Academic View 课程查询（Commit 24 Step 6）——**只读**。

        module 可传模块标识（如 major_core）或显示名（如 专业核心课）；
        空 = 全部课程。返回 {courses: [CourseView], count, module}。
        只读 data/knowledge 数据集；零写入、零状态流转。
        """
        from academic_copilot.academic_view import AcademicViewService

        service = AcademicViewService()
        courses = service.get_courses(major, version, module=module)
        return {
            "major": str(major).strip(),
            "version": version,
            "module": str(module).strip(),
            "count": len(courses),
            "courses": courses,
        }

    # ── 学生学业画像（Commit 25 视图 + Commit 24 Layer）──

    def get_student_academic_view(
        self, student: str, major: str = "", version: str = ""
    ) -> dict:
        """学生学业画像视图（Commit 25 Step 7）——**只读**。

        （Commit 24：原 get_student_profile 改名至此——student_hash 形态的
        `kernel.get_student_profile` 交给 Student Academic Profile Layer。）

        StudentProfileService（data/students/ fixture + 知识包）→
        StudentAcademicView：{profile, progress, missing_courses, completed_courses}。

        - profile：学生基本信息（student_id 为哈希，无敏感信息）；
        - progress：毕业进度（total_credit / earned_credit / completion_rate /
          completed_modules / missing_requirements / missing_courses）；
        - missing_courses：未完成课程（方案课程未修读通过）；
        - completed_courses：已修课程（PASSED）。

        major 缺省 → 用学生档案 major_code；version 缺省 → 2025。
        零写入、零状态流转：不修改成绩 / 培养方案 / registry / release / audit；
        无 Agent / 无 LLM；不参与任何毕业判定（get_status 链路不受影响）。
        """
        from academic_copilot.student_profile import StudentProfileService

        service = StudentProfileService()
        view = service.build_view(student, major, version)
        return view.to_dict()

    # ── Academic Copilot Context（Commit 25）：三层只读组合 ──

    def get_academic_context(
        self, student: str, major: str = "", version: str = ""
    ) -> dict:
        """Academic Copilot Context 只读查询（Commit 25）——**查询接口，非 Agent**。

        Student Profile + Academic Knowledge + Academic Intelligence →
        AcademicCopilotContext：{student, knowledge, intelligence,
        created_at, context_hash}。

        - student：StudentAcademicProfile（脱敏哈希 student_id_hash；gpa /
          credits / graduation_progress / risk_level / profile_hash）；
        - knowledge：AcademicProfile 只读视图（专业 / 模块 / 毕业要求 /
          数据集校验，Commit 24 展示层投影）；
        - intelligence：AcademicInsight（GPA / 学分进度 / 毕业风险 / 建议 /
          insight_hash，Commit 23 规则引擎）；
        - context_hash：SHA256(student_hash, profile_hash, knowledge,
          insight_hash)——时间无关、可复现。

        保证：
        - **只读**：fixture 学生 + 知识数据集，零写入（不写 state / registry /
          release / audit / gate / evaluation）；不 import ADE、不调用
          answer 链路（get_status 完全不受影响）；
        - **不参与毕业判定**：intelligence 段 graduation_status.status 沿用
          画像层 UNKNOWN 声明（毕业判定只回声 ADE，本层不独立判定）；
        - 无 Agent / 无 LLM：纯结构化数据装配（查询接口，非 Agent）。
        """
        from academic_copilot.context.builder import AcademicContextBuilder

        return AcademicContextBuilder().build_for_student(
            student, major, version
        ).to_dict()

    def get_student_profile(
        self,
        student_hash: str,
        refresh: bool = False,
        session: Any = None,
    ) -> dict:
        """学生学业画像（Commit 24 Step 5）——**只读**组合查询。

        Student Transcript + Knowledge Dataset → Academic Profile
        → Academic Insight（ProfileBuilder，复用 Commit 23 AcademicAnalyzer）：

        {student, major, progress, gpa, risk, insight}：
        - student：StudentAcademicProfile（student_id_hash 脱敏哈希；无敏感信息；
          credits_completed / credits_required / gpa / gpa_level /
          graduation_progress / risk_level / created_at / profile_hash）；
        - major：专业名（知识数据集口径）；
        - progress：{completed_credits, required_credits, completion_rate}；
        - gpa：学分加权 GPA（4.0 标尺；无数值成绩为 None）；
        - risk：整体风险等级（LOW/MEDIUM/HIGH，AcademicInsight）；
        - insight：完整 AcademicInsight（risks / recommendations / insight_hash）。

        保证：
        - **只读**：复用 profile 缓存（refresh=False 命中 state 缓存；未命中
          走 bridge 只读抓取），知识包为只读数据集加载——**不写数据库**、
          不修改 audit / release / registry / gate / state；
        - **不参与毕业判定**：不调用 ADE answer 链路（毕业判定只回声 ADE，
          本层 graduation_status=UNKNOWN 如实声明）；
        - 确定性：同输入同输出（insight_hash / profile_hash 可复现）。
        """
        profile = self._resolve_profile(student_hash, refresh, session)
        package = self._load_profile_package(profile)
        from academic_copilot.student_profile.builder import ProfileBuilder

        result = ProfileBuilder().build_with_insight(profile, package)
        academic_profile = result["profile"]
        insight = result["insight"]
        return {
            "student": academic_profile.to_dict(),
            "major": academic_profile.major,
            "progress": {
                "completed_credits": academic_profile.credits_completed,
                "required_credits": academic_profile.credits_required,
                "completion_rate": academic_profile.graduation_progress,
            },
            "gpa": insight.gpa,
            "risk": insight.risk_level.value,
            "insight": insight.to_dict(),
        }

    def _load_profile_package(self, profile: StudentProfile) -> Any:
        """学生档案 → 知识数据集包（只读加载；版本兜底 2025）。

        优先用学生入学年级（grade）匹配数据集版本；数据集未收录该版本时
        兜底 DEFAULT_VERSION（与 StudentProfileService 同口径）。失败抛
        DatasetLoadError（fail-fast，不静默补全）。
        """
        from academic_copilot.knowledge_dataset.loader import (
            DatasetLoader,
            DatasetLoadError,
        )
        from academic_copilot.student_profile.service import DEFAULT_VERSION

        loader = DatasetLoader()
        version = str(getattr(profile, "grade", "") or "").strip() or DEFAULT_VERSION
        try:
            return loader.load_major_any(str(profile.major), version)
        except DatasetLoadError:
            if version == DEFAULT_VERSION:
                raise
            return loader.load_major_any(str(profile.major), DEFAULT_VERSION)

    # ── 知识审计（Commit 18）：不可变事件日志只读视图 ────

    def get_knowledge_audit(
        self,
        release_id: str = "",
        major: str = "",
        version: str = "",
    ) -> dict:
        """知识审计只读视图（Commit 18 Step 8）。

        读取 knowledge_audit.sqlite（不可变事件日志）：
        {release_id, events:[{event_id, event_type, major, version,
          release_id, gate_hash, success, details, created_at}]}。

        - release_id 给定 → 只返回绑定该发布的审计事件；
        - major/version 可选过滤（与 release_id 可叠加）；
        - events 按发生顺序（created_at ASC，日志回放顺序）。

        只读审计数据；不写日志、不修改任何状态、不参与任何毕业判定。
        """
        events = self._audit_service.get_history(
            major=major, version=version, release_id=release_id
        )
        return {
            "release_id": release_id,
            "events": [e.to_dict() for e in events],
        }

    # ── 知识溯源（Commit 22）：只读 Provenance Graph ─────

    def get_knowledge_provenance(
        self, major: str, version: str, release_id: str = ""
    ) -> dict:
        """知识溯源只读视图（Commit 22 Step 5）。

        把既有 Audit Event Stream + Release 记录 + Registry 资产**只读聚合**
        为 Knowledge Provenance Graph：
        {major, version, release_id, release, artifacts, gate, compile,
         load, accuracy, provenance_hash}。

        - release_id 空 → 该 major:version 的当前生效发布（latest）；
        - provenance_hash 确定性：SHA256(release_id, artifact_ids, gate_hash,
          projection_hash, accuracy_summary)，时间无关；
        - 只读 audit / registry / release 三层，**零写入**：不写审计事件、
          不触发任何状态流转（不 enforce / 不发布 / 不审批）、不参与任何
          毕业判定。
        """
        return self._provenance_service.get_provenance(
            major, version, release_id
        ).to_dict()

    # ── 知识编译（Commit 19）：canonical compile 边界 ─────

    def compile_knowledge(
        self,
        plans_dir: str = "",
        db_path: str = "",
        major: str = "",
        version: str = "",
        release_id: str = "",
    ) -> dict:
        """ADE 知识编译公开入口（Commit 19 Step 8）。

        恒强制 Compile Gate（**无 bypass**）：resolve context →
        KnowledgeGateEnforcer.enforce() → FAIL 抛 KnowledgeGateError
        （不产生任何编译产物）→ PASS → build_projection → artifact。

        plans_dir / db_path 缺省用 kernel 装配的 plans_dir / 无（db_path 必填）；
        major/version 缺省从 plans_dir 解析；release_id 缺省用 latest。

        返回 {gate, context, compiled}；只读 registry/release + 写编译产物，
        不触发任何状态流转（不 approve / publish / rollback）。
        """
        return compile_knowledge(
            plans_dir=plans_dir or self._plans_dir,
            db_path=db_path,
            major=major,
            version=version,
            release_id=release_id,
            registry_repository=self._registry_repo,
            release_repository=self._release_repo,
            audit_repository=self._audit_repo,
        )

    # ── 语义层（Commit 7.2）：仅聚合与呈现，不参与判定 ────

    def _semantic_completion(self, profile: StudentProfile) -> dict:
        """语义模块完成学分：ADE 构建的 profile 通过课程 ∩ 语义模块课程。

        名称按 ADE normalizer 归一（全角/半角）；聚合结果与 progress.completed
        总量一致（未归因课程不计入任何模块）。
        """
        passed = {
            normalize_course_name(c.course_name): c.credits
            for c in profile.completed_courses
            if c.is_passed
        }
        completion = {}
        for mod in self._semantic_modules:
            earned = sum(
                passed.get(normalize_course_name(name), 0.0)
                for name in mod.get("courses", ())
            )
            completion[mod.get("name", "")] = round(earned, 2)
        return completion

    def get_curriculum(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """培养方案语义视图：{major, grade, modules:[{name,type,credits,completion}]}。"""
        profile = self._resolve_profile(student_hash, refresh, session)
        completion = self._semantic_completion(profile)
        modules = []
        for mod in self._semantic_modules:
            name = mod.get("name", "")
            modules.append(
                {
                    "name": name,
                    "type": mod.get("type", "UNKNOWN"),
                    "credits": float(mod.get("credits") or 0.0),
                    "completion": completion.get(name, 0.0),
                }
            )
        return {
            "major": profile.major,
            "grade": profile.grade,
            "modules": modules,
        }

    def get_attribution(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """成绩归属：51 门成绩 → 语义模块 / 未归属（Commit 8 Step 5）。

        多级匹配（EXACT/FUZZY/ALIAS/UNMATCHED）只做归属，不参与毕业判定；
        get_status 链路保持不变。
        """
        profile = self._resolve_profile(student_hash, refresh, session)
        curriculum = CurriculumModel.from_semantic_dicts(
            profile.major, profile.grade, 0.0, self._semantic_modules
        )
        report = build_attribution_report(
            profile, curriculum, aliases=self._course_aliases
        )
        coverage_rate = (
            round(report.attributed_courses / report.total_courses, 4)
            if report.total_courses
            else 0.0
        )
        return {
            "modules": {k: v.to_dict() for k, v in report.module_summary.items()},
            "unmatched": [a.to_dict() for a in report.unmatched_courses],
            "coverage_rate": coverage_rate,
            "report_hash": report.report_hash,
        }

    def get_knowledge_gap(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """培养方案知识缺口（Commit 9 Step 5）。

        复用 get_attribution 同款链路（bridge → Attribution → GapReport），
        只输出「缺失课程 + 建议」，不修改培养方案、不改变任何毕业判定。
        """
        profile = self._resolve_profile(student_hash, refresh, session)
        curriculum = CurriculumModel.from_semantic_dicts(
            profile.major, profile.grade, 0.0, self._semantic_modules
        )
        attribution = build_attribution_report(
            profile, curriculum, aliases=self._course_aliases
        )
        program_id = f"{profile.major}:{profile.grade}"
        gap_report = build_gap_report(attribution, program_id=program_id)
        return gap_report.to_dict()

    # ── 学业智能（Commit 23）：只读 Academic Insight ──────

    def analyze_academic_state(
        self, student_hash: str, refresh: bool = False, session: Any = None
    ) -> dict:
        """学业智能分析（Commit 23 Step 4，**只读**）。

        输入 student profile + 只读知识上下文 → AcademicInsight
        {student_hash, gpa, gpa_class, credit_progress, graduation_status,
         risks, recommendations, risk_level, insight_hash}。

        保证：
        - **只读**：复用 profile 缓存（refresh=False 命中 state 缓存），
          context_for / _semantic_completion 均为只读聚合——不写 state /
          registry / release / audit / evaluation 任何状态；
        - **不绕过 gate**：不加载知识、不触发 Gate（知识上下文只来自
          Kernel 已装配的语义层 + ADE context 回声）；
        - 毕业判定**只回声 ADE**（graduation_status.status），本层不独立判定；
        - insight_hash 确定性、时间无关（同输入同输出）。
        """
        profile = self._resolve_profile(student_hash, refresh, session)
        context = self._application.context_for(profile)
        completion = self._semantic_completion(profile)
        mandatory_modules = [
            m
            for m in self._semantic_modules
            if str(m.get("type", "")).upper() == "MANDATORY"
        ]
        mandatory_required = round(
            sum(float(m.get("credits") or 0.0) for m in mandatory_modules), 4
        )
        mandatory_completed = round(
            sum(
                completion.get(str(m.get("name", "")), 0.0)
                for m in mandatory_modules
            ),
            4,
        )
        core_courses = tuple(
            sorted(
                {
                    normalize_course_name(str(course))
                    for m in mandatory_modules
                    for course in m.get("courses", ())
                }
            )
        )
        knowledge_context = KnowledgeContext(
            major=profile.major,
            version=profile.grade,
            total_required_credits=float(
                getattr(context.progress, "total_required", 0.0) or 0.0
            ),
            mandatory_required_credits=mandatory_required,
            mandatory_completed_credits=mandatory_completed,
            core_courses=core_courses,
            course_aliases=self._course_aliases,
            graduation_status=str(
                getattr(context.snapshot, "status", "") or "UNKNOWN"
            ),
        )
        return AcademicAnalyzer().analyze(profile, knowledge_context).to_dict()
