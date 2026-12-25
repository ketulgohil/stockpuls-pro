from datetime import datetime
import json
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from core.more_features import _evaluate_ipo, _parse_issue_structure, get_ipo_data

IST = ZoneInfo("Asia/Kolkata")


def _mock_response(payload: dict):
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def test_get_ipo_data_merges_list_and_gmp_endpoints():
    gmp_payload = {
        "success": True,
        "updatedAt": 1796633401828,
        "rows": [
            {
                "company": "A J Packaging",
                "norm": "ajpackaging",
                "gmp": 10,
                "priceBand": 180,
                "estListing": 190,
                "gainPct": 5.56,
                "date": "1 Dec - 3 Dec",
                "type": "SME",
                "status": "Closed",
            },
            {
                "company": "Zero GMP Co",
                "norm": "zerogmp",
                "gmp": 0,
                "priceBand": 100,
                "estListing": 100,
                "gainPct": 0,
                "date": "3 Dec - 7 Dec",
                "type": "Mainboard",
                "status": "Open",
            },
            {
                "company": "Negative GMP Co",
                "norm": "neggmp",
                "gmp": -5,
                "priceBand": 100,
                "estListing": 95,
                "gainPct": -5.0,
                "date": "4 Dec - 8 Dec",
                "type": "Mainboard",
                "status": "Open",
            },
            {
                "company": "Null GMP Co",
                "norm": "nullgmp",
                "gmp": None,
                "priceBand": 114,
                "estListing": None,
                "gainPct": None,
                "date": "4 Dec - 8 Dec",
                "type": "SME",
                "status": "Open",
            },
        ],
    }

    list_payload = {
        "success": True,
        "updatedAt": 1796633366799,
        "open": [],
        "upcoming": [
            {
                "company": "Mehta Hitech Industries Limited",
                "symbol": "MEHTAHITEC",
                "segment": "Mainboard",
                "openDate": "2026-12-08",
                "closeDate": "2026-12-10",
                "priceBand": "Rs.225 to Rs.240",
                "issueSizeShares": 6396000,
                "lotSize": 60,
                "minInvestment": 14400,
                "faceValue": 10,
                "registrar": "KFIN Technologies Limited",
                "issueSizeText": '"Initial Public Offer"',
                "status": "Upcoming",
                "subscriptionX": 2.4,
                "gmp": None,
            }
        ],
        "closed": [],
    }

    def fake_urlopen(req, timeout=10):
        if req.full_url.endswith("/api/ipo/gmp"):
            return _mock_response(gmp_payload)
        return _mock_response(list_payload)

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        ipos = get_ipo_data()

    assert len(ipos) == 5

    upcoming = ipos[0]
    assert upcoming["name"] == "Mehta Hitech Industries Limited"
    assert upcoming["symbol"] == "MEHTAHITEC"
    assert upcoming["price_band"] == "₹225 - ₹240"
    assert upcoming["lot_size"] == 60
    assert upcoming["min_investment"] == 14400
    assert upcoming["registrar"] == "KFIN Technologies Limited"
    assert upcoming["subscription"] == {"total": 2.4}
    assert upcoming["date"] == "2026-12-08 - 2026-12-10"
    assert upcoming["status"] == "Upcoming"

    assert ipos[1]["gmp"] == "+₹10"
    assert ipos[1]["est_listing"] == "₹190"
    assert ipos[1]["gmp_pct"] == "5.56%"
    assert ipos[1]["status"] == "Closed"

    assert ipos[2]["gmp"] == "₹0"
    assert ipos[2]["gmp_pct"] == "0%"

    assert ipos[3]["gmp"] == "-₹5"
    assert ipos[3]["est_listing"] == "₹95"

    assert ipos[4]["gmp"] == "-"
    assert ipos[4]["gmp_pct"] == "-"
    assert ipos[4]["est_listing"] == "-"


def test_parse_issue_structure_handles_mixed_units_and_offer_of_sale_typo():
    kbuild = _parse_issue_structure(
        '"Initial Public Offer comprising of Fresh Issue of up to 90,00,000 Equity Shares and offer for sale of up to 9,00,000 Equity Shares (including Anchor Allocation portion of 29,70,000 Equity Shares)"',
        price_max=136,
        issue_size_shares=6930000,
    )
    assert kbuild == {"structure": "Fresh + OFS", "fresh_pct": 91, "ofs_pct": 9, "issue_size_cr": 134.6}

    sde = _parse_issue_structure(
        '"Initial Public offering comprising of Fresh issue aggregating up to Rs. 12,000 million and Offer for sale aggregating up to Rs. 22,095 million (Including Eligible Employee Reservation portion aggregating up to Rs. 22.50 million)"',
        price_max=98,
        issue_size_shares=204458873,
    )
    assert sde == {"structure": "Fresh + OFS", "fresh_pct": 35, "ofs_pct": 65, "issue_size_cr": 3409.5}

    oswal = _parse_issue_structure(
        '"Initial Public offer comprising of Fresh issue aggregating up to Rs. 3,000.00 million and Offer for Sale of up to 12,736,000 Equity shares"',
        price_max=106,
        issue_size_shares=42736000,
    )
    assert oswal == {"structure": "Fresh + OFS", "fresh_pct": 69, "ofs_pct": 31, "issue_size_cr": 435.0}

    transline = _parse_issue_structure(
        '"Initial Public Offering comprising of Offer of sale up to 16,191,500 Equity Shares."',
        price_max=265,
        issue_size_shares=16191500,
    )
    assert transline == {"structure": "Offer for Sale", "fresh_pct": 0, "ofs_pct": 100, "issue_size_cr": 429.1}


