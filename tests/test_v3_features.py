"""Comprehensive unit & API tests for Dual-Market Watchlist Agent v3."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from src.agent.copilot import answer_copilot_question
from src.api.server import app
from src.connectors.mock_data import load_mock_snapshots
from src.engine.macro import load_macro_snapshot
from src.engine.portfolio import simulate_portfolio
from src.engine.radar import build_opportunity_radar
from src.engine.scorer import score_asset
from src.engine.screener import (
    build_screener_row,
    export_screener_csv,
    filter_screener_rows,
)
from src.engine.technicals import (
    add_technical_indicators,
    load_technicals,
    summarize_technicals,
)
from src.storage.db import (
    delete_portfolio_position,
    delete_screener_filter,
    list_portfolio_positions,
    list_screener_filters,
    list_watchlist_alerts,
    save_portfolio_position,
    save_screener_filter,
    save_watchlist_alert,
)


def _make_ohlcv(n: int = 230, start_price: float = 100.0, step: float = 0.25) -> pd.DataFrame:
    start = datetime(2026, 1, 1)
    closes = [start_price + i * step for i in range(n)]
    return pd.DataFrame(
        {
            "Date": [start + timedelta(days=i) for i in range(n)],
            "Open": closes,
            "High": [c * 1.015 for c in closes],
            "Low": [c * 0.985 for c in closes],
            "Close": closes,
            "Volume": [1_000_000.0] * n,
        }
    )


def test_technicals_ma200_bollinger_multiframe_and_explanations(tmp_path: Path) -> None:
    df = _make_ohlcv(230)
    ind = add_technical_indicators(df)
    summary = summarize_technicals("FPT", "VN", "VND", ind, source="live:yfinance")
    assert summary.ma200 is not None
    assert summary.bb_upper is not None and summary.bb_lower is not None
    assert summary.bb_upper > summary.bb_lower
    assert summary.technical_score is not None and 0 <= summary.technical_score <= 100
    assert len(summary.explanations) >= 3

    # Multi-timeframe slicing: 1M slices to ~22 bars while still preserving computed MA200.
    s_1m, sliced_1m = load_technicals(
        symbol="FPT",
        market="VN",
        currency="VND",
        data_mode="auto",
        timeframe="1M",
        cache_dir=tmp_path,
        history_fetcher=lambda sym, period: df,
    )
    assert len(sliced_1m) == 22
    assert s_1m.ma200 is not None


def test_screener_filters_and_csv_export() -> None:
    memos = [score_asset(s) for s in load_mock_snapshots()]
    rows = [build_screener_row(m) for m in memos]

    vn_only = filter_screener_rows(rows, {"market": "VN"})
    assert len(vn_only) == 5
    assert all(r["market"] == "VN" for r in vn_only)

    # Numeric filter must exclude assets where metric is None (e.g. MWG has roe_pct=None).
    high_roe = filter_screener_rows(rows, {"min_roe": 20.0})
    assert all(r["roe_pct"] is not None and r["roe_pct"] >= 20.0 for r in high_roe)
    assert all(r["symbol"] != "MWG" for r in high_roe)

    csv_text = export_screener_csv(vn_only)
    assert "symbol,name,market" in csv_text
    assert "FPT" in csv_text


def test_radar_builds_all_6_groups(tmp_path: Path) -> None:
    memos = [score_asset(s) for s in load_mock_snapshots()]
    macro = load_macro_snapshot(data_mode="mock", cache_dir=tmp_path)
    radar = build_opportunity_radar(memos, {}, macro)
    assert len(radar["groups"]) == 6
    keys = [g["key"] for g in radar["groups"]]
    assert keys == [
        "strong_fundamentals",
        "technical_momentum",
        "potential_recovery",
        "attractive_valuation",
        "high_risk_caution",
        "insufficient_data",
    ]
    # MWG has low confidence so it must land in insufficient_data.
    insuff = next(g for g in radar["groups"] if g["key"] == "insufficient_data")
    assert any(c["symbol"] == "MWG" for c in insuff["cards"])


def test_portfolio_simulator_currency_isolation_hhi_and_correlation() -> None:
    memos = {m.snapshot.symbol: m for m in (score_asset(s) for s in load_mock_snapshots())}
    positions = [
        {"symbol": "FPT", "market": "VN", "weight_pct": 50.0, "quantity": 100, "avg_cost": 120000.0},
        {"symbol": "VOO", "market": "INTL", "weight_pct": 50.0, "quantity": 5, "avg_cost": 500.0},
    ]
    ohlcv = {
        "FPT": _make_ohlcv(60, 100000.0, 500.0),
        "VOO": _make_ohlcv(60, 500.0, 1.2),
    }
    sim = simulate_portfolio(positions, memos, ohlcv_by_symbol=ohlcv, usd_vnd_display_rate=25000.0)
    assert sim["native_totals"]["VN"]["currency"] == "VND"
    assert sim["native_totals"]["VN"]["total_value"] > 0
    assert sim["native_totals"]["INTL"]["currency"] == "USD"
    assert sim["native_totals"]["INTL"]["total_value"] > 0
    assert sim["risk_metrics"]["hhi"] > 0
    assert "FPT" in sim["correlation_matrix"]
    assert len(sim["simulated_curve"]) >= 10


def test_copilot_three_modes_structured_output(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    memos = [score_asset(s) for s in load_mock_snapshots()]
    macro = load_macro_snapshot(data_mode="mock", cache_dir=tmp_path)

    for mode in ("research", "beginner", "challenge"):
        ans, producer = answer_copilot_question(
            question="Phân tích FPT và HPG",
            memos=memos,
            technicals_by_symbol={},
            macro=macro,
            mode=mode,  # type: ignore[arg-type]
        )
        assert producer == "fallback:rule_based"
        assert "1. Facts" in ans
        assert "2. Analysis" in ans
        assert "3. Assumptions" in ans


def test_storage_filters_alerts_and_portfolio_tables(tmp_path: Path) -> None:
    db = tmp_path / "v3.db"
    saved = save_screener_filter("Quality VN", {"market": "VN", "min_roe": 15}, db_path=db)
    assert saved["name"] == "Quality VN"
    assert len(list_screener_filters(db_path=db)) == 1
    assert delete_screener_filter(saved["id"], db_path=db) is True

    alert = save_watchlist_alert("FPT", "VN", 130000.0, "Kiểm tra hỗ trợ MA50", db_path=db)
    assert alert["watch_price"] == 130000.0
    assert ("FPT", "VN") in list_watchlist_alerts(db_path=db)

    save_portfolio_position("VOO", "INTL", weight_pct=60.0, quantity=2, avg_cost=520.0, db_path=db)
    assert len(list_portfolio_positions(db_path=db)) == 1
    assert delete_portfolio_position("VOO", "INTL", db_path=db) is True


def test_fastapi_endpoints_in_mock_mode(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DATA_MODE", "mock")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "api_test.db"))

    client = TestClient(app)
    assert client.get("/api/v1/health").status_code == 200
    assert "PE" in client.get("/api/v1/glossary").json()["terms"]

    ov = client.get("/api/v1/overview")
    assert ov.status_code == 200
    assert len(ov.json()["heatmap"]) == 10

    sc = client.get("/api/v1/screener?market=INTL")
    assert sc.status_code == 200
    assert sc.json()["total"] == 5

    detail = client.get("/api/v1/assets/FPT?timeframe=3M")
    assert detail.status_code == 200
    assert detail.json()["memo"]["snapshot"]["symbol"] == "FPT"

    macro_res = client.get("/api/v1/macro")
    assert macro_res.status_code == 200
    assert macro_res.json()["macro"]["regime"] in {"Risk-On", "Neutral", "Risk-Off"}

    radar_res = client.get("/api/v1/radar")
    assert radar_res.status_code == 200
    assert len(radar_res.json()["radar"]["groups"]) == 6

    chat_res = client.post(
        "/api/v1/copilot/chat",
        json={"question": "Phản biện rủi ro của MWG", "mode": "challenge"},
    )
    assert chat_res.status_code == 200
    assert "MWG" in chat_res.json()["answer"]
