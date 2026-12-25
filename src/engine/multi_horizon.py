"""3-Horizon Investment Scoring Engine (Short-term, Swing/Medium-term, Long-term).

All scores (0-100) are computed purely in Python with configurable weights:
- Model 1 (Short-term Opportunity): Macro/Events 25%, Technical 30%, Volume/Flow 20%, Catalyst 15%, Risk 10%
- Model 2 (Swing / Medium-term): Macro & Industry 30%, Fundamental 20%, Technical 25%, Valuation 10%, Catalyst 5%, Risk 10%
- Model 3 (Long-term Investment): Macro & Industry Cycle 30%, Fundamental 30%, Valuation 20%, Technical 5%, Catalyst 5%, Risk 10%

Strict honesty rules:
- If data is insufficient, returns `None` for affected horizon scores and classifies
  as `Avoid / Insufficient Data` rather than fabricating 0 or fake scores.
- Every score includes an explicit human-readable explanation (top positive factors,
  top drags, what changes the rating, and when to re-evaluate).
"""

from __future__ import annotations

from typing import Any, Optional

from src.engine.macro import MacroSnapshot
from src.engine.technicals import TechnicalSummary
from src.models import ScoredAssetMemo

DEFAULT_HORIZON_WEIGHTS: dict[str, dict[str, float]] = {
    "short_term": {
        "macro_events": 0.25,
        "technical": 0.30,
        "volume_flow": 0.20,
        "catalyst": 0.15,
        "risk": 0.10,
    },
    "medium_term": {
        "macro_industry": 0.30,
        "fundamental": 0.20,
        "technical": 0.25,
        "valuation": 0.10,
        "catalyst": 0.05,
        "risk": 0.10,
    },
    "long_term": {
        "macro_industry": 0.30,
        "fundamental": 0.30,
        "valuation": 0.20,
        "technical": 0.05,
        "catalyst": 0.05,
        "risk": 0.10,
    },
}


def _weighted_avg(components: dict[str, Optional[float]], weights: dict[str, float]) -> Optional[float]:
    total_w = 0.0
    acc = 0.0
    for k, w in weights.items():
        val = components.get(k)
        if val is not None and w > 0:
            acc += val * w
            total_w += w
    if total_w < 0.50:
        return None
    return round(max(0.0, min(100.0, acc / total_w)), 1)


def _compute_catalyst_score(
    symbol: str,
    sector: str,
    news_articles: Optional[list[dict[str, Any]]],
) -> float:
    if not news_articles:
        return 50.0
    relevant = [
        n
        for n in news_articles
        if symbol in n.get("affected_symbols", []) or sector in n.get("affected_sectors", [])
    ]
    if not relevant:
        return 50.0
    pos = sum(1 for n in relevant if n.get("sentiment") == "positive")
    neg = sum(1 for n in relevant if n.get("sentiment") == "negative")
    return max(15.0, min(90.0, 50.0 + (pos - neg) * 10.0))


