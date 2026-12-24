"""Unit tests for v2 technicals, macro regime evaluator, and AI copilot fallback."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from src.agent.copilot import answer_copilot_question
from src.connectors.mock_data import load_mock_snapshots
from src.engine.macro import MacroIndicator, evaluate_market_regime, load_macro_snapshot
from src.engine.scorer import score_asset
from src.engine.technicals import (
    SIGNAL_ACCUMULATION,
    SIGNAL_BREAKDOWN,
    SIGNAL_MISSING,
    SIGNAL_OVERBOUGHT,
    SIGNAL_OVERSOLD,
    add_technical_indicators,
    classify_technical_signal,
    load_technicals,
    summarize_technicals,
)


def _make_ohlcv(closes: list[float], volume: float = 1_000_000.0) -> pd.DataFrame:
    start = datetime(2026, 9, 1)
    dates = [start + timedelta(days=i) for i in range(len(closes))]
    return pd.DataFrame(
        {
            "Date": dates,
            "Open": closes,
            "High": [c * 1.02 for c in closes],
            "Low": [c * 0.98 for c in closes],
            "Close": closes,
            "Volume": [volume] * len(closes),
        }
    )


def test_technical_indicators_compute_properly() -> None:
    closes = [100.0 + i * 0.8 for i in range(60)]
    df = _make_ohlcv(closes, volume=1_000_000.0)
    df.loc[df.index[-1], "Volume"] = 2_000_000.0

    ind = add_technical_indicators(df)
    summary = summarize_technicals("FPT", "VN", "VND", ind, source="live:yfinance")

    assert summary.bars_count == 60
    assert summary.ma20 is not None
    assert summary.ma50 is not None
    assert summary.ma20 > summary.ma50
    assert summary.rsi14 is not None and summary.rsi14 > 70.0
    assert summary.macd is not None and summary.macd_signal is not None
    assert summary.support_20d is not None and summary.resistance_20d is not None
    assert summary.resistance_20d > summary.support_20d
    assert summary.volume_ratio_20d is not None and summary.volume_ratio_20d > 1.8
    assert summary.signal_label == SIGNAL_OVERBOUGHT


def test_classify_technical_signal_all_labels() -> None:
    assert classify_technical_signal(None, 100.0, 95.0, 50.0) == SIGNAL_MISSING
    assert classify_technical_signal(100.0, None, None, None) == SIGNAL_MISSING
    assert classify_technical_signal(100.0, 98.0, 95.0, 25.0) == SIGNAL_OVERSOLD
    assert classify_technical_signal(100.0, 98.0, 95.0, 75.0) == SIGNAL_OVERBOUGHT
    assert classify_technical_signal(90.0, 95.0, 100.0, 45.0) == SIGNAL_BREAKDOWN
    assert classify_technical_signal(102.0, 100.0, 98.0, 55.0) == SIGNAL_ACCUMULATION


def test_load_technicals_mock_empty_and_cache(tmp_path: Path) -> None:
    # Mock mode returns empty DataFrame + Thiếu dữ liệu without fabricating prices.
    s_mock, df_mock = load_technicals(
        symbol="HPG",
        market="VN",
        currency="VND",
        data_mode="mock",
        cache_dir=tmp_path,
    )
    assert df_mock.empty
    assert s_mock.signal_label == SIGNAL_MISSING
    assert s_mock.ma20 is None

    # Auto mode fetches once, caches daily, and serves cached on second call.
    calls = 0

    def fake_fetcher(sym: str, period: str) -> pd.DataFrame:
        nonlocal calls
        calls += 1
        assert sym == "HPG.VN"
        return _make_ohlcv([25000.0 + i * 50 for i in range(55)])

    now = datetime(2026, 12, 24, 10, 0, 0, tzinfo=timezone.utc)
    s1, df1 = load_technicals(
        "HPG", "VN", "VND", data_mode="auto", cache_dir=tmp_path, history_fetcher=fake_fetcher, now=now
    )
    assert calls == 1
    assert not df1.empty
    assert s1.source == "live:yfinance"

    s2, _ = load_technicals(
        "HPG",
        "VN",
        "VND",
        data_mode="auto",
        cache_dir=tmp_path,
        history_fetcher=fake_fetcher,
        now=now + timedelta(hours=2),
    )
    assert calls == 1
    assert s2.source == "cached:live:yfinance"


def test_macro_regime_evaluator_and_loader(tmp_path: Path) -> None:
    risk_on = evaluate_market_regime(
        global_indicators=[
            MacroIndicator("US10Y", "US10Y", 3.8, -0.5, "%", "2026-12-24", "test"),
            MacroIndicator("DXY", "DXY", 100.5, -0.2, "điểm", "2026-12-24", "test"),
            MacroIndicator("SP500", "S&P 500", 6000.0, 0.8, "điểm", "2026-12-24", "test"),
        ],
        vn_indicators=[
            MacroIndicator("pmi", "PMI", 52.0, None, "điểm", "2026-12-24", "test"),
        ],
    )
    assert risk_on[0] == "Risk-On"

    risk_off = evaluate_market_regime(
        global_indicators=[
            MacroIndicator("US10Y", "US10Y", 4.9, 1.0, "%", "2026-12-24", "test"),
            MacroIndicator("DXY", "DXY", 108.0, 0.5, "điểm", "2026-12-24", "test"),
            MacroIndicator("SP500", "S&P 500", 5400.0, -1.6, "điểm", "2026-12-24", "test"),
        ],
        vn_indicators=[
            MacroIndicator("pmi", "PMI", 48.5, None, "điểm", "2026-12-24", "test"),
        ],
    )
    assert risk_off[0] == "Risk-Off"

    snap = load_macro_snapshot(
        data_mode="auto",
        cache_dir=tmp_path,
        benchmark_fetcher=lambda ticker: {
            "value": 4.2,
            "change_1d_pct": 0.1,
            "as_of_date": "2026-12-24",
        },
    )
    assert len(snap.global_indicators) == 5
    assert len(snap.vn_indicators) >= 4
    assert snap.regime in {"Risk-On", "Neutral", "Risk-Off"}


def test_copilot_rule_based_fallback_answers_symbols(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    memos = [score_asset(s) for s in load_mock_snapshots()]
    macro = load_macro_snapshot(data_mode="mock", cache_dir=tmp_path)
    tech_map = {
        m.snapshot.symbol: summarize_technicals(
            m.snapshot.symbol,
            m.snapshot.market,
            m.snapshot.currency,
            _make_ohlcv([100.0] * 55),
        )
        for m in memos
    }

    answer, producer = answer_copilot_question(
        question="Hôm nay nên giữ hay gom dần HPG, MWG?",
        memos=memos,
        technicals_by_symbol=tech_map,
        macro=macro,
    )
    assert producer == "fallback:rule_based"
    assert "HPG" in answer
    assert "MWG" in answer
    assert "không phải khuyến nghị" in answer.lower()
