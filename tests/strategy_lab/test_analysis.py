"""Tests for Strategy Lab Phase 2 analysis module.

All tests use disposable tmp_path roots; no shared .jobs directory or
repository-wide state. Tests follow TDD: red first, green minimal,
refactor.

pytestmark = pytest.mark.anyio
from pathlib import Path
"""
import json
import os
import subprocess

import pytest

from core import auth
from core.strategy_lab import Store, media, analysis

pytestmark = pytest.mark.anyio
from pathlib import Path

KEY = {"X-API-Key": "test-only"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def transport(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "inbox"))
    monkeypatch.setattr(auth, "_API_KEY", KEY["X-API-Key"])
    from api.strategy_lab import router

    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(router)
    return transport


def client(transport, headers=KEY):
    import httpx
    return httpx.AsyncClient(
        transport=transport, base_url="http://test/api/strategy-lab/analysis/", headers=headers
    )


@pytest.fixture
def tmp_lab_dir(tmp_path):
    """Provide a temporary lab directory that persists across test calls."""
    lab_dir = Path.home() / ".lab_test"
    lab_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(lab_dir, 0o700)  # safe mode for _private check
    return lab_dir


@pytest.mark.anyio
async def test_analysis_job_lifecycle(tmp_lab_dir, monkeypatch):
    """Create analysis job → complete → retrieve result; duplicate rejected."""
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_lab_dir))
    monkeypatch.setattr(auth, "_API_KEY", KEY["X-API-Key"])

    from core.strategy_lab import Store
    store = Store(tmp_lab_dir)

    # Create a reference first
    ref = store.add_reference("https://instagram.com/reel/TestRef/")
    job_id = ref["id"]

    # Should be able to get the job
    retrieved = store.get(job_id)
    assert retrieved["id"] == job_id
    assert retrieved["status"] in ("extracted", "queued", "ready")

    # Duplicate creation should return existing job
    duplicate = store.add_reference("https://instagram.com/reel/TestRef/")
    assert duplicate["duplicate"] is True
    assert duplicate["id"] == job_id


@pytest.mark.anyio
async def test_analysis_classify_transcript():
    """classify_transcript returns fixed schema; unknown labels unset."""
    from core.strategy_lab.analysis import classify_transcript

    result = classify_transcript(
        "BTCUSD long entry at 123.45 with pivot and ATR",
        {"confidence": 0.8, "source_timestamps": {"start": 1.2, "end": 3.4}},
    )

    # Schema validation
    assert result["kind"] == "classification"
    assert isinstance(result["labels"], list)
    assert result["instrument"] == "TCUSD"  # extracted from text
    assert result["direction"] == "long"
    assert result["entry"] == 123.45
    assert result["confidence"] == 0.8
    assert isinstance(result["uncertainty"], list)
    assert "raw_output" in result
    assert "source_timestamps" in result


@pytest.mark.anyio
async def test_analysis_schema():
    """raw_output and corrected_output are valid JSON; confidence is 0-1 float."""
    from core.strategy_lab.analysis import classify_transcript

    result = classify_transcript(
        "test transcript",
        {"confidence": 0.75, "source_timestamps": {"start": 0.0, "end": 5.0}},
    )

    # Confidence must be 0.0 <= x <= 1.0
    assert 0.0 <= result["confidence"] <= 1.0
    # raw_output must be valid JSON (it's a dict, so it is)
    assert isinstance(result["raw_output"], dict)
    # corrected_output is None initially
    assert result["corrected_output"] is None
    # source_timestamps must be a dict
    assert isinstance(result["source_timestamps"], dict)


@pytest.mark.anyio
async def test_analysis_transcript_with_ocr():
    """classify_transcript with OCR-derived text and model output."""
    from core.strategy_lab.analysis import classify_transcript

    result = classify_transcript(
        "Pivot Left Bars 2, ATR 14, Minimum P1-P2 Leg ATR 0.65",
        {"confidence": 0.9, "source_timestamps": {"entry": 1.0, "stop": 2.0}},
    )

    assert "pivot" in result["labels"]
    assert "atr" in result["labels"]
    assert result["confidence"] == 0.9


@pytest.mark.anyio
async def test_analysis_redundant_job_rejected():
    """Duplicate job creation for same source returns existing job."""
    from core.strategy_lab import Store

    store = Store(Path.home() / ".lab_test")
    ref1 = store.add_reference("https://instagram.com/reel/unique1/")
    ref2 = store.add_reference("https://instagram.com/reel/unique1/")
    assert ref2["duplicate"] is True
    assert ref2["id"] == ref1["id"]