from datetime import datetime, timedelta

import pytest

from core.intraday import paper_trial
from core.intraday.review_history import ReviewHistory
from core.trader_core.calendar import IST


def candidate(**overrides):
    row = {
        "symbol": "TEST", "strategy": "breakout_20d", "source": "20-session breakout",
        "mode": "shadow", "score": None, "entry_price": 101.5, "stop_loss": 100.2,
        "target": 104.1, "proposed_quantity": 73, "approved_quantity": 0,
        "rejection_reason": "shadow_mode", "result": "Shadow mode",
        "signal_bar": "2026-12-07T09:15:00+05:30", "strategy_version": "breakout_20d:intraday-confirm-v1",
    }
    row.update(overrides)
    return row


def position(**overrides):
    row = {
        "id": "abc12345", "symbol": "TEST", "strategy": "breakout_20d",
        "signal_source": "20-session breakout", "proposed_quantity": 73,
        "approved_quantity": 73, "quantity": 73, "entry_price": 101.5,
        "stop_loss": 100.2, "target": 104.1, "status": "OPEN",
        "created_at": "2026-12-07T09:20:05", "closed_at": None,
        "exit_price": None, "exit_reason": None, "realized_pnl": 0.0,
        "signal_bar": "2026-12-07T09:15:00+05:30",
        "strategy_version": "breakout_20d:intraday-confirm-v1",
    }
    row.update(overrides)
    return row


def test_candidates_are_idempotent_and_keyed_by_signal_bar(tmp_path):
    history = ReviewHistory(tmp_path / "review.json")
    row = candidate()

    assert history.record_candidates("2026-12-07", [row], "2026-12-07T09:20:00+05:30") is True
    assert history.record_candidates("2026-12-07", [row], "2026-12-07T09:20:15+05:30") is False
    history.record_candidates("2026-12-07", [candidate(signal_bar="2026-12-07T09:20:00+05:30")])

    review = history.review("2026-12-07")
    assert len(review["sessions"][0]["candidates"]) == 2
    assert review["sessions"][0]["summary"]["candidates"] == 2
    assert review["sessions"][0]["summary"]["skips"] == 2


def test_fill_and_exit_are_recorded_once_with_costs(tmp_path):
    history = ReviewHistory(tmp_path / "review.json")
    open_position = position()
    history.record_position(open_position, "2026-12-07")
    history.record_position(open_position, "2026-12-07")

    closed = position(status="CLOSED", closed_at="2026-12-07T15:25:05",
                      exit_price=102.0, exit_reason="SESSION_EXIT", realized_pnl=36.5)
    history.record_position(closed, "2026-12-07")
    history.record_position(closed, "2026-12-07")

    session = history.review("2026-12-07")["sessions"][0]
    assert len(session["fills"]) == 1
    assert len(session["exits"]) == 1
    exit_row = session["exits"][0]
    assert exit_row["exit_reason"] == "SESSION_EXIT"
    assert exit_row["gross_pnl"] == 36.5
    assert exit_row["estimated_costs"] > 0
    assert exit_row["net_pnl"] == pytest.approx(36.5 - exit_row["estimated_costs"], abs=0.01)
    assert session["summary"]["by_strategy"]["breakout_20d"]["net_pnl"] == exit_row["net_pnl"]


def test_review_filters_by_session_and_strategy(tmp_path):
    history = ReviewHistory(tmp_path / "review.json")
    history.record_candidates("2026-12-04", [candidate(symbol="OLD")])
    history.record_candidates("2026-12-07", [
        candidate(),
        candidate(symbol="OTHER", strategy="reclaim_ma20", source="MA20 reclaim",
                  signal_bar="2026-12-07T09:20:00+05:30"),
    ])

    all_rows = history.review()
    assert all_rows["available_sessions"] == ["2026-12-07", "2026-12-04"]
    assert all_rows["available_strategies"] == ["breakout_20d", "reclaim_ma20"]

    filtered = history.review("2026-12-07", "reclaim_ma20")
    assert [row["session_date"] for row in filtered["sessions"]] == ["2026-12-07"]
    assert [row["symbol"] for row in filtered["sessions"][0]["candidates"]] == ["OTHER"]
    assert filtered["totals"]["candidates"] == 1


