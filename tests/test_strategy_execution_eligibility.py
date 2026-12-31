"""Regression tests for SP-01 fill-time eligibility, artifact re-verification, and hash drift."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core.intraday.paper_trial import PaperTrialDesk
from core.strategy_lab import Store
from core.strategy_lab.eligibility import compute_config_hash, evaluate_trial_strategy_eligibility
from core.strategy_lab.indicators import create_indicator, create_version
from core.strategy_lab.paper import create_account, execute_paper_order
from core.strategy_lab.strategies import (
    approve_strategy_version,
    create_strategy,
    create_strategy_version,
    deprecate_strategy_version,
    run_backtest,
)
from core.strategy_lab.validation import register_indicator_engine


def _utc(offset_seconds=0):
    return datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=offset_seconds)


def _approved_fixture(tmp_path, slug="elig_s"):
    store = Store(tmp_path / f"lab_{slug}")
    engine_name = f"elig_engine_{slug}"
    register_indicator_engine(
        engine_name,
        lambda b, _p: {
            "signals": [
                {
                    "bar_time": b[0]["time"],
                    "confirmed_at": b[0]["time"],
                    "direction": "bullish",
                    "signal_kind": "break",
                }
            ]
        },
    )
    create_indicator(store, slug=engine_name, name=engine_name, fidelity="exact", status="verified")
    iv = create_version(
        store,
        engine_name,
        parameters={},
        formula_spec={"engine": engine_name},
        fidelity="exact",
        status="verified",
        open_questions=[],
    )
    create_strategy(store, slug=slug, name=f"Strat {slug}")
    sv = create_strategy_version(store, slug, indicator_version_id=iv["id"])
    bars = [
        {
            "time": _utc(-3600 * (3 - i)).isoformat(),
            "open": 100,
            "high": 103 if i >= 2 else 101,
            "low": 99,
            "close": 101,
            "volume": 10,
        }
        for i in range(4)
    ]
    bt = run_backtest(
        store,
        sv["id"],
        "BTCUSD",
        "1h",
        bars,
        split="out_of_sample",
        data_verified=True,
        data_source="verified_feed",
    )
    approved = approve_strategy_version(store, sv["id"], approved_by="ops")
    create_account(store, slug="acct", name="Acct", execution_enabled=True)
    return store, approved, bt


def _register_trial_artifact(desk, strategy_id="vwap_ema_trend", artifact_id="artifact-1", artifact_hash=None):
    cfg = desk.strategy_configs[strategy_id]
    return desk.register_validation_artifact(
        strategy_id=strategy_id,
        artifact_id=artifact_id,
        artifact_hash=artifact_hash or ("a" * 64),
        version=cfg["version"],
        config_hash=compute_config_hash(desk._config_hash_payload(cfg)),
    )


def test_fill_time_rejects_deleted_artifact_and_tampered_fixture(tmp_path):
    store, approved, bt = _approved_fixture(tmp_path, slug="art_tamper")
    now = _utc()

    # 1. Tamper persisted backtest artifact to external_fixture -> fill blocked!
    with sqlite3.connect(str(store.path)) as db:
        cfg = json.loads(db.execute("SELECT config FROM strategy_backtests WHERE id=?", (bt["id"],)).fetchone()[0])
        cfg["validation_artifact"]["run_kind"] = "external_fixture"
        db.execute("UPDATE strategy_backtests SET config=? WHERE id=?", (json.dumps(cfg), bt["id"]))

    r1 = execute_paper_order(
        store, "acct", execution_key="t1", symbol="BTCUSD", side="buy",
        qty=1, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-1",
        strategy_version_id=approved["id"], expected_config_hash=approved["config_hash"], now=now,
    )
    assert r1["status"] == "rejected"
    assert r1["reject_reason"] == "external_fixture_not_eligible"

    # 2. Delete backtest artifact entirely -> fill blocked!
    with sqlite3.connect(str(store.path)) as db:
        db.execute("DELETE FROM strategy_backtests WHERE id=?", (bt["id"],))

    r2 = execute_paper_order(
        store, "acct", execution_key="t2", symbol="BTCUSD", side="buy",
        qty=1, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-2",
        strategy_version_id=approved["id"], expected_config_hash=approved["config_hash"], now=now,
    )
    assert r2["status"] == "rejected"
    assert r2["reject_reason"] == "backtest_required"


def test_fill_time_rejects_mutated_config_and_revocation(tmp_path):
    store, approved, _bt = _approved_fixture(tmp_path, slug="mut_revoke")
    now = _utc()

    # Mutate strategy_versions exits directly in SQLite (without updating hash)
    with sqlite3.connect(str(store.path)) as db:
        db.execute(
            "UPDATE strategy_versions SET exits=? WHERE id=?",
            (json.dumps({"stop_loss_pct": 9.9, "take_profit_pct": 2.0, "trailing_stop_pct": None, "max_hold_bars": 20}), approved["id"]),
        )

    r1 = execute_paper_order(
        store, "acct", execution_key="m1", symbol="BTCUSD", side="buy",
        qty=1, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-m1",
        strategy_version_id=approved["id"], now=now,
    )
    assert r1["status"] == "rejected"
    assert r1["reject_reason"] == "validation_version_mismatch"

    # Explicit revocation blocks fills
    deprecate_strategy_version(store, approved["id"], reason="Revoked by operator")
    r2 = execute_paper_order(
        store, "acct", execution_key="m2", symbol="BTCUSD", side="buy",
        qty=1, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="sig-m2",
        strategy_version_id=approved["id"], now=now,
    )
    assert r2["status"] == "rejected"
    assert r2["reject_reason"] == "approval_deprecated"


def test_non_shadow_trial_strategy_cannot_inherit_old_approval_after_hash_drift():
    elig = evaluate_trial_strategy_eligibility(
        "vwap_ema_trend",
        requested_mode="live",
        config={"min_alignment_score": 60},
        approved_config_hash="0" * 64,
        verified=True,
        approved=True,
        deprecated=False,
    )
    assert elig["paper_execution_allowed"] is False
    assert elig["effective_mode"] == "shadow"
    assert "config_hash_mismatch" in elig["reasons"]


def test_trial_edit_never_inherits_prior_approval(tmp_path):
    desk = PaperTrialDesk(tmp_path / "inherit_trial.json")
    artifact = _register_trial_artifact(desk)
    desk.approve_trial_strategy(
        "vwap_ema_trend",
        approved_by="ops",
        verified=True,
        artifact_id=artifact["artifact_id"],
        artifact_hash=artifact["artifact_hash"],
    )
    desk.set_strategy_modes({"vwap_ema_trend": "live"})
    assert desk.strategy_mode("vwap_ema_trend") == "live"

    edited = desk.update_strategy_config("vwap_ema_trend", {"min_alignment_score": 90})
    assert edited["status"] == "draft"
    assert desk.strategy_mode("vwap_ema_trend") == "shadow"


def test_trial_approval_rejects_missing_or_fabricated_validation_artifact(tmp_path):
    desk = PaperTrialDesk(tmp_path / "artifact_required.json")

    with pytest.raises(ValueError, match="validation artifact"):
        desk.approve_trial_strategy(
            "vwap_ema_trend",
            approved_by="ops",
            verified=True,
            artifact_id="missing",
            artifact_hash="a" * 64,
        )

    desk.register_validation_artifact(
        strategy_id="vwap_ema_trend",
        artifact_id="server-artifact",
        artifact_hash="b" * 64,
        version=desk.strategy_configs["vwap_ema_trend"]["version"],
        config_hash=compute_config_hash(
            desk._config_hash_payload(desk.strategy_configs["vwap_ema_trend"])
        ),
    )
    with pytest.raises(ValueError, match="artifact hash"):
        desk.approve_trial_strategy(
            "vwap_ema_trend",
            approved_by="ops",
            verified=True,
            artifact_id="server-artifact",
            artifact_hash="c" * 64,
        )


def test_caller_verified_flag_cannot_bypass_artifact_validation(tmp_path):
    desk = PaperTrialDesk(tmp_path / "verified_flag.json")
    with pytest.raises(ValueError, match="validation artifact"):
        desk.approve_trial_strategy(
            "vwap_ema_trend",
            approved_by="ops",
            verified=True,
        )


def test_ai_identity_cannot_approve_even_with_valid_artifact(tmp_path):
    desk = PaperTrialDesk(tmp_path / "ai_approval.json")
    artifact = _register_trial_artifact(desk)
    with pytest.raises(ValueError, match="AI cannot"):
        desk.approve_trial_strategy(
            "vwap_ema_trend",
            authenticated_identity="ai-agent",
            verified=True,
            artifact_id=artifact["artifact_id"],
            artifact_hash=artifact["artifact_hash"],
        )


def test_all_automated_strategies_require_approval_and_exits_remain_allowed():
    # Built-in non-shadow strategy without approval hash/verification must be blocked for new entries
    blocked = evaluate_trial_strategy_eligibility(
        "vwap_ema_trend",
        requested_mode="live",
        config={"min_alignment_score": 60},
        approved_config_hash=None,
        verified=False,
        approved=False,
        deprecated=False,
    )
    assert blocked["paper_execution_allowed"] is False
    assert blocked["effective_mode"] == "shadow"
    assert "indicator_not_verified" in blocked["reasons"]
    assert "approval_required" in blocked["reasons"]
    assert "approval_hash_required" in blocked["reasons"]

    # Risk-reducing exit remains allowed even when approval is revoked/deprecated
    exit_ok = evaluate_trial_strategy_eligibility(
        "vwap_ema_trend",
        requested_mode="live",
        config={"min_alignment_score": 99},
        approved_config_hash="0" * 64,
        verified=False,
        approved=False,
        deprecated=True,
        is_exit=True,
    )
    assert exit_ok["paper_execution_allowed"] is True
    assert exit_ok["risk_reducing_exit"] is True
    assert exit_ok["reasons"] == []


def test_operator_endpoint_approves_and_activates_builtin_strategy(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api.paper_trading as pt_api

    desk = PaperTrialDesk(tmp_path / "op_approve_trial.json")
    artifact = _register_trial_artifact(desk)
    monkeypatch.setattr(pt_api, "trial_desk", desk)

    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.require_operator] = lambda: True
    client = TestClient(app)

    # Approve and activate built-in strategy without editing stored state
    resp = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/approve",
        json={
            "verified": True,
            "approved_by": "ops",
            "artifact_id": artifact["artifact_id"],
            "artifact_hash": artifact["artifact_hash"],
            "activate_live": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["approval"]["status"] == "approved"
    assert body["approval"]["verified"] is True
    assert body["mode"] == "live"

    # Unverified built-in strategy cannot be activated for live paper execution
    resp_unverified = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/approve",
        json={"verified": False, "approved_by": "ops", "activate_live": True},
    )
    assert resp_unverified.status_code == 400
    assert "validation artifact" in resp_unverified.json()["detail"]


def test_trial_approve_binds_version_hash_and_artifact_and_revoke_demotes(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api.paper_trading as pt_api

    desk = PaperTrialDesk(tmp_path / "bind_revoke_trial.json")
    artifact = _register_trial_artifact(desk, artifact_id="bt_oos_123", artifact_hash="a" * 64)
    monkeypatch.setattr(pt_api, "trial_desk", desk)

    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.require_operator] = lambda: True
    client = TestClient(app)

    # Wrong expected_version or expected_config_hash rejected
    r_bad_ver = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/approve",
        json={"verified": True, "approved_by": "ops", "expected_version": 99},
    )
    assert r_bad_ver.status_code == 400
    assert "version mismatch" in r_bad_ver.json()["detail"]

    r_bad_hash = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/approve",
        json={"verified": True, "approved_by": "ops", "expected_config_hash": "0" * 64},
    )
    assert r_bad_hash.status_code == 400
    assert "config_hash mismatch" in r_bad_hash.json()["detail"]

    # Valid approval records reason + artifact metadata
    r_ok = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/approve",
        json={
            "verified": True,
            "approved_by": "ops",
            "reason": "OOS validation passed",
            "artifact_id": "bt_oos_123",
            "artifact_hash": "a" * 64,
            "activate_live": True,
        },
    )
    assert r_ok.status_code == 200
    approval = r_ok.json()["approval"]
    assert approval["reason"] == "OOS validation passed"
    assert approval["artifact_id"] == "bt_oos_123"
    assert approval["artifact_hash"] == "a" * 64
    assert r_ok.json()["mode"] == "live"

    # Revoke demotes strategy to shadow and sets deprecated=True
    r_rev = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/revoke",
        json={"revoked_by": "ops", "reason": "Drift detected"},
    )
    assert r_rev.status_code == 200
    rev_body = r_rev.json()
    assert rev_body["approval"]["status"] == "deprecated"
    assert rev_body["approval"]["deprecated"] is True
    assert rev_body["approval"]["revoke_reason"] == "Drift detected"
    assert rev_body["mode"] == "shadow"

    # Risk-reducing exit remains permitted after revoke
    exit_ok = evaluate_trial_strategy_eligibility(
        "vwap_ema_trend",
        requested_mode="shadow",
        deprecated=True,
        verified=False,
        approved=False,
        is_exit=True,
    )
    assert exit_ok["paper_execution_allowed"] is True
    assert exit_ok["risk_reducing_exit"] is True


def test_trial_approve_and_revoke_require_operator_auth(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api.paper_trading as pt_api

    desk = PaperTrialDesk(tmp_path / "auth_trial.json")
    monkeypatch.setattr(pt_api, "trial_desk", desk)

    app = FastAPI()
    app.include_router(pt_api.router)
    client = TestClient(app)

    r_app = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/approve",
        json={"verified": True, "approved_by": "ops"},
    )
    r_rev = client.post(
        "/api/paper/auto-trial/strategies/vwap_ema_trend/revoke",
        json={"revoked_by": "ops"},
    )
    assert r_app.status_code in (401, 403)
    assert r_rev.status_code in (401, 403)
