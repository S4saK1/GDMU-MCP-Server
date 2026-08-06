"""Tests: Stage 5.6 - StudentSession model (ADR-0031)."""

import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.session import StudentSession


def _session(**overrides):
    values = {
        "student_hash": "a" * 64,
        "snapshot_hash": "b" * 16,
        "created_from": "api",
        "context_hash": "c" * 64,
    }
    values.update(overrides)
    return StudentSession(**values)


def test_session_is_frozen():
    session = _session()
    with pytest.raises(FrozenInstanceError):
        session.student_hash = "x"


def test_session_hash_deterministic():
    s1 = _session()
    s2 = _session()
    assert s1.session_hash == s2.session_hash
    assert hash(s1) == hash(s2)


def test_session_no_pii():
    session = _session()
    serialized = json.dumps(session.to_dict(), ensure_ascii=False)
    assert "S2023001" not in serialized
    assert "a" * 64 in serialized  # only hashes


def test_session_to_dict_json_serializable():
    session = _session()
    payload = session.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["created_from"] == "api"
    assert payload["session_hash"] == session.session_hash


def test_session_id_derived_from_hash():
    session = _session()
    assert session.session_id == session.session_hash[:16]


def test_session_equality_by_hash():
    assert _session() == _session()
    assert _session() != _session(created_from="web")


def test_session_digest_equals_hash():
    session = _session()
    assert session.digest() == session.session_hash


def test_session_hash_changes_with_context():
    s1 = _session(context_hash="c" * 64)
    s2 = _session(context_hash="d" * 64)
    assert s1.session_hash != s2.session_hash
