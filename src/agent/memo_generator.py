"""Qualitative research narrative generator (LLM + deterministic fallback).

Principle enforced:
- The LLM (if enabled) receives ONLY pre-computed JSON from `ScoredAssetMemo`
  and must NOT invent prices, ratios, buy/sell calls, or price predictions.
- When `LLM_PROVIDER=mock` or the required API key is absent, the generator
  falls back deterministically to a Vietnamese rule-based `ResearchNarrative`.
"""

from __future__ import annotations

import json
import os
from typing import Any

from src.models import (
    DEFAULT_DISCLAIMER,
    ResearchNarrative,
    ScoredAssetMemo,
)

STATUS_LABELS_VI = {
    "strong_watchlist": "Theo dõi ưu tiên (nghiên cứu sâu)",
    "monitor": "Theo dõi thêm",
    "caution": "Thận trọng / cần kiểm tra kỹ rủi ro",
    "insufficient_data": "Thiếu dữ liệu để xếp hạng",
}

CONFIDENCE_LABELS_VI = {
    "high": "cao",
    "medium": "trung bình",
    "low": "thấp",
}

_SYSTEM_PROMPT = (
    "Bạn là trợ lý nghiên cứu chứng khoán (Research Copilot) cho người mới. "
    "CHỈ được đọc dữ liệu JSON đã tính sẵn để viết nhận định, phản biện và điều kiện sai "
    "(invalidation trigger) bằng tiếng Việt dễ hiểu. "
    "TUYỆT ĐỐI KHÔNG khuyến nghị Mua/Bán, KHÔNG dự đoán giá, KHÔNG bịa thêm số liệu "
    "cho các trường bị thiếu (null/missing_fields). "
    "Trả về JSON đúng schema: summary (str), bull_points (list[str]), "
    "bear_counterpoints (list[str]), invalidation_triggers (list[str]), "
    "beginner_questions (list[str])."
)