def test_evaluate_ipo_differentiates_closing_day_issues():
    closing_late = datetime(2026, 12, 24, 16, 26, tzinfo=IST)

    # Strong broad demand + 100% fresh -> APPLY (capped at <= 90, never 97/100)
    supreet = _evaluate_ipo(
        segment="Mainboard",
        status="Open",
        sub_x=28.07,
        issue_size_shares=20895523,
        price_max=142,
        issue_size_text="Fresh Issue aggregating up to Rs. 4,000 million",
        subscription={"total": 28.07, "qib": 14.92, "nii": 89.08, "bnii": 108.84, "snii": 49.58, "rii": 9.44},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=closing_late,
    )
    assert supreet["verdict"] == "APPLY"
    assert supreet["score"] is not None and 75 <= supreet["score"] <= 90
    assert supreet["max_score"] == 90
    assert supreet["confidence"] == "high"
    assert supreet["fresh_pct"] == 100

    # Mostly fresh + 3.98x total, but QIB under-subscribed (0.84x) -> WATCH (not APPLY)
    kbuild = _evaluate_ipo(
        segment="Mainboard",
        status="Open",
        sub_x=3.98,
        issue_size_shares=6930000,
        price_max=136,
        issue_size_text="Fresh Issue of up to 90,00,000 Equity Shares and offer for sale of up to 9,00,000 Equity Shares",
        subscription={"total": 3.98, "qib": 0.84, "nii": 7.47, "bnii": 6.10, "snii": 10.23, "rii": 4.28},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=closing_late,
    )
    assert kbuild["verdict"] == "WATCH"
    assert kbuild["fresh_pct"] == 91
    assert any("QIB under-subscribed" in r for r in kbuild["reasons"])

    # OFS-heavy (65%) + weak 1.28x closing-day demand + bNII < 1x -> AVOID (not APPLY)
    sde = _evaluate_ipo(
        segment="Mainboard",
        status="Open",
        sub_x=1.28,
        issue_size_shares=204458873,
        price_max=98,
        issue_size_text="Fresh issue aggregating up to Rs. 12,000 million and Offer for sale aggregating up to Rs. 22,095 million",
        subscription={"total": 1.28, "qib": 1.30, "nii": 1.07, "bnii": 0.85, "snii": 1.50, "rii": 1.52},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=closing_late,
    )
    assert sde["verdict"] == "AVOID"
    assert sde["ofs_pct"] == 65
    assert any("bNII" in r or "Big-ticket NII" in r for r in sde["reasons"])


def test_evaluate_ipo_respects_early_sessions_and_missing_data():
    day1 = datetime(2026, 12, 22, 12, 0, tzinfo=IST)
    early_morning_close = datetime(2026, 12, 24, 11, 0, tzinfo=IST)
    closing_late = datetime(2026, 12, 24, 16, 0, tzinfo=IST)

    # Low Day 1 subscription should stay WATCH, not premature AVOID
    day1_result = _evaluate_ipo(
        segment="Mainboard",
        status="Open",
        sub_x=0.6,
        issue_size_shares=10000000,
        price_max=100,
        issue_size_text="Fresh Issue aggregating up to Rs. 1,000 million",
        subscription={"total": 0.6, "qib": 0.0, "nii": 0.5, "rii": 1.2},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=day1,
    )
    assert day1_result["phase"] == "open_early"
    assert day1_result["verdict"] == "WATCH"

    # Closing day morning weak QIB should wait until afternoon
    morning_result = _evaluate_ipo(
        segment="Mainboard",
        status="Open",
        sub_x=1.2,
        issue_size_shares=10000000,
        price_max=100,
        issue_size_text="Fresh Issue aggregating up to Rs. 1,000 million",
        subscription={"total": 1.2, "qib": 0.4, "nii": 1.0, "rii": 1.8},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=early_morning_close,
    )
    assert morning_result["phase"] == "closing_early"
    assert morning_result["verdict"] == "WATCH"

    # Open or closed IPO with missing subscription must be PENDING with no numeric score
    missing_sub = _evaluate_ipo(
        segment="Mainboard",
        status="Closed",
        sub_x=None,
        issue_size_shares=10000000,
        price_max=500,
        issue_size_text="Fresh Issue aggregating up to Rs. 5,000 million",
        open_date="2026-12-10",
        close_date="2026-12-12",
        now_ist=closing_late,
    )
    assert missing_sub["verdict"] == "PENDING"
    assert missing_sub["score"] is None

    # Mainboard without category breakdown caps at WATCH (never fabricates QIB conviction)
    no_qib_mainboard = _evaluate_ipo(
        segment="Mainboard",
        status="Open",
        sub_x=25.0,
        issue_size_shares=20000000,
        price_max=200,
        issue_size_text="Fresh Issue aggregating up to Rs. 4,000 million",
        subscription={"total": 25.0},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=closing_late,
    )
    assert no_qib_mainboard["verdict"] == "WATCH"
    assert no_qib_mainboard["confidence"] == "low"

    # Retail-hyped Mainboard with 0.2x QIB on closing day caps at WATCH
    retail_hype = _evaluate_ipo(
        segment="Mainboard",
        status="Open",
        sub_x=15.0,
        issue_size_shares=20000000,
        price_max=200,
        issue_size_text="Fresh Issue aggregating up to Rs. 4,000 million",
        subscription={"total": 15.0, "qib": 0.2, "nii": 20.0, "rii": 25.0},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=closing_late,
    )
    assert retail_hype["verdict"] == "WATCH"
    assert retail_hype["score"] is not None and retail_hype["score"] < 68


