import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime
from fastapi.testclient import TestClient
from main import app
from core.sentinel.dispatcher import dispatcher
from core.sentinel.engine import sentinel_engine
from core.sentinel.types import MarketDigest
from core.auth import get_api_key
from core.trader_core import IST

class TestSentinelAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_get_feed(self):
        response = self.client.get("/api/sentinel/feed")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("alerts", data)
        self.assertIsInstance(data["alerts"], list)

    def test_get_digests(self):
        response = self.client.get("/api/sentinel/digests")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("digests", data)
        self.assertIsInstance(data["digests"], list)

    def test_analyze_stock(self):
        response = self.client.post("/api/sentinel/analyze/RELIANCE.NS")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("symbol", data)
        self.assertEqual(data["symbol"], "RELIANCE.NS")
        self.assertIn("analysis", data)
        self.assertIn("bull_case", data["analysis"])
        self.assertIn("bear_case", data["analysis"])

    def test_trigger_routine_valid(self):
        quotes = {
            "NIFTY 50": {
                "name": "NIFTY 50",
                "price": 25000.0,
                "changePercent": 0.5,
                "tradeTimestamp": datetime.now(IST).isoformat(),
            },
            "SENSEX": {
                "name": "SENSEX",
                "price": 82000.0,
                "changePercent": -0.25,
                "tradeTimestamp": datetime.now(IST).isoformat(),
            },
        }
        digest = MarketDigest(
            id="test-pre-market",
            routine_type="PRE_MARKET",
            title="Pre-market test digest",
            summary="Deterministic test digest",
            timestamp=datetime.now(IST).isoformat(),
        )
        with (
            patch("core.sentinel.engine.upstox_data.get_market_indices", return_value=quotes),
            patch("core.sentinel.engine.GeminiSynthesizer.synthesize_market_digest", return_value=digest),
            patch("core.sentinel.engine.dispatcher.save_digest") as save_digest,
        ):
            response = self.client.post(
                "/api/sentinel/routine/PRE_MARKET",
                headers={"X-API-Key": get_api_key()},
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("message", data)
        self.assertIn("PRE_MARKET", data["message"])
        save_digest.assert_called_once_with(digest)

    def test_trigger_routine_without_timestamped_observations_returns_503(self):
        with patch("core.sentinel.engine.upstox_data.get_market_indices", return_value={}):
            response = self.client.post(
                "/api/sentinel/routine/PRE_MARKET",
                headers={"X-API-Key": get_api_key()},
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "No timestamped index observations available")

    def test_trigger_routine_invalid(self):
        response = self.client.post("/api/sentinel/routine/UNKNOWN_ROUTINE", headers={"X-API-Key": get_api_key()})
        self.assertEqual(response.status_code, 400)

    def test_get_config(self):
        response = self.client.get("/api/sentinel/config")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("is_running", data)
        self.assertIn("tracked_symbols", data)
        self.assertIsInstance(data["tracked_symbols"], list)

    def test_websocket_sentinel(self):
        initial_sub_count = len(dispatcher.ws_subscribers)
        with self.client.websocket_connect("/ws/sentinel", headers={"X-API-Key": get_api_key()}) as websocket:
            self.assertEqual(len(dispatcher.ws_subscribers), initial_sub_count + 1)
            websocket.send_text("ping")
        self.assertEqual(len(dispatcher.ws_subscribers), initial_sub_count)

if __name__ == "__main__":
    unittest.main()
