from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Optional
import json
import os

from core.auth import verify_api_key

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/portfolio")
def portfolio_analytics():
    from core.portfolio_analytics import get_portfolio_analytics
    result = get_portfolio_analytics()
    return result


# Market Status Banner
@router.get("/market-status")
def market_status():
    from core.more_features import get_market_status
    result = get_market_status()
    return result


# Alerts Pro
ALERTS_PRO_FILE = "data/alerts_pro.json"


class AlertProRequest(BaseModel):
    symbol: str
    conditions: dict
    name: Optional[str] = ""


def load_alerts_pro():
    from core.state_store import load_state
    data = load_state("alerts_pro", fallback_path=ALERTS_PRO_FILE, default=lambda: {"alerts": []})
    return data if isinstance(data, dict) else {"alerts": []}


def save_alerts_pro(data):
    from core.state_store import save_state
    save_state("alerts_pro", data, cache_path=ALERTS_PRO_FILE)


@router.get("/alerts")
def get_alerts_pro():
    return load_alerts_pro()


@router.post("/alerts")
def create_alert_pro(request: AlertProRequest, auth: bool = Depends(verify_api_key)):
    data = load_alerts_pro()
    alert = {
        "id": len(data["alerts"]) + 1,
        "symbol": request.symbol,
        "name": request.name or f"Alert on {request.symbol}",
        "conditions": request.conditions,
        "active": True
    }
    data["alerts"].append(alert)
    save_alerts_pro(data)
    return alert


@router.delete("/alerts/{alert_id}")
def delete_alert_pro(alert_id: int, auth: bool = Depends(verify_api_key)):
    data = load_alerts_pro()
    data["alerts"] = [a for a in data["alerts"] if a["id"] != alert_id]
    save_alerts_pro(data)
    return {"message": "Alert deleted"}


# PDF Export (simple text format)
@router.get("/portfolio/report")
def portfolio_report():
    from core.portfolio_analytics import get_portfolio_analytics
    from core.more_features import get_market_status
    
    analytics = get_portfolio_analytics()
    status = get_market_status()
    
    if "error" in analytics:
        return {"error": "No portfolio data"}
    
    report = {
        "title": "StockPulse Portfolio Report",
        "generatedAt": status.get("currentTime", ""),
        "marketStatus": status.get("status", ""),
        "summary": analytics.get("summary", {}),
        "holdings": analytics.get("holdings", []),
        "sectorAllocation": analytics.get("sectorAllocation", {}),
        "topPerformers": analytics.get("topPerformers", []),
        "worstPerformers": analytics.get("worstPerformers", [])
    }
    
    return report
