"""AccuracyService — Golden Dataset 准确率评估（Commit 11 Step 4 / Commit 14 Step 8）。

毕业判定**不是分类模型**，因此不强套 precision/recall 等 ML 指标——
统一口径：

    agreement_rate = MATCH / (MATCH + DIFFERENT)

即「Copilot 与教务的对齐率」（PENDING 未定案，不进分母；
分母为 0 时返回 None，不伪造数字）。

evaluate() 同时输出 difference_distribution（DIFFERENT 样本的根因分布），
errors 列表列出每条 DIFFERENT 样本的差异类型，作为改进输入。

Commit 14 Step 8：Accuracy 报告关联知识发布——evaluate(release_id=…) 只统计
绑定该发布的黄金样本；报告附 release_ids（样本中出现的发布标识集合）。

Commit 18 Step 7：评估完成后**自动记录 ACCURACY_EVALUATION 审计事件**
（accuracy / case_count 质量登记）；审计是观察者——审计失败不影响评估结果
（吞异常）。audit_repository 缺省 None = 不记录（保持纯只读语义）。
"""

from __future__ import annotations

from academic_copilot.evaluation.model import DifferenceType
from academic_copilot.evaluation.repository import EvaluationRepository
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService
from academic_copilot.reconciliation.model import ComparisonStatus


def _type_value(dtype: object) -> str:
    if isinstance(dtype, DifferenceType):
        return dtype.value
    return str(dtype)


class AccuracyService:
    """只读评估服务：输入 golden_cases 仓库，输出准确率报告。"""

    def __init__(
        self,
        repository: EvaluationRepository | None = None,
        audit_repository: AuditRepository | None = None,
    ):
        self._repository = repository or EvaluationRepository()
        # Commit 18：审计观察者（注入 audit_repository 才记录 ACCURACY_EVALUATION）
        self._audit = (
            KnowledgeAuditService(audit_repository)
            if audit_repository is not None
            else None
        )

    def evaluate(self, release_id: str | None = None) -> dict:
        """评估报告（可选按发布过滤）。

        {
          total_cases, match_count, different_count, pending_count,
          agreement_rate, difference_distribution, errors, release_ids
        }

        - release_id：给定则只统计绑定该发布的黄金样本（Commit 14 Step 8）；
        - agreement_rate：MATCH / (MATCH + DIFFERENT)，无定案样本为 None；
        - difference_distribution：{差异类型: 出现次数}（跨 DIFFERENT 样本统计）；
        - errors：[{case_id, difference_types}]，全部 DIFFERENT 样本（改进输入）；
        - release_ids：样本中出现的发布标识集合（确定性排序；空集表示未绑定）。
        """
        cases = self._repository.list()
        if release_id:
            cases = [c for c in cases if c.release_id == release_id]
        release_ids = sorted({c.release_id for c in cases if c.release_id})
        match = [c for c in cases if c.comparison_status == ComparisonStatus.MATCH]
        different = [c for c in cases if c.comparison_status == ComparisonStatus.DIFFERENT]
        pending = [c for c in cases if c.comparison_status == ComparisonStatus.PENDING]
        resolved = match + different
        agreement_rate = round(len(match) / len(resolved), 4) if resolved else None

        distribution: dict[str, int] = {}
        for case in different:
            for dtype in case.difference_types:
                key = _type_value(dtype)
                distribution[key] = distribution.get(key, 0) + 1

        errors = [
            {
                "case_id": case.case_id,
                "difference_types": [_type_value(t) for t in case.difference_types],
            }
            for case in sorted(different, key=lambda c: c.case_id)
        ]

        report = {
            "total_cases": len(cases),
            "match_count": len(match),
            "different_count": len(different),
            "pending_count": len(pending),
            "agreement_rate": agreement_rate,
            "difference_distribution": dict(sorted(distribution.items())),
            "errors": errors,
            "release_ids": release_ids,
        }
        # Commit 18：评估完成后自动登记 ACCURACY_EVALUATION（审计观察者）
        self._record_accuracy_audit(report, release_id or "")
        return report

    def _record_accuracy_audit(self, report: dict, release_id: str) -> None:
        """审计观察者：记录 ACCURACY_EVALUATION。

        原则：**评估是主体，审计是观察者**——审计失败（DB 异常等）被吞掉，
        绝不反向影响评估结果（evaluate 保持纯只读语义）。
        """
        if self._audit is None:
            return
        try:
            self._audit.record_accuracy_report(report, release_id=release_id)
        except Exception:  # noqa: BLE001, S110 — 审计是观察者：失败静默，绝不反向影响评估
            pass
