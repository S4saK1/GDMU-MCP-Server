# -*- coding: utf-8 -*-
"""Tests for the _capture_stdout context manager."""

import logging
import sys

import pytest

pytest.importorskip("mcp")
from server import _capture_stdout


def test_capture_logs_output_and_restores_stdout(caplog):
    old_stdout = sys.stdout
    caplog.set_level(logging.DEBUG, logger="gdmu_mcp")

    with _capture_stdout():
        print("hello stdout")

    assert sys.stdout is old_stdout
    messages = [r.message for r in caplog.records if r.name == "gdmu_mcp"]
    assert any("stdout: hello stdout" in m for m in messages)


def test_capture_truncates_long_output(caplog):
    old_stdout = sys.stdout
    caplog.set_level(logging.DEBUG, logger="gdmu_mcp")

    with _capture_stdout():
        print("x" * 300)

    assert sys.stdout is old_stdout
    messages = [r.message for r in caplog.records if r.name == "gdmu_mcp"]
    assert messages == ["stdout: " + "x" * 200]


def test_capture_stays_silent_without_output(caplog):
    caplog.set_level(logging.DEBUG, logger="gdmu_mcp")

    with _capture_stdout():
        pass

    assert not [r for r in caplog.records if r.name == "gdmu_mcp"]


def test_capture_restores_stdout_on_exception():
    old_stdout = sys.stdout

    with pytest.raises(RuntimeError):
        with _capture_stdout():
            print("boom")
            raise RuntimeError("boom")

    assert sys.stdout is old_stdout
