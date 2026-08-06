"""
Tests: TrainingProgram Identity & Deduplication — ADR-0011

Verifies:
  Case 1: Same PDF, different filenames → same program_id
  Case 2: Same major, different grades → different program_id
  Case 3: Same major+grade, different versions → same identity, different artifact
"""

import json
import hashlib
from pathlib import Path

# Use a simple import — the identity module is in the knowledge package
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knowledge.identity import (
    ProgramIdentity,
    ArtifactRecord,
    IdentityRegistry,
)

FIXTURES = Path(__file__).parent / "fixtures"


# ═══════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════

def _load_ir(name: str) -> dict:
    """Load a fixture IR document."""
    path = FIXTURES / f"{name}_ir.json"
    if not path.exists():
        # Fall back to nursing_2023_ir.json and patch
        base = json.loads((FIXTURES / "nursing_2023_ir.json").read_text(encoding="utf-8"))
        return base
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def _make_artifact(source_file: str, profile: str = "layout_001", sha: str = "") -> ArtifactRecord:
    return ArtifactRecord(
        artifact_id=f"build_{abs(hash(source_file)) % 10000:04d}",
        source_file=source_file,
        sha256=sha or _sha256(source_file.encode()),
        compiler_version="0.1.0",
        profile=profile,
        profile_version="1.0.0",
    )


# ═══════════════════════════════════════════════
# Case 1: Same PDF content, different filenames → same program_id
# ═══════════════════════════════════════════════

def test_same_content_different_filename_yields_same_identity():
    """
    Case 1: 同一份培养方案 PDF，但文件名不同（中文 vs 英文），
    应判定为同一个 TrainingProgram。

    Real-world example from M4.0 Audit:
      nursing.pdf vs 护理学2023版.pdf → same entity
    """
    ir_data = _load_ir("nursing_2023")
    identity_cn = ProgramIdentity(
        school_code="gdmru",
        college_name=ir_data.get("college", {}).get("name"),
        major_name=ir_data.get("major", {}).get("name"),
        grade=ir_data.get("grade", "2023"),
    )
    identity_en = ProgramIdentity(
        school_code="gdmru",
        college_name=ir_data.get("college", {}).get("name"),
        major_name=ir_data.get("major", {}).get("name"),
        grade=ir_data.get("grade", "2023"),
    )

    assert identity_cn.is_same_entity(identity_en), (
        "Same school+major+grade should be same entity regardless of source filename"
    )
    assert identity_cn.identity_key == identity_en.identity_key


def test_same_content_different_filename_dedup_in_registry():
    """
    Case 1 (registry): Two artifacts with different filenames but same identity
    should create one program entry in the registry.
    """
    ir_data = _load_ir("nursing_2023")
    identity = ProgramIdentity(
        school_code="gdmru",
        college_name=ir_data.get("college", {}).get("name"),
        major_name=ir_data.get("major", {}).get("name"),
        grade=ir_data.get("grade", "2023"),
    )

    registry = IdentityRegistry()

    # Same PDF content → same sha256
    pdf_content_hash = _sha256(b"nursing program content v1")

    art_cn = _make_artifact("护理学2023版.pdf", sha=pdf_content_hash)
    art_en = _make_artifact("nursing.pdf", sha=pdf_content_hash)

    entry1, is_new1 = registry.register(identity, art_cn)
    entry2, is_new2 = registry.register(identity, art_en)

    assert is_new1 is True, "First registration should be new"
    assert is_new2 is False, "Second registration with same identity should not be new"
    assert entry1 is entry2, "Same identity → same ProgramEntry"
    assert entry1.artifact_count == 1, (
        f"Duplicate sha256 should not create duplicate artifact entries, got {entry1.artifact_count}"
    )

    stats = registry.get_statistics()
    assert stats["unique_programs"] == 1
    assert stats["total_artifacts"] == 1  # sha256 dedup → only 1 artifact counted


# ═══════════════════════════════════════════════
# Case 2: Same major, different grades → different program_id
# ═══════════════════════════════════════════════

def test_same_major_different_grade_yields_different_identity():
    """
    Case 2: 同一专业但不同入学年级 → 不同的 TrainingProgram。

    护理学 2022 级和护理学 2023 级是不同的培养方案实体。
    """
    identity_2022 = ProgramIdentity(
        school_code="gdmru",
        major_name="护理学",
        grade="2022",
    )
    identity_2023 = ProgramIdentity(
        school_code="gdmru",
        major_name="护理学",
        grade="2023",
    )

    assert not identity_2022.is_same_entity(identity_2023), (
        "Different grades should be different TrainingProgram entities"
    )
    assert identity_2022.identity_key != identity_2023.identity_key
    assert identity_2022.is_different_grade(identity_2023), (
        "is_different_grade() should detect same major, different grade"
    )


