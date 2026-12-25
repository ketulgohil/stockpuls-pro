"""Tests for SP-11 Strategy Lab full lifecycle: diff, deterministic drafts, and source approval isolation."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import auth
from core.strategy_lab import LabError, Store, desktop_extract
from core.strategy_lab.strategies import (
    build_draft_from_spec,
    create_strategy,
    create_strategy_version,
    diff_strategy_versions,
)


def test_deterministic_draft_from_spec_rejects_code_or_unknown_fields():
    valid = build_draft_from_spec({
        "rules": {"allowed_directions": ["bullish"], "entry_on": ["break"]},
        "exits": {"stop_loss_pct": 1.2, "take_profit_pct": 3.0},
    })
    assert valid["rules"]["allowed_directions"] == ["bullish"]
    assert valid["exits"]["stop_loss_pct"] == 1.2

    with pytest.raises(LabError, match="invalid_input"):
        build_draft_from_spec({"code": "import os; os.system('id')"})
    with pytest.raises(LabError, match="invalid_input"):
        build_draft_from_spec({"script": "return True"})


def test_version_diff_reports_exact_changes_and_hashes(tmp_path: Path):
    store = Store(tmp_path / "diff_lab")
    create_strategy(store, slug="diff_strat", name="Diff Strategy")
    v1 = create_strategy_version(store, "diff_strat", exits={"stop_loss_pct": 1.0, "take_profit_pct": 2.0})
    v2 = create_strategy_version(store, "diff_strat", exits={"stop_loss_pct": 0.5, "take_profit_pct": 2.0})

    same = diff_strategy_versions(store, v1["id"], v1["id"])
    assert same["identical"] is True
    assert same["changes"] == {}

    diff = diff_strategy_versions(store, v1["id"], v2["id"])
    assert diff["identical"] is False
    assert diff["from_version"]["config_hash"] != diff["to_version"]["config_hash"]
    assert diff["changes"] == {"exits": {"stop_loss_pct": {"from": 1.0, "to": 0.5}}}


def test_source_approval_never_activates_paper_execution(tmp_path: Path, monkeypatch):
    source_id = "a" * 32
    out_dir = tmp_path / "extractions" / source_id / "output"
    out_dir.mkdir(parents=True)
    summary_data = {
        "auto_generated": True,
        "approval_status": "pending",
        "transcript_text": "demo",
        "ocr_highlights": ["1-2-3 Reversal"],
        "pending_ocr_lines": [{"text": "1-2-3 Reversal", "score": 0.9}],
        "mentioned_stocks": [],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary_data), encoding="utf-8")
    monkeypatch.setattr(
        desktop_extract,
        "_build_auto_summary",
        lambda *_args, **_kwargs: dict(summary_data),
    )
    monkeypatch.setattr(
        desktop_extract,
        "_auto_register_assets",
        lambda *_args, **_kwargs: {"registered_strategy": None, "registered_indicator": None},
    )

    approved = desktop_extract.approve_extraction(source_id, tmp_path)
    assert approved["approval_status"] == "approved"
    assert approved["paper_execution_allowed"] is False
    assert approved["execution_mode"] == "shadow"


def test_lifecycle_api_diff_and_draft_from_spec(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("STRATEGY_LAB_DIR", str(tmp_path / "api_lifecycle"))
    monkeypatch.setattr(auth, "_API_KEY", "lc-secret")
    from api import strategy_lab_strategies

    app = FastAPI()
    app.include_router(strategy_lab_strategies.router)
    client = TestClient(app)
    headers = {"X-API-Key": "lc-secret"}

    client.post(
        "/api/strategy-lab/strategies",
        headers=headers,
        json={"slug": "lc_strat", "name": "Lifecycle Strategy"},
    )
    v1 = client.post(
        "/api/strategy-lab/strategies/lc_strat/draft-from-spec",
        headers=headers,
        json={"exits": {"stop_loss_pct": 1.0, "take_profit_pct": 2.0}},
    ).json()
    v2 = client.post(
        "/api/strategy-lab/strategies/lc_strat/draft-from-spec",
        headers=headers,
        json={"exits": {"stop_loss_pct": 0.75, "take_profit_pct": 2.5}},
    ).json()

    assert v1["status"] == "draft" and v2["status"] == "draft"

    bad = client.post(
        "/api/strategy-lab/strategies/lc_strat/draft-from-spec",
        headers=headers,
        json={"code": "exec('bad')"},
    )
    assert bad.status_code == 422

    diff = client.get(
        f"/api/strategy-lab/strategies/versions/{v1['id']}/diff/{v2['id']}",
        headers=headers,
    )
    assert diff.status_code == 200
    assert diff.json()["changes"]["exits"]["stop_loss_pct"] == {"from": 1.0, "to": 0.75}
    assert diff.json()["changes"]["exits"]["take_profit_pct"] == {"from": 2.0, "to": 2.5}