def _build_prompt_payload(memo: ScoredAssetMemo) -> str:
    """Serialize only pre-computed deterministic fields for LLM grounding."""
    payload: dict[str, Any] = {
        "symbol": memo.snapshot.symbol,
        "name": memo.snapshot.name,
        "market": memo.snapshot.market,
        "exchange": memo.snapshot.exchange,
        "currency": memo.snapshot.currency,
        "asset_type": memo.snapshot.asset_type,
        "sector": memo.snapshot.sector,
        "total_score": memo.total_score,
        "research_status": memo.research_status,
        "pillar_scores": [p.model_dump() for p in memo.pillar_scores],
        "red_flags": [rf.model_dump() for rf in memo.red_flags],
        "computed_metrics": memo.computed_metrics,
        "data_quality": memo.data_quality.model_dump(),
        "price": memo.snapshot.price.model_dump(),
        "fundamentals": (
            memo.snapshot.fundamentals.model_dump()
            if memo.snapshot.fundamentals is not None
            else None
        ),
        "etf_metrics": (
            memo.snapshot.etf_metrics.model_dump()
            if memo.snapshot.etf_metrics is not None
            else None
        ),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def generate_rule_based_narrative(memo: ScoredAssetMemo) -> ResearchNarrative:
    """Deterministic Vietnamese fallback memo strictly grounded in computed data."""
    snap = memo.snapshot
    dq = memo.data_quality
    status_vi = STATUS_LABELS_VI.get(memo.research_status, memo.research_status)
    conf_vi = CONFIDENCE_LABELS_VI.get(dq.confidence_level, dq.confidence_level)

    summary = (
        f"{snap.symbol} ({snap.name} — {snap.market}/{snap.exchange}, {snap.currency}) "
        f"đạt {memo.total_score:.1f}/100 điểm nghiên cứu, trạng thái '{status_vi}'. "
        f"Độ tin cậy dữ liệu ở mức {conf_vi} "
        f"(hoàn thiện {dq.completeness_ratio * 100:.0f}%, "
        f"{len(memo.red_flags)} cờ đỏ)."
    )

    bull_points: list[str] = []
    bear_counterpoints: list[str] = []
    invalidation_triggers: list[str] = []
    beginner_questions: list[str] = []

    strong_pillars = sorted(
        [p for p in memo.pillar_scores if p.metrics_used and p.score >= 70.0],
        key=lambda x: x.score,
        reverse=True,
    )
    weak_pillars = sorted(
        [p for p in memo.pillar_scores if p.metrics_used and p.score < 55.0],
        key=lambda x: x.score,
    )

    for p in strong_pillars[:2]:
        bull_points.append(
            f"Trụ cột '{p.pillar}' nổi bật với {p.score:.1f}/100 điểm (trọng số {p.weight * 100:.0f}%)."
        )

    if snap.asset_type == "stock" and snap.fundamentals is not None:
        f = snap.fundamentals
        if f.roe_pct is not None and f.roe_pct >= 18.0:
            bull_points.append(f"ROE đạt {f.roe_pct:.1f}%, cho thấy hiệu quả sử dụng vốn tốt.")
        if f.revenue_growth_yoy_pct is not None and f.revenue_growth_yoy_pct >= 12.0:
            bull_points.append(f"Doanh thu tăng trưởng YoY {f.revenue_growth_yoy_pct:.1f}%.")
        invalidation_triggers.append(
            "Luận điểm cần xem lại nếu tăng trưởng doanh thu/EPS suy yếu liên tiếp 2 quý hoặc biên lợi nhuận giảm mạnh."
        )
        invalidation_triggers.append(
            "Kiểm tra lại giả định nếu tỷ lệ nợ vay (Debt/Equity) vượt ngưỡng an toàn của ngành."
        )
        beginner_questions.append(
            f"Lợi thế cạnh tranh chính giúp {snap.symbol} duy trì biên lợi nhuận hiện tại là gì?"
        )
        beginner_questions.append(
            f"Định giá P/E hiện tại của {snap.symbol} so với trung bình ngành và 3 năm gần nhất ra sao?"
        )
    elif snap.asset_type == "etf" and snap.etf_metrics is not None:
        e = snap.etf_metrics
        if e.expense_ratio_pct is not None and e.expense_ratio_pct <= 0.25:
            bull_points.append(
                f"Phí quản lý thấp ({e.expense_ratio_pct:.2f}%/năm), phù hợp cho theo dõi dài hạn."
            )
        if e.holdings_count is not None and e.holdings_count >= 100:
            bull_points.append(
                f"Độ đa dạng hóa cao với {e.holdings_count} mã trong danh mục ETF."
            )
        invalidation_triggers.append(
            "Xem lại vai trò ETF nếu sai lệch mô phỏng (tracking error) tăng cao kéo dài hoặc thanh khoản suy giảm mạnh."
        )
        beginner_questions.append(
            f"Chỉ số tham chiếu của {snap.symbol} có bị tập trung quá mức vào một vài cổ phiếu/ngành không?"
        )
        beginner_questions.append(
            f"Phí quản lý và chênh lệch giá mua-bán (spread) ảnh hưởng thế nào nếu nắm giữ dài hạn?"
        )

    if not bull_points:
        bull_points.append(
            "Chưa có trụ cột nào vượt ngưỡng 70 điểm; nên ưu tiên đọc báo cáo gốc trước khi kết luận."
        )

    for p in weak_pillars[:2]:
        bear_counterpoints.append(
            f"Trụ cột '{p.pillar}' còn yếu ({p.score:.1f}/100 điểm), cần kiểm tra nguyên nhân cụ thể."
        )

    for rf in memo.red_flags:
        severity_tag = "NGHIÊM TRỌNG" if rf.severity == "critical" else "Lưu ý"
        bear_counterpoints.append(f"[{severity_tag}] {rf.title}: {rf.explanation}")

    if dq.missing_fields:
        bear_counterpoints.append(
            f"Thiếu {len(dq.missing_fields)} trường dữ liệu ({', '.join(dq.missing_fields[:4])}) — không thể kết luận chắc chắn."
        )
        invalidation_triggers.append(
            "Chỉ cập nhật đánh giá đầy đủ sau khi bổ sung các trường dữ liệu trọng yếu còn thiếu."
        )

    if not bear_counterpoints:
        bear_counterpoints.append(
            "Hiện chưa kích hoạt cờ đỏ tự động; tuy nhiên vẫn cần kiểm tra rủi ro vĩ mô và chu kỳ ngành."
        )

    return ResearchNarrative(
        summary=summary,
        bull_points=bull_points,
        bear_counterpoints=bear_counterpoints,
        invalidation_triggers=invalidation_triggers,
        beginner_questions=beginner_questions,
        disclaimer=DEFAULT_DISCLAIMER,
        generated_by="fallback:rule_based",
    )


def _try_gemini_narrative(memo: ScoredAssetMemo) -> ResearchNarrative:
    from google import genai
    from google.genai import types

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    if not api_key:
        raise ValueError("Missing GEMINI_API_KEY")

    client = genai.Client(api_key=api_key)
    prompt = f"{_SYSTEM_PROMPT}\n\nDữ liệu JSON đã tính sẵn:\n{_build_prompt_payload(memo)}"
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    raw = json.loads(response.text)
    return ResearchNarrative(
        summary=str(raw["summary"]),
        bull_points=[str(x) for x in raw.get("bull_points", [])],
        bear_counterpoints=[str(x) for x in raw.get("bear_counterpoints", [])],
        invalidation_triggers=[str(x) for x in raw.get("invalidation_triggers", [])],
        beginner_questions=[str(x) for x in raw.get("beginner_questions", [])],
        disclaimer=DEFAULT_DISCLAIMER,
        generated_by=f"llm:{model_name}",
    )


def _try_openai_narrative(memo: ScoredAssetMemo) -> ResearchNarrative:
    from openai import OpenAI

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    if not api_key:
        raise ValueError("Missing OPENAI_API_KEY")

    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=model_name,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_prompt_payload(memo)},
        ],
    )
    content = response.choices[0].message.content or "{}"
    raw = json.loads(content)
    return ResearchNarrative(
        summary=str(raw["summary"]),
        bull_points=[str(x) for x in raw.get("bull_points", [])],
        bear_counterpoints=[str(x) for x in raw.get("bear_counterpoints", [])],
        invalidation_triggers=[str(x) for x in raw.get("invalidation_triggers", [])],
        beginner_questions=[str(x) for x in raw.get("beginner_questions", [])],
        disclaimer=DEFAULT_DISCLAIMER,
        generated_by=f"llm:{model_name}",
    )