def test_history_is_capped_at_sixty_sessions(tmp_path):
    history = ReviewHistory(tmp_path / "review.json")
    for day in range(1, 66):
        history.record_candidates("2026-%02d-%02d" % (1 + day // 28, 1 + day % 28), [candidate(symbol="S%d" % day)])

    sessions = history.available_sessions()
    assert len(sessions) == 60
    assert sessions[0] > sessions[-1]


class Quotes:
    def __init__(self):
        self.quotes = {}

    def get_latest_quotes(self):
        return self.quotes

    def quote(self, symbol, now, price, volume=1_000):
        self.quotes[symbol] = {
            "last_price": price, "bid": price - 0.5, "ask": price + 0.5,
            "volume": volume, "last_trade_time": now.isoformat(),
        }


def test_trial_persists_candidate_fill_and_exit_review(tmp_path, monkeypatch, approve_trial):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: None)
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)

    path = tmp_path / "trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    desk.discovery.state["runs"] = {"2026-12-04": {
        "session_date": "2026-12-04", "complete": True, "counts": {},
        "completed_at": "2026-12-07T08:00:00+05:30",
        "candidates": {"TEST": {
            "symbol": "TEST", "session_date": "2026-12-04",
            "setup_tags": ["breakout_20d"], "reference_levels": {"high20": 100.0},
            "status": "setup", "reason": None,
        }},
    }}
    desk.set_enabled(True)
    approve_trial(desk, "breakout_20d")
    desk.set_strategy_modes({"breakout_20d": "live"})
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    broker = Quotes()
    broker.quote("TEST.NS", start + timedelta(seconds=5), 100.2)
    desk.scan(broker, start + timedelta(seconds=5), [(start, end)])
    broker.quote("TEST.NS", start + timedelta(seconds=20), 100.5, 1_200)
    desk.scan(broker, start + timedelta(seconds=20), [(start, end)])
    when = start + timedelta(minutes=5, seconds=5)
    broker.quote("TEST.NS", when, 101.5, 2_000)
    desk.scan(broker, when, [(start, end)])
    assert len(desk.positions) == 1

    close_time = end - timedelta(minutes=4)
    broker.quote("TEST.NS", close_time, 102.0)
    desk.scan(broker, close_time, [(start, end)])

    review = desk.review_history.review("2026-12-07")
    session = review["sessions"][0]
    assert session["summary"]["fills"] == 1
    assert session["summary"]["by_strategy"]["breakout_20d"]["fills"] == 1
    assert session["fills"][0]["approved_quantity"] == 73
    assert session["exits"][0]["exit_reason"] == "SESSION_EXIT"
    assert session["exits"][0]["estimated_costs"] > 0
    assert session["summary"]["net_pnl"] == session["exits"][0]["net_pnl"]

    restarted = paper_trial.PaperTrialDesk(path)
    restarted.scan(broker, close_time + timedelta(seconds=20), [(start, end)])
    after = restarted.review_history.review("2026-12-07")["sessions"][0]
    assert len(after["fills"]) == 1
    assert len(after["exits"]) == 1
    assert len(after["candidates"]) == 1


def test_review_endpoint_filters_and_validates_the_session(tmp_path, monkeypatch):
    import asyncio

    from fastapi import HTTPException

    from api import paper_trading

    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    monkeypatch.setattr(paper_trading, "trial_desk", desk)
    desk.review_history.record_candidates("2026-12-07", [candidate()])
    desk.review_history.record_candidates("2026-12-04", [candidate(symbol="OLD")])

    result = asyncio.run(paper_trading.get_auto_trial_review(
        session="2026-12-07", strategy="breakout_20d", auth=True))
    assert result["available_sessions"] == ["2026-12-07", "2026-12-04"]
    assert [row["session_date"] for row in result["sessions"]] == ["2026-12-07"]
    assert result["totals"]["candidates"] == 1

    with pytest.raises(HTTPException) as error:
        asyncio.run(paper_trading.get_auto_trial_review(
            session="07-12-2026", strategy=None, auth=True))
    assert error.value.status_code == 400


def test_review_supersedes_a_skip_when_the_same_signal_fills(tmp_path):
    history = ReviewHistory(tmp_path / "review.json")
    day = "2026-12-07"
    skipped = candidate(rejection_reason="invalid_entry_range")
    filled = candidate(approved_quantity=5, rejection_reason=None, result="Opened", fill_id="abc12345")

    history.record_candidates(day, [skipped], f"{day}T09:20:00+05:30")
    history.record_candidates(day, [filled], f"{day}T09:20:15+05:30")
    history.record_candidates(day, [skipped], f"{day}T09:20:30+05:30")

    review = ReviewHistory(tmp_path / "review.json").review(day)
    row, = review["sessions"][0]["candidates"]
    assert row["fill_id"] == "abc12345"
    assert row["initial_rejection"]["reason"] == "invalid_entry_range"
    assert review["totals"]["skips"] == 0


@pytest.mark.asyncio
async def test_trial_routes_enforce_api_key_over_http(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from api import paper_trading
    from core import auth

    monkeypatch.setattr(auth, "get_api_key", lambda: "local-test-key")
    monkeypatch.setattr(paper_trading, "trial_desk", paper_trial.PaperTrialDesk(tmp_path / "trial.json"))
    app = FastAPI()
    app.include_router(paper_trading.router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/paper/auto-trial/review")).status_code == 401
        assert (await client.put("/api/paper/auto-trial", json={"enabled": True})).status_code == 401
        assert paper_trading.trial_desk.auto_trade_enabled is False
        response = await client.get("/api/paper/auto-trial", headers={"X-API-Key": "local-test-key"})
    assert response.status_code == 200
    assert response.json()["position_cap"] == 7_500
    assert response.json()["max_entries"] is None
    assert paper_trading.trial_desk.cash == 50_000


def test_review_recovers_candidate_link_from_persisted_fill(tmp_path):
    path = tmp_path / "review.json"
    day = "2026-12-07"
    history = ReviewHistory(path)
    original = position()
    history.record_candidates(day, [candidate(signal_bar=original["signal_bar"])])

    recovered = ReviewHistory(path)
    recovered.record_position(original, day)
    session = recovered.review(day)["sessions"][0]

    row, = session["candidates"]
    assert row["fill_id"] == session["fills"][0]["id"]
    assert row["approved_quantity"] == 73
    assert session["summary"]["skips"] == 0
