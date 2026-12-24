"""Pure Python Stock & ETF Screener with Valuation Band classification.

Never fabricates missing fields: if a user applies a numeric filter (e.g., max_pe=20),
assets with `pe_ratio=None` do not match that numeric constraint. Valuation bands
(`Undervalued`, `Fairly Valued`, `Overvalued`, `Insufficient Data`) are only assigned
when sufficient data is available.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Optional

from src.connectors.base import classify_source_badge
from src.engine.technicals import TechnicalSummary
from src.models import ScoredAssetMemo


def classify_valuation_band(memo: ScoredAssetMemo) -> str:
    """Classify relative valuation band purely from deterministic metrics."""
    s = memo.snapshot
    if s.asset_type == "stock" and s.fundamentals is not None:
        pe = s.fundamentals.pe_ratio
        pb = s.fundamentals.pb_ratio
        if pe is None and pb is None:
            return "Insufficient Data"
        if pe is not None and pe <= 0:
            return "Overvalued"
        # Reference heuristic band (strictly research-only, not intrinsic fair value)
        pe_band = 0
        count = 0
        if pe is not None:
            count += 1
            if pe < 16.0:
                pe_band -= 1
            elif pe > 32.0:
                pe_band += 1
        if pb is not None and pb > 0:
            count += 1
            if pb < 2.0:
                pe_band -= 1
            elif pb > 8.0:
                pe_band += 1
        if count == 0:
            return "Insufficient Data"
        if pe_band < 0:
            return "Undervalued"
        if pe_band > 0:
            return "Overvalued"
        return "Fairly Valued"

    if s.asset_type == "etf" and s.etf_metrics is not None:
        pe = s.etf_metrics.pe_ratio
        if pe is None or pe <= 0:
            return "Insufficient Data"
        if pe < 18.0:
            return "Undervalued"
        if pe > 28.0:
            return "Overvalued"
        return "Fairly Valued"

    return "Insufficient Data"


def build_screener_row(
    memo: ScoredAssetMemo,
    tech: Optional[TechnicalSummary] = None,
) -> dict[str, Any]:
    """Flatten a `ScoredAssetMemo` + `TechnicalSummary` into a screener record."""
    s = memo.snapshot
    f = s.fundamentals
    e = s.etf_metrics
    p = s.price
    valuation_band = classify_valuation_band(memo)

    above_ma20 = (
        (tech.last_close >= tech.ma20)
        if (tech and tech.last_close is not None and tech.ma20 is not None)
        else None
    )
    above_ma50 = (
        (tech.last_close >= tech.ma50)
        if (tech and tech.last_close is not None and tech.ma50 is not None)
        else None
    )
    volume_surge = (
        (tech.volume_ratio_20d >= 1.5)
        if (tech and tech.volume_ratio_20d is not None)
        else None
    )
    near_52w_high = (
        (memo.computed_metrics.get("drawdown_from_52w_high_pct") is not None
         and memo.computed_metrics["drawdown_from_52w_high_pct"] >= -10.0)
    )
    near_52w_low = (
        (memo.computed_metrics.get("range_position_52w_pct") is not None
         and memo.computed_metrics["range_position_52w_pct"] <= 20.0)
    )

    return {
        "symbol": s.symbol,
        "name": s.name,
        "market": s.market,
        "exchange": s.exchange,
        "currency": s.currency,
        "asset_type": s.asset_type,
        "sector": s.sector or "Other",
        "source": s.source,
        "source_badge": classify_source_badge(s.source),
        "as_of_date": s.as_of.strftime("%Y-%m-%d"),
        "current_price": p.current_price,
        "price_change_1d_pct": p.price_change_1d_pct,
        "return_1y_pct": p.return_1y_pct,
        "market_cap": f.market_cap if f else (e.aum if e else None),
        "pe_ratio": f.pe_ratio if f else (e.pe_ratio if e else None),
        "pb_ratio": f.pb_ratio if f else None,
        "ev_ebitda": f.ev_ebitda if f else None,
        "roe_pct": f.roe_pct if f else None,
        "roa_pct": f.roa_pct if f else None,
        "revenue_growth_yoy_pct": f.revenue_growth_yoy_pct if f else None,
        "eps_growth_yoy_pct": f.eps_growth_yoy_pct if f else None,
        "debt_to_equity": f.debt_to_equity if f else None,
        "current_ratio": f.current_ratio if f else None,
        "free_cash_flow": f.free_cash_flow if f else None,
        "dividend_yield_pct": f.dividend_yield_pct if f else (e.dividend_yield_pct if e else None),
        "expense_ratio_pct": e.expense_ratio_pct if e else None,
        "total_score": memo.total_score,
        "research_status": memo.research_status,
        "confidence_level": memo.data_quality.confidence_level,
        "completeness_ratio": memo.data_quality.completeness_ratio,
        "red_flag_count": len(memo.red_flags),
        "valuation_band": valuation_band,
        "technical_signal": tech.signal_label if tech else "Thiếu dữ liệu",
        "technical_score": tech.technical_score if tech else None,
        "rsi14": tech.rsi14 if tech else None,
        "macd_hist": tech.macd_hist if tech else None,
        "above_ma20": above_ma20,
        "above_ma50": above_ma50,
        "volume_surge": volume_surge,
        "volume_ratio_20d": tech.volume_ratio_20d if tech else None,
        "near_52w_high": near_52w_high,
        "near_52w_low": near_52w_low,
    }


def _check_min(val: Optional[float], bound: Optional[float]) -> bool:
    if bound is None:
        return True
    return val is not None and val >= bound


def _check_max(val: Optional[float], bound: Optional[float]) -> bool:
    if bound is None:
        return True
    return val is not None and val <= bound


def filter_screener_rows(
    rows: list[dict[str, Any]],
    criteria: dict[str, Any],
) -> list[dict[str, Any]]:
    """Apply multi-condition Fundamental, Technical, and Valuation filters."""
    market = criteria.get("market")
    asset_type = criteria.get("asset_type")
    sector = criteria.get("sector")
    search = (criteria.get("search") or "").strip().lower()
    valuation_band = criteria.get("valuation_band")
    above_ma20 = criteria.get("above_ma20")
    above_ma50 = criteria.get("above_ma50")
    volume_surge = criteria.get("volume_surge")
    positive_fcf = criteria.get("positive_fcf")
    macd_bullish = criteria.get("macd_bullish")
    near_52w_high = criteria.get("near_52w_high")
    near_52w_low = criteria.get("near_52w_low")

    filtered: list[dict[str, Any]] = []
    for r in rows:
        if market and market != "All" and r["market"] != market:
            continue
        if asset_type and asset_type != "All" and r["asset_type"] != asset_type:
            continue
        if sector and sector != "All" and r["sector"] != sector:
            continue
        if search and search not in r["symbol"].lower() and search not in r["name"].lower() and search not in r["sector"].lower():
            continue
        if valuation_band and valuation_band != "All" and r["valuation_band"] != valuation_band:
            continue

        if not _check_min(r["pe_ratio"], criteria.get("min_pe")):
            continue
        if not _check_max(r["pe_ratio"], criteria.get("max_pe")):
            continue
        if not _check_max(r["pb_ratio"], criteria.get("max_pb")):
            continue
        if not _check_min(r["roe_pct"], criteria.get("min_roe")):
            continue
        if not _check_min(r["roa_pct"], criteria.get("min_roa")):
            continue
        if not _check_min(r["revenue_growth_yoy_pct"], criteria.get("min_rev_growth")):
            continue
        if not _check_min(r["eps_growth_yoy_pct"], criteria.get("min_eps_growth")):
            continue
        if not _check_max(r["debt_to_equity"], criteria.get("max_de")):
            continue
        if not _check_min(r["current_ratio"], criteria.get("min_current_ratio")):
            continue
        if not _check_min(r["dividend_yield_pct"], criteria.get("min_div_yield")):
            continue
        if not _check_min(r["rsi14"], criteria.get("min_rsi")):
            continue
        if not _check_max(r["rsi14"], criteria.get("max_rsi")):
            continue
        if not _check_min(r["total_score"], criteria.get("min_score")):
            continue
        if not _check_max(r["red_flag_count"], criteria.get("max_red_flags")):
            continue

        if positive_fcf is True and (r["free_cash_flow"] is None or r["free_cash_flow"] <= 0):
            continue
        if above_ma20 is True and r["above_ma20"] is not True:
            continue
        if above_ma50 is True and r["above_ma50"] is not True:
            continue
        if volume_surge is True and r["volume_surge"] is not True:
            continue
        if macd_bullish is True and (r["macd_hist"] is None or r["macd_hist"] <= 0):
            continue
        if near_52w_high is True and not r["near_52w_high"]:
            continue
        if near_52w_low is True and not r["near_52w_low"]:
            continue

        filtered.append(r)

    sort_by = criteria.get("sort_by") or "total_score"
    descending = bool(criteria.get("descending", True))
    filtered.sort(
        key=lambda x: (x.get(sort_by) is None, x.get(sort_by) if x.get(sort_by) is not None else 0),
        reverse=descending,
    )
    return filtered


def export_screener_csv(rows: list[dict[str, Any]]) -> str:
    """Serialize screener rows to UTF-8 CSV."""
    if not rows:
        return ""
    fields = [
        "symbol", "name", "market", "exchange", "currency", "asset_type", "sector",
        "current_price", "total_score", "research_status", "valuation_band",
        "pe_ratio", "pb_ratio", "roe_pct", "debt_to_equity", "rsi14",
        "technical_signal", "red_flag_count", "confidence_level", "source_badge", "as_of_date",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
