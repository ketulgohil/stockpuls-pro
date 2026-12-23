from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
import json
import os

from core.auth import verify_api_key

router = APIRouter(prefix="/api/gemini", tags=["gemini"])

CONFIG_FILE = "data/gemini_config.json"


def _load_gemini_api_key() -> str | None:
    """Resolve the Gemini API key: env var takes precedence, JSON config as fallback."""
    return os.getenv("GEMINI_API_KEY") or load_config().get("api_key")


class AnalyzeRequest(BaseModel):
    symbol: str = Field(..., example="RELIANCE.NS", description="Symbol to analyze with Gemini AI")


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000, example="What do you think of Nifty IT sector today?", description="User query for market AI assistant")
    context: Optional[str] = Field("", max_length=8000, description="Optional market context to provide better answers")


class ConfigRequest(BaseModel):
    api_key: str = Field(..., example="AIzaSy...", description="Google Gemini API Key")


class AIStatusResponse(BaseModel):
    status: str = Field(..., example="ready")
    model: Optional[str] = Field(None, example="gemini-3.5-flash")


@router.post(
    "/config",
    summary="Save Gemini Config",
    description="Updates the Gemini API key for AI-powered analysis and chat."
)
def set_api_key(request: ConfigRequest, auth: bool = Depends(verify_api_key)):
    save_config({"api_key": request.api_key})

    from core.gemini import configure_gemini
    configure_gemini(request.api_key)

    return {"message": "API key saved", "status": "configured"}


@router.get(
    "/config",
    summary="Get Gemini Config Status",
    description="Returns whether AI features are configured and a masked version of the key."
)
def get_config(auth: bool = Depends(verify_api_key)):
    api_key = _load_gemini_api_key()
    if api_key:
        key = api_key
        masked = key[:8] + "..." + key[-4:] if len(key) > 12 else "***"
        return {"configured": True, "api_key_masked": masked, "source": "env" if os.getenv("GEMINI_API_KEY") else "config"}
    return {"configured": False}


@router.post(
    "/analyze",
    summary="AI Stock Analysis",
    description="Generates a deep-dive AI analysis of a stock including technical sentiment and recommendations."
)
def analyze_stock(request: AnalyzeRequest, auth: bool = Depends(verify_api_key)):
    api_key = _load_gemini_api_key()
    if not api_key:
        return {"error": "Gemini API key not configured. Set GEMINI_API_KEY env var or go to AI tab → Settings."}

    from core.gemini import configure_gemini, analyze_stock_with_gemini
    configure_gemini(api_key)

    result = analyze_stock_with_gemini(request.symbol)
    return result


@router.post(
    "/chat",
    summary="AI Market Assistant",
    description="Chat with an AI assistant that has access to current market context."
)
def chat(request: ChatRequest, auth: bool = Depends(verify_api_key)):
    api_key = _load_gemini_api_key()
    if not api_key:
        return {"error": "Gemini API key not configured. Set GEMINI_API_KEY env var or go to AI tab → Settings."}

    from core.gemini import configure_gemini, ai_chat, get_market_context
    configure_gemini(api_key)

    context = get_market_context()
    result = ai_chat(request.message, context)
    return result


@router.get(
    "/status",
    response_model=AIStatusResponse,
    summary="AI Service Status"
)
def status():
    api_key = _load_gemini_api_key()
    if api_key:
        from core.gemini import get_gemini_model
        model = get_gemini_model()
        if model:
            return {"status": "ready", "model": "gemini-3.5-flash"}
    return {"status": "not_configured"}
