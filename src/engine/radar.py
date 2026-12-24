"""Daily Research & Opportunity Radar — pure Python 6-group classifier.

Groups every watchlist asset deterministically into:
1. `strong_fundamentals` — Strong Fundamentals
2. `technical_momentum` — Technical Momentum
3. `potential_recovery` — Potential Recovery
4. `attractive_valuation` — Attractive Valuation
5. `high_risk_caution` — High Risk / Caution
6. `insufficient_data` — Insufficient Data

Produces complete 9-field Research Cards without fabricating values or making
certain price predictions.
"""

from __future__ import annotations

from typing import Any, Optional

from src.connectors.base import classify_source_badge
from src.engine.macro import MacroSnapshot
from src.engine.screener import classify_valuation_band
from src.engine.technicals import SIGNAL_BREAKDOWN, SIGNAL_OVERSOLD, TechnicalSummary
from src.models import ScoredAssetMemo

RADAR_GROUPS: list[dict[str, str]] = [
    {
        "key": "strong_fundamentals",
        "title": "Strong Fundamentals",
        "subtitle": "Nền tảng cơ bản khỏe, điểm cao và ít cờ đỏ rủi ro.",
    },
    {
        "key": "technical_momentum",
        "title": "Technical Momentum",
        "subtitle": "Đang giữ cấu trúc xu hướng trên MA50 kèm động lượng/dòng tiền tích cực.",
    },
    {
        "key": "potential_recovery",
        "title": "Potential Recovery",
        "subtitle": "Đang chiết khấu sâu từ đỉnh 52 tuần hoặc RSI thấp, cần theo dõi tín hiệu tạo đáy.",
    },
    {
        "key": "attractive_valuation",
        "title": "Attractive Valuation",
        "subtitle": "Định giá tương đối dễ chịu hơn mặt bằng tham chiếu (P/E, P/B).",
    },
    {
        "key": "high_risk_caution",
        "title": "High Risk / Caution",
        "subtitle": "Có nhiều cờ đỏ, biến động cao hoặc xu hướng kỹ thuật đang suy yếu.",
    },
    {
        "key": "insufficient_data",
        "title": "Insufficient Data",
        "subtitle": "Thiếu nhiều dữ liệu trọng yếu — cần bổ sung báo cáo gốc trước khi kết luận.",
    },
]


def _fmt_price(value: Optional[float], currency: str) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.0f} VND" if currency == "VND" else f"${value:,.2f} USD"


