"""
Snapshot Replay + Diff - ADE M4.6 (Tasks 4 & 5)

ReplayEngine diffs two immutable AuditSnapshots (e.g. last year vs this
year) and explains why a student's decision changed:

    AuditSnapshot A  ─┐
                      ├──► ReplayEngine.diff() ──► AuditDiff
    AuditSnapshot B  ─┘

AuditDiff answers:
  - added / removed passed courses
  - credit change
  - added / removed rules
  - per-rule evidence changes

Use case: "Why didn't I graduate last year, but I graduated this year?"
    diff = ReplayEngine().diff(snapshot_2025, snapshot_2026)
    print(ReplayEngine().explain_graduation_change(snapshot_2025, snapshot_2026))

Pure functions, deterministic.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class EvidenceChange:
    """Per-rule change between two snapshots."""

    rule: str
    status_a: str = ""
    status_b: str = ""
    actual_a: Optional[float] = None
    actual_b: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "status_a": self.status_a,
            "status_b": self.status_b,
            "actual_a": self.actual_a,
            "actual_b": self.actual_b,
        }


@dataclass(frozen=True)
class AuditDiff:
    """Structured diff between two AuditSnapshots."""

    snapshot_a_id: str = ""
    snapshot_b_id: str = ""
    status_change: tuple = ()            # (a_status, b_status)
    added_passed_courses: tuple = ()     # courses passed in B but not A
    removed_passed_courses: tuple = ()   # courses passed in A but not B
    credits_change: float = 0.0          # B.total_actual - A.total_actual
    added_rules: tuple = ()              # rules evaluated in B but not A
    removed_rules: tuple = ()            # rules evaluated in A but not B
    evidence_changes: tuple = ()         # tuple[EvidenceChange, ...]

    @property
    def passed(self) -> bool:
        """True when B passes and A did not (the graduation-change case)."""
        return (
            len(self.status_change) == 2
            and self.status_change[0] == "FAIL"
            and self.status_change[1] == "PASS"
        )

    def to_dict(self) -> dict:
        return {
            "snapshot_a_id": self.snapshot_a_id,
            "snapshot_b_id": self.snapshot_b_id,
            "status_change": list(self.status_change),
            "added_passed_courses": list(self.added_passed_courses),
            "removed_passed_courses": list(self.removed_passed_courses),
            "credits_change": self.credits_change,
            "added_rules": list(self.added_rules),
            "removed_rules": list(self.removed_rules),
            "evidence_changes": [e.to_dict() for e in self.evidence_changes],
        }


def _rules_map(snapshot) -> dict:
    """Extract rule_name -> {status, expected, actual} from evidence chain."""
    result: dict = {}
    chain = getattr(snapshot, "evidence_chain", ())
    if not chain:
        return result
    for child in chain[0].children:
        rule_name = child.description
        value = child.value or {}
        result[rule_name] = {
            "status": value.get("status", ""),
            "expected": value.get("expected"),
            "actual": value.get("actual"),
        }
    return result


def _passed_courses(snapshot) -> set:
    """Extract matched/passed course names from coverage items."""
    courses: set = set()
    coverage = getattr(snapshot, "coverage", None)
    if coverage is None:
        return courses
    for item in coverage.items:
        courses.update(item.matched_items or [])
    return courses


class ReplayEngine:
    """Deterministic diff between two AuditSnapshots."""

    VERSION = "1.0.0"

    def diff(self, snapshot_a, snapshot_b) -> AuditDiff:
        """Pure: same snapshots -> identical AuditDiff."""
        rules_a = _rules_map(snapshot_a)
        rules_b = _rules_map(snapshot_b)
        courses_a = _passed_courses(snapshot_a)
        courses_b = _passed_courses(snapshot_b)

        status_a = getattr(snapshot_a, "status", "")
        status_b = getattr(snapshot_b, "status", "")
        credits_a = (
            getattr(getattr(snapshot_a, "coverage", None), "total_actual", 0.0)
            or 0.0
        )
        credits_b = (
            getattr(getattr(snapshot_b, "coverage", None), "total_actual", 0.0)
            or 0.0
        )

        added_courses = tuple(sorted(courses_b - courses_a))
        removed_courses = tuple(sorted(courses_a - courses_b))
        added_rules = tuple(sorted(set(rules_b) - set(rules_a)))
        removed_rules = tuple(sorted(set(rules_a) - set(rules_b)))

        changes = []
        for rule in sorted(set(rules_a) | set(rules_b)):
            ra = rules_a.get(rule, {})
            rb = rules_b.get(rule, {})
            if (
                ra.get("status") != rb.get("status")
                or ra.get("actual") != rb.get("actual")
            ):
                changes.append(
                    EvidenceChange(
                        rule=rule,
                        status_a=ra.get("status", ""),
                        status_b=rb.get("status", ""),
                        actual_a=ra.get("actual"),
                        actual_b=rb.get("actual"),
                    )
                )

        return AuditDiff(
            snapshot_a_id=getattr(snapshot_a, "snapshot_id", ""),
            snapshot_b_id=getattr(snapshot_b, "snapshot_id", ""),
            status_change=(status_a, status_b),
            added_passed_courses=added_courses,
            removed_passed_courses=removed_courses,
            credits_change=round(credits_b - credits_a, 4),
            added_rules=added_rules,
            removed_rules=removed_rules,
            evidence_changes=tuple(changes),
        )

    def explain_graduation_change(
        self, snapshot_a, snapshot_b
    ) -> str:
        """Human-readable replay explanation for the student question:
        'Why didn't I graduate last year, but graduated this year?'"""
        diff = self.diff(snapshot_a, snapshot_b)
        lines = [
            f"Replay: {diff.snapshot_a_id} ({diff.status_change[0]}) "
            f"-> {diff.snapshot_b_id} ({diff.status_change[1]})",
        ]
        if diff.passed:
            lines.append("结论：从 FAIL 变为 PASS。")
        elif diff.status_change[0] == diff.status_change[1]:
            lines.append(f"结论：状态未变化（{diff.status_change[0]}）。")
        else:
            lines.append(f"结论：从 {diff.status_change[0]} 变为 {diff.status_change[1]}。")

        if diff.added_passed_courses:
            lines.append(
                "新增通过课程：" + "、".join(diff.added_passed_courses)
            )
        if diff.removed_passed_courses:
            lines.append(
                "不再计入的课程：" + "、".join(diff.removed_passed_courses)
            )
        lines.append(f"学分变化：{diff.credits_change:+.2f}")
        if diff.added_rules:
            lines.append("新增规则：" + "、".join(diff.added_rules))
        if diff.evidence_changes:
            lines.append("判定变化：")
            for change in diff.evidence_changes:
                lines.append(
                    f"  - {change.rule}: {change.status_a} "
                    f"(actual={change.actual_a}) -> {change.status_b} "
                    f"(actual={change.actual_b})"
                )
        return "\n".join(lines)
