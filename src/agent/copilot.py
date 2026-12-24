"""Grounded 3-mode AI Research Copilot (Research / Beginner / Challenge).

Enforces strict guardrails:
- LLM NEVER computes scores or fabricates missing metrics.
- Reads ONLY pre-computed JSON from Python engines.
- Separates Facts, Analysis, and Assumptions & Data Gaps clearly.
- Supports 3 modes:
  1. `research`: deep analytical synthesis grounded in fundamental/technical/macro JSON.
  2. `beginner`: plain Vietnamese explanations of terms + practical analogies.
  3. `challenge`: devil's advocate critiquing the thesis and highlighting invalidation triggers.
- Falls back deterministically when `LLM_PROVIDER=mock` or API key is missing.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Literal, Optional

from src.engine.macro import MacroSnapshot
from src.engine.screener import classify_valuation_band
from src.engine.technicals import TechnicalSummary
from src.models import DEFAULT_DISCLAIMER, ScoredAssetMemo

CopilotMode = Literal["research", "beginner", "challenge"]

_MODE_INSTRUCTIONS: dict[str, str] = {
    "research": (
        "Chế độ RESEARCH MODE: Phân tích chuyên sâu, súc tích, kết hợp điểm cơ bản, "
        "định giá tương đối, tín hiệu kỹ thuật và bối cảnh vĩ mô."
    ),
    "beginner": (
        "Chế độ BEGINNER MODE: Giải thích bằng tiếng Việt đơn giản dễ hiểu cho người mới, "
        "giải nghĩa các thuật ngữ như P/E, P/B, ROE, RSI, MA50 kèm ví dụ gần gũi."
    ),
    "challenge": (
        "Chế độ CHALLENGE MODE (Phản biện): Đóng vai nhà phân tích phản biện, "
        "tập trung tìm điểm yếu, cờ đỏ, rủi ro định giá, dữ liệu thiếu và các điều kiện khiến luận điểm sai."
    ),
}

_BASE_SYSTEM_PROMPT = (
    "Bạn là AI Research Copilot cho nền tảng nghiên cứu chứng khoán Việt Nam & Quốc tế. "
    "CHỈ sử dụng số liệu trong JSON được cung cấp. TUYỆT ĐỐI KHÔNG tự tính lại điểm số, "
    "KHÔNG bịa giá/P/E/ROE cho trường null, KHÔNG dự đoán giá chắc chắn và KHÔNG ra lệnh Mua/Bán. "
    "Nếu thiếu dữ liệu phải nói rõ không có dữ liệu. "
    "Luôn trình bày rõ 3 mục: **1. Facts (Dữ liệu thực tế)**, **2. Analysis (Phân tích)**, "
    "**3. Assumptions & Gaps (Giả định, rủi ro & dữ liệu thiếu)**."
)


def _extract_mentioned_symbols(
    question: str,
    available_symbols: list[str],
) -> list[str]:
    upper_q = question.upper()
    tokens = set(re.findall(r"[A-Z0-9]+", upper_q))
    return [sym for sym in available_symbols if sym.upper() in tokens]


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
        f = m.snapshot.fundamentals
        e = m.snapshot.etf_metrics
        assets_ctx.append(
            {
                "symbol": sym,
                "name": m.snapshot.name,
                "market": m.snapshot.market,
                "currency": m.snapshot.currency,
                "asset_type": m.snapshot.asset_type,
                "sector": m.snapshot.sector,
                "price": m.snapshot.price.current_price,
                "score": m.total_score,
                "research_status": m.research_status,
                "valuation_band": classify_valuation_band(m),
                "confidence_level": m.data_quality.confidence_level,
                "completeness_ratio": m.data_quality.completeness_ratio,
                "missing_fields": m.data_quality.missing_fields,
                "red_flags": [{"title": rf.title, "severity": rf.severity} for rf in m.red_flags],
                "pe_ratio": f.pe_ratio if f else (e.pe_ratio if e else None),
                "pb_ratio": f.pb_ratio if f else None,
                "roe_pct": f.roe_pct if f else None,
                "debt_to_equity": f.debt_to_equity if f else None,
                "expense_ratio_pct": e.expense_ratio_pct if e else None,
                "technical_signal": tech.signal_label if tech else "Thiếu dữ liệu",
                "ma20": tech.ma20 if tech else None,
                "ma50": tech.ma50 if tech else None,
                "ma200": tech.ma200 if tech else None,
                "rsi14": tech.rsi14 if tech else None,
                "macd_hist": tech.macd_hist if tech else None,
                "support_20d": tech.support_20d if tech else None,
                "resistance_20d": tech.resistance_20d if tech else None,
            }
        )
    return {
        "macro_regime": macro.regime,
        "suggested_equity_pct": macro.suggested_equity_pct,
        "suggested_cash_pct": macro.suggested_cash_pct,
        "macro_summary": macro.summary,
        "supporting_factors": macro.supporting_factors,
        "pressure_factors": macro.pressure_factors,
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
    mode: CopilotMode = "research",
) -> str:
    """Deterministic Vietnamese copilot answer for Research, Beginner, or Challenge mode."""
    by_sym = {m.snapshot.symbol: m for m in memos}
    mentioned = _extract_mentioned_symbols(question, list(by_sym.keys()))
    q_lower = question.lower()

    # Educational shortcut in Beginner Mode for conceptual questions without symbols.
    if mode == "beginner" and not mentioned and any(
        k in q_lower for k in ("p/e", "pe", "p/b", "pb", "roe", "rsi", "macd", "lãi suất")
    ):
        return (
            "### 1. Facts (Khái niệm cốt lõi)\n"
            "- **P/E**: Giá cổ phiếu chia cho lợi nhuận mỗi cổ phiếu (EPS). P/E cao nghĩa là thị trường kỳ vọng tăng trưởng cao, nhưng biên an toàn mỏng hơn.\n"
            "- **P/B**: Giá cổ phiếu chia cho giá trị sổ sách (rất quan trọng với ngân hàng như VCB).\n"
            "- **ROE**: Hiệu quả sinh lời trên vốn chủ sở hữu (trên 15% thường là doanh nghiệp dùng vốn tốt).\n"
            "- **RSI(14) & MACD**: Chỉ báo động lượng kỹ thuật (RSI > 70 quá mua, < 30 quá bán; MACD > 0 cho thấy đà tăng chiếm ưu thế).\n"
            "- **Lãi suất Mỹ (US10Y / Fed)**: Khi lãi suất Mỹ tăng mạnh, đồng USD (DXY) thường mạnh lên, tạo áp lực lên tỷ giá VND và mặt bằng định giá cổ phiếu.\n\n"
            "### 2. Analysis (Cách áp dụng khi xem app)\n"
            "- Không bao giờ chỉ nhìn 1 chỉ số đơn lẻ (ví dụ P/E rẻ nhưng doanh thu giảm và nợ vay cao).\n"
            "- Hãy kết hợp cả **Điểm cơ bản**, **Cờ đỏ rủi ro** và **Bối cảnh vĩ mô (Market Regime)**.\n\n"
            "### 3. Assumptions & Gaps\n"
            "- Các ngưỡng trên là quy tắc tham khảo phổ biến, có thể khác nhau giữa từng ngành (ví dụ ngân hàng có cơ cấu nợ khác doanh nghiệp sản xuất).\n\n"
            f"_{DEFAULT_DISCLAIMER}_"
        )

    targets = [by_sym[s] for s in mentioned] if mentioned else sorted(memos, key=lambda x: x.total_score, reverse=True)[:3]

    facts: list[str] = [
        f"Bối cảnh vĩ mô: **Market Regime = {macro.regime}** (tỷ trọng cổ phiếu tham khảo `{macro.suggested_equity_pct}`, tiền mặt `{macro.suggested_cash_pct}`).",
    ]
    analysis: list[str] = []
    assumptions: list[str] = []

    for m in targets:
        s = m.snapshot
        tech = technicals_by_symbol.get(s.symbol)
        sig = tech.signal_label if tech else "Thiếu dữ liệu"
        rsi_txt = f"{tech.rsi14:.1f}" if (tech and tech.rsi14 is not None) else "N/A"
        val_band = classify_valuation_band(m)
        sr_txt = (
            f"{_format_price(tech.support_20d, s.currency)} – {_format_price(tech.resistance_20d, s.currency)}"
            if (tech and tech.support_20d is not None and tech.resistance_20d is not None)
            else "Chưa có dữ liệu OHLCV"
        )
        facts.append(
            f"**{s.symbol}** ({s.market}/{s.currency}, nguồn `{s.source}`): "
            f"Giá `{_format_price(s.price.current_price, s.currency)}` · "
            f"Điểm **{m.total_score:.1f}/100** (`{m.research_status}`) · "
            f"Định giá `{val_band}` · Kỹ thuật `{sig}` (RSI14: `{rsi_txt}`) · "
            f"`{len(m.red_flags)}` cờ đỏ · Độ tin cậy `{m.data_quality.confidence_level}`."
        )

        if mode == "challenge":
            flags_str = (
                "; ".join(f"{rf.title} ({rf.severity})" for rf in m.red_flags)
                if m.red_flags
                else "chưa có cờ đỏ tự động nhưng vẫn tiềm ẩn rủi ro chu kỳ/định giá"
            )
            analysis.append(
                f"**Phản biện {s.symbol}**: Điểm yếu cần kiểm tra gồm {flags_str}. "
                f"Vùng hỗ trợ–kháng cự 20 phiên: `{sr_txt}`. Nếu giá đóng cửa thủng hỗ trợ hoặc lợi nhuận quý tới chững lại, luận điểm tích cực hiện tại sẽ mất hiệu lực."
            )
        elif mode == "beginner":
            analysis.append(
                f"**Giải thích dễ hiểu cho {s.symbol}**: Hệ thống chấm **{m.total_score:.1f}/100** dựa trên sức khỏe tài chính, hiệu quả sinh lời, định giá (`{val_band}`) và thanh khoản. "
                f"Về biểu đồ, mã đang ở trạng thái **{sig}** (vùng giá tham chiếu 20 phiên: `{sr_txt}`)."
            )
        else:
            analysis.append(
                f"**{s.symbol}**: Đạt **{m.total_score:.1f}/100** (`{val_band}`), kỹ thuật `{sig}` với vùng 20 phiên `{sr_txt}`. "
                f"{'Có ' + str(len(m.red_flags)) + ' cờ đỏ cần rà soát trước khi nâng ưu tiên.' if m.red_flags else 'Chưa kích hoạt cờ đỏ tự động, phù hợp đưa vào danh sách theo dõi sâu.'}"
            )

        if m.data_quality.missing_fields:
            assumptions.append(
                f"**{s.symbol}** đang thiếu {len(m.data_quality.missing_fields)} trường (`{', '.join(m.data_quality.missing_fields[:4])}`) — hệ thống giữ nguyên `None` và hạ độ tin cậy xuống `{m.data_quality.confidence_level}`."
            )

    if not assumptions:
        assumptions.append(
            "Dữ liệu đầu vào phản ánh trạng thái tại thời điểm cập nhật gần nhất; không bao hàm tin tức đột biến chưa phản ánh vào báo cáo tài chính."
        )

    mode_title = {
        "research": "Research Mode",
        "beginner": "Beginner Mode",
        "challenge": "Challenge Mode (Phản biện)",
    }.get(mode, "Research Mode")

    sections = [
        f"**Chế độ:** `{mode_title}`",
        "",
        "### 1. Facts (Dữ liệu thực tế)",
        *[f"- {x}" for x in facts],
        "",
        "### 2. Analysis (Phân tích)",
        *[f"- {x}" for x in analysis],
        "",
        "### 3. Assumptions & Gaps (Giả định, rủi ro & dữ liệu thiếu)",
        *[f"- {x}" for x in assumptions],
        "",
        f"_{DEFAULT_DISCLAIMER}_",
    ]
    return "\n".join(sections)


def answer_copilot_question(
    question: str,
    memos: list[ScoredAssetMemo],
    technicals_by_symbol: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    provider: Optional[str] = None,
    mode: CopilotMode = "research",
) -> tuple[str, str]:
    """Return `(answer_markdown, producer_label)` using LLM or 3-mode rule-based fallback."""
    norm_mode: CopilotMode = mode if mode in {"research", "beginner", "challenge"} else "research"
    selected_provider = (provider or os.getenv("LLM_PROVIDER", "mock")).strip().lower()
    mentioned = _extract_mentioned_symbols(question, [m.snapshot.symbol for m in memos])
    context_json = json.dumps(
        _build_context_payload(memos, technicals_by_symbol, macro, mentioned),
        ensure_ascii=False,
        indent=2,
    )
    system_prompt = f"{_BASE_SYSTEM_PROMPT}\n{_MODE_INSTRUCTIONS[norm_mode]}"
    user_prompt = f"Câu hỏi người dùng: {question}\n\nDữ liệu JSON thực tế:\n{context_json}"

    if selected_provider == "gemini" and os.getenv("GEMINI_API_KEY", "").strip():
        try:
            from google import genai

            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", "").strip())
            resp = client.models.generate_content(
                model=model_name,
                contents=f"{system_prompt}\n\n{user_prompt}",
            )
            if resp.text:
                return resp.text.strip(), f"llm:{model_name}:{norm_mode}"
        except Exception:
            return (
                generate_rule_based_reply(
                    question, memos, technicals_by_symbol, macro, mode=norm_mode
                ),
                f"fallback:rule_based_after_gemini_error:{norm_mode}",
            )

    if selected_provider == "openai" and os.getenv("OPENAI_API_KEY", "").strip():
        try:
            from openai import OpenAI

            model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
            client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "").strip())
            resp = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = (resp.choices[0].message.content or "").strip()
            if content:
                return content, f"llm:{model_name}:{norm_mode}"
        except Exception:
            return (
                generate_rule_based_reply(
                    question, memos, technicals_by_symbol, macro, mode=norm_mode
                ),
                f"fallback:rule_based_after_openai_error:{norm_mode}",
            )

    return (
        generate_rule_based_reply(
            question, memos, technicals_by_symbol, macro, mode=norm_mode
        ),
        "fallback:rule_based",
    )
