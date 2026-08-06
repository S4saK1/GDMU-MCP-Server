"""
Shared bootstrap for ADE examples.

Loads a demo student and builds the real facade
(KnowledgeRepository + OntologyMatcherService + rules).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_EXAMPLES = Path(__file__).resolve().parent
_PROJECT_ROOT = _EXAMPLES.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"
_VALIDATION_ROOT = _PROJECT_ROOT / "validation"

for p in [
    str(_VALIDATION_ROOT),
    str(_PROJECT_ROOT),
    str(_ADE_ROOT.parent),   # packages/ (may shadow: keep _ADE_ROOT first)
]:
    if p not in sys.path:
        sys.path.insert(0, p)
if str(_ADE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ADE_ROOT))  # packages/ade wins over packages/*


MAJOR_PLANS = {
    "nursing": ("gdmru", "nursing_seed.json", "nursing_2023_rules_real.json"),
    "clinical": ("clinical", "clinical_seed.json", "clinical_rules_real.json"),
    "med_image": ("med_image", "med_image_seed.json", "med_image_rules_real.json"),
    "med_test": ("med_test", "med_test_seed.json", "med_test_rules_real.json"),
    "stomatology": ("stomatology", "stomatology_seed.json", "stomatology_rules_real.json"),
}

MAJOR_DISPLAY = {
    "nursing": "护理学",
    "clinical": "临床医学",
    "med_image": "医学影像学",
    "med_test": "医学检验技术",
    "stomatology": "口腔医学",
}


def load_student(name: str):
    """Load a demo student JSON -> (StudentProfile, major)."""
    from student.models import CourseRecord, TranscriptSnapshot
    from student.profile import StudentProfile

    path = _PROJECT_ROOT / "demo" / "students" / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    courses = [
        CourseRecord(
            course_name=c["course_name"],
            credits=c["credits"],
            grade=c.get("grade"),
            grade_level=c.get("grade_level"),
            semester=c.get("semester", ""),
            course_type=c.get("course_type", ""),
            is_passed=c.get("is_passed", True),
            source=c.get("source", "demo"),
        )
        for c in data.get("courses", [])
    ]
    transcript = TranscriptSnapshot(
        student_id=data["student_id"], courses=courses
    )
    profile = StudentProfile.from_transcript(
        data["student_id"],
        transcript,
        major=MAJOR_DISPLAY.get(data.get("major", "nursing"), data.get("major", "nursing")),
        grade=data.get("grade", "2023"),
    )
    return profile, data.get("major", "nursing")


def build_facade(major: str):
    """Build the real AcademicCopilotFacade for a major."""
    from application.facade import AcademicCopilotFacade
    from decision.services.matcher_service import OntologyMatcherService
    from knowledge.ontology.repository import OntologyRepository
    from knowledge.repository import KnowledgeRepository

    plan_dir, seed_name, rules_name = MAJOR_PLANS[major]
    plan_files = sorted(
        (_ADE_ROOT / "data" / "plans" / plan_dir).glob("*.json")
    )
    if not plan_files:
        raise FileNotFoundError(f"no plan for {major}")
    seed = _ADE_ROOT / "knowledge" / "ontology" / "data" / seed_name
    rules = _VALIDATION_ROOT / "cases" / major / rules_name

    repository = OntologyRepository.from_compiled_json(
        plan_files[0], seed if seed.exists() else None
    )
    knowledge_repo = KnowledgeRepository(
        str(_PROJECT_ROOT / "data" / "ade.sqlite")
    )
    facade = AcademicCopilotFacade(
        knowledge_repo,
        OntologyMatcherService(repository),
        rules_json_path=str(rules) if rules.exists() else None,
    )
    return facade
