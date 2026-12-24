"""Pure Python derived metrics and data-quality assessment.

Zero LLM involvement and zero fabricated values: missing inputs stay `None`,
division-by-zero is guarded safely, and missing required fields are recorded in
`DataQuality.missing_fields` to downgrade `confidence_level`.
"""

from __future__ import annotations

from typing import Any, Optional

from src.models import AssetSnapshot, ConfidenceLevel, DataQuality

STOCK_REQUIRED_FIELDS: tuple[str, ...] = (
    "price.current_price",
    "price.avg_daily_value",
    "price.beta",
    "fundamentals.pe_ratio",
    "fundamentals.pb_ratio",
    "fundamentals.roe_pct",
    "fundamentals.net_margin_pct",
    "fundamentals.revenue_growth_yoy_pct",
    "fundamentals.debt_to_equity",
    "fundamentals.current_ratio",
)

ETF_REQUIRED_FIELDS: tuple[str, ...] = (
    "price.current_price",
    "price.avg_daily_value",
    "etf_metrics.expense_ratio_pct",
    "etf_metrics.aum",
    "etf_metrics.holdings_count",
    "etf_metrics.tracking_error_pct",
    "etf_metrics.dividend_yield_pct",
    "etf_metrics.pe_ratio",
)


def safe_div(numerator: Optional[float], denominator: Optional[float]) -> Optional[float]:
    """Divide two optional floats safely; return None on None or zero denominator."""
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _get_nested_value(snapshot: AssetSnapshot, dotted_path: str) -> Any:
    """Resolve a dotted attribute path on an `AssetSnapshot`."""
    current: Any = snapshot
    for part in dotted_path.split("."):
        if current is None:
            return None
        current = getattr(current, part, None)
    return current


def compute_derived_metrics(snapshot: AssetSnapshot) -> dict[str, Optional[float]]:
    """Compute derived ratios purely in Python without mutating raw inputs."""
    price = snapshot.price
    drawdown_from_52w_high_pct: Optional[float] = None
    ratio_high = safe_div(price.current_price, price.high_52w)
    if ratio_high is not None:
        drawdown_from_52w_high_pct = round((ratio_high - 1.0) * 100.0, 2)

    range_position_52w_pct: Optional[float] = None
    if (
        price.current_price is not None
        and price.high_52w is not None
        and price.low_52w is not None
        and price.high_52w > price.low_52w
    ):
        pos = (price.current_price - price.low_52w) / (price.high_52w - price.low_52w)
        range_position_52w_pct = round(max(0.0, min(1.0, pos)) * 100.0, 2)

    metrics: dict[str, Optional[float]] = {
        "drawdown_from_52w_high_pct": drawdown_from_52w_high_pct,
        "range_position_52w_pct": range_position_52w_pct,
    }

    if snapshot.asset_type == "stock" and snapshot.fundamentals is not None:
        f = snapshot.fundamentals
        earnings_yield_pct: Optional[float] = None
        if f.pe_ratio is not None and f.pe_ratio > 0:
            earnings_yield_pct = round((1.0 / f.pe_ratio) * 100.0, 2)

        fcf_yield_pct: Optional[float] = None
        raw_fcf_yield = safe_div(f.free_cash_flow, f.market_cap)
        if raw_fcf_yield is not None:
            fcf_yield_pct = round(raw_fcf_yield * 100.0, 2)

        peg_ratio: Optional[float] = None
        if (
            f.pe_ratio is not None
            and f.pe_ratio > 0
            and f.eps_growth_yoy_pct is not None
            and f.eps_growth_yoy_pct > 0
        ):
            peg_ratio = round(f.pe_ratio / f.eps_growth_yoy_pct, 2)

        metrics.update(
            {
                "earnings_yield_pct": earnings_yield_pct,
                "fcf_yield_pct": fcf_yield_pct,
                "peg_ratio": peg_ratio,
            }
        )
    elif snapshot.asset_type == "etf" and snapshot.etf_metrics is not None:
        e = snapshot.etf_metrics
        earnings_yield_pct = None
        if e.pe_ratio is not None and e.pe_ratio > 0:
            earnings_yield_pct = round((1.0 / e.pe_ratio) * 100.0, 2)

        annual_fee_per_100m: Optional[float] = None
        if e.expense_ratio_pct is not None:
            annual_fee_per_100m = round((e.expense_ratio_pct / 100.0) * 100.0, 4)

        metrics.update(
            {
                "earnings_yield_pct": earnings_yield_pct,
                "annual_fee_pct": annual_fee_per_100m,
            }
        )

    return metrics


def assess_data_quality(
    snapshot: AssetSnapshot,
    confidence_rules: dict[str, Any],
) -> DataQuality:
    """Measure field completeness and downgrade confidence when data is missing."""
    required_fields = (
        STOCK_REQUIRED_FIELDS if snapshot.asset_type == "stock" else ETF_REQUIRED_FIELDS
    )
    missing_fields = [
        path for path in required_fields if _get_nested_value(snapshot, path) is None
    ]

    total = len(required_fields)
    present = total - len(missing_fields)
    completeness_ratio = round(present / total, 4) if total > 0 else 0.0

    critical_key = (
        "critical_fields_stock"
        if snapshot.asset_type == "stock"
        else "critical_fields_etf"
    )
    critical_fields: list[str] = confidence_rules.get(critical_key, [])
    missing_critical = [
        path for path in critical_fields if _get_nested_value(snapshot, path) is None
    ]

    high_min = float(confidence_rules.get("high_min_completeness", 0.85))
    medium_min = float(confidence_rules.get("medium_min_completeness", 0.60))

    confidence_level: ConfidenceLevel
    if completeness_ratio >= high_min and not missing_critical:
        confidence_level = "high"
    elif completeness_ratio >= medium_min and len(missing_critical) <= 1:
        confidence_level = "medium"
    else:
        confidence_level = "low"

    notes: list[str] = []
    if missing_fields:
        notes.append(
            f"Thiếu {len(missing_fields)}/{total} trường dữ liệu chấm điểm; không tự suy đoán hoặc điền giả."
        )
    if missing_critical:
        notes.append(
            f"Thiếu trường trọng yếu: {', '.join(missing_critical)} — đã hạ độ tin cậy."
        )

    return DataQuality(
        missing_fields=missing_fields,
        completeness_ratio=completeness_ratio,
        confidence_level=confidence_level,
        notes=notes,
    )
