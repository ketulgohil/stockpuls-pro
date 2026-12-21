import json
from unittest.mock import MagicMock, patch

from core.more_features import get_ipo_data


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
