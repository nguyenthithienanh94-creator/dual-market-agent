"""Pure Python Portfolio Simulator (Research & Risk Analytics ONLY — no trading).

Strict currency separation:
- Native market values & unrealized PnL are computed strictly in native currency
  (`VND` block for VN assets, `USD` block for INTL assets).
- Combined allocation weights and display-only total valuation convert via
  `usd_vnd_display_rate` ONLY at the display summary layer with explicit source note.
"""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd

from src.models import ScoredAssetMemo


def simulate_portfolio(
    positions: list[dict[str, Any]],
    memos_by_symbol: dict[str, ScoredAssetMemo],
    ohlcv_by_symbol: Optional[dict[str, pd.DataFrame]] = None,
    usd_vnd_display_rate: float = 25400.0,
) -> dict[str, Any]:
    """Compute allocation, concentration risk (HHI), sector/market split, and correlation."""
    enriched: list[dict[str, Any]] = []
    vn_total_value_vnd = 0.0
    vn_total_cost_vnd = 0.0
    intl_total_value_usd = 0.0
    intl_total_cost_usd = 0.0

    for pos in positions:
        sym = str(pos.get("symbol", "")).strip().upper()
        memo = memos_by_symbol.get(sym)
        if memo is None:
            continue
        s = memo.snapshot
        qty = max(0.0, float(pos.get("quantity", 0.0) or 0.0))
        avg_cost = max(0.0, float(pos.get("avg_cost", 0.0) or 0.0))
        manual_weight = max(0.0, float(pos.get("weight_pct", 0.0) or 0.0))
        current_price = s.price.current_price

        native_value = (qty * current_price) if (qty > 0 and current_price is not None) else None
        native_cost = (qty * avg_cost) if (qty > 0 and avg_cost > 0) else None
        pnl_pct: Optional[float] = None
        if native_value is not None and native_cost is not None and native_cost > 0:
            pnl_pct = round(((native_value - native_cost) / native_cost) * 100.0, 2)

        if s.currency == "VND":
            if native_value is not None:
                vn_total_value_vnd += native_value
            if native_cost is not None:
                vn_total_cost_vnd += native_cost
        else:
            if native_value is not None:
                intl_total_value_usd += native_value
            if native_cost is not None:
                intl_total_cost_usd += native_cost

        display_value_vnd: Optional[float] = None
        if native_value is not None:
            display_value_vnd = (
                native_value if s.currency == "VND" else native_value * usd_vnd_display_rate
            )

        enriched.append(
            {
                "symbol": sym,
                "name": s.name,
                "market": s.market,
                "currency": s.currency,
                "sector": s.sector or "Other",
                "asset_type": s.asset_type,
                "quantity": qty,
                "avg_cost": avg_cost,
                "current_price": current_price,
                "native_value": round(native_value, 2) if native_value is not None else None,
                "native_cost": round(native_cost, 2) if native_cost is not None else None,
                "pnl_pct": pnl_pct,
                "display_value_vnd": round(display_value_vnd, 0) if display_value_vnd is not None else None,
                "manual_weight_pct": manual_weight,
                "effective_weight_pct": 0.0,
                "total_score": memo.total_score,
                "red_flag_count": len(memo.red_flags),
                "confidence_level": memo.data_quality.confidence_level,
            }
        )

    # Determine effective weights: use display_value_vnd if quantities exist, else manual_weight_pct.
    total_display_vnd = sum(
        item["display_value_vnd"] for item in enriched if item["display_value_vnd"] is not None
    )
    total_manual_w = sum(item["manual_weight_pct"] for item in enriched)

    for item in enriched:
        if total_display_vnd > 0 and item["display_value_vnd"] is not None:
            item["effective_weight_pct"] = round(
                (item["display_value_vnd"] / total_display_vnd) * 100.0, 2
            )
        elif total_manual_w > 0:
            item["effective_weight_pct"] = round(
                (item["manual_weight_pct"] / total_manual_w) * 100.0, 2
            )
        elif enriched:
            item["effective_weight_pct"] = round(100.0 / len(enriched), 2)

    # Sector & market breakdown
    by_sector: dict[str, float] = {}
    by_market: dict[str, float] = {"VN": 0.0, "INTL": 0.0}
    for item in enriched:
        w = item["effective_weight_pct"]
        by_sector[item["sector"]] = round(by_sector.get(item["sector"], 0.0) + w, 2)
        by_market[item["market"]] = round(by_market.get(item["market"], 0.0) + w, 2)

    # Concentration risk (HHI on 0-10,000 scale + Top-3 weight)
    sorted_weights = sorted((item["effective_weight_pct"] for item in enriched), reverse=True)
    hhi = round(sum(w * w for w in sorted_weights), 1)
    top3_weight = round(sum(sorted_weights[:3]), 2)
    if hhi >= 3500 or top3_weight >= 80:
        concentration_level = "Cao (tập trung mạnh)"
    elif hhi >= 2000 or top3_weight >= 60:
        concentration_level = "Trung bình"
    else:
        concentration_level = "Thấp (phân bổ tương đối đa dạng)"

    weighted_score = round(
        sum(item["total_score"] * (item["effective_weight_pct"] / 100.0) for item in enriched),
        1,
    ) if enriched else 0.0
    total_red_flags = sum(item["red_flag_count"] for item in enriched)
    high_risk_weight = round(
        sum(item["effective_weight_pct"] for item in enriched if item["red_flag_count"] >= 2),
        2,
    )

    # Optional correlation matrix & simulated indexed performance curve (base=100) from OHLCV
    correlation_matrix: dict[str, dict[str, Optional[float]]] = {}
    simulated_curve: list[dict[str, Any]] = []
    if ohlcv_by_symbol and len(enriched) >= 1:
        closes_map: dict[str, pd.Series] = {}
        weight_map = {item["symbol"]: item["effective_weight_pct"] / 100.0 for item in enriched}
        for item in enriched:
            sym = item["symbol"]
            df = ohlcv_by_symbol.get(sym)
            if df is not None and not df.empty and "Date" in df.columns and "Close" in df.columns:
                ser = df.set_index(pd.to_datetime(df["Date"]))["Close"].dropna()
                if len(ser) >= 10:
                    closes_map[sym] = ser

        if len(closes_map) >= 2:
            aligned = pd.DataFrame(closes_map).ffill().dropna()
            if len(aligned) >= 10:
                returns = aligned.pct_change().dropna()
                corr = returns.corr()
                for s1 in corr.columns:
                    correlation_matrix[s1] = {
                        s2: (round(float(corr.loc[s1, s2]), 2) if pd.notna(corr.loc[s1, s2]) else None)
                        for s2 in corr.columns
                    }
                # Normalized portfolio curve (base = 100)
                active_w = {s: weight_map.get(s, 0.0) for s in aligned.columns}
                w_sum = sum(active_w.values())
                if w_sum > 0:
                    norm_prices = aligned / aligned.iloc[0] * 100.0
                    port_series = sum(norm_prices[s] * (active_w[s] / w_sum) for s in aligned.columns)
                    for dt, val in port_series.tail(90).items():
                        simulated_curve.append({"date": dt.strftime("%Y-%m-%d"), "index": round(float(val), 2)})

    return {
        "positions": enriched,
        "native_totals": {
            "VN": {
                "currency": "VND",
                "total_value": round(vn_total_value_vnd, 0),
                "total_cost": round(vn_total_cost_vnd, 0),
            },
            "INTL": {
                "currency": "USD",
                "total_value": round(intl_total_value_usd, 2),
                "total_cost": round(intl_total_cost_usd, 2),
            },
        },
        "display_summary": {
            "usd_vnd_display_rate": usd_vnd_display_rate,
            "combined_value_vnd": round(total_display_vnd, 0),
            "fx_disclaimer": "Tổng quy đổi VND chỉ dùng cho hiển thị tham khảo; engine không trộn VND và USD.",
        },
        "allocation_by_sector": [
            {"sector": k, "weight_pct": v}
            for k, v in sorted(by_sector.items(), key=lambda x: x[1], reverse=True)
        ],
        "allocation_by_market": [
            {"market": k, "weight_pct": v} for k, v in by_market.items() if v > 0
        ],
        "risk_metrics": {
            "hhi": hhi,
            "top3_weight_pct": top3_weight,
            "concentration_level": concentration_level,
            "weighted_research_score": weighted_score,
            "total_red_flags": total_red_flags,
            "high_risk_weight_pct": high_risk_weight,
        },
        "correlation_matrix": correlation_matrix,
        "simulated_curve": simulated_curve,
    }
