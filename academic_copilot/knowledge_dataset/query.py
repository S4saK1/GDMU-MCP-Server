"""RuntimeKnowledgeQuery — 知识运行时只读查询（Commit 23 Step 7）。

kernel.build() 编译后，ADE 投影库（ade.sqlite）只有 6 张索引表
（program_identity / compiler_build / artifact / training_program /
quality_report / promotion_event），**不含课程明细**——课程/学分要求的
权威载体是编译输入的 plan JSON（artifact.compiled_json_path）。

本查询器回答四类问题（MCP 展示入口，只读）：
- get_major_info()             专业信息（major / college / degree / total_credits）
- get_course_list()            课程清单（每模块：课程名 + 学分）
- get_credit_requirement()     学分要求（每模块：required_credits + 课程数）
- get_graduation_requirement() 毕业要求（总学分 + 模块要求 + 必修/实践/论文要求）

只读、确定性、无 LLM / 无 Agent。plan = 编译输入（数据集 to_plan_dict() 或
kernel 编译使用的同一 plan JSON）；package 可选（数据集包，提供 graduation
requirements 细节；缺省则从 plan 推导模块学分）。
"""

from __future__ import annotations

from typing import Any

__all__ = ["RuntimeKnowledgeQuery"]


class RuntimeKnowledgeQuery:
    """基于已编译 plan 的知识运行时查询（只读）。"""

    def __init__(self, plan: dict, package: Any = None):
        if not isinstance(plan, dict):
            raise TypeError("RuntimeKnowledgeQuery 需要 plan dict（ADE plan JSON）")
        self._plan = plan
        self._package = package  # MajorKnowledgePackage | None（毕业要求细节）

    # ── 专业信息 ──────────────────────────────────────────

    def get_major_info(self) -> dict:
        """专业信息（与 ADE ProgramContext 同口径的字段子集）。"""
        major = self._plan.get("major") or {}
        college = self._plan.get("college") or {}
        return {
            "major": (
                major.get("name", "") if isinstance(major, dict) else str(major or "")
            ),
            "major_code": (
                major.get("code") if isinstance(major, dict) else None
            ),
            "grade": self._plan.get("grade", ""),
            "college": college.get("name", "") if isinstance(college, dict) else "",
            "degree": self._plan.get("degree"),
            "edu_level": self._plan.get("edu_level"),
            "edu_length": self._plan.get("edu_length"),
            "total_credits": float(self._plan.get("total_credits") or 0.0),
            "course_count": len(self.get_course_list()),
            "module_count": len(self._modules()),
        }

    # 兼容别名（Commit 23 原实现命名）
    def major_information(self) -> dict:
        return self.get_major_info()

    # ── 课程清单 ──────────────────────────────────────────

    def get_course_list(self) -> list[dict]:
        """课程清单（确定性：按模块序 + 课程名排序）。

        每条：{id, name, credits, module, module_type, required}。
        ADE plan 的课程不含 id（code 为 None），以 name 为键，id 为空字符串。
        """
        courses: list[dict] = []
        for group in self._plan.get("module_groups", []):
            group_name = str(group.get("group_name") or "")
            for module in group.get("modules", []):
                module_name = str(module.get("name") or group_name)
                mtype = str(module.get("type") or "unknown")
                for course in module.get("courses", []):
                    name = str(course.get("name") or "") if isinstance(course, dict) else str(course)
                    if not name:
                        continue
                    courses.append(
                        {
                            "id": "",
                            "name": name,
                            "credits": float(course.get("credits") or 0.0),
                            "module": module_name,
                            "module_type": mtype,
                            "required": mtype in ("required", "MANDATORY"),
                        }
                    )
        return sorted(courses, key=lambda c: (c["module"], c["name"]))

    # 兼容别名
    def course_list(self) -> list[dict]:
        return self.get_course_list()

    def course_names(self) -> list[str]:
        """全部课程名（确定性排序）。"""
        return [c["name"] for c in self.get_course_list()]

    # ── 学分要求 ──────────────────────────────────────────

    def get_credit_requirement(self) -> list[dict]:
        """学分要求（确定性：按模块名排序）。

        每条：{module, module_name, required_credits, course_count, courses}。
        required_credits 取模块 min_credits（语义层 metadata.modules.credits 同口径）。
        """
        requirements: list[dict] = []
        for group in self._plan.get("module_groups", []):
            group_name = str(group.get("group_name") or "")
            for module in group.get("modules", []):
                module_name = str(module.get("name") or group_name)
                min_credits = float(module.get("min_credits") or 0.0)
                courses = [
                    str(c.get("name") or "")
                    for c in module.get("courses", [])
                    if isinstance(c, dict) and c.get("name")
                ]
                requirements.append(
                    {
                        "module": module_name,
                        "module_name": module_name,
                        "required_credits": min_credits,
                        "course_count": len(courses),
                        "courses": sorted(courses),
                    }
                )
        return sorted(requirements, key=lambda r: r["module"])

    # 兼容别名
    def credit_requirements(self) -> list[dict]:
        return self.get_credit_requirement()

    def module_credits(self, module_name: str) -> float:
        """按模块名查 required_credits（不存在返回 0.0）。"""
        for req in self.get_credit_requirement():
            if req["module"] == module_name:
                return req["required_credits"]
        return 0.0

    # ── 毕业要求 ──────────────────────────────────────────

    def get_graduation_requirement(self) -> dict:
        """毕业要求：总学分 + 模块要求 + 必修/选修/实践/论文要求。

        package 提供时（数据集加载路径），requirements 直接来自 graduation.json
        （真实来源）；否则从 plan 模块推导（实践/论文按模块名含关键词匹配）。
        """
        package = self._package
        requirements = getattr(package, "requirements", None) if package is not None else None
        if requirements:
            return {
                "major": getattr(package, "major", ""),
                "major_code": getattr(package, "major_code", ""),
                "version": getattr(package, "version", ""),
                "total_credits": getattr(package, "total_credits", 0.0),
                "source_type": getattr(package, "source_type", ""),
                "modules": [
                    {
                        "module": m.module,
                        "name": m.name,
                        "type": m.type or "",
                        "required_credits": m.required_credits,
                        "rules": [r.to_dict() for r in m.rules],
                    }
                    for m in package.modules
                ],
                "requirements": dict(requirements),
            }
        # 无数据集包：从 plan 推导（只读退化路径）
        modules = self.get_credit_requirement()
        total = float(self._plan.get("total_credits") or 0.0)
        required = sum(
            r["required_credits"]
            for r in modules
            if r["module"] in self._mandatory_module_names()
        )
        practice = sum(
            r["required_credits"]
            for r in modules
            if "实践" in r["module"] or "实习" in r["module"]
        )
        thesis = sum(
            r["required_credits"]
            for r in modules
            if "论文" in r["module"]
        )
        return {
            "total_credits": total,
            "modules": modules,
            "requirements": {
                "required": {"credits": round(required, 2)},
                "practice": {"credits": round(practice, 2)},
                "thesis": {"credits": round(thesis, 2)},
            },
        }

    # ── 内部 ──────────────────────────────────────────────

    def _modules(self) -> list[dict[str, Any]]:
        modules: list[dict[str, Any]] = []
        for group in self._plan.get("module_groups", []):
            group_name = str(group.get("group_name") or "")
            for module in group.get("modules", []):
                modules.append(
                    {
                        "name": str(module.get("name") or group_name),
                        "type": str(module.get("type") or "unknown"),
                    }
                )
        return modules

    def _mandatory_module_names(self) -> set[str]:
        """plan 中必修（required/MANDATORY）模块名集合。"""
        names: set[str] = set()
        for group in self._plan.get("module_groups", []):
            group_name = str(group.get("group_name") or "")
            for module in group.get("modules", []):
                mtype = str(module.get("type") or "")
                if mtype in ("required", "MANDATORY"):
                    names.add(str(module.get("name") or group_name))
        return names
