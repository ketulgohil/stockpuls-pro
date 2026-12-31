from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
import json
import os

from core.auth import verify_api_key
from core import telegram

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
TELEGRAM_ALERTS = "data/telegram_alerts.json"


class TelegramConfigRequest(BaseModel):
    bot_token: str
    chat_id: str


class TelegramAlertRequest(BaseModel):
    symbol: str
    alert_type: str
    target_price: Optional[float] = None


class PaperTelegramRequest(BaseModel):
    enabled: bool


def load_telegram_alerts():
    from core.state_store import load_state
    data = load_state("telegram_alerts", fallback_path=TELEGRAM_ALERTS, default=lambda: {"alerts": []})
    return data if isinstance(data, dict) else {"alerts": []}


def save_telegram_alerts(data):
    from core.state_store import save_state
    save_state("telegram_alerts", data, cache_path=TELEGRAM_ALERTS)


@router.post("/telegram/config")
def set_telegram_config(request: TelegramConfigRequest, auth: bool = Depends(verify_api_key)):
    try:
        status = telegram.update_telegram_credentials(request.bot_token, request.chat_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    return {**status, "message": "Telegram config saved", "status": "configured"}


@router.get("/telegram/config")
def get_telegram_config(auth: bool = Depends(verify_api_key)):
    return telegram.telegram_status(telegram.read_json(telegram.CONFIG_PATH))


@router.put("/telegram/paper-trades")
def configure_paper_telegram(request: PaperTelegramRequest, auth: bool = Depends(verify_api_key)):
    try:
        return telegram.set_paper_telegram(request.enabled)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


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


def send_telegram_message(text: str, *, parse_mode: Optional[str] = None, channel: Optional[str] = None) -> dict:
    """Send a message via Telegram using shared core.telegram credentials."""
    config = telegram.read_json(telegram.CONFIG_PATH)
    credentials = telegram.telegram_credentials(config)
    if credentials is None:
        return {"ok": False, "error": "Telegram not configured. Set TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID env vars or configure via API."}
    thread_id = telegram.topic_id(config, channel) if channel else None
    try:
        telegram.send_telegram(credentials, text, parse_mode=parse_mode, message_thread_id=thread_id)
        return {"ok": True}
    except telegram.TelegramError as exc:
        return {"ok": False, "error": str(exc)}


@router.post("/telegram/test")
def test_telegram(auth: bool = Depends(verify_api_key)):
    credentials = telegram.telegram_credentials(telegram.read_json(telegram.CONFIG_PATH))
    if credentials is None:
        raise HTTPException(status_code=400, detail="Telegram is not configured.")
    try:
        telegram.send_telegram(credentials, "StockPulse test notification. Telegram delivery is working.")
    except telegram.TelegramError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    return {"message": "Test message sent successfully"}
