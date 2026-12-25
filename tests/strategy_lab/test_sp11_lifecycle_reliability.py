"""SP-11 tests: malformed specs, missing media, approval reasons/history, shadow-only gate, and version diffs."""

from __future__ import annotations

import json
import pytest

from core.strategy_lab import LabError, Store
from core.strategy_lab.desktop_extract import approve_extraction, reject_extraction
from core.strategy_lab.strategies import (
    build_draft_from_spec,
    create_strategy,
    create_strategy_version,
    diff_strategy_versions,
)


def test_build_draft_from_spec_rejects_malformed_and_code_payloads():
    with pytest.raises(LabError):
        build_draft_from_spec("not-a-dict")  # type: ignore[arg-type]

    # Top-level executable field rejected
    with pytest.raises(LabError):
        build_draft_from_spec({"rules": {}, "code": "import os"})

    # Nested executable field rejected
    with pytest.raises(LabError):
        build_draft_from_spec({"rules": {"entry": {"script": "eval('1+1')"}}})


def test_missing_media_summary_raises_not_found(tmp_path):
    sid = "a" * 32
    with pytest.raises(FileNotFoundError):
        approve_extraction(sid, tmp_path, reason="test")
    with pytest.raises(FileNotFoundError):
        reject_extraction(sid, tmp_path, reason="test")


def test_source_approve_and_reject_record_reason_history_and_stay_shadow_only(tmp_path, monkeypatch):
    sid = "b" * 32
    out_dir = tmp_path / "extractions" / sid / "output"
    out_dir.mkdir(parents=True)
    summary_path = out_dir / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "approval_status": "pending",
                "labels": ["RSI"],
                "ocr_highlights": ["RSI 14"],
                "transcript_text": "demo",
                "mentioned_stocks": [],
                "registered_strategy": None,
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "core.strategy_lab.desktop_extract._auto_register_assets",
        lambda *args, **kwargs: {"registered_strategy": None, "registered_indicator": None},
    )

    rejected = reject_extraction(sid, tmp_path, reason="Low OCR confidence", decided_by="alice")
    assert rejected["approval_status"] == "rejected"
    assert rejected["paper_execution_allowed"] is False
    assert rejected["decision_reason"] == "Low OCR confidence"
    assert len(rejected["approval_history"]) == 1
    assert rejected["approval_history"][0]["decided_by"] == "alice"

    approved = approve_extraction(sid, tmp_path, reason="Manual review passed", decided_by="bob")
    assert approved["approval_status"] == "approved"
    assert approved["paper_execution_allowed"] is False
    assert approved["execution_mode"] == "shadow"
    assert approved["decision_reason"] == "Manual review passed"
    assert len(approved["approval_history"]) == 2
    assert approved["approval_history"][0]["decision"] == "rejected"
    assert approved["approval_history"][1]["decision"] == "approved"
    assert approved["approval_history"][1]["decided_by"] == "bob"

    with pytest.raises(ValueError, match="invalid_reason"):
        reject_extraction(sid, tmp_path, reason=123)  # type: ignore[arg-type]


def test_edit_resubmit_creates_new_draft_and_diff_tracks_changes(tmp_path):
    store = Store(tmp_path / "lab.sqlite")
    create_strategy(store, slug="sp11-demo", name="SP11 Demo")
    v1 = create_strategy_version(
        store,
        "sp11-demo",
        rules={"direction": "long", "atr_stop_mult": 1.5},
    )
    v2 = create_strategy_version(
        store,
        "sp11-demo",
        rules={"direction": "long", "atr_stop_mult": 2.0},
    )
    diff = diff_strategy_versions(store, v1["id"], v2["id"])
    assert diff["identical"] is False
    assert diff["changes"]["rules"]["atr_stop_mult"] == {"from": 1.5, "to": 2.0}
    assert v1["status"] == "draft"
    assert v2["status"] == "draft"
    assert v1["config_hash"] != v2["config_hash"]
