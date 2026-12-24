"""Unit tests for deterministic scoring engine, red flags, missing data, and memo fallback."""

from __future__ import annotations

from src.agent.memo_generator import generate_narrative
from src.connectors.mock_data import load_mock_snapshots
from src.engine.metrics import compute_derived_metrics, safe_div
from src.engine.red_flags import detect_red_flags
from src.engine.scorer import load_scoring_weights, score_asset
from src.models import (
    AssetSnapshot,
    EtfMetrics,
    FundamentalMetrics,
    PriceMetrics,
)


def test_mock_data_covers_all_watchlist_symbols() -> None:
    snapshots = load_mock_snapshots()
    symbols = {s.symbol for s in snapshots}
    expected = {"FPT", "VCB", "HPG", "MWG", "E1VFVN30", "VOO", "QQQ", "AAPL", "MSFT", "NVDA"}
    assert symbols == expected
    assert len(snapshots) == 10


def test_market_currency_separation_enforced() -> None:
    snapshots = load_mock_snapshots()
    for snap in snapshots:
        if snap.market == "VN":
            assert snap.currency == "VND"
            assert snap.exchange in {"HOSE", "HNX", "UPCOM"}
        else:
            assert snap.currency == "USD"
            assert snap.exchange in {"NYSE", "NASDAQ", "AMEX", "ETF_US", "OTHER"}


def test_safe_div_and_derived_metrics_handle_zero_and_none() -> None:
    assert safe_div(10.0, 0.0) is None
    assert safe_div(None, 5.0) is None
    assert safe_div(10.0, None) is None
    assert safe_div(10.0, 2.0) == 5.0

    sparse = AssetSnapshot(
        symbol="ZERO",
        name="Zero Test",
        market="VN",
        exchange="HOSE",
        currency="VND",
        asset_type="stock",
        price=PriceMetrics(current_price=10000.0, high_52w=10000.0, low_52w=10000.0),
        fundamentals=FundamentalMetrics(market_cap=0.0, pe_ratio=0.0, eps_growth_yoy_pct=0.0),
    )
    derived = compute_derived_metrics(sparse)
    assert derived["drawdown_from_52w_high_pct"] == 0.0
    assert derived["range_position_52w_pct"] is None
    assert derived["earnings_yield_pct"] is None
    assert derived["fcf_yield_pct"] is None
    assert derived["peg_ratio"] is None


def test_missing_data_downgrades_confidence_and_records_fields() -> None:
    snapshots = {s.symbol: s for s in load_mock_snapshots()}
    mwg_memo = score_asset(snapshots["MWG"])
    assert "fundamentals.roe_pct" in mwg_memo.data_quality.missing_fields
    assert "fundamentals.debt_to_equity" in mwg_memo.data_quality.missing_fields
    assert mwg_memo.data_quality.confidence_level == "low"
    assert mwg_memo.data_quality.completeness_ratio == 0.7

    etf_memo = score_asset(snapshots["E1VFVN30"])
    assert "etf_metrics.tracking_error_pct" in etf_memo.data_quality.missing_fields
    assert "etf_metrics.pe_ratio" in etf_memo.data_quality.missing_fields
    assert etf_memo.data_quality.confidence_level == "medium"


def test_insufficient_data_status_when_below_threshold() -> None:
    empty_stock = AssetSnapshot(
        symbol="EMPTY",
        name="Empty Stock",
        market="INTL",
        exchange="NASDAQ",
        currency="USD",
        asset_type="stock",
        price=PriceMetrics(current_price=10.0),
        fundamentals=FundamentalMetrics(),
    )
    memo = score_asset(empty_stock)
    assert memo.research_status == "insufficient_data"
    assert memo.data_quality.confidence_level == "low"
    assert len(memo.data_quality.missing_fields) >= 8


def test_stock_and_etf_use_distinct_pillar_sets() -> None:
    snapshots = {s.symbol: s for s in load_mock_snapshots()}
    stock_memo = score_asset(snapshots["FPT"])
    etf_memo = score_asset(snapshots["VOO"])

    stock_pillars = {p.pillar for p in stock_memo.pillar_scores}
    etf_pillars = {p.pillar for p in etf_memo.pillar_scores}

    assert stock_pillars == {
        "quality",
        "financial_health",
        "valuation",
        "liquidity_stability",
    }
    assert etf_pillars == {
        "cost_efficiency",
        "liquidity_scale",
        "diversification_tracking",
        "valuation_yield",
    }
    assert 0.0 <= stock_memo.total_score <= 100.0
    assert 0.0 <= etf_memo.total_score <= 100.0


