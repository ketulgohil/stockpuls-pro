"""Tests for R09 account-scoped paper trading journal read model and annotations."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.intraday.trade_journal import (
    JournalAnnotationStore,
    build_journal_entries,
    filter_and_paginate_journal,
    summarize_journal_day,
)


def _sample_decisions():
    return [
        {
            "decision_id": "d1",
            "symbol": "RELIANCE",
            "strategy": "vwap_ema_trend",
            "strategy_version": 2,
            "market_regime": "STRONG_BULLISH_TREND",
            "timestamp": "2026-12-25T10:00:00+05:30",
            "session_day": "2026-12-25",
            "proposed_quantity": 10,
            "approved_quantity": 10,
            "entry_price": 2500.0,
            "fees": 15.0,
        },
        {
            "decision_id": "d2",
            "symbol": "TCS",
            "strategy": "orb",
            "market_regime": "SIDEWAYS",
            "timestamp": "2026-12-25T10:05:00+05:30",
            "session_day": "2026-12-25",
            "proposed_quantity": 5,
            "approved_quantity": 0,
            "rejection_reason": "daily_limit",
            "result": "Daily limit reached",
        },
        {
            "decision_id": "d3",
            "symbol": "INFY",
            "strategy": "vwap_ema_trend",
            "timestamp": "2026-12-25T10:10:00+05:30",
            "session_day": "2026-12-25",
            "status": "CLOSED",
            "entry_price": 1500.0,
            "exit_price": 1520.0,
            "quantity": 10,
            "fees": 10.0,
            "gross_pnl": 200.0,
            "realized_pnl": 190.0,
        },
    ]


def test_journal_read_model_preserves_missing_fields_as_none_and_separates_accounts(tmp_path):
    store = JournalAnnotationStore(tmp_path / "ann.json")
    store.set_note(
        account_id="auto_trial",
        decision_id="d1",
        note="Clean breakout\x00",
        tags=["breakout", "  trend  "],
        updated_by="ops",
    )
    entries = build_journal_entries(
        _sample_decisions(),
        account_id="auto_trial",
        annotations=store.get_for_account("auto_trial"),
    )
    by_id = {e["decision_id"]: e for e in entries}
    assert by_id["d1"]["status"] == "filled"
    assert by_id["d1"]["note"] == "Clean breakout"
    assert by_id["d1"]["tags"] == ["breakout", "trend"]
    assert by_id["d1"]["exit_price"] is None  # missing legacy field -> None, never 0
    assert by_id["d2"]["status"] == "rejected"
    assert by_id["d2"]["rejection_reason"] == "daily_limit"
    assert by_id["d3"]["status"] == "closed"
    assert by_id["d3"]["net_pnl"] == 190.0

    # Account boundary isolation
    manual_page = filter_and_paginate_journal(entries, account_id="manual_desk")
    assert manual_page["total"] == 0

    # Pagination & sorting newest first
    page = filter_and_paginate_journal(entries, account_id="auto_trial", offset=0, limit=2)
    assert page["total"] == 3
    assert [e["decision_id"] for e in page["entries"]] == ["d3", "d2"]


def test_journal_daily_summary_reconciles_counts_and_net_pnl():
    entries = build_journal_entries(_sample_decisions(), account_id="auto_trial")
    summary = summarize_journal_day(entries, account_id="auto_trial", session_day="2026-12-25")
    assert summary["total_events"] == 3
    assert summary["entries"] == 1
    assert summary["exits"] == 1
    assert summary["rejections"] == 1
    assert summary["rejections_by_reason"] == {"daily_limit": 1}
    assert summary["total_fees"] == 25.0
    assert summary["total_net_pnl"] == 190.0


def test_journal_notes_and_summary_endpoints(tmp_path, monkeypatch):
    import api.paper_trading as pt_api
    import core.intraday.trade_journal as tj

    monkeypatch.setattr(tj, "JournalAnnotationStore", lambda: JournalAnnotationStore(tmp_path / "api_ann.json"))
    monkeypatch.setattr(pt_api.trial_desk, "decision_log", _sample_decisions())

    app = FastAPI()
    app.include_router(pt_api.router)
    app.dependency_overrides[pt_api.verify_api_key] = lambda: True
    client = TestClient(app)

    r_note = client.post(
        "/api/paper/journal/d1/notes",
        json={"account_id": "auto_trial", "note": "Verified setup", "tags": ["setup"]},
    )
    assert r_note.status_code == 200
    assert r_note.json()["annotation"]["note"] == "Verified setup"

    r_sum = client.get("/api/paper/journal/summary?account_id=auto_trial&session_day=2026-12-25")
    assert r_sum.status_code == 200
    assert r_sum.json()["rejections"] == 1
    assert r_sum.json()["total_net_pnl"] == 190.0
