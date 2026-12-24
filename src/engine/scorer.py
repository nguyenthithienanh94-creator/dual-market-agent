"""Deterministic 0-100 scoring engine separating stocks and ETFs.

Reads weights and thresholds from `config/scoring_weights.json`, supports optional
custom pillar weight overrides (for the UI weight sandbox), safely ignores missing
(`None`) metrics without fabricating values, and emits a `ScoredAssetMemo`.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from src.engine.metrics import assess_data_quality, compute_derived_metrics
from src.engine.red_flags import detect_red_flags
from src.models import (
    AssetSnapshot,
    PillarScore,
    ResearchStatus,
    ScoredAssetMemo,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WEIGHTS_PATH = PROJECT_ROOT / "config" / "scoring_weights.json"


def load_scoring_weights(path: Path = DEFAULT_WEIGHTS_PATH) -> dict[str, Any]:
    """Load scoring weights and thresholds from JSON configuration."""
    return json.loads(path.read_text(encoding="utf-8"))


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _scale_linear(value: float, worst: float, best: float) -> float:
    """Map `value` linearly onto [0, 100] whether higher or lower is better."""
    if best == worst:
        return 50.0
    ratio = (value - worst) / (best - worst)
    return _clamp(ratio * 100.0)


def _normalize_weights(weights: dict[str, float]) -> dict[str, float]:
    """Normalize pillar weights so they sum to 1.0 (handles zero sum safely)."""
    cleaned = {k: max(0.0, float(v)) for k, v in weights.items()}
    total = sum(cleaned.values())
    if total <= 0:
        n = len(cleaned)
        return {k: (1.0 / n if n > 0 else 0.0) for k in cleaned}
    return {k: v / total for k, v in cleaned.items()}


def _aggregate_metrics(
    entries: list[tuple[str, Optional[float]]],
) -> tuple[float, list[str], list[str]]:
    """Average available metric sub-scores without fabricating missing ones."""
    used: list[str] = []
    missing: list[str] = []
    values: list[float] = []

    for name, score in entries:
        if score is None:
            missing.append(name)
        else:
            used.append(name)
            values.append(score)

    if not values:
        return 0.0, used, missing
    return round(sum(values) / len(values), 2), used, missing


def _score_stock_pillars(
    snapshot: AssetSnapshot,
    computed: dict[str, Optional[float]],
    weights: dict[str, float],
) -> list[PillarScore]:
    f = snapshot.fundamentals
    p = snapshot.price
    assert f is not None

    quality_entries: list[tuple[str, Optional[float]]] = [
        (
            "fundamentals.roe_pct",
            _scale_linear(f.roe_pct, 0.0, 25.0) if f.roe_pct is not None else None,
        ),
        (
            "fundamentals.net_margin_pct",
            _scale_linear(f.net_margin_pct, 0.0, 25.0)
            if f.net_margin_pct is not None
            else None,
        ),
        (
            "fundamentals.revenue_growth_yoy_pct",
            _scale_linear(f.revenue_growth_yoy_pct, -10.0, 25.0)
            if f.revenue_growth_yoy_pct is not None
            else None,
        ),
        (
            "fundamentals.eps_growth_yoy_pct",
            _scale_linear(f.eps_growth_yoy_pct, -10.0, 25.0)
            if f.eps_growth_yoy_pct is not None
            else None,
        ),
    ]

    health_entries: list[tuple[str, Optional[float]]] = [
        (
            "fundamentals.debt_to_equity",
            _scale_linear(f.debt_to_equity, 3.0, 0.2)
            if f.debt_to_equity is not None
            else None,
        ),
        (
            "fundamentals.current_ratio",
            _scale_linear(f.current_ratio, 0.7, 2.0)
            if f.current_ratio is not None
            else None,
        ),
        (
            "computed.fcf_yield_pct",
            _scale_linear(computed["fcf_yield_pct"], 0.0, 5.0)
            if computed.get("fcf_yield_pct") is not None
            else None,
        ),
    ]

    pe_score: Optional[float] = None
    if f.pe_ratio is not None:
        if f.pe_ratio <= 0:
            pe_score = 0.0
        else:
            pe_score = _scale_linear(f.pe_ratio, 55.0, 10.0)

    pb_score: Optional[float] = None
    if f.pb_ratio is not None:
        if f.pb_ratio <= 0:
            pb_score = 0.0
        else:
            pb_score = _scale_linear(f.pb_ratio, 12.0, 1.0)

    valuation_entries: list[tuple[str, Optional[float]]] = [
        ("fundamentals.pe_ratio", pe_score),
        ("fundamentals.pb_ratio", pb_score),
        (
            "fundamentals.dividend_yield_pct",
            _scale_linear(f.dividend_yield_pct, 0.0, 4.0)
            if f.dividend_yield_pct is not None
            else None,
        ),
    ]

    adv_best = 300_000_000_000.0 if snapshot.market == "VN" else 1_000_000_000.0
    adv_worst = 5_000_000_000.0 if snapshot.market == "VN" else 5_000_000.0
    liquidity_entries: list[tuple[str, Optional[float]]] = [
        (
            "price.avg_daily_value",
            _scale_linear(p.avg_daily_value, adv_worst, adv_best)
            if p.avg_daily_value is not None
            else None,
        ),
        (
            "price.beta",
            _scale_linear(abs(p.beta - 1.0), 1.0, 0.0) if p.beta is not None else None,
        ),
        (
            "computed.drawdown_from_52w_high_pct",
            _scale_linear(computed["drawdown_from_52w_high_pct"], -40.0, 0.0)
            if computed.get("drawdown_from_52w_high_pct") is not None
            else None,
        ),
    ]

    raw_pillars = {
        "quality": quality_entries,
        "financial_health": health_entries,
        "valuation": valuation_entries,
        "liquidity_stability": liquidity_entries,
    }

    norm_weights = _normalize_weights(weights)
    results: list[PillarScore] = []
    for pillar_name, entries in raw_pillars.items():
        score, used, missing = _aggregate_metrics(entries)
        w = norm_weights.get(pillar_name, 0.0)
        results.append(
            PillarScore(
                pillar=pillar_name,
                score=score,
                weight=round(w, 4),
                weighted_points=round(score * w, 2),
                metrics_used=used,
                missing_metrics=missing,
            )
        )
    return results


def _score_etf_pillars(
    snapshot: AssetSnapshot,
    weights: dict[str, float],
) -> list[PillarScore]:
    e = snapshot.etf_metrics
    p = snapshot.price
    assert e is not None

    cost_entries: list[tuple[str, Optional[float]]] = [
        (
            "etf_metrics.expense_ratio_pct",
            _scale_linear(e.expense_ratio_pct, 1.00, 0.03)
            if e.expense_ratio_pct is not None
            else None,
        ),
    ]

    aum_best = 10_000_000_000_000.0 if snapshot.market == "VN" else 100_000_000_000.0
    aum_worst = 500_000_000_000.0 if snapshot.market == "VN" else 500_000_000.0
    adv_best = 50_000_000_000.0 if snapshot.market == "VN" else 1_000_000_000.0
    adv_worst = 2_000_000_000.0 if snapshot.market == "VN" else 5_000_000.0

    liquidity_scale_entries: list[tuple[str, Optional[float]]] = [
        (
            "price.avg_daily_value",
            _scale_linear(p.avg_daily_value, adv_worst, adv_best)
            if p.avg_daily_value is not None
            else None,
        ),
        (
            "etf_metrics.aum",
            _scale_linear(e.aum, aum_worst, aum_best) if e.aum is not None else None,
        ),
    ]

    diversification_entries: list[tuple[str, Optional[float]]] = [
        (
            "etf_metrics.holdings_count",
            _scale_linear(float(e.holdings_count), 10.0, 300.0)
            if e.holdings_count is not None
            else None,
        ),
        (
            "etf_metrics.tracking_error_pct",
            _scale_linear(e.tracking_error_pct, 1.50, 0.03)
            if e.tracking_error_pct is not None
            else None,
        ),
    ]

    pe_score: Optional[float] = None
    if e.pe_ratio is not None:
        pe_score = 0.0 if e.pe_ratio <= 0 else _scale_linear(e.pe_ratio, 45.0, 12.0)

    valuation_yield_entries: list[tuple[str, Optional[float]]] = [
        ("etf_metrics.pe_ratio", pe_score),
        (
            "etf_metrics.dividend_yield_pct",
            _scale_linear(e.dividend_yield_pct, 0.0, 3.5)
            if e.dividend_yield_pct is not None
            else None,
        ),
    ]

    raw_pillars = {
        "cost_efficiency": cost_entries,
        "liquidity_scale": liquidity_scale_entries,
        "diversification_tracking": diversification_entries,
        "valuation_yield": valuation_yield_entries,
    }

    norm_weights = _normalize_weights(weights)
    results: list[PillarScore] = []
    for pillar_name, entries in raw_pillars.items():
        score, used, missing = _aggregate_metrics(entries)
        w = norm_weights.get(pillar_name, 0.0)
        results.append(
            PillarScore(
                pillar=pillar_name,
                score=score,
                weight=round(w, 4),
                weighted_points=round(score * w, 2),
                metrics_used=used,
                missing_metrics=missing,
            )
        )
    return results


def _determine_research_status(
    total_score: float,
    completeness_ratio: float,
    status_thresholds: dict[str, Any],
) -> ResearchStatus:
    min_completeness = float(status_thresholds.get("min_completeness_for_rating", 0.50))
    if completeness_ratio < min_completeness:
        return "insufficient_data"

    strong_min = float(status_thresholds.get("strong_watchlist", 75.0))
    monitor_min = float(status_thresholds.get("monitor", 55.0))
    if total_score >= strong_min:
        return "strong_watchlist"
    if total_score >= monitor_min:
        return "monitor"
    return "caution"


def score_asset(
    snapshot: AssetSnapshot,
    weights_config: Optional[dict[str, Any]] = None,
    custom_weights: Optional[dict[str, float]] = None,
) -> ScoredAssetMemo:
    """Compute a complete deterministic `ScoredAssetMemo` for one asset."""
    cfg = weights_config if weights_config is not None else load_scoring_weights()
    computed = compute_derived_metrics(snapshot)
    data_quality = assess_data_quality(snapshot, cfg.get("confidence_rules", {}))
    if snapshot.data_quality.notes:
        merged_notes = list(dict.fromkeys([*data_quality.notes, *snapshot.data_quality.notes]))
        data_quality = data_quality.model_copy(update={"notes": merged_notes})
    red_flags = detect_red_flags(snapshot, computed, cfg)

    if snapshot.asset_type == "stock":
        base_weights = custom_weights or cfg.get("stock_pillar_weights", {})
        pillar_scores = _score_stock_pillars(snapshot, computed, base_weights)
    else:
        base_weights = custom_weights or cfg.get("etf_pillar_weights", {})
        pillar_scores = _score_etf_pillars(snapshot, base_weights)

    # Re-weight across pillars that actually have at least one observed metric
    # so missing entire pillars do not fabricate a 0 score; completeness tracks the gap.
    active_weight_sum = sum(p.weight for p in pillar_scores if p.metrics_used)
    if active_weight_sum > 0:
        total_score = sum(
            p.score * (p.weight / active_weight_sum)
            for p in pillar_scores
            if p.metrics_used
        )
    else:
        total_score = 0.0

    total_score = round(_clamp(total_score), 2)

    research_status = _determine_research_status(
        total_score=total_score,
        completeness_ratio=data_quality.completeness_ratio,
        status_thresholds=cfg.get("research_status_thresholds", {}),
    )

    updated_snapshot = snapshot.model_copy(update={"data_quality": data_quality})

    return ScoredAssetMemo(
        snapshot=updated_snapshot,
        total_score=total_score,
        research_status=research_status,
        pillar_scores=pillar_scores,
        red_flags=red_flags,
        computed_metrics=computed,
        data_quality=data_quality,
        narrative=None,
        scored_at=datetime.now(timezone.utc),
        engine_version=str(cfg.get("engine_version", "0.1.0")),
    )
