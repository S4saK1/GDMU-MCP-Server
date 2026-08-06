"""Tests: Stage 5.6 - production boundary checks (ADR-0031)."""

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api.contracts as contracts_module
import api.schemas as schemas_module
import application.academic_service as academic_service_module
import application.facade as facade_module
import application.session as session_module


def _assert_no_domain_access(source: str):
    assert "sqlite3" not in source
    assert "RuleCompiler" not in source
    assert "json.load" not in source
    assert ".read_text(" not in source
    assert "run_decision" not in source
    assert "run_audit" not in source
    assert "knowledge.repository" not in source
    assert "knowledge.builder" not in source


def test_application_layer_has_no_domain_access():
    for module in (academic_service_module, facade_module, session_module):
        _assert_no_domain_access(inspect.getsource(module))
    source = inspect.getsource(academic_service_module)
    assert "AcademicCopilot" in source
    assert "CopilotContextBuilder" in source


def test_api_layer_has_no_domain_access():
    for module in (schemas_module, contracts_module):
        _assert_no_domain_access(inspect.getsource(module))


def test_application_does_not_compute_credits():
    source = inspect.getsource(academic_service_module)
    assert "total_credits" not in source
    assert "credits_earned" not in source


def test_session_contains_only_hashes():
    source = inspect.getsource(session_module)
    assert "student_hash" in source
    assert "snapshot_hash" in source
    assert "context_hash" in source
