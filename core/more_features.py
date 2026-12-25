from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo
import json
import math
import re
import urllib.parse
import urllib.request
import urllib.error

from core import upstox_data
from core.data_fetcher import get_stock_info


DOWNSTOX_IPO_URL = "https://downstox.com/api/ipo/gmp"
DOWNSTOX_IPO_LIST_URL = "https://downstox.com/api/ipo"
DOWNSTOX_IPO_DETAIL_URL = "https://downstox.com/api/ipo/{slug}"
IST_ZONE = ZoneInfo("Asia/Kolkata")
IPO_MAX_OBSERVABLE_SCORE = 90
IPO_DETAIL_MAX_WORKERS = 6
IPO_DETAIL_MAX_FETCH = 20
IPO_DETAIL_TIMEOUT_SECONDS = 6


def _fetch_json(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _normalize_company_key(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    for suffix in ("limited", "ltd", "india"):
        if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
            cleaned = cleaned[: -len(suffix)]
    return cleaned


def _build_research_links(company: str) -> list[dict]:
    query = urllib.parse.quote_plus(f"{company} IPO")
    review_query = urllib.parse.quote_plus(f"{company} IPO broker review subscribe avoid")
    return [
        {"label": "Chittorgarh", "url": f"https://www.google.com/search?q=site:chittorgarh.com+{query}"},
        {"label": "InvestorGain", "url": f"https://www.google.com/search?q=site:investorgain.com+{query}"},
        {"label": "Broker reviews", "url": f"https://www.google.com/search?q={review_query}"},
    ]


def _numeric_gmp(gmp) -> Optional[float]:
    if isinstance(gmp, dict):
        gmp = gmp.get("gmp")
    if gmp is None:
        return None
    try:
        return float(gmp)
    except (TypeError, ValueError):
        return None


def _format_gmp(gmp) -> str:
    if isinstance(gmp, dict):
        gmp = gmp.get("gmp")
    if gmp is None:
        return "-"
    try:
        value = float(gmp)
    except (TypeError, ValueError):
        return "-"
    if value > 0:
        return f"+₹{int(value) if value.is_integer() else value}"
    if value < 0:
        return f"-₹{int(abs(value)) if abs(value).is_integer() else abs(value)}"
    return "₹0"


def _classify_issue_structure(text: str) -> str:
    lower = (text or "").lower()
    has_fresh = bool(re.search(r"\bfresh\s+(?:issue|equity)\b", lower))
    has_ofs = bool(re.search(r"\boffer\s+(?:for|of)\s+sale\b|\bofs\b", lower))
    if has_fresh and has_ofs:
        return "Fresh + OFS"
    if has_fresh:
        return "Fresh Issue"
    if has_ofs:
        return "Offer for Sale"
    return "Unknown"


def _extract_leg_cr(segment: str, price_max: Optional[float]) -> Optional[float]:
    money_match = re.search(
        r"(?:rs\.?|₹|inr)\s*([\d,]+(?:\.\d+)?)\s*(crore|crores|cr\.?|million|mn|lakh|lakhs|lac|lacs)\b",
        segment,
        flags=re.IGNORECASE,
    )
    if money_match:
        amount = float(money_match.group(1).replace(",", ""))
        unit = money_match.group(2).lower().rstrip(".")
        if unit in ("million", "mn"):
            return amount / 10.0
        if unit in ("lakh", "lakhs", "lac", "lacs"):
            return amount / 100.0
        return amount

    shares_match = re.search(r"([\d,]+)\s*(?:equity\s+)?shares?\b", segment, flags=re.IGNORECASE)
    if shares_match and price_max and price_max > 0:
        shares = int(shares_match.group(1).replace(",", ""))
        return (shares * float(price_max)) / 1e7
    return None


def _parse_issue_structure(
    text: str,
    price_max: Optional[float],
    issue_size_shares: int,
) -> dict:
    cleaned = re.sub(r"\s+", " ", (text or "").strip().strip('"'))
    main_text = re.split(
        r"\(\s*(?:including|incl\.?|excluding|excl\.?)",
        cleaned,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    structure = _classify_issue_structure(main_text)

    markers: list[tuple[int, str]] = []
    fresh_match = re.search(r"\bfresh\s+(?:issue|equity)\b", main_text, flags=re.IGNORECASE)
    if fresh_match:
        markers.append((fresh_match.start(), "fresh"))
    ofs_match = re.search(r"\boffer\s+(?:for|of)\s+sale\b|\bofs\b", main_text, flags=re.IGNORECASE)
    if ofs_match:
        markers.append((ofs_match.start(), "ofs"))
    markers.sort(key=lambda item: item[0])

    fresh_cr: Optional[float] = None
    ofs_cr: Optional[float] = None
    for idx, (pos, kind) in enumerate(markers):
        end = markers[idx + 1][0] if idx + 1 < len(markers) else len(main_text)
        value_cr = _extract_leg_cr(main_text[pos:end], price_max)
        if kind == "fresh":
            fresh_cr = value_cr
        else:
            ofs_cr = value_cr

    fresh_pct: Optional[int] = None
    ofs_pct: Optional[int] = None
    issue_size_cr: Optional[float] = None

    if structure == "Fresh Issue":
        fresh_pct, ofs_pct = 100, 0
        if fresh_cr is not None:
            issue_size_cr = round(fresh_cr, 1)
    elif structure == "Offer for Sale":
        fresh_pct, ofs_pct = 0, 100
        if ofs_cr is not None:
            issue_size_cr = round(ofs_cr, 1)
    elif structure == "Fresh + OFS" and fresh_cr is not None and ofs_cr is not None and (fresh_cr + ofs_cr) > 0:
        total = fresh_cr + ofs_cr
        issue_size_cr = round(total, 1)
        fresh_pct = round((fresh_cr / total) * 100)
        if fresh_cr > 0 and ofs_cr > 0:
            fresh_pct = min(99, max(1, fresh_pct))
        ofs_pct = 100 - fresh_pct

    if issue_size_cr is None and issue_size_shares and price_max and price_max > 0:
        issue_size_cr = round((issue_size_shares * float(price_max)) / 1e7, 1)

    return {
        "structure": structure,
        "fresh_pct": fresh_pct,
        "ofs_pct": ofs_pct,
        "issue_size_cr": issue_size_cr,
    }


def _parse_subscription_breakdown(rows) -> Optional[dict[str, float]]:
    if not isinstance(rows, list):
        return None
    breakdown: dict[str, float] = {}
    for item in rows:
        if not isinstance(item, dict):
            continue
        label = (item.get("category") or "").strip().lower()
        times = item.get("times")
        if times is None:
            continue
        try:
            value = float(times)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value) or value < 0:
            continue

        if label == "total":
            key = "total"
        elif "qualified institutional" in label or re.search(r"\bqib\b", label):
            key = "qib"
        elif "10 lakh" in label and "above" in label:
            key = "bnii"
        elif ("2 to 10 lakh" in label) or ("10 lakh" in label and ("below" in label or "up to" in label or "upto" in label)):
            key = "snii"
        elif "non institutional" in label or re.search(r"\bnii\b", label):
            key = "nii"
        elif "retail" in label or re.search(r"\brii\b", label):
            key = "rii"
        elif "employee" in label:
            key = "employee"
        else:
            continue
        breakdown[key] = value
    return breakdown or None


def _fetch_ipo_detail(slug: str) -> Optional[dict]:
    if not slug or not re.fullmatch(r"[a-z0-9-]+", slug):
        return None
    try:
        return _fetch_json(DOWNSTOX_IPO_DETAIL_URL.format(slug=slug), timeout=IPO_DETAIL_TIMEOUT_SECONDS)
    except Exception:
        return None


def _parse_iso_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def _determine_ipo_phase(
    status: str,
    open_date: Optional[str],
    close_date: Optional[str],
    now_ist: datetime,
) -> str:
    state = (status or "").lower()
    if re.search(r"closed|close|listed|allotment", state):
        return "closed"
    if "upcoming" in state or not re.search(r"\bopen\b", state):
        return "upcoming"

    today_ist = now_ist.date()
    parsed_open = _parse_iso_date(open_date)
    parsed_close = _parse_iso_date(close_date)
    if parsed_open and today_ist < parsed_open:
        return "upcoming"
    if parsed_close is None:
        return "open"
    if today_ist > parsed_close:
        return "closed"
    if today_ist == parsed_close:
        return "closing_final" if now_ist.hour >= 14 else "closing_early"
    return "open_early"


def _tier_score(value: float, tiers: list[tuple[float, int]]) -> int:
    for threshold, points in tiers:
        if value >= threshold:
            return points
    return 0


def _evaluate_ipo(
    *,
    segment: str,
    status: str,
    sub_x: Optional[float],
    issue_size_shares: int,
    price_max: Optional[float],
    issue_size_text: str,
    subscription: Optional[dict[str, float]] = None,
    open_date: Optional[str] = None,
    close_date: Optional[str] = None,
    now_ist: Optional[datetime] = None,
) -> dict:
    """Transparent, GMP-free, closing-day-aware IPO scorecard (0-90 observable)."""
    if now_ist is None:
        now_ist = datetime.now(IST_ZONE)
    elif now_ist.tzinfo is None:
        now_ist = now_ist.replace(tzinfo=IST_ZONE)

    parsed_structure = _parse_issue_structure(issue_size_text, price_max, issue_size_shares)
    structure = parsed_structure["structure"]
    fresh_pct = parsed_structure["fresh_pct"]
    ofs_pct = parsed_structure["ofs_pct"]
    issue_size_cr = parsed_structure["issue_size_cr"]
    phase = _determine_ipo_phase(status, open_date, close_date, now_ist)
    is_sme = "sme" in (segment or "").lower()

    breakdown = dict(subscription or {})
    total_sub = breakdown.get("total", sub_x)
    if total_sub is not None:
        total_sub = float(total_sub)
    qib = breakdown.get("qib")
    nii = breakdown.get("nii")
    bnii = breakdown.get("bnii")
    rii = breakdown.get("rii")

    reasons: list[str] = []

    # 1. Structure & liquidity (max 35 pts — cannot reach WATCH/APPLY without demand)
    if structure == "Fresh Issue":
        fresh_pts = 18
        reasons.append("100% Fresh Issue (proceeds fund company growth)")
    elif structure == "Fresh + OFS" and fresh_pct is not None:
        if fresh_pct >= 75:
            fresh_pts = 14
            reasons.append(f"Mostly Fresh Issue ({fresh_pct}% fresh / {ofs_pct}% OFS)")
        elif fresh_pct >= 50:
            fresh_pts = 10
            reasons.append(f"Balanced Fresh + OFS ({fresh_pct}% fresh / {ofs_pct}% OFS)")
        elif fresh_pct >= 25:
            fresh_pts = 6
            reasons.append(f"OFS-heavy ({fresh_pct}% fresh / {ofs_pct}% OFS — majority promoter/investor exit)")
        else:
            fresh_pts = 3
            reasons.append(f"Mostly Offer for Sale ({fresh_pct}% fresh / {ofs_pct}% OFS)")
    elif structure == "Fresh + OFS":
        fresh_pts = 8
        reasons.append("Mixed Fresh Issue + OFS (exact split not specified)")
    elif structure == "Offer for Sale":
        fresh_pts = 2
        reasons.append("100% Offer for Sale (no fresh capital enters company)")
    else:
        fresh_pts = 6
        reasons.append("Issue structure not specified")

    if is_sme:
        segment_pts = 4
        reasons.append("SME issue (higher volatility, larger lot & lower liquidity)")
    else:
        segment_pts = 9

    if issue_size_cr is None:
        size_pts = 3
    elif issue_size_cr >= 500:
        size_pts = 8
        reasons.append(f"Large {'SME' if is_sme else 'Mainboard'} issue (~₹{issue_size_cr:,.0f} Cr)")
    elif issue_size_cr >= 150:
        size_pts = 6
        reasons.append(f"Mid-size {'SME' if is_sme else 'Mainboard'} issue (~₹{issue_size_cr:,.0f} Cr)")
    elif issue_size_cr >= 50:
        size_pts = 4
        reasons.append(f"Small {'SME' if is_sme else 'Mainboard'} issue (~₹{issue_size_cr:,.0f} Cr)")
    else:
        size_pts = 2
        reasons.append(f"Very small {'SME' if is_sme else 'Mainboard'} issue (~₹{issue_size_cr:,.0f} Cr, higher risk)")

    struct_score = fresh_pts + segment_pts + size_pts

    # Pending when upcoming or subscription data is missing
    if phase == "upcoming" or total_sub is None:
        reasons.append("Subscription data not available yet — wait for bidding demand")
        reasons.append("10 pts unassessed: RHP valuation, financials & broker consensus not in feed")
        return {
            "verdict": "PENDING",
            "score": None,
            "max_score": IPO_MAX_OBSERVABLE_SCORE,
            "phase": phase,
            "confidence": "low",
            "issue_structure": structure,
            "fresh_pct": fresh_pct,
            "ofs_pct": ofs_pct,
            "issue_size_cr": issue_size_cr,
            "reasons": reasons,
        }

    # 2. Live demand & institutional conviction (max 55 pts)
    if is_sme:
        total_pts = _tier_score(total_sub, [(100, 18), (50, 16), (25, 13), (10, 10), (5, 6), (2, 3)])
        qib_tiers = [(25, 24), (10, 20), (5, 16), (2, 12), (1, 6)]
        nii_tiers = [(100, 9), (50, 8), (20, 6), (10, 4), (3, 2)]
        rii_tiers = [(50, 4), (25, 3), (10, 2), (3, 1)]
    else:
        total_pts = _tier_score(total_sub, [(40, 18), (20, 16), (10, 14), (5, 12), (3, 9), (1.5, 5), (1.0, 2)])
        qib_tiers = [(25, 24), (10, 21), (5, 18), (2, 14), (1.5, 10), (1.0, 6)]
        nii_tiers = [(50, 9), (20, 8), (10, 7), (5, 5), (2, 3), (1.0, 1)]
        rii_tiers = [(15, 4), (5, 3), (2, 2), (1.0, 1)]

    nii_pts = _tier_score(nii, nii_tiers) if nii is not None else 0
    rii_pts = _tier_score(rii, rii_tiers) if rii is not None else 0

    parts = [f"Total {total_sub:.2f}x"]
    if qib is not None:
        parts.append(f"QIB {qib:.2f}x")
    if nii is not None:
        parts.append(f"NII {nii:.2f}x")
    if rii is not None:
        parts.append(f"RII {rii:.2f}x")
    sub_summary = " · ".join(parts)

    if qib is not None:
        qib_pts = _tier_score(qib, qib_tiers)
        bnii_penalty = 0
        if bnii is not None and bnii < 1.0 and phase in ("closing_final", "closed"):
            bnii_penalty = 2
            reasons.append(f"Big-ticket NII (>₹10L) under-subscribed ({bnii:.2f}x)")
        demand_score = total_pts + qib_pts + max(0, nii_pts - bnii_penalty) + rii_pts
        confidence = "high" if phase in ("closing_final", "closed") else "medium"
        reasons.insert(0, f"Subscription ({phase.replace('_', ' ')}): {sub_summary}")
        if qib < 1.0 and phase in ("closing_final", "closed"):
            reasons.insert(1, f"Caution: QIB under-subscribed ({qib:.2f}x) on closing day — institutions stayed cautious")
        elif qib >= 10.0:
            reasons.insert(1, f"Strong institutional conviction (QIB {qib:.2f}x)")
    elif is_sme and (nii is not None or rii is not None):
        # Many SME IPOs have no QIB tranche; redistribute across observed categories
        available_max = 18 + (9 if nii is not None else 0) + (4 if rii is not None else 0)
        raw_sub = total_pts + nii_pts + rii_pts
        demand_score = round((raw_sub / available_max) * 55) if available_max else 0
        confidence = "medium"
        reasons.insert(0, f"Subscription ({phase.replace('_', ' ')}): {sub_summary}")
        reasons.append("No QIB tranche reported for this SME issue")
    else:
        # Total-only fallback: do not fabricate institutional QIB conviction
        demand_score = round((total_pts / 18) * 37)
        confidence = "low"
        reasons.insert(0, f"Total subscription ({phase.replace('_', ' ')}): {total_sub:.2f}x (category breakdown unavailable)")
        reasons.append("QIB/NII/RII breakdown unavailable — confirm institutional demand before applying")

    score = max(0, min(IPO_MAX_OBSERVABLE_SCORE, struct_score + demand_score))
    if score >= 68:
        verdict = "APPLY"
    elif score >= 42:
        verdict = "WATCH"
    else:
        verdict = "AVOID"

    # 3. Closing-day & institutional conviction guardrails
    if phase in ("closing_final", "closed"):
        if total_sub < 1.0:
            verdict = "AVOID"
            reasons.insert(0, f"Under-subscribed ({total_sub:.2f}x) on closing day")
        elif ofs_pct is not None and ofs_pct >= 60 and total_sub < 2.0 and (qib is None or qib < 2.0):
            verdict = "AVOID"
            reasons.insert(0, f"Avoid: OFS-heavy ({ofs_pct}% OFS) with weak closing-day demand ({total_sub:.2f}x)")
        elif not is_sme and total_sub < 1.5 and (qib is None or qib < 1.5):
            verdict = "AVOID"
            reasons.insert(0, f"Weak closing-day demand across total ({total_sub:.2f}x) and QIB books")
        elif verdict == "APPLY":
            min_total = 10.0 if is_sme else 3.0
            if qib is not None and qib < 1.0:
                verdict = "WATCH"
                reasons.insert(0, f"Downgraded to Watch: QIB under-subscribed ({qib:.2f}x) on closing day")
            elif qib is not None and qib < 2.0:
                verdict = "WATCH"
                reasons.insert(0, f"Downgraded to Watch: modest institutional demand (QIB {qib:.2f}x < 2x)")
            elif qib is None and not is_sme:
                verdict = "WATCH"
                reasons.insert(0, "Capped at Watch: QIB breakdown unavailable to confirm institutional demand")
            elif total_sub < min_total:
                verdict = "WATCH"
                reasons.insert(0, f"Capped at Watch: total subscription {total_sub:.2f}x below {min_total:.0f}x bar")
    elif phase == "closing_early":
        if verdict == "AVOID":
            verdict = "WATCH"
            reasons.insert(0, "Closing day morning — QIB bids typically arrive after 2 PM IST; re-check later")
        elif verdict == "APPLY":
            min_early = 10.0 if is_sme else 3.0
            if total_sub < min_early or (qib is not None and qib < 1.0):
                verdict = "WATCH"
                reasons.insert(0, "Closing day morning — wait for afternoon QIB demand to settle")
    else:
        # Day 1 / Day 2 (open_early) or open with unknown close date
        if verdict == "AVOID":
            verdict = "WATCH"
            reasons.insert(0, "Early bidding window — subscription typically builds on closing day")
        elif verdict == "APPLY":
            min_early = 15.0 if is_sme else 5.0
            if total_sub < min_early or (qib is not None and qib < 2.0):
                verdict = "WATCH"
                reasons.insert(0, "Strong early interest — confirm closing-day QIB demand before applying")

    reasons.append("10 pts unassessed: RHP valuation, financials & broker consensus not in feed")

    return {
        "verdict": verdict,
        "score": score,
        "max_score": IPO_MAX_OBSERVABLE_SCORE,
        "phase": phase,
        "confidence": confidence,
        "issue_structure": structure,
        "fresh_pct": fresh_pct,
        "ofs_pct": ofs_pct,
        "issue_size_cr": issue_size_cr,
        "reasons": reasons,
    }


def _format_price_band(price_band) -> str:
    if price_band is None or price_band == "":
        return "TBA"
    if isinstance(price_band, (int, float)):
        return f"₹{price_band}"
    text = str(price_band).strip()
    text = re.sub(r"Rs\.?\s*", "₹", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+to\s+", " - ", text, flags=re.IGNORECASE)
    return text


def get_ipo_data() -> list[dict]:
    gmp_data = {}
    list_data = {}

    try:
        gmp_data = _fetch_json(DOWNSTOX_IPO_URL)
    except Exception as e:
        print(f"Error fetching IPO GMP data from Downstox: {e}")

    try:
        list_data = _fetch_json(DOWNSTOX_IPO_LIST_URL)
    except Exception as e:
        print(f"Error fetching IPO list data from Downstox: {e}")

    gmp_rows = gmp_data.get("rows") if gmp_data.get("success") else []
    gmp_by_key = {}
    for row in gmp_rows or []:
        key = _normalize_company_key(row.get("norm") or row.get("company") or "")
        if key:
            gmp_by_key[key] = row

    updated_at = list_data.get("updatedAt") or gmp_data.get("updatedAt")
    ipos: list[dict] = []
    seen_keys: set[str] = set()

    if list_data.get("success"):
        now_ist = datetime.now(IST_ZONE)
        detail_slugs: list[str] = []
        for bucket in ("open", "closed"):
            for row in list_data.get(bucket) or []:
                slug = (row.get("slug") or "").strip()
                if slug and slug not in detail_slugs:
                    detail_slugs.append(slug)
        detail_slugs = detail_slugs[:IPO_DETAIL_MAX_FETCH]
        detail_by_slug: dict[str, dict] = {}
        if detail_slugs:
            with ThreadPoolExecutor(max_workers=min(IPO_DETAIL_MAX_WORKERS, len(detail_slugs))) as pool:
                for slug, payload in zip(detail_slugs, pool.map(_fetch_ipo_detail, detail_slugs)):
                    if isinstance(payload, dict) and payload.get("success"):
                        detail_by_slug[slug] = payload

        for bucket, default_status in (("open", "Open"), ("upcoming", "Upcoming"), ("closed", "Closed")):
            for row in list_data.get(bucket) or []:
                key = _normalize_company_key(row.get("company") or row.get("symbol") or "")
                if key:
                    seen_keys.add(key)
                slug = (row.get("slug") or "").strip()
                detail = detail_by_slug.get(slug) or {}
                raw_gmp = row.get("gmp")
                nested_gmp = raw_gmp if isinstance(raw_gmp, dict) else {}
                gmp_row = {**gmp_by_key.get(key, {}), **{k: v for k, v in nested_gmp.items() if v is not None}}

                gmp = nested_gmp.get("gmp") if isinstance(raw_gmp, dict) else raw_gmp
                if gmp is None:
                    gmp = gmp_row.get("gmp")
                gain_pct = gmp_row.get("gainPct")
                est_listing = gmp_row.get("estListing")
                open_date = row.get("openDate")
                close_date = row.get("closeDate")
                date_str = f"{open_date} - {close_date}" if open_date and close_date else (open_date or close_date or "TBA")

                breakdown = _parse_subscription_breakdown(detail.get("subscription"))
                sub_x = row.get("subscriptionX")
                sub_val = float(sub_x) if sub_x is not None else None
                if breakdown and "total" in breakdown:
                    sub_val = breakdown["total"]
                subscription_payload = dict(breakdown) if breakdown else ({"total": sub_val} if sub_val is not None else None)
                if subscription_payload is not None and sub_val is not None and "total" not in subscription_payload:
                    subscription_payload["total"] = sub_val

                seg = row.get("segment") or gmp_row.get("type") or "Mainboard"
                st_label = row.get("status") or default_status
                issue_size_shares = int(row.get("issueSizeShares") or 0)
                issue_text = (row.get("issueSizeText") or "").strip('"')
                price_max = row.get("priceMax")
                assessment = _evaluate_ipo(
                    segment=seg,
                    status=st_label,
                    sub_x=sub_val,
                    issue_size_shares=issue_size_shares,
                    price_max=float(price_max) if price_max is not None else None,
                    issue_size_text=issue_text,
                    subscription=subscription_payload,
                    open_date=open_date,
                    close_date=close_date,
                    now_ist=now_ist,
                )

                lot_size = int(row.get("lotSize") or 0)
                num_gmp = _numeric_gmp(gmp)
                est_profit_per_lot = round(num_gmp * lot_size, 2) if (num_gmp is not None and lot_size > 0) else None
                company_name = row.get("company", "Unknown")

                ipos.append({
                    "name": company_name,
                    "symbol": (row.get("symbol") or gmp_row.get("norm") or "").upper(),
                    "price_band": _format_price_band(row.get("priceBand") or gmp_row.get("priceBand")),
                    "lot_size": lot_size,
                    "min_investment": row.get("minInvestment"),
                    "face_value": row.get("faceValue"),
                    "issue_size": issue_size_shares,
                    "issue_size_text": issue_text,
                    "gmp": _format_gmp(gmp),
                    "gmp_pct": f"{gain_pct}%" if gain_pct is not None else "-",
                    "est_listing": f"₹{est_listing}" if est_listing is not None else "-",
                    "est_profit_per_lot": est_profit_per_lot,
                    "date": date_str,
                    "type": seg,
                    "status": st_label,
                    "registrar": row.get("registrar") or "TBA",
                    "last_updated": detail.get("subscriptionReadAt") or updated_at or st_label,
                    "subscription": subscription_payload,
                    "assessment": assessment,
                    "research_links": _build_research_links(company_name),
                })

    for row in gmp_rows or []:
        key = _normalize_company_key(row.get("norm") or row.get("company") or "")
        if key and key in seen_keys:
            continue
        gmp = row.get("gmp")
        est_listing = row.get("estListing")
        gain_pct = row.get("gainPct")
        status = row.get("status") or "Upcoming"

        company_name = row.get("company", "Unknown")
        ipos.append({
            "name": company_name,
            "symbol": (row.get("norm") or "").upper(),
            "price_band": _format_price_band(row.get("priceBand")),
            "lot_size": 0,
            "min_investment": None,
            "face_value": None,
            "issue_size": 0,
            "issue_size_text": "",
            "gmp": _format_gmp(gmp),
            "gmp_pct": f"{gain_pct}%" if gain_pct is not None else "-",
            "est_listing": f"₹{est_listing}" if est_listing is not None else "-",
            "est_profit_per_lot": None,
            "date": row.get("date") or "TBA",
            "type": row.get("type") or "Mainboard",
            "status": status,
            "registrar": "TBA",
            "last_updated": gmp_data.get("updatedAt") or status,
            "subscription": None,
            "assessment": _evaluate_ipo(
                segment=row.get("type") or "Mainboard",
                status=status,
                sub_x=None,
                issue_size_shares=0,
                price_max=None,
                issue_size_text="",
            ),
            "research_links": _build_research_links(company_name),
        })

    return ipos


def get_stock_financials(symbol: str) -> dict:
    """Fundamentals sourced from Upstox via get_stock_info."""
    try:
        info = get_stock_info(symbol)
        if not info:
            return {"symbol": symbol, "error": "Could not fetch financials"}

        return {
            "symbol": symbol,
            "name": info.get("name", symbol),
            "marketCap": info.get("marketCap"),
            "enterpriseValue": None,
            "trailingPE": info.get("pe"),
            "forwardPE": None,
            "pegRatio": None,
            "priceToBook": info.get("pb"),
            "priceToSales": None,
            "dividendYield": info.get("dividendYield"),
            "profitMargins": None,
            "returnOnEquity": info.get("roe"),
            "returnOnAssets": None,
            "revenueGrowth": None,
            "earningsGrowth": None,
            "debtToEquity": None,
            "currentRatio": None,
            "quickRatio": None,
            "freeCashflow": None,
            "operatingCashflow": None,
            "totalRevenue": None,
            "totalDebt": None,
            "totalCash": None,
            "bookValue": info.get("bookValue"),
            "earningsPerShare": None,
            "revenuePerShare": None,
            "quarterlyRevenue": [],
        }
    except Exception as e:
        return {"error": str(e)}


def get_dividend_history(symbol: str) -> dict:
    """Dividend history is not available from Upstox / Downstox."""
    return {
        "symbol": symbol,
        "name": symbol.replace(".NS", ""),
        "dividendYield": None,
        "dividendRate": None,
        "exDividendDate": None,
        "payoutRatio": None,
        "history": [],
        "available": False,
        "error": "Dividend history is not available with the current data provider.",
    }


def get_market_status(now: Optional[datetime] = None) -> dict:
    from core.trader_core.calendar import get_default_calendar

    cal = get_default_calendar()
    if now is None:
        ist_time = datetime.now(IST_ZONE)
    elif now.tzinfo is None:
        ist_time = now.replace(tzinfo=IST_ZONE)
    else:
        ist_time = now.astimezone(IST_ZONE)

    today = ist_time.date()
    date_str = today.isoformat()
    holiday_name = cal.holidays.get(date_str)
    special_session = cal.special_sessions.get(date_str)

    market_open = ist_time.replace(hour=9, minute=15, second=0, microsecond=0)
    market_close = ist_time.replace(hour=15, minute=30, second=0, microsecond=0)
    pre_market_start = ist_time.replace(hour=9, minute=0, second=0, microsecond=0)

    is_open = False
    open_label = "09:15 AM IST"
    close_label = "03:30 PM IST"

    if special_session is not None:
        st_time = datetime.strptime(special_session.start_time, "%H:%M:%S").time()
        et_time = datetime.strptime(special_session.end_time, "%H:%M:%S").time()
        special_start = ist_time.replace(hour=st_time.hour, minute=st_time.minute, second=st_time.second, microsecond=0)
        special_end = ist_time.replace(hour=et_time.hour, minute=et_time.minute, second=et_time.second, microsecond=0)
        open_label = special_start.strftime("%I:%M %p IST")
        close_label = special_end.strftime("%I:%M %p IST")
        if special_start <= ist_time <= special_end:
            status = "OPEN"
            is_open = True
            message = f"{special_session.name} is live"
        elif ist_time < special_start:
            status = "CLOSED"
            message = f"{special_session.name} starts at {open_label}"
        else:
            status = "AFTER_HOURS"
            message = f"{special_session.name} has ended"
    elif holiday_name:
        status = "HOLIDAY"
        message = f"Market closed ({holiday_name})"
    elif today.weekday() >= 5:
        status = "CLOSED"
        message = "Market closed (Weekend)"
    elif market_open <= ist_time <= market_close:
        status = "OPEN"
        is_open = True
        message = "Market is open for trading"
    elif pre_market_start <= ist_time < market_open:
        status = "PRE_MARKET"
        message = "Pre-market session"
    elif ist_time > market_close:
        status = "AFTER_HOURS"
        message = "Market closed for today"
    else:
        status = "CLOSED"
        message = "Market opens at 9:15 AM IST"

    next_open = None
    if not is_open:
        if status == "PRE_MARKET" or (
            status == "CLOSED"
            and cal.is_regular_trading_day(today)
            and ist_time < market_open
        ):
            next_open = f"Today · {open_label}"
        elif special_session is not None and status == "CLOSED":
            next_open = f"Today · {open_label}"
        else:
            candidate = today + timedelta(days=1)
            for _ in range(14):
                if candidate.isoformat() in cal.special_sessions:
                    ss = cal.special_sessions[candidate.isoformat()]
                    ss_time = datetime.strptime(ss.start_time, "%H:%M:%S").strftime("%I:%M %p IST")
                    next_open = f"{candidate.strftime('%a, %d %b')} · {ss_time}"
                    break
                if cal.is_regular_trading_day(candidate):
                    next_open = f"{candidate.strftime('%a, %d %b')} · 09:15 AM IST"
                    break
                candidate += timedelta(days=1)

    return {
        "status": status,
        "isOpen": is_open,
        "message": message,
        "holidayName": holiday_name,
        "nextOpen": next_open,
        "calendarExpired": cal.is_expired(today),
        "currentTime": ist_time.strftime("%Y-%m-%d %H:%M:%S IST"),
        "marketOpen": open_label,
        "marketClose": close_label,
    }


def get_economic_calendar() -> list[dict]:
    today = datetime.now()
    events = []

    rbi_dates = [
        ("2026-10-01", "RBI Monetary Policy Decision", "High", "Rate decision"),
        ("2026-12-01", "RBI Policy Review", "High", "-"),
        ("2027-02-01", "Union Budget 2027", "High", "-"),
        ("2027-04-01", "RBI Policy Review", "High", "-"),
    ]

    for date_str, event, importance, expected in rbi_dates:
        event_date = datetime.strptime(date_str, "%Y-%m-%d")
        if event_date >= today:
            events.append({
                "date": date_str,
                "event": event,
                "importance": importance,
                "expected": expected,
                "daysUntil": (event_date - today).days,
            })

    monthly_events = [
        ("CPI Inflation", "High", "3.5-4.5%"),
        ("IIP Data", "Medium", "3.0-4.0%"),
        ("GST Collections", "Medium", "₹1.6-1.8 Lakh Cr"),
        ("Trade Deficit Data", "Medium", "-"),
    ]

    from datetime import timedelta
    for i in range(1, 6):
        month = today.month + i
        year = today.year + (month - 1) // 12
        month = ((month - 1) % 12) + 1
        for event_name, importance, expected in monthly_events:
            events.append({
                "date": f"{year}-{month:02d}-15",
                "event": f"{event_name} ({datetime(year, month, 1).strftime('%b %Y')})",
                "importance": importance,
                "expected": expected,
                "daysUntil": (datetime(year, month, 15) - today).days,
            })

    events.sort(key=lambda x: x["daysUntil"])
    return [e for e in events if e["daysUntil"] >= 0][:15]