def test_red_flags_detect_stock_and_etf_risks_without_fabricating_on_none() -> None:
    weights = load_scoring_weights()

    risky_stock = AssetSnapshot(
        symbol="RISK",
        name="Risky Co",
        market="VN",
        exchange="HNX",
        currency="VND",
        asset_type="stock",
        price=PriceMetrics(
            current_price=5000.0,
            high_52w=10000.0,
            avg_daily_value=1_000_000_000.0,
            beta=1.9,
        ),
        fundamentals=FundamentalMetrics(
            pe_ratio=-5.0,
            debt_to_equity=3.5,
            current_ratio=0.8,
            roe_pct=4.0,
            revenue_growth_yoy_pct=-12.0,
        ),
    )
    stock_flags = {
        rf.code for rf in detect_red_flags(risky_stock, compute_derived_metrics(risky_stock), weights)
    }
    assert {
        "LOW_LIQUIDITY",
        "NEGATIVE_EARNINGS",
        "EXTREME_LEVERAGE",
        "LOW_CURRENT_RATIO",
        "LOW_ROE",
        "NEGATIVE_REVENUE_GROWTH",
        "DEEP_52W_DRAWDOWN",
        "HIGH_BETA",
    }.issubset(stock_flags)

    risky_etf = AssetSnapshot(
        symbol="RETF",
        name="High Fee ETF",
        market="INTL",
        exchange="NYSE",
        currency="USD",
        asset_type="etf",
        price=PriceMetrics(current_price=25.0, avg_daily_value=1_000_000.0),
        etf_metrics=EtfMetrics(
            expense_ratio_pct=1.25,
            tracking_error_pct=1.5,
            holdings_count=12,
        ),
    )
    etf_flags = {
        rf.code for rf in detect_red_flags(risky_etf, compute_derived_metrics(risky_etf), weights)
    }
    assert {
        "LOW_LIQUIDITY",
        "EXTREME_EXPENSE_RATIO",
        "HIGH_TRACKING_ERROR",
        "LOW_DIVERSIFICATION",
    }.issubset(etf_flags)

    # None metrics must never trigger fabricated flags.
    none_stock = AssetSnapshot(
        symbol="NONE",
        name="No Metrics",
        market="VN",
        exchange="UPCOM",
        currency="VND",
        asset_type="stock",
    )
    assert detect_red_flags(none_stock, compute_derived_metrics(none_stock), weights) == []


def test_custom_weights_sandbox_changes_score() -> None:
    snapshots = {s.symbol: s for s in load_mock_snapshots()}
    nvda = snapshots["NVDA"]

    quality_heavy = score_asset(
        nvda,
        custom_weights={
            "quality": 0.85,
            "financial_health": 0.05,
            "valuation": 0.05,
            "liquidity_stability": 0.05,
        },
    )
    valuation_heavy = score_asset(
        nvda,
        custom_weights={
            "quality": 0.05,
            "financial_health": 0.05,
            "valuation": 0.85,
            "liquidity_stability": 0.05,
        },
    )
    assert quality_heavy.total_score > valuation_heavy.total_score


def test_memo_generator_falls_back_when_mock_or_missing_api_key(monkeypatch) -> None:
    snapshots = {s.symbol: s for s in load_mock_snapshots()}
    memo = score_asset(snapshots["FPT"])

    monkeypatch.setenv("LLM_PROVIDER", "mock")
    narrative_mock = generate_narrative(memo)
    assert narrative_mock.generated_by == "fallback:rule_based"
    assert narrative_mock.bull_points
    assert narrative_mock.bear_counterpoints
    assert narrative_mock.invalidation_triggers
    assert "không phải khuyến nghị" in narrative_mock.disclaimer.lower()

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    narrative_no_key = generate_narrative(memo)
    assert narrative_no_key.generated_by == "fallback:rule_based"
