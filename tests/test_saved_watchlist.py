from concurrent.futures import ThreadPoolExecutor

from api import portfolio as routes
from core import portfolio


def test_empty_watchlist_is_not_seeded_and_remains_empty_after_removal(tmp_path, monkeypatch):
    path = tmp_path / "watchlist.json"
    monkeypatch.setattr(portfolio, "WATCHLIST_FILE", str(path))

    assert portfolio.get_watchlist() == []
    assert not path.exists()

    portfolio.add_to_watchlist("SBIN.NS", "State Bank of India")
    portfolio.add_to_watchlist("sbin")
    assert len(portfolio.get_watchlist()) == 1
    assert portfolio.remove_from_watchlist("sbin")

    assert portfolio.get_watchlist() == []


def test_watchlist_writes_keep_concurrent_additions(tmp_path, monkeypatch):
    monkeypatch.setattr(portfolio, "WATCHLIST_FILE", str(tmp_path / "watchlist.json"))
    symbols = ["SBIN.NS", "INFY.NS", "TCS.NS"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(portfolio.add_to_watchlist, symbols))
    assert {row["symbol"] for row in portfolio.get_watchlist()} == set(symbols)


def test_metadata_only_watchlist_does_not_query_quotes(monkeypatch):
    stored = [{"symbol": "SBIN.NS", "name": "State Bank of India"}]
    monkeypatch.setattr(routes, "get_watchlist", lambda: stored)

    def unexpected_quote(*args):
        raise AssertionError("Expected a saved-symbols-only response")

    monkeypatch.setattr(routes, "get_live_price", unexpected_quote)
    assert routes.watchlist(auth=True, include_quotes=False) == {"watchlist": stored}
