from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/results", tags=["results"])


@router.get("/notices")
def result_notices():
    from core.quarterly_results import get_result_notices
    notices = get_result_notices()
    if notices is None:
        raise HTTPException(503, "Exchange results notices unavailable")
    return {"notices": notices, "source": "Exchange disclosures via Downstox"}


@router.get("/upcoming")
def upcoming_results():
    from core.quarterly_results import get_upcoming_results
    return {"results": get_upcoming_results()}


@router.get("/financials/{symbol}")
def stock_financials(symbol: str):
    from core.quarterly_results import get_stock_financials
    return get_stock_financials(symbol.upper())
