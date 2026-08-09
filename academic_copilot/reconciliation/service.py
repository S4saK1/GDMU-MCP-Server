"""毕业审核对账服务（Commit 10 Step 3）。

compare(copilot_response, official_record) → {status_match, differences, confidence}

纯函数：只比较、只记录差异，**绝不修改任何判定**（ADE / Copilot 输出零改动）。

confidence 语义（= 对账结论的可靠度，**不是**任一侧判定的置信度）：
  HIGH   —— 双侧数据完整：无差异（一致），或毕业状态明确不一致（差异确凿）
  MEDIUM —— 毕业状态一致但缺失项明细有差异（部分一致）
  LOW    —— 官方结果未录入 / 数据不完整（PENDING）

本模块不 import ADE（compare 可直接对 dict 调用；CopilotResponse 走鸭子类型提取）。
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

# 官方录入模板字段（docs/templates/graduation_audit_template.json）
_TEMPLATE_FIELDS = (
    "student_hash",
    "official_source",
    "official_status",
    "missing_items",
    "checked_by",
    "checked_at",
)

_RE_CREDIT_GAP = re.compile(r"学分缺口[:：]?\s*([0-9]+(?:\.[0-9]+)?)")


# ── 负载提取（CopilotResponse → dict，鸭子类型，不 import ADE）───────


def extract_copilot_payload(response: Any) -> dict:
    """CopilotResponse → {status, missing_credits, missing_items, evidence_hash}。

    - status：decision.status（PASS/FAIL）；
    - missing_credits：优先 decision.missing_credits，回退 evidence credit_gap
      detail「学分缺口：14.5」，再回退 0.0；
    - missing_items：evidence missing_required_course + facts「缺少：…」去重排序；
    - evidence_hash：evidence 序列化的确定性 sha256。
    """
    decision = dict(getattr(response, "decision", None) or {})
    facts = tuple(getattr(response, "facts", ()) or ())
    evidence = tuple(getattr(response, "evidence", ()) or ())
    return {
        "status": str(decision.get("status") or ""),
        "missing_credits": _extract_missing_credits(decision, evidence),
        "missing_items": sorted(
            {
                *_extract_items_from_evidence(evidence),
                *_extract_items_from_facts(facts),
            }
        ),
        "evidence_hash": _evidence_hash(evidence),
    }


def _extract_missing_credits(decision: dict, evidence: tuple) -> float:
    """学分缺口：结构化 decision 字段优先，evidence credit_gap 回退。"""
    for key in ("missing_credits", "missing_credit"):
        value = decision.get(key)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
    for entry in evidence:
        if str(entry.get("type", "")) == "credit_gap":
            m = _RE_CREDIT_GAP.search(str(entry.get("detail", "")))
            if m:
                return float(m.group(1))
    return 0.0


def _extract_items_from_evidence(evidence: tuple) -> list:
    """evidence missing_required_course detail「缺少课程：中医翻译」→ 课程名。"""
    items = []
    for entry in evidence:
        detail = str(entry.get("detail", ""))
        etype = str(entry.get("type", ""))
        if etype != "missing_required_course" and not detail.startswith("缺少"):
            continue
        for prefix in ("缺少课程：", "缺少课程:", "缺少：", "缺少:"):
            if detail.startswith(prefix):
                detail = detail[len(prefix):]
                break
        if detail:
            items.append(detail)
    return items


def _extract_items_from_facts(facts: tuple) -> list:
    """facts「缺少：总学分要求」→「总学分要求」。"""
    items = []
    for fact in facts:
        text = str(fact)
        if "缺少" not in text:
            continue
        for prefix in ("缺少：", "缺少:"):
            if text.startswith(prefix):
                text = text[len(prefix):]
                break
        if text:
            items.append(text)
    return items


def _evidence_hash(evidence: tuple) -> str:
    """证据链确定性哈希（与 record_hash 同风格：sort_keys + ensure_ascii=False）。"""
    seed = [
        {k: v for k, v in sorted(entry.items())}
        for entry in evidence
        if isinstance(entry, dict)
    ]
    return hashlib.sha256(
        json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


# ── 官方记录归一化 ─────────────────────────────────────────


def normalize_official_record(official_record: dict | None) -> dict:
    """人工 record → {status, missing_items, source}（缺失字段默认空，不推断）。

    同时接受模板键（official_status）与负载键（status）。
    """
    if not official_record:
        return {"status": "", "missing_items": [], "source": ""}
    return {
        "status": str(
            official_record.get("status")
            or official_record.get("official_status")
            or ""
        ).strip(),
        "missing_items": [
            str(i) for i in (official_record.get("missing_items") or [])
        ],
        "source": str(
            official_record.get("source")
            or official_record.get("official_source")
            or ""
        ).strip(),
    }


def load_official_record(path: str | Path) -> dict:
    """读取并校验人工录入 JSON（模板格式）→ 归一化 {official_*} dict。

    校验失败抛 ValueError（不静默补全、不猜测）。
    """
    path = Path(path)
    if not path.exists():
        raise ValueError(f"record 文件不存在: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"record JSON 解析失败: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("record 必须是 JSON 对象")

    unknown = set(data) - set(_TEMPLATE_FIELDS)
    if unknown:
        raise ValueError(f"record 包含未知字段: {sorted(unknown)}")

    missing_items = data.get("missing_items", [])
    if not isinstance(missing_items, list) or not all(
        isinstance(i, str) for i in missing_items
    ):
        raise ValueError("missing_items 必须是字符串数组")

    status = str(data.get("official_status") or "").strip()
    if status not in ("", "PASS", "FAIL"):
        raise ValueError(f"official_status 必须为 PASS/FAIL 或空，got {status!r}")

    return {
        "student_hash": str(data.get("student_hash") or "").strip(),
        "official_status": status,
        "missing_items": [str(i).strip() for i in missing_items],
        "official_source": str(
            data.get("official_source") or "教务毕业审核"
        ).strip(),
        "checked_by": str(data.get("checked_by") or "").strip(),
        "checked_at": str(data.get("checked_at") or "").strip(),
    }


# ── 对账核心 ──────────────────────────────────────────────


def _normalize_copilot(copilot_response: Any) -> dict:
    """compare 入参归一化：CopilotResponse（鸭子类型）或 dict → 对账负载。"""
    if hasattr(copilot_response, "decision"):
        return extract_copilot_payload(copilot_response)
    if isinstance(copilot_response, dict):
        return {
            "status": str(copilot_response.get("status") or ""),
            "missing_credits": float(
                copilot_response.get("missing_credits") or 0.0
            ),
            "missing_items": sorted(
                str(i)
                for i in (copilot_response.get("missing_items") or [])
            ),
            "evidence_hash": str(copilot_response.get("evidence_hash") or ""),
        }
    raise TypeError(
        "copilot_response 必须是 CopilotResponse 或 {status, missing_items, ...} dict，"
        f"got {type(copilot_response).__name__}"
    )


def compare(copilot_response: Any, official_record: dict | None) -> dict:
    """Copilot 结果 vs 教务官方 record → {status_match, differences, confidence}。

    - status_match：毕业状态（PASS/FAIL）是否一致（官方未录入恒为 False）；
    - differences：字段级差异列表 [{field, copilot, official}]，
      field ∈ {status, missing_items, official_status}；
    - confidence：见模块 docstring（HIGH/MEDIUM/LOW）。

    纯函数：不做任何判定修改；双侧数据均原样呈现。
    """
    copilot = _normalize_copilot(copilot_response)
    official = normalize_official_record(official_record)

    copilot_status = copilot["status"].upper()
    official_status = official["status"].upper()

    # PENDING：官方未录入（无状态即无法对账）
    if not official_status:
        return {
            "status_match": False,
            "differences": [
                {
                    "field": "official_status",
                    "copilot": copilot_status or "(无判定)",
                    "official": "(未录入)",
                }
            ],
            "confidence": "LOW",
        }

    differences: list[dict] = []
    if copilot_status != official_status:
        differences.append(
            {
                "field": "status",
                "copilot": copilot_status,
                "official": official_status,
            }
        )

    copilot_items = set(copilot["missing_items"])
    official_items = set(official["missing_items"])
    if copilot_items != official_items:
        differences.append(
            {
                "field": "missing_items",
                "copilot": sorted(copilot_items - official_items),
                "official": sorted(official_items - copilot_items),
            }
        )

    status_match = copilot_status == official_status
    if not differences:
        confidence = "HIGH"
    elif status_match:
        confidence = "MEDIUM"  # 状态一致但缺失项明细有差
    else:
        confidence = "HIGH"  # 双侧数据完整，差异确凿
    return {
        "status_match": status_match,
        "differences": differences,
        "confidence": confidence,
    }
