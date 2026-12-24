"""Deterministic mock market snapshots for offline MVP development and testing.

All snapshots strictly conform to `AssetSnapshot` (Pydantic v2):
- VN market uses VND currency and HOSE/HNX/UPCOM exchanges.
- INTL market uses USD currency and international exchanges.
- Missing metrics are intentionally left as `None` on selected symbols (`MWG` and
  `E1VFVN30`) to exercise `data_quality.missing_fields` tracking and automatic
  `confidence_level` downgrading without fabricating values.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.models import (
    AssetSnapshot,
    EtfMetrics,
    FundamentalMetrics,
    PriceMetrics,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WATCHLIST_PATH = PROJECT_ROOT / "config" / "watchlist.json"
DEFAULT_AS_OF = datetime(2026, 12, 23, 8, 0, 0, tzinfo=timezone.utc)

# NOTE: Illustrative mock figures for research-copilot MVP testing ONLY.
# They are NOT live market quotes and NOT investment advice.
_MOCK_METRICS_BY_SYMBOL: dict[str, dict[str, Any]] = {
    # --- VN Market (VND, HOSE) ---
    "FPT": {
        "price": {
            "current_price": 136500.0,
            "price_change_1d_pct": 1.1,
            "return_1y_pct": 28.4,
            "high_52w": 142000.0,
            "low_52w": 96500.0,
            "avg_daily_volume": 4_200_000.0,
            "avg_daily_value": 565_000_000_000.0,
            "beta": 0.92,
        },
        "fundamentals": {
            "market_cap": 199_000_000_000_000.0,
            "pe_ratio": 24.5,
            "pb_ratio": 5.8,
            "roe_pct": 26.8,
            "net_margin_pct": 13.4,
            "revenue_growth_yoy_pct": 19.2,
            "eps_growth_yoy_pct": 21.5,
            "debt_to_equity": 0.42,
            "current_ratio": 1.38,
            "dividend_yield_pct": 1.5,
            "free_cash_flow": 5_800_000_000_000.0,
        },
    },
    "VCB": {
        "price": {
            "current_price": 92400.0,
            "price_change_1d_pct": 0.4,
            "return_1y_pct": 11.2,
            "high_52w": 97500.0,
            "low_52w": 81500.0,
            "avg_daily_volume": 1_850_000.0,
            "avg_daily_value": 170_000_000_000.0,
            "beta": 0.78,
        },
        "fundamentals": {
            "market_cap": 516_000_000_000_000.0,
            "pe_ratio": 15.2,
            "pb_ratio": 2.7,
            "roe_pct": 20.1,
            "net_margin_pct": 34.0,
            "revenue_growth_yoy_pct": 8.4,
            "eps_growth_yoy_pct": 10.2,
            "debt_to_equity": 0.95,
            "current_ratio": 1.15,
            "dividend_yield_pct": 0.9,
            "free_cash_flow": None,
        },
    },
    "HPG": {
        "price": {
            "current_price": 27200.0,
            "price_change_1d_pct": -0.9,
            "return_1y_pct": -4.6,
            "high_52w": 31800.0,
            "low_52w": 24100.0,
            "avg_daily_volume": 24_500_000.0,
            "avg_daily_value": 665_000_000_000.0,
            "beta": 1.32,
        },
        "fundamentals": {
            "market_cap": 174_000_000_000_000.0,
            "pe_ratio": 14.8,
            "pb_ratio": 1.6,
            "roe_pct": 11.4,
            "net_margin_pct": 8.6,
            "revenue_growth_yoy_pct": 6.8,
            "eps_growth_yoy_pct": 18.0,
            "debt_to_equity": 1.68,
            "current_ratio": 1.12,
            "dividend_yield_pct": 1.8,
            "free_cash_flow": 4_200_000_000_000.0,
        },
    },
    # Intentionally missing multiple key fundamental fields to test confidence downgrade.
    "MWG": {
        "price": {
            "current_price": 58900.0,
            "price_change_1d_pct": -1.5,
            "return_1y_pct": 9.8,
            "high_52w": 71200.0,
            "low_52w": 42000.0,
            "avg_daily_volume": 5_600_000.0,
            "avg_daily_value": 330_000_000_000.0,
            "beta": 1.41,
        },
        "fundamentals": {
            "market_cap": 86_000_000_000_000.0,
            "pe_ratio": 38.2,
            "pb_ratio": None,
            "roe_pct": None,
            "net_margin_pct": 2.9,
            "revenue_growth_yoy_pct": -6.2,
            "eps_growth_yoy_pct": None,
            "debt_to_equity": None,
            "current_ratio": 0.94,
            "dividend_yield_pct": 0.8,
            "free_cash_flow": None,
        },
    },
    # Intentionally missing tracking_error_pct and pe_ratio to test ETF missing-data handling.
    "E1VFVN30": {
        "price": {
            "current_price": 23800.0,
            "price_change_1d_pct": 0.3,
            "return_1y_pct": 14.5,
            "high_52w": 24900.0,
            "low_52w": 19800.0,
            "avg_daily_volume": 420_000.0,
            "avg_daily_value": 10_000_000_000.0,
            "beta": 0.98,
        },
        "etf_metrics": {
            "expense_ratio_pct": 0.65,
            "aum": 7_200_000_000_000.0,
            "holdings_count": 30,
            "tracking_error_pct": None,
            "dividend_yield_pct": 1.2,
            "pe_ratio": None,
        },
    },
    # --- INTL Market (USD, NYSE / NASDAQ) ---
    "VOO": {
        "price": {
            "current_price": 538.40,
            "price_change_1d_pct": 0.45,
            "return_1y_pct": 21.8,
            "high_52w": 552.10,
            "low_52w": 438.20,
            "avg_daily_volume": 5_400_000.0,
            "avg_daily_value": 2_900_000_000.0,
            "beta": 1.00,
        },
        "etf_metrics": {
            "expense_ratio_pct": 0.03,
            "aum": 560_000_000_000.0,
            "holdings_count": 503,
            "tracking_error_pct": 0.04,
            "dividend_yield_pct": 1.32,
            "pe_ratio": 25.4,
        },
    },
    "QQQ": {
        "price": {
            "current_price": 506.20,
            "price_change_1d_pct": 0.72,
            "return_1y_pct": 26.4,
            "high_52w": 524.80,
            "low_52w": 402.10,
            "avg_daily_volume": 32_000_000.0,
            "avg_daily_value": 16_200_000_000.0,
            "beta": 1.18,
        },
        "etf_metrics": {
            "expense_ratio_pct": 0.20,
            "aum": 310_000_000_000.0,
            "holdings_count": 101,
            "tracking_error_pct": 0.09,
            "dividend_yield_pct": 0.58,
            "pe_ratio": 33.1,
        },
    },
    "AAPL": {
        "price": {
            "current_price": 244.50,
            "price_change_1d_pct": 0.35,
            "return_1y_pct": 19.6,
            "high_52w": 252.80,
            "low_52w": 164.08,
            "avg_daily_volume": 48_000_000.0,
            "avg_daily_value": 11_700_000_000.0,
            "beta": 1.24,
        },
        "fundamentals": {
            "market_cap": 3_720_000_000_000.0,
            "pe_ratio": 34.8,
            "pb_ratio": 48.2,
            "roe_pct": 147.2,
            "net_margin_pct": 26.4,
            "revenue_growth_yoy_pct": 5.9,
            "eps_growth_yoy_pct": 11.4,
            "debt_to_equity": 1.45,
            "current_ratio": 1.07,
            "dividend_yield_pct": 0.42,
            "free_cash_flow": 108_000_000_000.0,
        },
    },
    "MSFT": {
        "price": {
            "current_price": 438.10,
            "price_change_1d_pct": 0.62,
            "return_1y_pct": 16.5,
            "high_52w": 468.35,
            "low_52w": 366.50,
            "avg_daily_volume": 21_000_000.0,
            "avg_daily_value": 9_200_000_000.0,
            "beta": 0.90,
        },
        "fundamentals": {
            "market_cap": 3_250_000_000_000.0,
            "pe_ratio": 33.2,
            "pb_ratio": 11.4,
            "roe_pct": 35.6,
            "net_margin_pct": 35.9,
            "revenue_growth_yoy_pct": 15.8,
            "eps_growth_yoy_pct": 16.2,
            "debt_to_equity": 0.34,
            "current_ratio": 1.32,
            "dividend_yield_pct": 0.76,
            "free_cash_flow": 74_000_000_000.0,
        },
    },
    "NVDA": {
        "price": {
            "current_price": 134.80,
            "price_change_1d_pct": -1.8,
            "return_1y_pct": 118.4,
            "high_52w": 152.89,
            "low_52w": 47.32,
            "avg_daily_volume": 220_000_000.0,
            "avg_daily_value": 29_600_000_000.0,
            "beta": 1.72,
        },
        "fundamentals": {
            "market_cap": 3_300_000_000_000.0,
            "pe_ratio": 52.6,
            "pb_ratio": 42.0,
            "roe_pct": 115.0,
            "net_margin_pct": 55.2,
            "revenue_growth_yoy_pct": 94.0,
            "eps_growth_yoy_pct": 103.0,
            "debt_to_equity": 0.17,
            "current_ratio": 4.10,
            "dividend_yield_pct": 0.03,
            "free_cash_flow": 60_800_000_000.0,
        },
    },
}


def load_watchlist_config(path: Path = DEFAULT_WATCHLIST_PATH) -> dict[str, Any]:
    """Load the watchlist JSON configuration separating VN and INTL markets."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_mock_snapshots(
    watchlist_path: Path = DEFAULT_WATCHLIST_PATH,
    as_of: datetime = DEFAULT_AS_OF,
) -> list[AssetSnapshot]:
    """Build validated `AssetSnapshot` instances for every symbol in watchlist.json."""
    watchlist = load_watchlist_config(watchlist_path)
    snapshots: list[AssetSnapshot] = []

    for market_key, market_cfg in watchlist.get("markets", {}).items():
        currency = market_cfg["currency"]
        for asset in market_cfg.get("assets", []):
            symbol = asset["symbol"]
            raw = _MOCK_METRICS_BY_SYMBOL.get(symbol, {})
            asset_type = asset["asset_type"]

            price = PriceMetrics(**raw.get("price", {}))
            fundamentals = (
                FundamentalMetrics(**raw.get("fundamentals", {}))
                if asset_type == "stock"
                else None
            )
            etf_metrics = (
                EtfMetrics(**raw.get("etf_metrics", {}))
                if asset_type == "etf"
                else None
            )

            snapshots.append(
                AssetSnapshot(
                    symbol=symbol,
                    name=asset["name"],
                    market=market_key,
                    exchange=asset["exchange"],
                    currency=currency,
                    asset_type=asset_type,
                    sector=asset.get("sector"),
                    user_note=asset.get("user_note"),
                    as_of=as_of,
                    source="mock",
                    price=price,
                    fundamentals=fundamentals,
                    etf_metrics=etf_metrics,
                )
            )

    return snapshots
