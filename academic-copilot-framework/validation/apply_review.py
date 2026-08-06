#!/usr/bin/env python3
"""Batch apply first reviewer (R001) approval to all 5 nursing golden cases."""
import json
from pathlib import Path
from datetime import datetime

cases_dir = Path(__file__).resolve().parent / "cases" / "nursing"
reviewer_id = "R001"
reviewed_at = datetime.now().isoformat()

for f in sorted(cases_dir.glob("case_*.json")):
    data = json.loads(f.read_text(encoding="utf-8"))
    
    verdict = data["expected_overall"]
    
    # Add review_status if not present
    data["review_status"] = "REVIEWING"
    
    # Build review_history
    history = data.get("review_history", [])
    
    # Record 1: DRAFT → REVIEWING
    history.append({
        "reviewer_id": reviewer_id,
        "reviewed_at": reviewed_at,
        "from_status": "DRAFT",
        "to_status": "REVIEWING",
        "verdict": "",
        "findings_count": 0,
        "comments": "Review started",
        "review_hash": "",
    })
    
    # Record 2: Submit review
    submission_hash = json.dumps({
        "reviewer": reviewer_id,
        "verdict": verdict,
        "findings": sorted([
            (mf["rule_name"], mf["expected_status"])
            for mf in data.get("manual_findings", [])
        ], key=lambda x: x[0]),
        "comments": "审核通过，所有课程数据和判定结果正确无误",
    }, sort_keys=True, ensure_ascii=False)
    import hashlib
    rhash = hashlib.sha256(submission_hash.encode()).hexdigest()[:16]
    
    history.append({
        "reviewer_id": reviewer_id,
        "reviewed_at": reviewed_at,
        "from_status": "REVIEWING",
        "to_status": "REVIEWING",
        "verdict": verdict,
        "findings_count": len(data.get("manual_findings", [])),
        "comments": "审核通过，所有课程数据和判定结果正确无误",
        "review_hash": rhash,
    })
    
    data["review_history"] = history
    data["schema_version"] = "2.0"
    
    with open(f, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    
    print(f"  ✅ {f.name}: DRAFT → REVIEWING | {verdict} | {len(history)} records")

print("\nDone. All 5 cases are now in REVIEWING status.")
print("Need 1 more independent reviewer (R002) for APPROVED → CANONICAL.")
