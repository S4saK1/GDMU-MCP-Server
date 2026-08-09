"""课程类别推断（Commit 9 Step 3）。

只回答一个问题："这门未归属课程最可能属于哪个类别？"
用于给 KnowledgeGap.category_guess 提供**数据驱动的候选推断**，不修改任何方案数据。

类别全集（唯一允许输出）：
    POLITICAL / MILITARY / PUBLIC_BASIC / GENERAL_EDUCATION / MAJOR / PRACTICE / UNKNOWN

规则来源：data/course_categories.json（关键词表配置文件，禁止写死在代码）。
匹配优先级：exact 课程名 → 关键词命中 → UNKNOWN（不猜）。
"""

from __future__ import annotations

import json
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CONFIG = _REPO_ROOT / "data" / "course_categories.json"

# 允许输出的类别全集（唯一允许值；"数据驱动"指映射表在 JSON，类别集合是契约）
CATEGORIES = frozenset(
    {
        "POLITICAL",
        "MILITARY",
        "PUBLIC_BASIC",
        "GENERAL_EDUCATION",
        "MAJOR",
        "PRACTICE",
        "UNKNOWN",
    }
)


def load_categories(path: str | Path | None = None) -> dict:
    """加载类别配置文件；缺失/损坏时回退空配置（全部 UNKNOWN，不猜）。"""
    config_path = Path(path) if path else _DEFAULT_CONFIG
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"exact": {}, "keywords": {}, "confidence": {}}
    return {
        "exact": {str(k): str(v) for k, v in data.get("exact", {}).items()},
        "keywords": {
            str(k): [str(x) for x in v] for k, v in data.get("keywords", {}).items()
        },
        "confidence": dict(data.get("confidence", {})),
    }


def infer_category(course_name: str, config: dict | None = None) -> str:
    """推断课程类别（只返回 CATEGORIES 内值，否则 UNKNOWN）。"""
    category, _, _ = infer_category_detail(course_name, config)
    return category


def infer_category_detail(
    course_name: str, config: dict | None = None
) -> tuple[str, float, str]:
    """推断类别 + 置信度 + 命中规则。

    Returns:
        (category, confidence, rule) — rule ∈ {"exact", "keyword", "unknown"}
    """
    cfg = config if config is not None else load_categories()
    name = str(course_name or "").strip()
    if not name:
        return "UNKNOWN", 0.0, "unknown"

    # 1. exact 课程名命中（最高置信）
    exact = cfg.get("exact", {})
    if name in exact:
        conf = cfg.get("confidence", {}).get("exact", 0.95)
        return exact[name], float(conf), "exact"

    # 2. 关键词命中（按类别顺序，取第一个命中）
    keywords = cfg.get("keywords", {})
    for category, words in keywords.items():
        for word in words:
            if word and word in name:
                conf = cfg.get("confidence", {}).get("keyword", 0.7)
                return category, float(conf), "keyword"

    # 3. 未命中 → UNKNOWN（不猜）
    return "UNKNOWN", 0.0, "unknown"