def build_opportunity_radar(
    memos: list[ScoredAssetMemo],
    technicals_by_symbol: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
) -> dict[str, Any]:
    """Group all assets into the 6 Opportunity Radar buckets with full Research Cards."""
    buckets: dict[str, list[dict[str, Any]]] = {g["key"]: [] for g in RADAR_GROUPS}

    for memo in sorted(memos, key=lambda x: x.total_score, reverse=True):
        s = memo.snapshot
        tech = technicals_by_symbol.get(s.symbol)
        val_band = classify_valuation_band(memo)
        dd_52w = memo.computed_metrics.get("drawdown_from_52w_high_pct")
        crit_flags = [rf for rf in memo.red_flags if rf.severity == "critical"]

        # Deterministic assignment into primary + secondary relevant groups
        reasons: list[tuple[str, str]] = []
        if memo.research_status == "insufficient_data" or memo.data_quality.confidence_level == "low":
            reasons.append(
                (
                    "insufficient_data",
                    f"Thiếu {len(memo.data_quality.missing_fields)} trường chấm điểm "
                    f"(hoàn thiện {memo.data_quality.completeness_ratio * 100:.0f}%, độ tin cậy {memo.data_quality.confidence_level}).",
                )
            )
        else:
            if memo.total_score >= 70.0 and len(crit_flags) == 0:
                reasons.append(
                    (
                        "strong_fundamentals",
                        f"Điểm nghiên cứu đạt {memo.total_score:.1f}/100 với 0 cờ đỏ nghiêm trọng.",
                    )
                )

            if (
                tech is not None
                and tech.last_close is not None
                and tech.ma50 is not None
                and tech.last_close >= tech.ma50
                and (tech.macd_hist is None or tech.macd_hist >= 0)
                and (tech.rsi14 is None or 48.0 <= tech.rsi14 <= 70.0)
            ):
                reasons.append(
                    (
                        "technical_momentum",
                        f"Giá giữ trên MA50 ({_fmt_price(tech.ma50, s.currency)}), tín hiệu '{tech.signal_label}'.",
                    )
                )

            if (
                (tech is not None and tech.signal_label == SIGNAL_OVERSOLD)
                or (dd_52w is not None and dd_52w <= -18.0 and memo.total_score >= 55.0)
            ):
                reasons.append(
                    (
                        "potential_recovery",
                        f"Đang điều chỉnh {abs(dd_52w):.1f}% từ đỉnh 52 tuần hoặc RSI thấp, trong khi nền tảng đạt {memo.total_score:.1f}/100."
                        if dd_52w is not None
                        else "RSI(14) ở vùng quá bán — cần theo dõi dấu hiệu cân bằng cung cầu.",
                    )
                )

            if val_band == "Undervalued":
                reasons.append(
                    (
                        "attractive_valuation",
                        "Định giá P/E và/hoặc P/B nằm ở vùng thấp tương đối so với ngưỡng tham chiếu.",
                    )
                )

            if (
                len(memo.red_flags) >= 2
                or len(crit_flags) >= 1
                or memo.research_status == "caution"
                or (tech is not None and tech.signal_label == SIGNAL_BREAKDOWN)
            ):
                reasons.append(
                    (
                        "high_risk_caution",
                        f"Có {len(memo.red_flags)} cờ đỏ rủi ro và/hoặc tín hiệu kỹ thuật suy yếu ({tech.signal_label if tech else 'N/A'}).",
                    )
                )

        if not reasons:
            reasons.append(
                (
                    "strong_fundamentals" if memo.total_score >= 60.0 else "high_risk_caution",
                    f"Điểm tổng hợp {memo.total_score:.1f}/100 ở trạng thái '{memo.research_status}'.",
                )
            )

        # Build reusable Research Card
        positives = [
            f"Trụ cột {p.pillar}: {p.score:.1f}/100"
            for p in sorted(memo.pillar_scores, key=lambda x: x.score, reverse=True)[:2]
            if p.metrics_used and p.score >= 65.0
        ]
        if not positives:
            positives.append("Chưa có trụ cột nổi bật trên 65 điểm — cần đối chiếu báo cáo tài chính gốc.")

        negatives = [f"{rf.title}: {rf.explanation}" for rf in memo.red_flags[:3]]
        if memo.data_quality.missing_fields:
            negatives.append(
                f"Thiếu {len(memo.data_quality.missing_fields)} trường dữ liệu ({', '.join(memo.data_quality.missing_fields[:3])})."
            )
        if not negatives:
            negatives.append("Chưa phát hiện cờ đỏ tự động; vẫn cần theo dõi rủi ro ngành và vĩ mô.")

        watch_zone = (
            f"Hỗ trợ {_fmt_price(tech.support_20d, s.currency)} – Kháng cự {_fmt_price(tech.resistance_20d, s.currency)}"
            if (tech and tech.support_20d is not None and tech.resistance_20d is not None)
            else "Chưa đủ dữ liệu OHLCV để xác định vùng giá 20 phiên."
        )
        invalidation = (
            f"Đóng cửa dưới hỗ trợ {_fmt_price(tech.support_20d, s.currency)} kèm khối lượng lớn, hoặc phát sinh cờ đỏ cơ bản mới."
            if (tech and tech.support_20d is not None)
            else "Luận điểm mất hiệu lực nếu kết quả kinh doanh suy yếu liên tiếp 2 quý hoặc đòn bẩy nợ vượt ngưỡng an toàn."
        )
        watch_next = [
            f"Bối cảnh vĩ mô hiện tại: {macro.regime} (tỷ trọng cổ phiếu tham khảo {macro.suggested_equity_pct}).",
            "Theo dõi báo cáo kết quả kinh doanh quý gần nhất và diễn biến khối lượng quanh vùng hỗ trợ/kháng cự.",
        ]

        for group_key, reason in reasons:
            buckets[group_key].append(
                {
                    "symbol": s.symbol,
                    "name": s.name,
                    "market": s.market,
                    "exchange": s.exchange,
                    "currency": s.currency,
                    "asset_type": s.asset_type,
                    "sector": s.sector or "General",
                    "current_price": s.price.current_price,
                    "total_score": memo.total_score,
                    "research_status": memo.research_status,
                    "confidence_level": memo.data_quality.confidence_level,
                    "source_badge": classify_source_badge(s.source),
                    "as_of_date": s.as_of.strftime("%Y-%m-%d"),
                    "why_selected": reason,
                    "positives": positives,
                    "negatives": negatives,
                    "technical_signal": tech.signal_label if tech else "Thiếu dữ liệu",
                    "valuation_band": val_band,
                    "risk_count": len(memo.red_flags),
                    "watch_zone": watch_zone,
                    "invalidation_trigger": invalidation,
                    "watch_next": watch_next,
                }
            )

    return {
        "macro_regime": macro.regime,
        "groups": [
            {
                **g,
                "count": len(buckets[g["key"]]),
                "cards": buckets[g["key"]],
            }
            for g in RADAR_GROUPS
        ],
    }
