from pathlib import Path


def test_react_frontend_shell():
    html = Path("frontend/index.html").read_text(encoding="utf-8")
    assert 'id="root"' in html
    assert "/src/main.tsx" in html


def test_upstox_intraday_route_configured():
    app_src = Path("frontend/src/App.tsx").read_text(encoding="utf-8")
    assert "UpstoxIntraday" in app_src
