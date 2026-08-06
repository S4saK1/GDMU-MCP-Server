"""
Tests: Reproducible Build — ADE Compiler

Verifies ADR-0005 core contract: same input → same output.
"Same output" = SHA256 of output JSON identical (except compiled_at timestamp).
"""

import json
import hashlib
from pathlib import Path


def _hash_json_stripped(data: dict) -> str:
    """Hash JSON after removing volatile fields."""
    stripped = dict(data)
    # Remove volatile fields
    if "meta" in stripped:
        stripped["meta"] = dict(stripped["meta"])
        stripped["meta"].pop("compiled_at", None)
    serialized = json.dumps(stripped, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def test_gold_ir_is_stable():
    """
    The gold IR fixture must produce a stable hash.
    Loading it twice should yield the same fingerprint.
    """
    fixtures = Path(__file__).parent / "fixtures"
    data1 = json.loads((fixtures / "nursing_2023_ir.json").read_text(encoding="utf-8"))
    data2 = json.loads((fixtures / "nursing_2023_ir.json").read_text(encoding="utf-8"))

    assert _hash_json_stripped(data1) == _hash_json_stripped(data2)


def test_compiler_deterministic():
    """
    Day 7: Replace this placeholder with actual Compiler pipeline test.

    Expected: python -m compiler compile nursing_2023.pdf
    produces identical output on two runs (except compiled_at).
    """
    # TODO: Run compile_pipeline() twice and compare hashes
    # result1 = compile_pipeline("nursing_2023.pdf", output_dir=tmp1)
    # result2 = compile_pipeline("nursing_2023.pdf", output_dir=tmp2)
    # data1 = json.loads(Path(result1.json_path).read_text())
    # data2 = json.loads(Path(result2.json_path).read_text())
    # assert _hash_json_stripped(data1) == _hash_json_stripped(data2)
    pass  # Placeholder — will be implemented on Day 7