def test_same_major_different_grade_separate_registry_entries():
    """
    Case 2 (registry): 不同年级的同一专业应创建两个 ProgramEntry。
    """
    registry = IdentityRegistry()

    identity_2022 = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2022")
    identity_2023 = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2023")

    art_2022 = _make_artifact("护理学2022版.pdf")
    art_2023 = _make_artifact("护理学2023版.pdf")

    _, is_new_2022 = registry.register(identity_2022, art_2022)
    _, is_new_2023 = registry.register(identity_2023, art_2023)

    assert is_new_2022 is True
    assert is_new_2023 is True
    assert len(registry) == 2, f"Expected 2 entries for different grades, got {len(registry)}"

    stats = registry.get_statistics()
    assert stats["unique_programs"] == 2
    assert stats["duplicate_artifacts"] == 0


# ═══════════════════════════════════════════════
# Case 3: Same major+grade, different versions → same identity, different artifact
# ═══════════════════════════════════════════════

def test_same_identity_different_version_same_program():
    """
    Case 3: 同一专业同一年级，但培养方案修订了（v1 → v2），
    是同一个 ProgramIdentity 下的不同 Artifact。

    Nursing 2023 v1 和 Nursing 2023 v2 → same program_id, different artifact sha256.
    """
    identity = ProgramIdentity(
        school_code="gdmru",
        major_name="护理学",
        grade="2023",
    )

    registry = IdentityRegistry()

    art_v1 = _make_artifact("护理学2023_v1.pdf", sha=_sha256(b"nursing 2023 v1 content"))
    art_v2 = _make_artifact("护理学2023_v2.pdf", sha=_sha256(b"nursing 2023 v2 updated content"))

    entry1, is_new1 = registry.register(identity, art_v1)
    entry2, is_new2 = registry.register(identity, art_v2)

    assert is_new1 is True, "v1 should create a new entry"
    assert is_new2 is False, "v2 should reuse the same identity, not create a new entry"
    assert entry1 is entry2, "v1 and v2 should share the same ProgramEntry"
    assert entry1.artifact_count == 2, (
        f"Should have 2 artifacts (v1 + v2), got {entry1.artifact_count}"
    )
    assert entry1.latest_artifact.sha256 == art_v2.sha256, (
        "latest_artifact should be v2"
    )

    stats = registry.get_statistics()
    assert stats["unique_programs"] == 1
    assert stats["total_artifacts"] == 2
    assert stats["entries_with_multiple_artifacts"] == 1


# ═══════════════════════════════════════════════
# M4.0 Audit: Real-world dedup scenario
# ═══════════════════════════════════════════════

def test_m4_0_real_world_dedup():
    """
    Replay the M4.0 Audit dedup scenario:
      38 compiler outputs → 35 unique programs (3 duplicates)

    Duplicates: nursing=护理学, clinical=临床医学, english=英语
    Each pair has different source filenames but same PDF content (same sha256).
    """
    registry = IdentityRegistry()

    # Define the 3 duplicate pairs from M4.0 audit
    duplicate_pairs = [
        (("gdmru", "护理学", "2023"), [
            ("护理学2023版.pdf", "0c7b63871b74"),
            ("nursing.pdf", "0c7b63871b74"),
        ]),
        (("gdmru", "临床医学", "2023"), [
            ("临床医学2023版.pdf", "bbbbbbbbbbbb"),
            ("clinical.pdf", "bbbbbbbbbbbb"),
        ]),
        (("gdmru", "英语", "2023"), [
            ("英语2023版.pdf", "cccccccccccc"),
            ("english.pdf", "cccccccccccc"),
        ]),
    ]

    for (school, major, grade), artifacts in duplicate_pairs:
        identity = ProgramIdentity(school_code=school, major_name=major, grade=grade)
        for source_file, sha in artifacts:
            art = _make_artifact(source_file, sha=sha)
            registry.register(identity, art)

    stats = registry.get_statistics()
    assert stats["unique_programs"] == 3, (
        f"3 duplicate pairs should yield 3 unique programs, got {stats['unique_programs']}"
    )
    assert stats["total_artifacts"] == 3, (
        f"sha256 dedup within each pair should yield 3 total artifacts, got {stats['total_artifacts']}"
    )
    assert stats["duplicate_artifacts"] == 0, (
        "Same sha256 within pairs should be deduped"
    )


# ═══════════════════════════════════════════════
# Edge: college_name null handling
# ═══════════════════════════════════════════════

def test_null_college_name_generates_valid_key():
    """
    Some PDFs don't contain college_name.
    Identity should still produce a valid, unique key.
    """
    identity_with = ProgramIdentity(
        school_code="gdmru", college_name="护理学院", major_name="护理学", grade="2023"
    )
    identity_without = ProgramIdentity(
        school_code="gdmru", college_name=None, major_name="护理学", grade="2023"
    )

    # With college → distinct
    # Without college → uses '_' placeholder
    assert identity_with.identity_key != identity_without.identity_key, (
        "Different college (including None) should yield different keys"
    )
    assert "_" in identity_without.identity_key, (
        "Null college should use '_' placeholder in key"
    )
