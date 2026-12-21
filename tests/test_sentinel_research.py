from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi import HTTPException

from api import sentinel
from core.sentinel.synthesizer import GeminiSynthesizer
from core.sentinel.types import DeskFinding


def test_research_dossier_excludes_forming_candle_and_uses_no_placeholder_model(monkeypatch):
    monkeypatch.setattr(sentinel, "last_completed_session", lambda now: date(2026, 12, 4))
    monkeypatch.setattr(sentinel, "get_stock_data", lambda *args, **kwargs: pd.DataFrame(
        {"Close": [100, 110, 999], "RSI": [41, 46, 100]},
        index=["2026-12-03T00:00:00+05:30", "2026-12-04T00:00:00+05:30", "2026-12-07T00:00:00+05:30"],
    ))
    monkeypatch.setattr(sentinel, "add_all_indicators", lambda frame: frame)
    for desk in (sentinel.ActivityDesk, sentinel.TechnicalDesk, sentinel.NewsDesk, sentinel.FundamentalsDesk):
        monkeypatch.setattr(desk, "scan", lambda *args: [])
    monkeypatch.setattr(sentinel.GeminiSynthesizer, "research_review", lambda *args: None)

    result = sentinel.research_stock("sbin")

    assert result["symbol"] == "SBIN.NS"
    assert result["reference_close"] == 110
    assert result["session_date"] == "2026-12-04"
    assert result["findings"][0].headline == "Daily RSI: 46.0 on 2026-12-04"
    assert result["review"] is None and result["model"] is None


def test_research_rejects_exchange_suffix_other_than_nse():
    with pytest.raises(HTTPException) as error:
        sentinel.research_stock("SBIN.BO")
    assert error.value.status_code == 400


def test_research_summary_omits_model_price_targets(monkeypatch):
    from core.sentinel import synthesizer

    def generate_content(**kwargs):
        return SimpleNamespace(text='{"bull_case": "Evidence", "bear_case": "", "target_resistance": 100}')

    monkeypatch.setattr(synthesizer.gemini_core, "client", SimpleNamespace(
        models=SimpleNamespace(generate_content=generate_content),
    ))
    finding = DeskFinding(desk="TECHNICAL", symbol="SBIN", headline="Evidence", timestamp="2026-12-04")
    assert GeminiSynthesizer.research_review("SBIN", [finding]) == {"bull_case": "Evidence", "bear_case": ""}
