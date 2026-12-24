"""Unified watchlist data loader controlled by `DATA_MODE` (`mock` | `live` | `auto`).

Fallback behavior:
- `mock`: always returns deterministic offline snapshots from `mock_data.py`.
- `live`: checks daily JSON cache in `data/raw/` first (TTL 1 day), otherwise
  calls live connectors (`intl_yfinance` / `vn_connector`). If a symbol fails
  (network/rate limit/empty response), falls back to that symbol's mock snapshot
  and attaches a clear source note without crashing the dashboard.
- `auto`: identical cache-first live strategy with automatic per-symbol fallback
  to mock data when live data is unavailable.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from src.connectors.base import (
    DEFAULT_CACHE_DIR,
    DEFAULT_TTL_DAYS,
    read_cached_snapshot,
    write_cached_snapshot,
)
from src.connectors.intl_yfinance import fetch_intl_snapshot
from src.connectors.mock_data import (
    DEFAULT_WATCHLIST_PATH,
    load_mock_snapshots,
    load_watchlist_config,
)
from src.connectors.vn_connector import VNMarketDataProvider, fetch_vn_snapshot
from src.models import AssetSnapshot, DataQuality

FetchFn = Callable[[dict], AssetSnapshot]


def _normalize_data_mode(mode: Optional[str] = None) -> str:
    raw = (mode or os.getenv("DATA_MODE", "mock")).strip().lower()
    if raw not in {"mock", "live", "auto"}:
        return "mock"
    return raw


def _attach_fallback_note(
    mock_snapshot: AssetSnapshot,
    mode: str,
    reason: str,
) -> AssetSnapshot:
    dq = mock_snapshot.data_quality
    note = (
        f"Fallback về dữ liệu mock (DATA_MODE={mode}) do không lấy được dữ liệu live: {reason}"
    )
    updated_dq = DataQuality(
        missing_fields=list(dq.missing_fields),
        completeness_ratio=dq.completeness_ratio,
        confidence_level=dq.confidence_level,
        notes=[*dq.notes, note],
    )
    return mock_snapshot.model_copy(
        update={
            "source": "mock:fallback",
            "data_quality": updated_dq,
        }
    )


def load_watchlist_snapshots(
    data_mode: Optional[str] = None,
    watchlist_path: Path = DEFAULT_WATCHLIST_PATH,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_days: int = DEFAULT_TTL_DAYS,
    force_refresh: bool = False,
    intl_fetcher: Optional[FetchFn] = None,
    vn_provider: Optional[VNMarketDataProvider] = None,
    vn_fetcher: Optional[FetchFn] = None,
    now: Optional[datetime] = None,
) -> list[AssetSnapshot]:
    """Load validated `AssetSnapshot` records for all symbols in `watchlist.json`."""
    mode = _normalize_data_mode(data_mode)
    mock_list = load_mock_snapshots(watchlist_path=watchlist_path)
    if mode == "mock":
        return mock_list

    mock_by_symbol = {s.symbol: s for s in mock_list}
    watchlist = load_watchlist_config(watchlist_path)
    current_time = now or datetime.now(timezone.utc)

    results: list[AssetSnapshot] = []
    for market_key, market_cfg in watchlist.get("markets", {}).items():
        for asset_cfg in market_cfg.get("assets", []):
            symbol = asset_cfg["symbol"]

            if not force_refresh:
                cached = read_cached_snapshot(
                    symbol=symbol,
                    market=market_key,
                    cache_dir=cache_dir,
                    ttl_days=ttl_days,
                    now=current_time,
                )
                if cached is not None:
                    results.append(cached)
                    continue

            try:
                if market_key == "INTL":
                    if intl_fetcher is not None:
                        snap = intl_fetcher(asset_cfg)
                    else:
                        snap = fetch_intl_snapshot(asset_cfg, as_of=current_time)
                elif market_key == "VN":
                    if vn_fetcher is not None:
                        snap = vn_fetcher(asset_cfg)
                    else:
                        snap = fetch_vn_snapshot(
                            asset_cfg,
                            provider=vn_provider,
                            as_of=current_time,
                        )
                else:
                    raise ValueError(f"Unsupported market '{market_key}'")

                write_cached_snapshot(snap, cache_dir=cache_dir, now=current_time)
                results.append(snap)
            except Exception as exc:
                fallback_base = mock_by_symbol.get(symbol)
                if fallback_base is None:
                    raise
                results.append(
                    _attach_fallback_note(
                        mock_snapshot=fallback_base,
                        mode=mode,
                        reason=str(exc) or exc.__class__.__name__,
                    )
                )

    return results
