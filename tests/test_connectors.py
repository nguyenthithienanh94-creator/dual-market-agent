"""Unit tests for daily cache, INTL/VN connectors, and DATA_MODE fallback logic.

All tests are fully offline and deterministic using mocked ticker factories
and temporary cache directories (`tmp_path`).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from src.connectors.base import (
    classify_source_badge,
    read_cached_snapshot,
    write_cached_snapshot,
)
from src.connectors.intl_yfinance import fetch_intl_snapshot
from src.connectors.loader import load_watchlist_snapshots
from src.connectors.vn_connector import YFinanceVNProvider, fetch_vn_snapshot
from src.engine.scorer import score_asset
from src.models import AssetSnapshot, PriceMetrics


class _FakeTicker:
    def __init__(self, info: dict[str, Any]) -> None:
        self.info = info


def test_cache_write_read_and_ttl_expiry(tmp_path: Path) -> None:
    now = datetime(2026, 12, 24, 9, 0, 0, tzinfo=timezone.utc)
    snap = AssetSnapshot(
        symbol="AAPL",
        name="Apple Inc.",
        market="INTL",
        exchange="NASDAQ",
        currency="USD",
        asset_type="stock",
        as_of=now,
        source="live:yfinance",
        price=PriceMetrics(current_price=245.0),
    )

    cache_file = write_cached_snapshot(snap, cache_dir=tmp_path, now=now)
    assert cache_file.exists()
    assert cache_file.name == "INTL_AAPL_2026-12-24.json"

    hit = read_cached_snapshot(
        symbol="AAPL",
        market="INTL",
        cache_dir=tmp_path,
        ttl_days=1,
        now=now + timedelta(hours=12),
    )
    assert hit is not None
    assert hit.source == "cached:live:yfinance"
    assert classify_source_badge(hit.source) == "cached"
    assert hit.price.current_price == 245.0

    expired = read_cached_snapshot(
        symbol="AAPL",
        market="INTL",
        cache_dir=tmp_path,
        ttl_days=1,
        now=now + timedelta(days=2),
    )
    assert expired is None


def test_intl_yfinance_maps_fields_and_preserves_none() -> None:
    asset_cfg = {
        "symbol": "MSFT",
        "name": "Microsoft Corporation",
        "exchange": "NASDAQ",
        "asset_type": "stock",
        "sector": "Information Technology",
    }
    payload = {
        "currentPrice": 440.5,
        "regularMarketPreviousClose": 436.0,
        "averageVolume": 20_000_000,
        "trailingPE": 33.4,
        "returnOnEquity": 0.36,
        "debtToEquity": 34.0,
        # Intentionally omit priceToBook, currentRatio, revenueGrowth, beta, freeCashflow
    }

    snap = fetch_intl_snapshot(
        asset_cfg,
        ticker_factory=lambda symbol: _FakeTicker(payload),
    )
    assert snap.market == "INTL"
    assert snap.currency == "USD"
    assert snap.source == "live:yfinance"
    assert classify_source_badge(snap.source) == "live"
    assert snap.price.current_price == 440.5
    assert snap.fundamentals is not None
    assert snap.fundamentals.pe_ratio == 33.4
    assert snap.fundamentals.roe_pct == 36.0
    assert snap.fundamentals.debt_to_equity == 0.34
    assert snap.fundamentals.pb_ratio is None
    assert snap.fundamentals.current_ratio is None
    assert snap.fundamentals.free_cash_flow is None

    memo = score_asset(snap)
    assert "fundamentals.pb_ratio" in memo.data_quality.missing_fields
    assert "fundamentals.current_ratio" in memo.data_quality.missing_fields
    assert memo.data_quality.confidence_level != "high"


def test_vn_yfinance_uses_vn_suffix_and_handles_missing_fundamentals() -> None:
    seen_symbols: list[str] = []

    def fake_factory(sym: str) -> _FakeTicker:
        seen_symbols.append(sym)
        return _FakeTicker({"regularMarketPrice": 135000.0, "averageVolume": 3_000_000})

    asset_cfg = {
        "symbol": "FPT",
        "name": "FPT Corporation",
        "exchange": "HOSE",
        "asset_type": "stock",
        "sector": "Information Technology",
    }
    provider = YFinanceVNProvider(ticker_factory=fake_factory)
    snap = fetch_vn_snapshot(asset_cfg, provider=provider)

    assert seen_symbols == ["FPT.VN"]
    assert snap.market == "VN"
    assert snap.currency == "VND"
    assert snap.source == "live:yfinance_vn"
    assert snap.price.current_price == 135000.0
    assert snap.fundamentals is not None
    assert snap.fundamentals.pe_ratio is None
    assert snap.fundamentals.roe_pct is None

    memo = score_asset(snap)
    assert memo.data_quality.confidence_level == "low"
    assert "fundamentals.pe_ratio" in memo.data_quality.missing_fields


def test_vn_custom_adapter_interface() -> None:
    class _CustomVNProvider:
        provider_name = "mock_vnstock"

        def fetch_snapshot(
            self,
            asset_cfg: dict[str, Any],
            as_of: Optional[datetime] = None,
        ) -> AssetSnapshot:
            return AssetSnapshot(
                symbol=asset_cfg["symbol"],
                name=asset_cfg["name"],
                market="VN",
                exchange=asset_cfg["exchange"],
                currency="VND",
                asset_type=asset_cfg["asset_type"],
                as_of=as_of or datetime.now(timezone.utc),
                source="live:vnstock",
                price=PriceMetrics(current_price=92000.0),
            )

    asset_cfg = {
        "symbol": "VCB",
        "name": "Vietcombank",
        "exchange": "HOSE",
        "asset_type": "stock",
    }
    snap = fetch_vn_snapshot(asset_cfg, provider=_CustomVNProvider())
    assert snap.source == "live:vnstock"
    assert snap.price.current_price == 92000.0


def test_loader_mock_mode_cache_hit_and_per_symbol_fallback(tmp_path: Path) -> None:
    now = datetime(2026, 12, 24, 10, 0, 0, tzinfo=timezone.utc)

    # 1. Mock mode never calls live fetchers.
    mock_snaps = load_watchlist_snapshots(
        data_mode="mock",
        cache_dir=tmp_path,
        intl_fetcher=lambda cfg: (_ for _ in ()).throw(AssertionError("should not fetch")),
        vn_fetcher=lambda cfg: (_ for _ in ()).throw(AssertionError("should not fetch")),
    )
    assert len(mock_snaps) == 10
    assert all(classify_source_badge(s.source) == "mock" for s in mock_snaps)

    # 2. Auto mode: AAPL succeeds (live -> cached), others fail -> fallback to mock.
    calls: dict[str, int] = {}

    def intl_fetcher(cfg: dict[str, Any]) -> AssetSnapshot:
        sym = cfg["symbol"]
        calls[sym] = calls.get(sym, 0) + 1
        if sym == "AAPL":
            return AssetSnapshot(
                symbol="AAPL",
                name=cfg["name"],
                market="INTL",
                exchange=cfg["exchange"],
                currency="USD",
                asset_type=cfg["asset_type"],
                as_of=now,
                source="live:yfinance",
                price=PriceMetrics(current_price=250.0),
            )
        raise RuntimeError("429 Too Many Requests")

    def vn_fetcher(cfg: dict[str, Any]) -> AssetSnapshot:
        raise ConnectionError("network unavailable")

    first = {
        s.symbol: s
        for s in load_watchlist_snapshots(
            data_mode="auto",
            cache_dir=tmp_path,
            intl_fetcher=intl_fetcher,
            vn_fetcher=vn_fetcher,
            now=now,
        )
    }
    assert first["AAPL"].source == "live:yfinance"
    assert first["AAPL"].price.current_price == 250.0
    assert first["NVDA"].source == "mock:fallback"
    assert first["FPT"].source == "mock:fallback"
    assert any("Fallback về dữ liệu mock" in n for n in first["FPT"].data_quality.notes)

    # Fallback notes must survive scoring!
    fpt_memo = score_asset(first["FPT"])
    assert any("Fallback về dữ liệu mock" in n for n in fpt_memo.data_quality.notes)

    # 3. Second auto call within TTL serves AAPL from cache without re-fetching.
    second = {
        s.symbol: s
        for s in load_watchlist_snapshots(
            data_mode="auto",
            cache_dir=tmp_path,
            intl_fetcher=intl_fetcher,
            vn_fetcher=vn_fetcher,
            now=now + timedelta(hours=1),
        )
    }
    assert calls["AAPL"] == 1
    assert second["AAPL"].source == "cached:live:yfinance"
    assert classify_source_badge(second["AAPL"].source) == "cached"
    assert second["NVDA"].source == "mock:fallback"


def test_classify_source_badge() -> None:
    assert classify_source_badge("mock") == "mock"
    assert classify_source_badge("mock:fallback") == "mock"
    assert classify_source_badge("live:yfinance") == "live"
    assert classify_source_badge("live:yfinance_vn") == "live"
    assert classify_source_badge("cached:live:yfinance") == "cached"


def test_etf_percentage_fields_not_double_scaled() -> None:
    voo_cfg = {
        "symbol": "VOO",
        "name": "Vanguard S&P 500 ETF",
        "exchange": "NYSE",
        "asset_type": "etf",
        "sector": "Broad Market ETF",
    }
    # Modern yfinance shape: netExpenseRatio and dividendYield already in %.
    snap_pct = fetch_intl_snapshot(
        voo_cfg,
        ticker_factory=lambda _: _FakeTicker(
            {
                "regularMarketPrice": 675.39,
                "averageVolume": 5_000_000,
                "netExpenseRatio": 0.03,
                "dividendYield": 1.10,
                "totalAssets": 1_700_000_000_000,
                "trailingPE": 22.3,
            }
        ),
    )
    assert snap_pct.etf_metrics is not None
    assert snap_pct.etf_metrics.expense_ratio_pct == 0.03
    assert snap_pct.etf_metrics.dividend_yield_pct == 1.10
    memo_pct = score_asset(snap_pct)
    assert not any(
        rf.code in {"HIGH_EXPENSE_RATIO", "EXTREME_EXPENSE_RATIO"}
        for rf in memo_pct.red_flags
    )

    # Legacy decimal-ratio fields must still be converted to %.
    snap_ratio = fetch_intl_snapshot(
        voo_cfg,
        ticker_factory=lambda _: _FakeTicker(
            {
                "regularMarketPrice": 675.39,
                "annualReportExpenseRatio": 0.0003,
                "trailingAnnualDividendYield": 0.011,
            }
        ),
    )
    assert snap_ratio.etf_metrics is not None
    assert snap_ratio.etf_metrics.expense_ratio_pct == 0.03
    assert snap_ratio.etf_metrics.dividend_yield_pct == 1.10

