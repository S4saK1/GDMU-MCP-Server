"""
Validation Reporter — ADE Validation Workspace

Generates:
  1. JSON report — machine-readable, full metrics
  2. Markdown report — human-readable, summary + per-case breakdown
  3. Console summary — compact terminal output

Input: AggregateMetrics from AuditComparator
"""

from __future__ import annotations
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from comparator.comparator import AggregateMetrics


# ═══════════════════════════════════════════════
# ValidationReport
# ═══════════════════════════════════════════════

@dataclass
class ValidationReport:
    """Complete validation report."""
    title: str
    generated_at: str
    metrics: AggregateMetrics
    metadata: dict

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "generated_at": self.generated_at,
            "version": "1.0.0",
            "metrics": self.metrics.to_dict(),
            "metadata": self.metadata,
        }

    def to_json(self, path: str | Path) -> Path:
        """Write full JSON report."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)
        return path

    def to_markdown(self, path: str | Path) -> Path:
        """Write human-readable Markdown report."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(self._render_markdown())
        return path

    def _render_markdown(self) -> str:
        m = self.metrics
        lines = []

        # Title
        lines.append(f"# {self.title}")
        lines.append(f"")
        lines.append(f"**生成时间**: {self.generated_at}")
        lines.append(f"**版本**: 1.0.0")
        lines.append(f"")
        lines.append(f"---")
        lines.append(f"")

        # Executive summary
        lines.append(f"## 执行摘要")
        lines.append(f"")
        lines.append(f"| 指标 | 值 |")
        lines.append(f"|------|-----|")
        lines.append(f"| 总案例数 | {m.total_cases} |")
        lines.append(f"| 总体判定匹配数 | {m.overall_matches} |")
        lines.append(f"| 总体判定不匹配数 | {m.overall_mismatches} |")
        lines.append(f"| **总体准确率** | **{m.overall_accuracy:.2%}** |")
        lines.append(f"| 规则级比对总数 | {m.total_rule_comparisons} |")
        lines.append(f"| 规则级匹配数 | {m.matched_rules} |")
        lines.append(f"| **规则级准确率** | **{m.rule_accuracy:.2%}** |")
        lines.append(f"")

        # Confusion matrix
        lines.append(f"## 混淆矩阵 (总体判定)")
        lines.append(f"")
        lines.append(f"|  | ADE: PASS | ADE: FAIL |")
        lines.append(f"|--|-----------|-----------|")
        lines.append(f"| **Manual: PASS** | TP={m.true_positive} | FP={m.false_positive} |")
        lines.append(f"| **Manual: FAIL** | FN={m.false_negative} | TN={m.true_negative} |")
        lines.append(f"")

        # Derived metrics
        lines.append(f"## 性能指标")
        lines.append(f"")
        lines.append(f"| 指标 | 值 |")
        lines.append(f"|------|-----|")
        lines.append(f"| Precision (精确率) | {m.precision:.2%} |")
        lines.append(f"| Recall (召回率) | {m.recall:.2%} |")
        lines.append(f"| F1 Score | {m.f1_score:.2%} |")
        lines.append(f"| False Positive Rate | {m.false_positive / m.total_cases if m.total_cases > 0 else 0:.2%} |")
        lines.append(f"| False Negative Rate | {m.false_negative / m.total_cases if m.total_cases > 0 else 0:.2%} |")
        lines.append(f"")

        # Per-case breakdown
        lines.append(f"## 逐案例详情")
        lines.append(f"")
        for cr in m.case_results:
            icon = "✅" if cr.overall_match else "❌"
            lines.append(f"### {icon} {cr.case_id}: {cr.description}")
            lines.append(f"")
            lines.append(f"- **学生 ID**: {cr.student_id}")
            lines.append(f"- **ADE 判定**: `{cr.ade_overall}`")
            lines.append(f"- **人工判定**: `{cr.manual_overall}`")
            lines.append(f"- **总体匹配**: {'是' if cr.overall_match else '否'}")
            lines.append(f"- **规则比对**: {cr.matched_rules}/{cr.total_rules} 匹配")
            lines.append(f"  - 规则级假阳性 (FP): {cr.false_positives}")
            lines.append(f"  - 规则级假阴性 (FN): {cr.false_negatives}")
            lines.append(f"")

            if cr.rule_comparisons:
                lines.append(f"| 规则 | ADE | 人工 | 匹配 | 类型 |")
                lines.append(f"|------|-----|------|------|------|")
                for rc in cr.rule_comparisons:
                    match_icon = "✅" if rc.match else "❌"
                    mm_type = rc.mismatch_type if rc.mismatch_type else "-"
                    lines.append(
                        f"| {rc.rule_name} | {rc.ade_status} | "
                        f"{rc.manual_status} | {match_icon} | {mm_type} |"
                    )
                lines.append(f"")

        # Footer
        lines.append(f"---")
        lines.append(f"*报告由 ADE Validation Reporter v1.0.0 自动生成*")
        lines.append(f"")

        return "\n".join(lines)

    def print_summary(self):
        """Print compact summary to console."""
        m = self.metrics
        print(f"\n{'='*60}")
        print(f"  {self.title}")
        print(f"  生成时间: {self.generated_at}")
        print(f"{'='*60}")
        print(f"  总案例数:           {m.total_cases}")
        print(f"  总体判定匹配:       {m.overall_matches}/{m.total_cases} "
              f"({m.overall_accuracy:.1%})")
        print(f"  规则级匹配:         {m.matched_rules}/{m.total_rule_comparisons} "
              f"({m.rule_accuracy:.1%})")
        print(f"  ---")
        print(f"  Precision:          {m.precision:.2%}")
        print(f"  Recall:             {m.recall:.2%}")
        print(f"  F1 Score:           {m.f1_score:.2%}")
        print(f"  False Positive:     {m.false_positive}")
        print(f"  False Negative:     {m.false_negative}")
        print(f"{'='*60}")
        for cr in m.case_results:
            icon = "PASS" if cr.overall_match else "MISMATCH"
            print(f"  [{icon}] {cr.case_id}: ADE={cr.ade_overall} "
                  f"Manual={cr.manual_overall} "
                  f"({cr.matched_rules}/{cr.total_rules} rules)")
        print(f"{'='*60}\n")


# ═══════════════════════════════════════════════
# Reporter
# ═══════════════════════════════════════════════

class ValidationReporter:
    """Generate validation reports from aggregate metrics.

    Usage:
        reporter = ValidationReporter()
        report = reporter.generate(metrics, title="Nursing Validation")
        reporter.save(report, "validation/reports/")
    """

    def generate(
        self,
        metrics: AggregateMetrics,
        title: str = "ADE Validation Report",
        metadata: dict | None = None,
    ) -> ValidationReport:
        """Generate a validation report from aggregate metrics."""
        return ValidationReport(
            title=title,
            generated_at=datetime.now().isoformat(),
            metrics=metrics,
            metadata=metadata or {},
        )

    def save(
        self,
        report: ValidationReport,
        output_dir: str | Path,
        prefix: str = "validation_report",
    ) -> tuple[Path, Path]:
        """Save report as both JSON and Markdown.

        Returns:
            (json_path, md_path)
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        json_path = report.to_json(output_dir / f"{prefix}.json")
        md_path = report.to_markdown(output_dir / f"{prefix}.md")

        return json_path, md_path
