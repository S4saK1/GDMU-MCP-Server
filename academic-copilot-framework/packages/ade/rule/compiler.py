"""
Rule Compiler — ADE Stage 3 Sprint 1 (ADR-0016)

CEL text → CompiledRule. Pure function.
Rule Engine never parses text — only consumes CompiledRule.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
import json
import hashlib
import re
from pathlib import Path
from typing import Optional

from .models import CompiledRule, RuleIdentity, RuleBundle


# ═══════════════════════════════════════════════
# CEL Expression Parser (lightweight)
# ═══════════════════════════════════════════════

# Simple CEL pattern matching — full CEL grammar deferred to M4.3
_CEL_PATTERNS = {
    "credit_total": re.compile(r"totalCredits\s*(>=|<=|==|>|<)\s*(\d+(?:\.\d+)?)"),
    "module_credits": re.compile(r'module\["([^"]+)"\]\.credits\s*(>=|<=|==|>|<)\s*(\d+(?:\.\d+)?)'),
    "certificate_passed": re.compile(r'certificate\["([^"]+)"\]\.passed\s*==\s*true'),
    "logic_op": re.compile(r"(\|\||&&)"),
}


def _extract_category(expression: str, rule_name: str = "") -> str:
    """Infer rule category from expression content."""
    text = (expression + " " + rule_name).lower()
    if "module" in text or "模块" in text:
        return "MODULE"
    if "practice" in text or "实习" in text or "实践" in text:
        return "PRACTICE"
    if "certificate" in text or "证书" in text or "第二课堂" in text:
        return "SPECIAL"
    if "substitut" in text or "替代" in text:
        return "SUBSTITUTION"
    if "credit" in text or "学分" in text or "totalcredits" in text:
        return "CREDIT"
    return "MODULE"


class RuleCompiler:
    """Compile CEL rules into CompiledRule objects.

    Pure function — same input → same CompiledRule every time.
    """

    def compile_rule(
        self,
        expression: str,
        name: str,
        program_id: str,
        severity: str = "BLOCKING",
        description: str = "",
        rule_schema: str = "2026.1",
    ) -> CompiledRule:
        """Compile a single CEL expression into a CompiledRule.

        Args:
            expression: CEL expression string
            name: Human-readable rule name
            program_id: Target TrainingProgram
            severity: BLOCKING | WARNING | INFO
            description: Optional description
            rule_schema: Rule schema version

        Returns:
            Frozen CompiledRule
        """
        category = _extract_category(expression, name)

        identity = RuleIdentity(
            rule_id="",  # computed below
            program_id=program_id,
            name=name,
            category=category,
            rule_schema=rule_schema,
        )
        # Deterministic rule_id from content
        content_seed = f"{name}:{program_id}:{expression}:{category}"
        object.__setattr__(identity, "rule_id",
                          hashlib.sha256(content_seed.encode()).hexdigest()[:12])

        return CompiledRule(
            identity=identity,
            expression=expression,
            severity=severity,
            description=description,
            compiled_by="0.1.0",
        )

    def compile_from_json(
        self,
        rules_json: Path | str | dict,
        program_id: str,
    ) -> RuleBundle:
        """Compile all rules from a nursing-style rules JSON.

        Args:
            rules_json: Path to JSON or dict
            program_id: Target TrainingProgram

        Returns:
            RuleBundle with all CompiledRules
        """
        if isinstance(rules_json, (str, Path)):
            data = json.loads(Path(rules_json).read_text(encoding="utf-8"))
        else:
            data = rules_json

        rules: list[CompiledRule] = []

        # Credit requirements → BLOCKING rules
        credit = data.get("credit_requirements", {})
        if credit:
            total_min = credit.get("total_min", 0)
            if total_min:
                rules.append(self.compile_rule(
                    expression=f"totalCredits >= {total_min}",
                    name=f"总学分 ≥ {total_min}",
                    program_id=program_id,
                    severity="BLOCKING",
                    description=credit.get("overview", ""),
                ))

            breakdown = credit.get("breakdown", {})
            for key, info in breakdown.items():
                if isinstance(info, dict) and info.get("credits", 0) > 0:
                    rules.append(self.compile_rule(
                        expression=f"module[\"{info['description']}\"].credits >= {info['credits']}",
                        name=info.get("description", key),
                        program_id=program_id,
                        severity="BLOCKING",
                    ))

            notes = credit.get("notes", {})
            if notes.get("art_elective_min"):
                rules.append(self.compile_rule(
                    expression=f"module[\"艺术类选修\"].credits >= {notes['art_elective_min']}",
                    name="艺术类选修 ≥ 2 学分",
                    program_id=program_id,
                    severity="BLOCKING",
                ))

        # Direction requirements → BLOCKING rules
        for dr in data.get("direction_requirements", []):
            if dr.get("type") == "alternative_choice":
                options = dr.get("options", [])
                for opt in options:
                    course_list = " && ".join(
                        f'module["{opt["name"]}"].passed == true'
                        for _ in opt.get("courses", [])
                    ) or "true"
                    rules.append(self.compile_rule(
                        expression=f"totalCredits >= {opt.get('total_credits', 0)} || {course_list}",
                        name=f"方向: {opt['name']} ({opt.get('credits', 0)}学分)",
                        program_id=program_id,
                        severity="BLOCKING",
                        description=f"选择 {opt['name']} 则总学分 ≥ {opt.get('total_credits')}",
                    ))

        # Special requirements
        for sr in data.get("special_requirements", []):
            severity = sr.get("severity", "BLOCKING")
            if sr.get("type") == "pass_condition":
                rules.append(self.compile_rule(
                    expression=f'certificate["{sr["name"]}"].passed == true',
                    name=sr.get("name", ""),
                    program_id=program_id,
                    severity=severity,
                    description=sr.get("description", ""),
                ))
            elif sr.get("type") == "credit_constraint":
                rules.append(self.compile_rule(
                    expression=f'module["{sr["name"]}"].credits >= {sr.get("min_credits", 0)}',
                    name=sr.get("name", ""),
                    program_id=program_id,
                    severity=severity,
                    description=sr.get("description", ""),
                ))

        # CEL rules (if present)
        existing_expressions = {r.expression for r in rules}
        for cel_rule in data.get("cel_rules", []):
            if isinstance(cel_rule, str):
                if cel_rule not in existing_expressions:
                    rules.append(self.compile_rule(
                        expression=cel_rule,
                        name=f"CEL Rule: {cel_rule[:40]}",
                        program_id=program_id,
                        severity="BLOCKING",
                    ))
                    existing_expressions.add(cel_rule)
            elif isinstance(cel_rule, dict):
                expr = cel_rule.get("expression", "")
                if expr not in existing_expressions:
                    rules.append(self.compile_rule(
                        expression=expr,
                        name=cel_rule.get("name", ""),
                        program_id=program_id,
                        severity=cel_rule.get("severity", "BLOCKING"),
                        description=cel_rule.get("description", ""),
                    ))
                    existing_expressions.add(expr)

        return RuleBundle(program_id=program_id, rules=rules)