def generate_narrative(
    memo: ScoredAssetMemo,
    provider: str | None = None,
) -> ResearchNarrative:
    """Generate `ResearchNarrative` via configured LLM or safe rule-based fallback."""
    selected = (provider or os.getenv("LLM_PROVIDER", "mock")).strip().lower()

    if selected == "gemini" and os.getenv("GEMINI_API_KEY", "").strip():
        try:
            return _try_gemini_narrative(memo)
        except Exception:
            fallback = generate_rule_based_narrative(memo)
            return fallback.model_copy(
                update={"generated_by": "fallback:rule_based_after_gemini_error"}
            )

    if selected == "openai" and os.getenv("OPENAI_API_KEY", "").strip():
        try:
            return _try_openai_narrative(memo)
        except Exception:
            fallback = generate_rule_based_narrative(memo)
            return fallback.model_copy(
                update={"generated_by": "fallback:rule_based_after_openai_error"}
            )

    return generate_rule_based_narrative(memo)


def attach_narrative(
    memo: ScoredAssetMemo,
    provider: str | None = None,
) -> ScoredAssetMemo:
    """Return a copy of `ScoredAssetMemo` with `narrative` populated."""
    narrative = generate_narrative(memo, provider=provider)
    return memo.model_copy(update={"narrative": narrative})
