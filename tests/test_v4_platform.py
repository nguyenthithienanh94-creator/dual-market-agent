"""Unit tests for v4 Dual-Market Intelligence Platform."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from src.connectors.mock_data import load_mock_snapshots
from src.connectors.news_rss import fetch_latest_news, parse_rss_xml
from src.connectors.universe_providers import (
    ensure_universe_initialized,
    search_universe,
    sync_us_universe_from_nasdaqtrader,
)
from src.engine.discovery_radar import run_discovery_scan
from src.engine.industry import build_industry_dashboard
from src.engine.macro import load_macro_snapshot
from src.engine.multi_horizon import score_multi_horizon
from src.engine.scorer import score_asset
from src.engine.technicals import add_technical_indicators, summarize_technicals
from src.models import AssetSnapshot, FundamentalMetrics, PriceMetrics
from src.storage.db import (
    add_item_to_watchlist_group,
    create_watchlist_group,
    list_portfolio_positions,
    list_watchlist_groups,
    remove_item_from_watchlist_group,
    save_portfolio_position,
)


def _make_ohlcv(n: int = 220, start: float = 100.0, step: float = 0.2) -> pd.DataFrame:
    d0 = datetime(2026, 1, 1)
    closes = [start + i * step for i in range(n)]
    return pd.DataFrame(
        {
            "Date": [d0 + timedelta(days=i) for i in range(n)],
            "Open": closes,
            "High": [c * 1.02 for c in closes],
            "Low": [c * 0.98 for c in closes],
            "Close": closes,
            "Volume": [1_000_000.0] * n,
        }
    )


def test_universe_search_outside_initial_10_symbols(tmp_path: Path) -> None:
    db = tmp_path / "uni.db"
    stats = ensure_universe_initialized(sync_us_live=False, db_path=db)
    assert stats["total"] >= 100
    assert stats["by_market"]["VN"] >= 85
    assert stats["by_market"]["INTL"] >= 25

    # Search symbols not in the initial 10-ticker watchlist.
    tcb = search_universe(search="TCB", market="VN", db_path=db)
    assert any(r["symbol"] == "TCB" and r["sector"] == "Ngân hàng" for r in tcb)

    amd = search_universe(search="AMD", market="INTL", db_path=db)
    assert any(r["symbol"] == "AMD" and r["currency"] == "USD" for r in amd)


def test_nasdaqtrader_sync_and_error_fallback(tmp_path: Path) -> None:
    db = tmp_path / "sync.db"
    fake_nasdaq = (
        "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n"
        "PLTR|Palantir Technologies Inc.|Q|N|N|100|N|N\n"
        "SOXX|iShares Semiconductor ETF|G|N|N|100|Y|N\n"
        "File Creation Time: 12252026\n"
    )
    fake_other = (
        "ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol\n"
        "BRK|Berkshire Hathaway|N|BRK|N|100|N|BRK\n"
        "File Creation Time: 12252026\n"
    )

    def fetcher(url: str) -> str:
        return fake_nasdaq if "nasdaqlisted" in url else fake_other

    res = sync_us_universe_from_nasdaqtrader(text_fetcher=fetcher, db_path=db)
    assert res["source"] == "live:nasdaqtrader"
    assert res["synced"] == 3
    pltr = search_universe(search="PLTR", market="INTL", db_path=db)
    assert any(r["symbol"] == "PLTR" for r in pltr)

    # Provider error falls back cleanly to US curated seed.
    db2 = tmp_path / "sync_err.db"
    res_err = sync_us_universe_from_nasdaqtrader(
        text_fetcher=lambda _: (_ for _ in ()).throw(ConnectionError("timeout")),
        db_path=db2,
    )
    assert res_err["source"] == "seed:us_curated_fallback"
    assert res_err["synced"] >= 20


def test_rss_news_parser_and_sqlite_persistence(tmp_path: Path) -> None:
    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Test Feed</title>
      <item>
        <title>Fed giữ nguyên lãi suất điều hành, lợi suất trái phiếu Mỹ giảm</title>
        <link>https://example.com/fed-news-1</link>
        <description>Thị trường chứng khoán và nhóm ngân hàng phản ứng tích cực.</description>
        <pubDate>Fri, 25 Dec 2026 03:00:00 GMT</pubDate>
      </item>
    </channel></rss>
    """
    parsed = parse_rss_xml(sample_xml, source="Test RSS", region="US")
    assert len(parsed) == 1
    assert parsed[0]["source"] == "Test RSS"
    assert parsed[0]["snippet_only"] is True
    assert parsed[0]["importance"] == "Cao"
    assert "Ngân hàng" in parsed[0]["affected_sectors"]

    db = tmp_path / "news.db"
    saved = fetch_latest_news(
        data_mode="auto",
        text_fetcher=lambda _: sample_xml,
        db_path=db,
        limit=10,
    )
    assert len(saved) >= 1
    assert saved[0]["url"] == "https://example.com/fed-news-1"