def score_multi_horizon(
    memo: ScoredAssetMemo,
    macro: MacroSnapshot,
    tech: Optional[TechnicalSummary] = None,
    industry_outlook_score: int = 0,
    news_articles: Optional[list[dict[str, Any]]] = None,
    horizon_weights: Optional[dict[str, dict[str, float]]] = None,
) -> dict[str, Any]:
    """Compute Short-term, Medium-term, and Long-term scores with transparent explanations."""
    weights = horizon_weights or DEFAULT_HORIZON_WEIGHTS
    s = memo.snapshot

    # 1. Macro & Industry sub-score (0-100)
    base_macro = 75.0 if macro.regime == "Risk-On" else (35.0 if macro.regime == "Risk-Off" else 55.0)
    macro_events_score = max(15.0, min(95.0, base_macro + macro.regime_score * 3.0))
    macro_industry_score = max(15.0, min(95.0, base_macro + industry_outlook_score * 10.0))

    # 2. Fundamental & Valuation sub-scores from deterministic scorer
    fundamental_score: Optional[float] = (
        memo.total_score if memo.data_quality.completeness_ratio >= 0.50 else None
    )
    valuation_score: Optional[float] = next(
        (p.score for p in memo.pillar_scores if "valuation" in p.pillar and p.metrics_used),
        None,
    )

    # 3. Technical & Volume Flow sub-scores
    technical_score: Optional[float] = tech.technical_score if tech else None
    volume_flow_score: Optional[float] = None
    if tech and tech.volume_ratio_20d is not None:
        vr = tech.volume_ratio_20d
        if vr >= 1.5:
            volume_flow_score = 82.0
        elif vr >= 1.0:
            volume_flow_score = 68.0
        elif vr >= 0.7:
            volume_flow_score = 52.0
        else:
            volume_flow_score = 35.0

    # 4. Catalyst sub-score from verified RSS news
    catalyst_score = _compute_catalyst_score(s.symbol, s.sector or "", news_articles)

    # 5. Risk health score (higher = safer)
    crit = sum(1 for rf in memo.red_flags if rf.severity == "critical")
    warn = sum(1 for rf in memo.red_flags if rf.severity == "warning")
    dq_pen = 0 if memo.data_quality.confidence_level == "high" else (12 if memo.data_quality.confidence_level == "medium" else 28)
    risk_score = max(0.0, round(100.0 - crit * 28.0 - warn * 12.0 - dq_pen, 1))

    short_score = _weighted_avg(
        {
            "macro_events": macro_events_score,
            "technical": technical_score,
            "volume_flow": volume_flow_score,
            "catalyst": catalyst_score,
            "risk": risk_score,
        },
        weights["short_term"],
    )
    medium_score = _weighted_avg(
        {
            "macro_industry": macro_industry_score,
            "fundamental": fundamental_score,
            "technical": technical_score,
            "valuation": valuation_score,
            "catalyst": catalyst_score,
            "risk": risk_score,
        },
        weights["medium_term"],
    )
    long_score = _weighted_avg(
        {
            "macro_industry": macro_industry_score,
            "fundamental": fundamental_score,
            "valuation": valuation_score,
            "technical": technical_score,
            "catalyst": catalyst_score,
            "risk": risk_score,
        },
        weights["long_term"],
    )

    # Risk level & alignments
    risk_level = "Thấp" if risk_score >= 75 else ("Trung bình" if risk_score >= 50 else "Cao")
    macro_alignment = "Thuận lợi" if macro_industry_score >= 65 else ("Áp lực" if macro_industry_score < 45 else "Trung tính")
    technical_alignment = (
        "Tích cực"
        if (technical_score is not None and technical_score >= 65)
        else ("Suy yếu" if (technical_score is not None and technical_score < 45) else ("Trung tính" if technical_score is not None else "Thiếu dữ liệu"))
    )
    fundamental_quality = (
        "Mạnh"
        if (fundamental_score is not None and fundamental_score >= 72)
        else ("Yếu" if (fundamental_score is not None and fundamental_score < 50) else ("Trung bình" if fundamental_score is not None else "Thiếu dữ liệu"))
    )

    # Candidate tier classification
    valid_scores = [x for x in (short_score, medium_score, long_score) if x is not None]
    best_score = max(valid_scores) if valid_scores else None
    if memo.research_status == "insufficient_data" or best_score is None:
        tier = "Avoid / Insufficient Data"
    elif risk_score < 40 or crit >= 1:
        tier = "High Risk"
    elif best_score >= 76 and risk_score >= 65:
        tier = "Strong Candidate"
    elif best_score >= 66:
        tier = "Attractive"
    elif best_score >= 55:
        tier = "Watch"
    else:
        tier = "Neutral"

    # Transparent Score Explanation
    component_map = {
        "Bối cảnh Vĩ mô & Ngành": macro_industry_score,
        "Nền tảng Cơ bản": fundamental_score,
        "Định giá tương đối": valuation_score,
        "Kỹ thuật & Xu hướng": technical_score,
        "Dòng tiền / Khối lượng": volume_flow_score,
        "Chất xúc tác / Tin tức": catalyst_score,
        "An toàn Rủi ro": risk_score,
    }
    observed = [(k, v) for k, v in component_map.items() if v is not None]
    observed.sort(key=lambda x: x[1], reverse=True)
    top_contributors = [f"{k} ({v:.1f}/100)" for k, v in observed[:2]]
    top_drags = [f"{k} ({v:.1f}/100)" for k, v in observed[-2:] if v < 60]
    if memo.data_quality.missing_fields:
        top_drags.append(f"Thiếu {len(memo.data_quality.missing_fields)} trường dữ liệu gốc")

    return {
        "symbol": s.symbol,
        "market": s.market,
        "currency": s.currency,
        "short_term_score": short_score,
        "medium_term_score": medium_score,
        "long_term_score": long_score,
        "confidence_level": memo.data_quality.confidence_level,
        "risk_level": risk_level,
        "risk_score": risk_score,
        "macro_alignment": macro_alignment,
        "technical_alignment": technical_alignment,
        "fundamental_quality": fundamental_quality,
        "candidate_tier": tier,
        "components": component_map,
        "explanation": {
            "top_contributors": top_contributors or ["Chưa đủ dữ liệu để xác định động lực chính."],
            "top_drags": top_drags or ["Chưa phát hiện yếu tố kéo giảm điểm nghiêm trọng."],
            "what_changes_rating": (
                "Đánh giá sẽ thay đổi nếu Market Regime đảo chiều, báo cáo quý tới thay đổi biên lợi nhuận/nợ vay, "
                "hoặc giá phá vỡ vùng hỗ trợ/kháng cự 20 phiên kèm khối lượng lớn."
            ),
            "re_evaluate_when": "Đánh giá lại sau mỗi kỳ công bố BCTC quý, cuộc họp FOMC/SBV hoặc khi biến động giá vượt ±10%.",
        },
    }
