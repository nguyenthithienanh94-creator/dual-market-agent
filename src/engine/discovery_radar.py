"""AI Discovery Radar — Proactive incremental scanner across Market Universe.

Scans a bounded batch of symbols from `market_universe` (avoiding full-market
blocking loads), combines Macro Regime + Industry Intelligence + News + Technicals
+ Fundamentals + 3-Horizon Scores, and outputs 6 actionable research lists:
1. Top Short-term Opportunities
2. Top Medium-term Opportunities
3. Top Long-term Candidates
4. Emerging Stocks (abnormal volume / new technical trend)
5. High-risk Stocks
6. Stocks to Avoid / Review

Never auto-adds to Watchlist — users inspect evidence and click Add to Watchlist.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from src.connectors.base import classify_source_badge, read_cached_snapshot, write_cached_snapshot
from src.connectors.intl_yfinance import fetch_intl_snapshot
from src.connectors.vn_connector import fetch_vn_snapshot
from src.engine.industry import build_industry_dashboard
from src.engine.macro import MacroSnapshot
from src.engine.multi_horizon import score_multi_horizon
from src.engine.scorer import load_scoring_weights, score_asset
from src.engine.technicals import load_technicals
from src.models import AssetSnapshot, PriceMetrics


def _fetch_universe_snapshot(
    rec: dict[str, Any],
    data_mode: str,
    cache_dir: Optional[Path] = None,
) -> Optional[AssetSnapshot]:
    symbol = rec["symbol"]
    market = rec["market"]
    asset_cfg = {
        "symbol": symbol,
        "name": rec["company_name"],
        "exchange": rec["exchange"],
        "asset_type": rec["asset_type"],
        "sector": rec["sector"],
        "user_note": "",
    }
    if data_mode == "mock":
        return AssetSnapshot(
            symbol=symbol,
            name=rec["company_name"],
            market=market,
            exchange=rec["exchange"],
            currency=rec["currency"],
            asset_type=rec["asset_type"],
            sector=rec["sector"],
            source="mock:universe_only",
            price=PriceMetrics(),
        )

    kwargs = {"cache_dir": cache_dir} if cache_dir else {}
    cached = read_cached_snapshot(symbol=symbol, market=market, **kwargs)
    if cached is not None:
        return cached

    try:
        snap = (
            fetch_intl_snapshot(asset_cfg)
            if market == "INTL"
            else fetch_vn_snapshot(asset_cfg)
        )
        write_cached_snapshot(snap, **kwargs)
        return snap
    except Exception:
        return None


def run_discovery_scan(
    universe_candidates: list[dict[str, Any]],
    macro: MacroSnapshot,
    news_articles: Optional[list[dict[str, Any]]] = None,
    data_mode: str = "auto",
    max_scan: int = 12,
    cache_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """Scan up to `max_scan` symbols from Market Universe and rank across 3 horizons."""
    batch = universe_candidates[:max_scan]
    weights_cfg = load_scoring_weights()
    industry_list = build_industry_dashboard(macro, universe_candidates, news_articles)
    ind_score_map = {item["sector"]: item["outlook_score"] for item in industry_list}

    def _process(rec: dict[str, Any]) -> Optional[dict[str, Any]]:
        snap = _fetch_universe_snapshot(rec, data_mode=data_mode, cache_dir=cache_dir)
        if snap is None:
            return None
        memo = score_asset(snap, weights_config=weights_cfg)
        tech, _ = load_technicals(
            symbol=snap.symbol,
            market=snap.market,
            currency=snap.currency,
            data_mode=data_mode,
            timeframe="6M",
            **(({"cache_dir": cache_dir}) if cache_dir else {}),
        )
        mh = score_multi_horizon(
            memo=memo,
            macro=macro,
            tech=tech,
            industry_outlook_score=ind_score_map.get(snap.sector or "", 0),
            news_articles=news_articles,
        )
        return {
            "symbol": snap.symbol,
            "name": snap.name,
            "market": snap.market,
            "exchange": snap.exchange,
            "currency": snap.currency,
            "sector": snap.sector or "General",
            "asset_type": snap.asset_type,
            "price": snap.price.current_price,
            "source": snap.source,
            "source_badge": classify_source_badge(snap.source),
            "as_of_date": snap.as_of.strftime("%Y-%m-%d"),
            "short_term_score": mh["short_term_score"],
            "medium_term_score": mh["medium_term_score"],
            "long_term_score": mh["long_term_score"],
            "candidate_tier": mh["candidate_tier"],
            "confidence_level": mh["confidence_level"],
            "risk_level": mh["risk_level"],
            "red_flag_count": len(memo.red_flags),
            "technical_signal": tech.signal_label,
            "volume_ratio_20d": tech.volume_ratio_20d,
            "pattern_flag": tech.pattern_flag,
            "explanation": mh["explanation"],
        }

    evaluated: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for item in pool.map(_process, batch):
            if item is not None:
                evaluated.append(item)

    valid = [e for e in evaluated if e["candidate_tier"] != "Avoid / Insufficient Data"]
    short_top = sorted(
        [e for e in valid if e["short_term_score"] is not None],
        key=lambda x: x["short_term_score"],
        reverse=True,
    )[:5]
    med_top = sorted(
        [e for e in valid if e["medium_term_score"] is not None],
        key=lambda x: x["medium_term_score"],
        reverse=True,
    )[:5]
    long_top = sorted(
        [e for e in valid if e["long_term_score"] is not None],
        key=lambda x: x["long_term_score"],
        reverse=True,
    )[:5]
    emerging = [
        e
        for e in valid
        if (e["volume_ratio_20d"] is not None and e["volume_ratio_20d"] >= 1.4)
        or e["pattern_flag"] == "Breakout"
    ][:6]
    high_risk = [
        e for e in evaluated if e["candidate_tier"] == "High Risk" or e["red_flag_count"] >= 2
    ][:6]
    avoid = [
        e
        for e in evaluated
        if e["candidate_tier"] == "Avoid / Insufficient Data" or e["confidence_level"] == "low"
    ][:6]

    return {
        "scanned_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "scanned_count": len(evaluated),
        "macro_regime": macro.regime,
        "buckets": {
            "Top Short-term Opportunities": short_top,
            "Top Medium-term Opportunities": med_top,
            "Top Long-term Candidates": long_top,
            "Emerging Stocks": emerging,
            "High-risk Stocks": high_risk,
            "Stocks to Avoid / Review": avoid,
        },
        "all_evaluated": evaluated,
    }
