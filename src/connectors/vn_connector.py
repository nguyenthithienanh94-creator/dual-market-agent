"""Vietnam market (VND) connector with a pluggable adapter interface.

Architecture:
- `VNMarketDataProvider` defines a clean Protocol so specialized VN providers
  (e.g. `vnstock`, SSI, TCBS) can be plugged in later without changing the engine.
- `YFinanceVNProvider` attempts public Yahoo Finance quotes using the `.VN` suffix.
- Any missing fundamental field stays `None` so `DataQuality` downgrades
  `confidence_level` automatically instead of fabricating values.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional, Protocol

from src.connectors.intl_yfinance import (
    TickerFactory,
    _default_ticker_factory,
    _map_yfinance_info,
)
from src.models import AssetSnapshot


class VNMarketDataProvider(Protocol):
    """Adapter interface for Vietnam market (VND, HOSE/HNX/UPCOM) data sources."""

    provider_name: str

    def fetch_snapshot(
        self,
        asset_cfg: dict[str, Any],
        as_of: Optional[datetime] = None,
    ) -> AssetSnapshot:
        """Fetch a single VN asset snapshot in VND; raise on unavailable data."""
        ...


class YFinanceVNProvider:
    """Default public VN adapter querying Yahoo Finance with `.VN` ticker suffix."""

    provider_name: str = "yfinance_vn"

    def __init__(self, ticker_factory: Optional[TickerFactory] = None) -> None:
        self._ticker_factory = ticker_factory or _default_ticker_factory

    def fetch_snapshot(
        self,
        asset_cfg: dict[str, Any],
        as_of: Optional[datetime] = None,
    ) -> AssetSnapshot:
        symbol = asset_cfg["symbol"].strip().upper()
        yf_symbol = symbol if symbol.endswith(".VN") else f"{symbol}.VN"
        ticker = self._ticker_factory(yf_symbol)
        info = ticker.info or {}
        if not isinstance(info, dict) or not info:
            raise RuntimeError(f"Empty yfinance payload for VN symbol '{yf_symbol}'.")

        return _map_yfinance_info(
            info=info,
            asset_cfg=asset_cfg,
            as_of=as_of or datetime.now(timezone.utc),
            source_label="live:yfinance_vn",
            market="VN",
            currency="VND",
        )


def fetch_vn_snapshot(
    asset_cfg: dict[str, Any],
    provider: Optional[VNMarketDataProvider] = None,
    as_of: Optional[datetime] = None,
) -> AssetSnapshot:
    """Fetch a single VN (VND) asset snapshot via the configured adapter."""
    adapter: VNMarketDataProvider = provider or YFinanceVNProvider()
    return adapter.fetch_snapshot(asset_cfg=asset_cfg, as_of=as_of)
