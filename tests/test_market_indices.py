import os
import unittest
from datetime import date
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bist_radar.api import market_indices as module


class MarketIndicesTests(unittest.TestCase):
    def setUp(self):
        module._cached = None
        self.addCleanup(setattr, module, "_cached", None)
        app = FastAPI()
        app.include_router(module.router)
        self.client = TestClient(app)

    def test_disabled_by_default_and_no_network(self):
        with patch.dict(os.environ, {"BIST_RADAR_DEV_INDICES": "false"}), patch.object(module, "_history") as history:
            response = self.client.get("/market/indices")
        self.assertEqual(response.json(), {"status": "disabled", "items": []})
        history.assert_not_called()

    def test_prior_daily_observations_only(self):
        frame = pd.DataFrame({"Close": [100, 105, 999]}, index=pd.to_datetime(["2026-12-29", "2026-12-30", "2026-12-31"]))
        with patch.object(module, "_history", return_value=frame):
            result = module._index_quote("XU100", date(2026, 12, 31))
        self.assertEqual(result, {"symbol": "XU100", "date": "2026-12-30", "close": 105.0, "change_percent": 5.0})

    def test_cache_and_partial_failure(self):
        frame = pd.DataFrame({"Close": [100, 95]}, index=pd.to_datetime(["2025-12-29", "2025-12-30"]))
        with patch.dict(os.environ, {"BIST_RADAR_DEV_INDICES": "true"}), patch.object(module, "_history", side_effect=[frame, RuntimeError("secret"), frame]) as history, self.assertLogs(module.logger, "WARNING") as records:
            first = self.client.get("/market/indices").json()
            second = self.client.get("/market/indices").json()
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "partial")
        self.assertIsNone(first["items"][1]["close"])
        self.assertNotIn("secret", "\n".join(records.output))
        self.assertEqual(history.call_count, 3)

    def test_invalid_nonfinite_values_are_unavailable(self):
        frame = pd.DataFrame({"Close": [float("nan"), float("inf"), 0]}, index=pd.to_datetime(["2026-12-27", "2026-12-28", "2026-12-29"]))
        with patch.object(module, "_history", return_value=frame):
            result = module._index_quote("XBANK", date(2026, 12, 31))
        self.assertIsNone(result["date"])
        self.assertIsNone(result["change_percent"])
