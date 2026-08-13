"""真实培养方案 → Academic Knowledge Dataset 派生器（Commit 23 修正）。

把仓库内已有的真实培养方案 plan JSON（ADE IR 格式）转换为知识数据集：

    parse 培养方案（复用 knowledge_pipeline.parser 语义口径）
        │
        ▼
    模块划分（metadata.modules 优先；缺省按 module_groups 分组）
        │
        ▼
    major.json / courses.json / graduation.json（source_type=official）

来源约束：
- **不编造**：课程 / 学分 / 模块 / 学期全部来自源 plan；course id 只是
  确定性生成的内部键（专业前缀 + 序号），不是课程内容；
- **不自动补课程**：plan 未列举的课程不进数据集；
- source_note 注明来源文件；source_plan_grade 保留源方案年级（如 2023）。

用法：
    python scripts/derive_dataset_from_plan.py PLAN_JSON \
        --version 2025 --prefix ENG \
        [--major-code 050201] [--college 外国语学院] [--degree 文学学士] \
        [--duration 4] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()


_SCHOOL = {"name": "广东医科大学", "code": "gdmru"}

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _repo_relative(p: Path) -> str:
    """仓库内路径存相对形式，避免把开发者本机绝对路径写进数据集。"""
    try:
        return str(p.resolve().relative_to(_REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return p.name

# plan 模块 type → 语义层 ModuleType
_PLAN_TYPE_MAP = {
    "required": "MANDATORY",
    "mandatory": "MANDATORY",
    "必修": "MANDATORY",
    "elective": "OPTIONAL",
    "optional": "OPTIONAL",
    "选修": "OPTIONAL",
    "track": "TRACK",
    "方向": "TRACK",
    "practice": "PRACTICE",
    "实践": "PRACTICE",
    "实习": "PRACTICE",
    "certificate": "CERTIFICATE",
    "证书": "CERTIFICATE",
}

# 语义层 ModuleType → 课程 type
_TYPE_TO_COURSE_TYPE = {
    "MANDATORY": "required",
    "OPTIONAL": "elective",
    "TRACK": "track",
    "PRACTICE": "practice",
    "CERTIFICATE": "certificate",
}

_ORDINAL_RE = re.compile(r"[（(]\s*[一二三四五六七八九十百0-9IVX]+\s*[）)]\s*$")


def _semester_of(course: dict) -> int | None:
    """plan 学期字段 → int：'1,2,4' → 1（取首个）；None → None。"""
    raw = course.get("semester")
    if raw is None:
        return None
    for token in str(raw).split(","):
        token = token.strip()
        if token.isdigit():
            return int(token)
    return None


def _course_id(prefix: str, seq: int) -> str:
    return f"{prefix}{seq:03d}"


def _metadata_partition(plan: dict) -> list[dict] | None:
    """metadata.modules 划分（语义权威）；名字唯一且学分和 ≈ total 时使用。"""
    metadata = plan.get("metadata") or {}
    modules = metadata.get("modules") if isinstance(metadata, dict) else None
    if not modules:
        return None
    names = [str(m.get("name") or "") for m in modules]
    if len(set(names)) != len(names):
        return None  # 名字重复（如 护理学 plan 无语义元数据）→ 走分组划分
    total = float(plan.get("total_credits") or 0.0)
    credit_sum = sum(float(m.get("credits") or 0.0) for m in modules)
    if abs(credit_sum - total) > max(1.0, 0.01 * total):
        return None
    return modules


def _credit_index(plan: dict) -> dict[str, float]:
    """全量课程学分索引（raw_name/name 归一化查找键，复用 parser 口径）。"""
    index: dict[str, float] = {}
    for group in plan.get("module_groups", []):
        for module in group.get("modules", []):
            for course in module.get("courses", []):
                if not isinstance(course, dict):
                    continue
                name = str(course.get("name") or "")
                raw = str(course.get("raw_name") or "")
                credits = float(course.get("credits") or 0.0)
                for key in (raw, name):
                    if key:
                        index.setdefault(key, credits)
    return index


def _extract_modules(plan: dict) -> list[dict]:
    """plan → [{key, name, type, required_credits, courses:[{name, credits, semester}]}]。

    metadata.modules 优先（语义权威）；否则按 module_groups 分组划分
    （key = 组名_模块名，保证唯一）。
    """
    total = float(plan.get("total_credits") or 0.0)
    credit_index = _credit_index(plan)

    def _course_from_meta(cname: str) -> dict:
        name = str(cname).strip()
        credits = 0.0
        for key, value in credit_index.items():
            if key == name or key.endswith(name) or name in key:
                credits = value
                break
        return {"name": name, "credits": credits, "semester": None}

    meta_modules = _metadata_partition(plan)
    if meta_modules is not None:
        modules = []
        for m in meta_modules:
            name = str(m.get("name") or "")
            mtype = str(m.get("type") or "").strip().upper() or "UNKNOWN"
            mtype = mtype if mtype in _TYPE_TO_COURSE_TYPE else "UNKNOWN"
            modules.append(
                {
                    "key": name,
                    "name": name,
                    "type": mtype,
                    "required_credits": float(m.get("credits") or 0.0),
                    "courses": [
                        _course_from_meta(c)
                        for c in m.get("courses", [])
                        if str(c).strip()
                    ],
                }
            )
        return modules

    modules = []
    for group in plan.get("module_groups", []):
        group_name = str(group.get("group_name") or "")
        for m in group.get("modules", []):
            module_name = str(m.get("name") or group_name)
            key = f"{group_name}_{module_name}" if group_name else module_name
            mtype_raw = str(m.get("type") or "").strip().lower()
            mtype = _PLAN_TYPE_MAP.get(mtype_raw, "UNKNOWN")
            courses = []
            for course in m.get("courses", []):
                if not isinstance(course, dict):
                    continue
                name = str(course.get("name") or "").strip()
                if not name:
                    continue
                courses.append(
                    {
                        "name": name,
                        "credits": float(course.get("credits") or 0.0),
                        "semester": _semester_of(course),
                    }
                )
            modules.append(
                {
                    "key": key,
                    "name": module_name,
                    "type": mtype,
                    "required_credits": float(m.get("min_credits") or 0.0),
                    "courses": courses,
                }
            )
    # 校验：模块学分和与总学分在容差内（真实方案允许小幅漂移）
    module_sum = sum(m["required_credits"] for m in modules)
    tolerance = max(1.0, 0.01 * total)
    if abs(module_sum - total) > tolerance:
        raise ValueError(
            f"模块学分和 {module_sum} 与 total_credits {total} 偏差超容差"
            f"（{tolerance:.1f}）——请人工核验 plan 结构"
        )
    return modules


def derive(plan_path: str | Path, *, version: str, prefix: str,
           major_code: str = "", college: str = "", degree: str = "",
           duration: int = 0) -> dict:
    """培养方案 plan JSON → {major, courses, graduation} 三文档。"""
    plan_path = Path(plan_path)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise TypeError(f"plan 必须是 JSON 对象: {plan_path}")

    # 元数据（缺省从 plan 读取；显式覆盖优先）
    major_raw = plan.get("major", {})
    plan_name = (
        major_raw.get("name", "") if isinstance(major_raw, dict) else str(major_raw or "")
    )
    name = re.sub(r"\([0-9A-Za-z]+\)$", "", plan_name).strip() or plan_name
    plan_code = major_raw.get("code") if isinstance(major_raw, dict) else None
    plan_college = (plan.get("college") or {}).get("name", "")
    plan_degree = plan.get("degree") or ""
    plan_duration = int(plan.get("edu_length") or 0)

    modules = _extract_modules(plan)
    if not modules:
        raise ValueError(f"plan 无任何模块: {plan_path}")

    # 课程（确定性 id：专业前缀 + 全量序号）
    courses: list[dict] = []
    for module in modules:
        for course in module["courses"]:
            courses.append(
                {
                    "id": _course_id(prefix, len(courses) + 1),
                    "name": course["name"],
                    "credits": course["credits"],
                    "semester": course["semester"],
                    "type": _TYPE_TO_COURSE_TYPE.get(module["type"], "required"),
                    "module": module["key"],
                }
            )
    if not courses:
        raise ValueError(f"plan 无任何课程（模块列举为空）: {plan_path}")
    ids = [c["id"] for c in courses]
    if len(set(ids)) != len(ids):
        raise ValueError("派生课程 id 冲突（prefix 过短？）")
    names = [c["name"] for c in courses]
    if len(set(names)) != len(names):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise ValueError(f"派生课程名重复（plan 本身重复）: {dupes}")

    total_credits = float(plan.get("total_credits") or 0.0)
    graduation_modules = [
        {
            "module": m["key"],
            "name": m["name"],
            "type": m["type"],
            "required_credits": m["required_credits"],
            "rules": [],
        }
        for m in modules
    ]

    def _sum_by_type(mtype: str) -> float:
        return round(
            sum(m["required_credits"] for m in modules if m["type"] == mtype), 2
        )

    requirements = {
        "required": {"credits": _sum_by_type("MANDATORY")},
        "elective": {"credits": _sum_by_type("OPTIONAL") + _sum_by_type("TRACK")
                     + _sum_by_type("CERTIFICATE")},
        "practice": {"credits": _sum_by_type("PRACTICE")},
        "thesis": {
            "credits": round(
                sum(m["required_credits"] for m in modules if "毕业论文" in m["name"]), 2
            )
        },
    }

    major = {
        "schema_version": "1.0",
        "name": name,
        "major_code": major_code or (str(plan_code) if plan_code else ""),
        "college": college or plan_college,
        "degree": degree or plan_degree,
        "duration": duration or plan_duration,
        "version": version,
        "academic_year": version,
        "total_credits": total_credits,
        "source_type": "official",
        "source_note": (
            f"广东医科大学公开培养方案整理（来源：{plan_path.name}，"
            f"源方案年级 {plan.get('grade', '')}）"
        ),
        "provenance": {
            "school": _SCHOOL,
            "data_class": "official",
            "source_file": _repo_relative(plan_path),
            "source_plan_grade": str(plan.get("grade") or ""),
            "generated_by": "scripts/derive_dataset_from_plan.py",
        },
    }
    courses_doc = {
        "schema_version": "1.0",
        "major_code": major["major_code"],
        "major_name": name,
        "version": version,
        "source_type": "official",
        "courses": courses,
    }
    graduation_doc = {
        "schema_version": "1.0",
        "major_code": major["major_code"],
        "major_name": name,
        "version": version,
        "total_credits": total_credits,
        "source_type": "official",
        "modules": graduation_modules,
        "requirements": requirements,
    }
    return {"major": major, "courses": courses_doc, "graduation": graduation_doc}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="真实培养方案 → Academic Knowledge Dataset（Commit 23 修正）"
    )
    parser.add_argument("plan", help="源培养方案 plan JSON 路径")
    parser.add_argument("--version", required=True, help="数据集版本年（如 2025）")
    parser.add_argument("--prefix", required=True, help="课程 id 前缀（如 ENG/NUR）")
    parser.add_argument("--major-code", default="", help="专业代码覆盖（缺省从 plan 读）")
    parser.add_argument("--college", default="", help="学院覆盖")
    parser.add_argument("--degree", default="", help="学位覆盖（如 理学学士）")
    parser.add_argument("--duration", type=int, default=0, help="学制覆盖（年）")
    parser.add_argument("--out", default=None, help="输出目录（缺省 data/knowledge/<code>_<name>/<version>）")
    args = parser.parse_args(argv)

    docs = derive(
        args.plan,
        version=args.version,
        prefix=args.prefix,
        major_code=args.major_code,
        college=args.college,
        degree=args.degree,
        duration=args.duration,
    )
    major = docs["major"]
    if not major["major_code"]:
        sys.exit("❌ 无法确定 major_code（plan 无 code，请用 --major-code 显式指定）")
    if not major["college"]:
        sys.exit("❌ 无法确定 college（plan 无 college，请用 --college 显式指定）")
    if not major["degree"]:
        sys.exit("❌ 无法确定 degree（plan 无 degree，请用 --degree 显式指定）")

    out_dir = Path(args.out) if args.out else (
        Path(__file__).resolve().parents[1] / "academic_copilot" / "data" / "knowledge"
        / f"{major['major_code']}_{major['name']}" / args.version
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    for filename, doc in docs.items():
        text = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        (out_dir / f"{filename}.json").write_text(text, encoding="utf-8")

    module_sum = sum(m["required_credits"] for m in docs["graduation"]["modules"])
    print(
        f"✅ {major['major_code']} {major['name']}@{args.version} "
        f"(source_type=official, total={major['total_credits']}, "
        f"模块和={module_sum}, courses={len(docs['courses']['courses'])})"
    )
    print(f"   来源: {args.plan}")
    if abs(module_sum - major["total_credits"]) > 1e-6:
        print(f"   ⚠ 模块学分和与总学分偏差 {major['total_credits'] - module_sum:+.1f}"
              f"（源方案自身口径，validator 容差内放行）")
    print(f"   输出: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
