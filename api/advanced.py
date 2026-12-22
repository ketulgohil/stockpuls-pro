from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Optional
import json
import os

from core.auth import verify_api_key

router = APIRouter(prefix="/api/advanced", tags=["advanced"])


@router.get("/heatmap")
def heatmap():
    from core.advanced import get_heatmap_data
    result = get_heatmap_data()
    return result


@router.get("/global")
def global_markets():
    from core.advanced import get_global_markets
    result = get_global_markets()
    return result


@router.get("/promoter/{symbol}")
def promoter_data(symbol: str):
    from core.advanced import get_promoter_data
    result = get_promoter_data(symbol)
    return result


# Telegram Alerts
TELEGRAM_CONFIG = "data/telegram_config.json"
TELEGRAM_ALERTS = "data/telegram_alerts.json"


def _load_telegram_config() -> dict:
    """Resolve Telegram config: env vars take precedence, JSON config as fallback."""
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if bot_token or chat_id:
        return {"bot_token": bot_token or "", "chat_id": chat_id or "", "source": "env"}
    if os.path.exists(TELEGRAM_CONFIG):
        with open(TELEGRAM_CONFIG, "r") as f:
            data = json.load(f)
            data.setdefault("source", "config")
            return data
    return {}


class TelegramConfigRequest(BaseModel):
    bot_token: str
    chat_id: str


class TelegramAlertRequest(BaseModel):
    symbol: str
    alert_type: str
    target_price: Optional[float] = None


def load_telegram_config():
    if os.path.exists(TELEGRAM_CONFIG):
        with open(TELEGRAM_CONFIG, "r") as f:
            return json.load(f)
    return {}


def save_telegram_config(data):
    os.makedirs(os.path.dirname(TELEGRAM_CONFIG), exist_ok=True)
    with open(TELEGRAM_CONFIG, "w") as f:
        json.dump(data, f)


def load_telegram_alerts():
    if os.path.exists(TELEGRAM_ALERTS):
        with open(TELEGRAM_ALERTS, "r") as f:
            return json.load(f)
    return {"alerts": []}


def save_telegram_alerts(data):
    os.makedirs(os.path.dirname(TELEGRAM_ALERTS), exist_ok=True)
    with open(TELEGRAM_ALERTS, "w") as f:
        json.dump(data, f)


@router.post("/telegram/config")
def set_telegram_config(request: TelegramConfigRequest, auth: bool = Depends(verify_api_key)):
    # Env var takes precedence; only save to JSON if not set via env.
    if os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_CHAT_ID"):
        return {"message": "Telegram credentials are set via environment variables", "status": "configured", "source": "env"}
    save_telegram_config({
        "bot_token": request.bot_token,
        "chat_id": request.chat_id
    })
    return {"message": "Telegram config saved", "status": "configured", "source": "config"}


@router.get("/telegram/config")
def get_telegram_config(auth: bool = Depends(verify_api_key)):
    config = _load_telegram_config()
    if config.get("bot_token"):
        return {"configured": True, "source": config.get("source", "config")}
    return {"configured": False}


@router.post("/telegram/alert")
def create_telegram_alert(request: TelegramAlertRequest, auth: bool = Depends(verify_api_key)):
    data = load_telegram_alerts()
    alert = {
        "id": len(data["alerts"]) + 1,
        "symbol": request.symbol,
        "alert_type": request.alert_type,
        "target_price": request.target_price,
        "active": True
    }
    data["alerts"].append(alert)
    save_telegram_alerts(data)
    return alert


@router.get("/telegram/alerts")
def get_telegram_alerts(auth: bool = Depends(verify_api_key)):
    return load_telegram_alerts()


@router.delete("/telegram/alert/{alert_id}")
def delete_telegram_alert(alert_id: int, auth: bool = Depends(verify_api_key)):
    data = load_telegram_alerts()
    data["alerts"] = [a for a in data["alerts"] if a["id"] != alert_id]
    save_telegram_alerts(data)
    return {"message": "Alert deleted"}


def send_telegram_message(text: str) -> dict:
    """Send a message via Telegram using configured bot credentials.

    Returns ``{"ok": True}`` on success or ``{"ok": False, "error": ...}`` on failure.
    Credentials resolve from env vars (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID) first,
    then the persisted JSON config as a fallback.
    """
    import urllib.request
    import urllib.parse

    config = _load_telegram_config()
    if not config.get("bot_token") or not config.get("chat_id"):
        return {"ok": False, "error": "Telegram not configured. Set TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID env vars or configure via API."}

    try:
        url = f"https://api.telegram.org/bot{config['bot_token']}/sendMessage"
        data = urllib.parse.urlencode({
            "chat_id": config["chat_id"],
            "text": text,
            "parse_mode": "HTML",
        }).encode()
        req = urllib.request.Request(url, data=data)
        urllib.request.urlopen(req)
        return {"ok": True}
    except Exception as exc:  # pragma: no cover - network boundary
        return {"ok": False, "error": str(exc)}


@router.post("/telegram/test")
def test_telegram(auth: bool = Depends(verify_api_key)):
    result = send_telegram_message("StockPulse Alert Test! Your Telegram alerts are working.")
    if result["ok"]:
        return {"message": "Test message sent successfully"}
    return {"error": result["error"]}
