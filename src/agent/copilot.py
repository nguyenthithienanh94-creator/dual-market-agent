"""Grounded AI Copilot chat grounded in watchlist scores, technicals, and macro regime.

Uses `LLM_PROVIDER` (`mock` | `gemini` | `openai`).
When `LLM_PROVIDER=mock`, API key is missing, or the provider call fails,
falls back cleanly to a smart Vietnamese rule-based copilot response.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Optional

from src.engine.macro import MacroSnapshot
from src.engine.technicals import TechnicalSummary
from src.models import DEFAULT_DISCLAIMER, ScoredAssetMemo

_COPILOT_SYSTEM_PROMPT = (
    "Bạn là trợ lý AI Copilot nghiên cứu chứng khoán Việt Nam & Quốc tế cho người mới. "
    "CHỈ dùng đúng số liệu JSON được cung cấp (điểm cơ bản, cờ đỏ, tín hiệu kỹ thuật, vĩ mô). "
    "TUYỆT ĐỐI KHÔNG bịa thêm số liệu cho các trường null, KHÔNG dự đoán giá chắc chắn "
    "và KHÔNG ra lệnh Mua/Bán dứt khoát — luôn trình bày theo dạng góc nhìn tham khảo, "
    "vùng theo dõi, rủi ro và điều kiện sai (invalidation trigger). Trả lời tiếng Việt ngắn gọn, rõ ràng."
)


def _extract_mentioned_symbols(
    question: str,
    available_symbols: list[str],
) -> list[str]:
    upper_q = question.upper()
    tokens = set(re.findall(r"[A-Z0-9]+", upper_q))
    matched = [sym for sym in available_symbols if sym.upper() in tokens]
    return matched


def _build_context_payload(
    memos: list[ScoredAssetMemo],
    technicals_by_symbol: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    focus_symbols: list[str],
) -> dict[str, Any]:
    selected = [m for m in memos if not focus_symbols or m.snapshot.symbol in focus_symbols]
    assets_ctx = []
    for m in selected:
        sym = m.snapshot.symbol
        tech = technicals_by_symbol.get(sym)
        assets_ctx.append(
            {
                "symbol": sym,
                "market": m.snapshot.market,
                "currency": m.snapshot.currency,
                "asset_type": m.snapshot.asset_type,
                "price": m.snapshot.price.current_price,
                "score": m.total_score,
                "research_status": m.research_status,
                "confidence_level": m.data_quality.confidence_level,
                "missing_fields": m.data_quality.missing_fields,
                "red_flags": [rf.title for rf in m.red_flags],
                "technical_signal": tech.signal_label if tech else "Thiếu dữ liệu",
                "ma20": tech.ma20 if tech else None,
                "ma50": tech.ma50 if tech else None,
                "rsi14": tech.rsi14 if tech else None,
                "support_20d": tech.support_20d if tech else None,
                "resistance_20d": tech.resistance_20d if tech else None,
            }
        )
    return {
        "macro_regime": macro.regime,
        "suggested_equity_pct": macro.suggested_equity_pct,
        "suggested_cash_pct": macro.suggested_cash_pct,
        "macro_summary": macro.summary,
        "assets": assets_ctx,
    }


def _format_price(value: Optional[float], currency: str) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.0f} VND" if currency == "VND" else f"${value:,.2f} USD"


def generate_rule_based_reply(
    question: str,
    memos: list[ScoredAssetMemo],
    technicals_by_symbol: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
) -> str:
    """Deterministic Vietnamese copilot answer grounded purely in computed data."""
    by_sym = {m.snapshot.symbol: m for m in memos}
    mentioned = _extract_mentioned_symbols(question, list(by_sym.keys()))

    lines: list[str] = [
        f"**Bối cảnh vĩ mô hiện tại:** Market Regime **{macro.regime}** "
        f"(tỷ trọng tham khảo: cổ phiếu **{macro.suggested_equity_pct}**, tiền mặt **{macro.suggested_cash_pct}**).",
        "",
    ]

    if mentioned:
        lines.append("**Phân tích các mã bạn hỏi (góc nhìn nghiên cứu tham khảo):**")
        for sym in mentioned:
            m = by_sym[sym]
            s = m.snapshot
            tech = technicals_by_symbol.get(sym)
            sig = tech.signal_label if tech else "Thiếu dữ liệu"
            rsi_txt = f"{tech.rsi14:.1f}" if (tech and tech.rsi14 is not None) else "N/A"
            sr_txt = (
                f"{_format_price(tech.support_20d, s.currency)} – {_format_price(tech.resistance_20d, s.currency)}"
                if (tech and tech.support_20d is not None and tech.resistance_20d is not None)
                else "N/A"
            )
            flags_txt = (
                "; ".join(rf.title for rf in m.red_flags)
                if m.red_flags
                else "Chưa có cờ đỏ tự động"
            )

            # Balanced research guidance without buy/sell commands.
            if m.data_quality.confidence_level == "low":
                stance = "Chưa đủ độ tin cậy dữ liệu — ưu tiên bổ sung số liệu còn thiếu trước khi cân nhắc."
            elif m.total_score >= 70 and tech and "Gãy xu hướng" not in sig and "Quá mua" not in sig:
                stance = "Điểm cơ bản khá tốt và kỹ thuật chưa xấu — phù hợp đưa vào diện theo dõi ưu tiên quanh vùng hỗ trợ."
            elif tech and "Gãy xu hướng" in sig:
                stance = "Kỹ thuật đang suy yếu (dưới MA50) — ưu tiên quan sát thêm tín hiệu tạo nền, tránh vội vàng."
            elif m.red_flags:
                stance = "Đang có cờ đỏ rủi ro — nên đọc kỹ phần phản biện và chỉ theo dõi tỷ trọng nhỏ nếu phù hợp."
            else:
                stance = "Trạng thái trung tính — phù hợp theo dõi định kỳ theo kế hoạch cá nhân."

            lines.append(
                f"- **{sym}** (`{s.market}/{s.currency}` — giá `{_format_price(s.price.current_price, s.currency)}`):\n"
                f"  - Điểm cơ bản: **{m.total_score:.1f}/100** (`{m.research_status}`, độ tin cậy: `{m.data_quality.confidence_level}`)\n"
                f"  - Tín hiệu kỹ thuật: **{sig}** (RSI14: `{rsi_txt}` | vùng hỗ trợ–kháng cự 20p: `{sr_txt}`)\n"
                f"  - Cờ đỏ: {flags_txt}\n"
                f"  - Góc nhìn tham khảo: {stance}"
            )
    else:
        top = sorted(memos, key=lambda x: x.total_score, reverse=True)[:3]
        lines.append("**Top 3 mã điểm cơ bản cao nhất hiện tại trong watchlist:**")
        for m in top:
            tech = technicals_by_symbol.get(m.snapshot.symbol)
            sig = tech.signal_label if tech else "Thiếu dữ liệu"
            lines.append(
                f"- **{m.snapshot.symbol}** ({m.snapshot.market}/{m.snapshot.currency}): "
                f"**{m.total_score:.1f}/100** · `{sig}` · `{len(m.red_flags)}` cờ đỏ · tin cậy `{m.data_quality.confidence_level}`."
            )
        lines.append("")
        lines.append(
            "Gợi ý: Bạn có thể hỏi cụ thể tên mã, ví dụ: *\"Hôm nay nên theo dõi HPG, MWG thế nào?\"* "
            "hoặc *\"So sánh rủi ro giữa VOO và QQQ\"*."
        )

    lines.append("")
    lines.append(f"_{DEFAULT_DISCLAIMER}_")
    return "\n".join(lines)


def answer_copilot_question(
    question: str,
    memos: list[ScoredAssetMemo],
    technicals_by_symbol: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    provider: Optional[str] = None,
) -> tuple[str, str]:
    """Return `(answer_markdown, producer_label)` using LLM or rule-based fallback."""
    selected_provider = (provider or os.getenv("LLM_PROVIDER", "mock")).strip().lower()
    mentioned = _extract_mentioned_symbols(question, [m.snapshot.symbol for m in memos])
    context_json = json.dumps(
        _build_context_payload(memos, technicals_by_symbol, macro, mentioned),
        ensure_ascii=False,
        indent=2,
    )
    user_prompt = f"Câu hỏi người dùng: {question}\n\nDữ liệu JSON thực tế:\n{context_json}"

    if selected_provider == "gemini" and os.getenv("GEMINI_API_KEY", "").strip():
        try:
            from google import genai

            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", "").strip())
            resp = client.models.generate_content(
                model=model_name,
                contents=f"{_COPILOT_SYSTEM_PROMPT}\n\n{user_prompt}",
            )
            if resp.text:
                return resp.text.strip(), f"llm:{model_name}"
        except Exception:
            return (
                generate_rule_based_reply(question, memos, technicals_by_symbol, macro),
                "fallback:rule_based_after_gemini_error",
            )

    if selected_provider == "openai" and os.getenv("OPENAI_API_KEY", "").strip():
        try:
            from openai import OpenAI

            model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
            client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "").strip())
            resp = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": _COPILOT_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = (resp.choices[0].message.content or "").strip()
            if content:
                return content, f"llm:{model_name}"
        except Exception:
            return (
                generate_rule_based_reply(question, memos, technicals_by_symbol, macro),
                "fallback:rule_based_after_openai_error",
            )

    return (
        generate_rule_based_reply(question, memos, technicals_by_symbol, macro),
        "fallback:rule_based",
    )