def test_industry_dashboard_covers_all_core_sectors(tmp_path: Path) -> None:
    db = tmp_path / "ind.db"
    ensure_universe_initialized(db_path=db)
    uni = search_universe(limit=500, db_path=db)
    macro = load_macro_snapshot(data_mode="mock", cache_dir=tmp_path)
    dash = build_industry_dashboard(macro, uni)
    sectors = {d["sector"] for d in dash}
    assert {"Ngân hàng", "Chứng khoán", "Bất động sản", "Thép", "Công nghệ", "Bán lẻ", "Điện", "Dầu khí"}.issubset(sectors)


def test_technicals_ma100_atr14_and_trends() -> None:
    df = _make_ohlcv(220)
    ind = add_technical_indicators(df)
    summary = summarize_technicals("FPT", "VN", "VND", ind, source="live:yfinance")
    assert summary.ma100 is not None
    assert summary.atr14 is not None and summary.atr14 > 0
    assert "Tăng" in summary.short_term_trend
    assert "Tăng" in summary.medium_term_trend
    assert "Tăng" in summary.long_term_trend


def test_multi_horizon_scoring_and_insufficient_data_handling(tmp_path: Path) -> None:
    macro = load_macro_snapshot(data_mode="mock", cache_dir=tmp_path)
    snaps = {s.symbol: s for s in load_mock_snapshots()}
    fpt_memo = score_asset(snaps["FPT"])
    fpt_tech = summarize_technicals("FPT", "VN", "VND", _make_ohlcv(220))

    mh = score_multi_horizon(fpt_memo, macro, tech=fpt_tech, industry_outlook_score=1)
    assert mh["short_term_score"] is not None and 0 <= mh["short_term_score"] <= 100
    assert mh["medium_term_score"] is not None and 0 <= mh["medium_term_score"] <= 100
    assert mh["long_term_score"] is not None and 0 <= mh["long_term_score"] <= 100
    assert mh["explanation"]["top_contributors"]

    # Missing data must NOT produce fake scores; must be Avoid / Insufficient Data.
    empty = AssetSnapshot(
        symbol="NODATA",
        name="No Data Co",
        market="VN",
        exchange="UPCOM",
        currency="VND",
        asset_type="stock",
        price=PriceMetrics(),
        fundamentals=FundamentalMetrics(),
    )
    mh_empty = score_multi_horizon(score_asset(empty), macro, tech=None)
    assert mh_empty["candidate_tier"] == "Avoid / Insufficient Data"


def test_discovery_radar_bounded_scan_and_multi_watchlist_db(tmp_path: Path) -> None:
    db = tmp_path / "radar.db"
    ensure_universe_initialized(db_path=db)
    candidates = search_universe(market="VN", limit=6, db_path=db)
    macro = load_macro_snapshot(data_mode="mock", cache_dir=tmp_path)

    res = run_discovery_scan(candidates, macro, data_mode="mock", max_scan=4, cache_dir=tmp_path)
    assert res["scanned_count"] == 4
    assert len(res["buckets"]) == 6

    grp = create_watchlist_group("Cổ tức dài hạn", "Ưu tiên dòng tiền ổn định", db_path=db)
    add_item_to_watchlist_group(grp["id"], "VCB", "VN", db_path=db)
    groups = list_watchlist_groups(db_path=db)
    assert len(groups) == 1 and groups[0]["items"][0]["symbol"] == "VCB"
    assert remove_item_from_watchlist_group(grp["id"], "VCB", "VN", db_path=db) is True

    save_portfolio_position(
        "FPT", "VN", weight_pct=40.0, quantity=100, avg_cost=120000.0,
        buy_date="2026-12-01", strategy="Long-term", note="Nắm giữ dài hạn", db_path=db
    )
    pos = list_portfolio_positions(db_path=db)
    assert pos[0]["strategy"] == "Long-term"
    assert pos[0]["buy_date"] == "2026-12-01"