def test_evaluate_ipo_applies_stricter_sme_thresholds():
    closing_late = datetime(2026, 12, 24, 16, 0, tzinfo=IST)

    # 4x SME without QIB tranche is weak relative to typical SME demand
    weak_sme = _evaluate_ipo(
        segment="SME",
        status="Open",
        sub_x=4.0,
        issue_size_shares=2500000,
        price_max=100,
        issue_size_text="Fresh Issue of up to 25,00,000 Equity Shares",
        subscription={"total": 4.0, "nii": 5.0, "rii": 3.0},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=closing_late,
    )
    assert weak_sme["verdict"] == "AVOID"
    assert weak_sme["confidence"] == "medium"

    # Heavily subscribed SME across QIB/NII/RII qualifies for APPLY with SME warning
    strong_sme = _evaluate_ipo(
        segment="SME",
        status="Open",
        sub_x=85.0,
        issue_size_shares=4000000,
        price_max=100,
        issue_size_text="Fresh Issue of up to 40,00,000 Equity Shares",
        subscription={"total": 85.0, "qib": 30.0, "nii": 120.0, "rii": 60.0},
        open_date="2026-12-22",
        close_date="2026-12-24",
        now_ist=closing_late,
    )
    assert strong_sme["verdict"] == "APPLY"
    assert any("SME issue" in r for r in strong_sme["reasons"])


def test_get_ipo_data_enriches_open_issue_subscription_breakdown():
    list_payload = {
        "success": True,
        "updatedAt": 1798109662093,
        "open": [
            {
                "slug": "alpha-ipo",
                "company": "Alpha Limited",
                "symbol": "ALPHA",
                "segment": "Mainboard",
                "openDate": "2026-12-22",
                "closeDate": "2026-12-24",
                "priceBand": "Rs.100 to Rs.110",
                "priceMax": 110,
                "issueSizeShares": 10000000,
                "lotSize": 100,
                "minInvestment": 11000,
                "issueSizeText": "Fresh Issue aggregating up to Rs. 1,000 million",
                "status": "Open",
                "subscriptionX": 3.5,
            }
        ],
        "upcoming": [],
        "closed": [],
    }
    detail_payload = {
        "success": True,
        "subscriptionReadAt": 1798109810785,
        "subscription": [
            {"category": "Qualified Institutional Buyers", "times": 0.8},
            {"category": "Non Institutional Investors", "times": 6.2},
            {"category": "Non Institutional Investors, bids above ₹10 lakh", "times": 5.0},
            {"category": "Non Institutional Investors, bids of ₹2 to 10 lakh", "times": 8.5},
            {"category": "Retail Individual Investors", "times": 4.1},
            {"category": "Employees", "times": 1.7},
            {"category": "Total", "times": 3.6},
        ],
    }

    def fake_urlopen(req, timeout=10):
        if req.full_url.endswith("/api/ipo/gmp"):
            raise RuntimeError("404")
        if req.full_url.endswith("/api/ipo/alpha-ipo"):
            return _mock_response(detail_payload)
        return _mock_response(list_payload)

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        ipos = get_ipo_data()

    assert len(ipos) == 1
    sub = ipos[0]["subscription"]
    assert sub["total"] == 3.6
    assert sub["qib"] == 0.8
    assert sub["nii"] == 6.2
    assert sub["bnii"] == 5.0
    assert sub["snii"] == 8.5
    assert sub["rii"] == 4.1
    assert sub["employee"] == 1.7
    assert ipos[0]["last_updated"] == 1798109810785
