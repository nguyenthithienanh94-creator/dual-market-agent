"""Dual-Market Watchlist Agent v2 — 4-Tab Streamlit Research Copilot.

Tabs:
1. Macro Pulse (Vĩ mô theo ngày & Market Regime)
2. Technical & Flow Scanner (Biểu đồ nến Plotly + MA20/MA50 + RSI(14) + quét tín hiệu)
3. Daily Actionable Picks (Thẻ đề xuất động + Chi tiết mã + Lịch sử điểm & Ghi chú SQLite)
4. AI Copilot Chat (Hỏi đáp trực tiếp trên dữ liệu thật của watchlist + vĩ mô)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from plotly.subplots import make_subplots

# Ensure repo root is importable when launched via `streamlit run src/ui/app.py`.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent.copilot import answer_copilot_question  # noqa: E402
from src.agent.memo_generator import (  # noqa: E402
    CONFIDENCE_LABELS_VI,
    STATUS_LABELS_VI,
    attach_narrative,
)
from src.connectors.base import classify_source_badge  # noqa: E402
from src.connectors.loader import load_watchlist_snapshots  # noqa: E402
from src.engine.macro import MacroIndicator, MacroSnapshot, load_macro_snapshot  # noqa: E402
from src.engine.scorer import load_scoring_weights, score_asset  # noqa: E402
from src.engine.technicals import TechnicalSummary, load_technicals  # noqa: E402
from src.models import DEFAULT_DISCLAIMER, ScoredAssetMemo  # noqa: E402
from src.storage.db import (  # noqa: E402
    get_score_history,
    get_user_note,
    save_score_snapshots,
    save_user_note,
)

load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_FX_RATE = float(os.getenv("USD_VND_DISPLAY_RATE", "25400"))
FX_RATE_SOURCE = os.getenv(
    "USD_VND_DISPLAY_RATE_SOURCE",
    "Cấu hình tĩnh (.env / mặc định MVP)",
)
FX_RATE_AS_OF = os.getenv("USD_VND_DISPLAY_RATE_AS_OF", "2026-12-24")


def _inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .dm-card {
            background: rgba(15, 23, 42, 0.04);
            border: 1px solid rgba(100, 116, 139, 0.25);
            border-radius: 12px;
            padding: 14px 16px;
            margin-bottom: 10px;
        }
        .dm-regime-risk-on {
            background: linear-gradient(135deg, rgba(16, 185, 129, 0.14), rgba(5, 150, 105, 0.06));
            border-left: 5px solid #10b981;
            border-radius: 12px;
            padding: 16px 20px;
            margin-bottom: 16px;
        }
        .dm-regime-neutral {
            background: linear-gradient(135deg, rgba(245, 158, 11, 0.14), rgba(217, 119, 6, 0.06));
            border-left: 5px solid #f59e0b;
            border-radius: 12px;
            padding: 16px 20px;
            margin-bottom: 16px;
        }
        .dm-regime-risk-off {
            background: linear-gradient(135deg, rgba(239, 68, 68, 0.14), rgba(220, 38, 38, 0.06));
            border-left: 5px solid #ef4444;
            border-radius: 12px;
            padding: 16px 20px;
            margin-bottom: 16px;
        }
        .dm-badge {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            background: rgba(59, 130, 246, 0.15);
            color: #1d4ed8;
            margin-right: 6px;
        }
        .dm-badge-warn {
            background: rgba(245, 158, 11, 0.2);
            color: #b45309;
        }
        .dm-badge-good {
            background: rgba(16, 185, 129, 0.2);
            color: #047857;
        }
        .dm-badge-risk {
            background: rgba(239, 68, 68, 0.2);
            color: #b91c1c;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _format_native_price(value: Optional[float], currency: str) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.0f} VND" if currency == "VND" else f"${value:,.2f} USD"


def _format_display_converted(
    value: Optional[float],
    currency: str,
    fx_rate: float,
) -> str:
    if value is None or fx_rate <= 0:
        return "N/A"
    if currency == "USD":
        return f"≈ {value * fx_rate:,.0f} VND"
    return f"≈ ${value / fx_rate:,.2f} USD"


def _render_indicator_cards(indicators: list[MacroIndicator], cols_per_row: int = 3) -> None:
    for i in range(0, len(indicators), cols_per_row):
        row = indicators[i : i + cols_per_row]
        cols = st.columns(len(row))
        for col, ind in zip(cols, row):
            with col:
                val_txt = (
                    f"{ind.value:,.2f} {ind.unit}".strip()
                    if ind.value is not None
                    else "N/A"
                )
                delta_txt = (
                    f"{ind.change_1d_pct:+.2f}%"
                    if ind.change_1d_pct is not None
                    else None
                )
                st.metric(
                    label=ind.label,
                    value=val_txt,
                    delta=delta_txt,
                    help=f"Nguồn: {ind.source} | Ngày: {ind.as_of_date or 'N/A'}\n{ind.note}",
                )
                st.caption(f"Nguồn: `{ind.source}` · Ngày: `{ind.as_of_date or 'N/A'}`")


def _build_candlestick_figure(
    symbol: str,
    currency: str,
    ind_df: pd.DataFrame,
    tech: TechnicalSummary,
) -> go.Figure:
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.58, 0.20, 0.22],
        subplot_titles=(
            f"{symbol} — Giá & Đường xu hướng ({currency})",
            "Khối lượng giao dịch",
            "RSI (14)",
        ),
    )

    fig.add_trace(
        go.Candlestick(
            x=ind_df["Date"],
            open=ind_df["Open"],
            high=ind_df["High"],
            low=ind_df["Low"],
            close=ind_df["Close"],
            name="Giá OHLC",
            increasing_line_color="#10b981",
            decreasing_line_color="#ef4444",
        ),
        row=1,
        col=1,
    )

    if "MA20" in ind_df.columns and ind_df["MA20"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=ind_df["Date"],
                y=ind_df["MA20"],
                name="MA20",
                line=dict(color="#3b82f6", width=1.6),
            ),
            row=1,
            col=1,
        )
    if "MA50" in ind_df.columns and ind_df["MA50"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=ind_df["Date"],
                y=ind_df["MA50"],
                name="MA50",
                line=dict(color="#f59e0b", width=1.8),
            ),
            row=1,
            col=1,
        )

    if tech.support_20d is not None:
        fig.add_hline(
            y=tech.support_20d,
            line_dash="dot",
            line_color="#10b981",
            annotation_text=f"Hỗ trợ 20p: {tech.support_20d:,.2f}",
            annotation_position="bottom left",
            row=1,
            col=1,
        )
    if tech.resistance_20d is not None:
        fig.add_hline(
            y=tech.resistance_20d,
            line_dash="dot",
            line_color="#ef4444",
            annotation_text=f"Kháng cự 20p: {tech.resistance_20d:,.2f}",
            annotation_position="top left",
            row=1,
            col=1,
        )

    fig.add_trace(
        go.Bar(
            x=ind_df["Date"],
            y=ind_df["Volume"],
            name="Volume",
            marker_color="rgba(100, 116, 139, 0.55)",
        ),
        row=2,
        col=1,
    )

    if "RSI14" in ind_df.columns and ind_df["RSI14"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=ind_df["Date"],
                y=ind_df["RSI14"],
                name="RSI(14)",
                line=dict(color="#8b5cf6", width=1.8),
            ),
            row=3,
            col=1,
        )
        fig.add_hline(y=70, line_dash="dash", line_color="#ef4444", row=3, col=1)
        fig.add_hline(y=30, line_dash="dash", line_color="#10b981", row=3, col=1)
        fig.update_yaxes(range=[0, 100], row=3, col=1)

    fig.update_layout(
        height=700,
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=20, r=20, t=50, b=20),
    )
    return fig


def _render_macro_tab(macro: MacroSnapshot, fx_rate: float) -> None:
    regime_cls = {
        "Risk-On": "dm-regime-risk-on",
        "Risk-Off": "dm-regime-risk-off",
    }.get(macro.regime, "dm-regime-neutral")

    st.markdown(
        f"""
        <div class="{regime_cls}">
            <h3 style="margin:0 0 6px 0;">Market Regime: {macro.regime} (điểm: {macro.regime_score:+d})</h3>
            <p style="margin:0 0 8px 0;">{macro.summary}</p>
            <p style="margin:0; font-weight:600;">
                Tỷ trọng tham khảo: Cổ phiếu {macro.suggested_equity_pct} · Tiền mặt {macro.suggested_cash_pct}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.subheader("Chỉ số vĩ mô Quốc tế & Thị trường")
    _render_indicator_cards(macro.global_indicators, cols_per_row=3)
    st.caption(
        f"Lưu ý tỷ giá hiển thị ở lớp UI: `1 USD = {fx_rate:,.0f} VND` "
        f"(nguồn: {FX_RATE_SOURCE}, ngày: {FX_RATE_AS_OF}). Không trộn lẫn tiền tệ khi chấm điểm."
    )

    st.divider()
    st.subheader("Chỉ số vĩ mô Việt Nam (từ `config/macro_snapshot.json`)")
    _render_indicator_cards(macro.vn_indicators, cols_per_row=2)
    st.caption(f"Ngày cập nhật cấu hình VN: `{macro.vn_macro_as_of}` · {macro.vn_macro_source}")

    st.subheader("Cơ sở đánh giá Market Regime hôm nay")
    for drv in macro.drivers:
        st.write(f"- {drv}")


def _render_technical_tab(
    memos: list[ScoredAssetMemo],
    tech_summaries: dict[str, TechnicalSummary],
    tech_dfs: dict[str, pd.DataFrame],
) -> None:
    st.subheader("Bảng quét tín hiệu kỹ thuật & dòng tiền toàn watchlist")
    scan_rows = []
    for m in sorted(memos, key=lambda x: x.total_score, reverse=True):
        s = m.snapshot
        t = tech_summaries.get(s.symbol)
        scan_rows.append(
            {
                "Mã": s.symbol,
                "TT": s.market,
                "Tiền tệ": s.currency,
                "Giá đóng cửa": _format_native_price(
                    t.last_close if t else s.price.current_price,
                    s.currency,
                ),
                "MA20": round(t.ma20, 2) if (t and t.ma20 is not None) else None,
                "MA50": round(t.ma50, 2) if (t and t.ma50 is not None) else None,
                "RSI(14)": t.rsi14 if t else None,
                "MACD Hist": t.macd_hist if t else None,
                "Hỗ trợ 20p": t.support_20d if t else None,
                "Kháng cự 20p": t.resistance_20d if t else None,
                "Vol/TB20": f"{t.volume_ratio_20d:.2f}x"
                if (t and t.volume_ratio_20d is not None)
                else "N/A",
                "Tín hiệu kỹ thuật": t.signal_label if t else "Thiếu dữ liệu",
                "Nguồn OHLCV": t.source if t else "N/A",
            }
        )
    st.dataframe(pd.DataFrame(scan_rows), use_container_width=True, hide_index=True)

    st.divider()
    symbols = [m.snapshot.symbol for m in sorted(memos, key=lambda x: x.total_score, reverse=True)]
    chosen = st.selectbox("Chọn mã để xem biểu đồ nến & RSI(14)", options=symbols, key="tech_sym")
    tech = tech_summaries[chosen]
    df = tech_dfs.get(chosen, pd.DataFrame())

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tín hiệu", tech.signal_label)
    c2.metric("RSI(14)", f"{tech.rsi14:.1f}" if tech.rsi14 is not None else "N/A")
    c3.metric(
        "Vol / TB 20 phiên",
        f"{tech.volume_ratio_20d:.2f}x" if tech.volume_ratio_20d is not None else "N/A",
    )
    c4.metric(
        "MACD / Signal",
        f"{tech.macd:.2f} / {tech.macd_signal:.2f}"
        if (tech.macd is not None and tech.macd_signal is not None)
        else "N/A",
    )

    if df.empty:
        st.warning(
            f"Chưa có dữ liệu OHLCV cho `{chosen}` (chế độ `DATA_MODE=mock` hoặc nguồn dữ liệu không trả về lịch sử giá). "
            "Không tự vẽ dữ liệu giả."
        )
    else:
        fig = _build_candlestick_figure(chosen, tech.currency, df, tech)
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            f"Dữ liệu OHLCV: `{tech.source}` · Cập nhật đến `{tech.as_of_date}` ({tech.bars_count} phiên). "
            "Mọi chỉ số kỹ thuật được tính thuần bằng Python."
        )


def _render_picks_tab(
    memos: list[ScoredAssetMemo],
    tech_summaries: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    fx_rate: float,
    use_sandbox: bool,
) -> None:
    sorted_memos = sorted(memos, key=lambda x: x.total_score, reverse=True)

    # Summary KPI row
    total_flags = sum(len(m.red_flags) for m in memos)
    low_conf = sum(1 for m in memos if m.data_quality.confidence_level != "high")
    avg_score = sum(m.total_score for m in memos) / len(memos)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Số mã theo dõi", len(memos))
    k2.metric("Điểm TB", f"{avg_score:.1f} / 100")
    k3.metric("Tổng cờ đỏ", total_flags)
    k4.metric("Mã hạ tin cậy", low_conf)

    if use_sandbox:
        st.info("Đang bật **Sandbox tỷ trọng giả lập** — điểm số thay đổi theo thanh trượt sidebar (không ghi đè DB lịch sử).")

    st.subheader("Thẻ đề xuất theo dõi trong ngày (Daily Actionable Picks)")
    st.caption(
        f"Kết hợp điểm cơ bản + tín hiệu kỹ thuật + bối cảnh vĩ mô **{macro.regime}** "
        "(phục vụ nghiên cứu, không phải lệnh Mua/Bán)."
    )

    for i in range(0, min(len(sorted_memos), 6), 2):
        pair = sorted_memos[i : i + 2]
        cols = st.columns(len(pair))
        for col, m in zip(cols, pair):
            s = m.snapshot
            t = tech_summaries.get(s.symbol)
            sig = t.signal_label if t else "Thiếu dữ liệu"
            badge_cls = (
                "dm-badge-good"
                if m.research_status == "strong_watchlist"
                else ("dm-badge-risk" if m.research_status == "caution" else "dm-badge-warn")
            )
            sr_text = (
                f"{_format_native_price(t.support_20d, s.currency)} – {_format_native_price(t.resistance_20d, s.currency)}"
                if (t and t.support_20d is not None and t.resistance_20d is not None)
                else "Thiếu dữ liệu OHLCV"
            )
            invalidation = (
                f"Đóng cửa dưới hỗ trợ {_format_native_price(t.support_20d, s.currency)} hoặc phát sinh cờ đỏ mới."
                if (t and t.support_20d is not None)
                else "Kiểm tra lại nếu tăng trưởng cơ bản suy yếu hoặc thiếu dữ liệu trọng yếu."
            )
            with col:
                st.markdown(
                    f"""
                    <div class="dm-card">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <strong>{s.symbol} · {s.market} ({s.exchange})</strong>
                            <span class="dm-badge {badge_cls}">{m.total_score:.1f}/100</span>
                        </div>
                        <div style="font-size:0.88rem; margin:6px 0;">
                            Giá gốc: <b>{_format_native_price(s.price.current_price, s.currency)}</b>
                            ({ _format_display_converted(s.price.current_price, s.currency, fx_rate) })
                        </div>
                        <div style="font-size:0.85rem; margin:4px 0;">
                            Kỹ thuật: <b>{sig}</b> · Cờ đỏ: <b>{len(m.red_flags)}</b> · Tin cậy: <b>{m.data_quality.confidence_level}</b>
                        </div>
                        <div style="font-size:0.83rem; margin:4px 0;">
                            Vùng theo dõi (20p): <code>{sr_text}</code>
                        </div>
                        <div style="font-size:0.82rem; opacity:0.88;">
                            <i>Điều kiện sai:</i> {invalidation}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.divider()
    st.subheader("Bảng xếp hạng đầy đủ")
    ranking_rows = []
    for m in sorted_memos:
        s = m.snapshot
        t = tech_summaries.get(s.symbol)
        ranking_rows.append(
            {
                "Mã": s.symbol,
                "TT": s.market,
                "Loại": s.asset_type.upper(),
                "Nguồn": classify_source_badge(s.source),
                "Ngày": s.as_of.strftime("%Y-%m-%d"),
                "Giá gốc": _format_native_price(s.price.current_price, s.currency),
                "Điểm": m.total_score,
                "Trạng thái": STATUS_LABELS_VI.get(m.research_status, m.research_status),
                "Kỹ thuật": t.signal_label if t else "Thiếu dữ liệu",
                "Độ tin cậy": CONFIDENCE_LABELS_VI.get(
                    m.data_quality.confidence_level, m.data_quality.confidence_level
                ).capitalize(),
                "Cờ đỏ": len(m.red_flags),
            }
        )
    st.dataframe(pd.DataFrame(ranking_rows), use_container_width=True, hide_index=True)

    # Asset detail + SQLite History/Notes sub-tabs (preserved from v1)
    st.divider()
    st.subheader("Chi tiết mã & Lịch sử điểm (SQLite)")
    selected_symbol = st.selectbox(
        "Chọn mã để nghiên cứu chi tiết",
        options=[m.snapshot.symbol for m in sorted_memos],
        key="detail_symbol",
    )
    selected_memo = attach_narrative(
        next(m for m in memos if m.snapshot.symbol == selected_symbol)
    )
    s = selected_memo.snapshot

    d1, d2, d3, d4 = st.columns(4)
    d1.metric("Mã / Sàn", f"{s.symbol} ({s.exchange})")
    d2.metric(
        f"Giá gốc ({s.currency})",
        _format_native_price(s.price.current_price, s.currency),
    )
    d3.metric(
        "Quy đổi hiển thị",
        _format_display_converted(s.price.current_price, s.currency, fx_rate),
    )
    d4.metric("Điểm cơ bản", f"{selected_memo.total_score:.1f} / 100")

    sub_detail, sub_history = st.tabs(["Chi tiết & Nhận định", "Lịch sử điểm & Ghi chú"])
    with sub_detail:
        left, right = st.columns(2)
        with left:
            st.markdown("**Điểm theo trụ cột**")
            pillar_df = pd.DataFrame(
                [
                    {
                        "Trụ cột": p.pillar,
                        "Điểm": p.score,
                        "Trọng số (%)": round(p.weight * 100, 1),
                        "Đóng góp": p.weighted_points,
                        "Thiếu": ", ".join(p.missing_metrics) if p.missing_metrics else "Không",
                    }
                    for p in selected_memo.pillar_scores
                ]
            )
            st.dataframe(pillar_df, use_container_width=True, hide_index=True)
            dq = selected_memo.data_quality
            if dq.missing_fields:
                st.warning(f"Thiếu dữ liệu (`None`): {', '.join(dq.missing_fields)}")
            else:
                st.success("Đầy đủ các trường dữ liệu chấm điểm.")
            for note in dq.notes:
                st.info(note)

        with right:
            nar = selected_memo.narrative
            if nar is not None:
                st.write(nar.summary)
                st.caption(f"Nguồn nhận định: `{nar.generated_by}`")
                st.markdown("*Điểm tích cực:*")
                for item in nar.bull_points:
                    st.write(f"- {item}")
                st.markdown("*Phản biện & rủi ro:*")
                for item in nar.bear_counterpoints:
                    st.write(f"- {item}")
                st.markdown("*Điều kiện sai (Invalidation triggers):*")
                for item in nar.invalidation_triggers:
                    st.write(f"- {item}")

    with sub_history:
        history_rows = get_score_history(symbol=s.symbol, market=s.market)
        if history_rows:
            hist_df = pd.DataFrame(
                [
                    {
                        "Ngày (run_date)": r["run_date"],
                        "Điểm (0-100)": r["total_score"],
                        "Trạng thái": STATUS_LABELS_VI.get(
                            r["research_status"], r["research_status"]
                        ),
                        "Độ tin cậy": CONFIDENCE_LABELS_VI.get(
                            r["confidence_level"], r["confidence_level"]
                        ).capitalize(),
                        "Hoàn thiện (%)": round(r["completeness_ratio"] * 100.0, 0),
                        "Số cờ đỏ": r["red_flag_count"],
                        "Nguồn": r["source"],
                    }
                    for r in history_rows
                ]
            )
            st.dataframe(hist_df, use_container_width=True, hide_index=True)
            if len(history_rows) >= 2:
                chart_df = (
                    pd.DataFrame(history_rows)[["run_date", "total_score"]]
                    .sort_values("run_date")
                    .set_index("run_date")
                )
                st.line_chart(chart_df)
        else:
            st.info("Chưa có lịch sử điểm cho mã này.")

        st.divider()
        st.markdown(f"**Ghi chú cá nhân — {s.symbol} ({s.market})**")
        saved_note = get_user_note(symbol=s.symbol, market=s.market)
        default_text = saved_note["note"] if saved_note is not None else (s.user_note or "")
        note_text = st.text_area(
            "Nội dung ghi chú nghiên cứu",
            value=default_text,
            height=110,
            key=f"note_input_{s.market}_{s.symbol}",
        )
        if st.button("Lưu ghi chú", key=f"save_note_{s.market}_{s.symbol}"):
            save_user_note(symbol=s.symbol, market=s.market, note=note_text.strip())
            st.success(f"Đã lưu ghi chú cho {s.symbol}.")
            saved_note = get_user_note(symbol=s.symbol, market=s.market)
        if saved_note is not None:
            st.caption(f"Cập nhật lần cuối: `{saved_note['updated_at']}`")


def _render_copilot_tab(
    memos: list[ScoredAssetMemo],
    tech_summaries: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    llm_provider: str,
) -> None:
    st.subheader("AI Copilot Chat (dựa trên dữ liệu thật của watchlist + vĩ mô)")
    st.caption(
        f"Provider hiện tại: `{llm_provider}` (tự fallback rule-based khi là `mock` hoặc thiếu API key). "
        "Không dự đoán giá và không ra lệnh Mua/Bán dứt khoát."
    )

    if "copilot_messages" not in st.session_state:
        st.session_state["copilot_messages"] = [
            {
                "role": "assistant",
                "content": (
                    "Chào bạn! Mình đã nạp sẵn điểm cơ bản, cờ đỏ, tín hiệu kỹ thuật và bối cảnh vĩ mô. "
                    "Hãy thử hỏi: *\"Hôm nay nên giữ hay gom dần HPG, MWG?\"* hoặc *\"Đánh giá VOO, QQQ\"*."
                ),
                "producer": "system",
            }
        ]

    # Quick-prompt buttons
    qcols = st.columns(3)
    quick_prompt: Optional[str] = None
    if qcols[0].button("Hôm nay HPG, MWG thế nào?"):
        quick_prompt = "Hôm nay nên giữ hay gom dần HPG, MWG?"
    if qcols[1].button("So sánh rủi ro VOO và QQQ"):
        quick_prompt = "Đánh giá và so sánh rủi ro giữa VOO và QQQ hôm nay?"
    if qcols[2].button("Top mã điểm cao nhất?"):
        quick_prompt = "Top mã nào đang nổi bật nhất theo bối cảnh vĩ mô hôm nay?"

    for msg in st.session_state["copilot_messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("producer") and msg["role"] == "assistant" and msg["producer"] != "system":
                st.caption(f"Nguồn trả lời: `{msg['producer']}`")

    typed_prompt = st.chat_input("Nhập câu hỏi về mã trong watchlist hoặc vĩ mô...")
    prompt = quick_prompt or typed_prompt
    if prompt:
        st.session_state["copilot_messages"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        reply, producer = answer_copilot_question(
            question=prompt,
            memos=memos,
            technicals_by_symbol=tech_summaries,
            macro=macro,
            provider=llm_provider,
        )
        st.session_state["copilot_messages"].append(
            {"role": "assistant", "content": reply, "producer": producer}
        )
        with st.chat_message("assistant"):
            st.markdown(reply)
            st.caption(f"Nguồn trả lời: `{producer}`")


def main() -> None:
    st.set_page_config(
        page_title="Dual-Market Watchlist Agent v2",
        layout="wide",
    )
    _inject_custom_css()

    st.title("Dual-Market Watchlist Agent v2")
    st.caption(DEFAULT_DISCLAIMER)

    weights_cfg = load_scoring_weights()
    default_stock_w: dict[str, float] = weights_cfg["stock_pillar_weights"]
    default_etf_w: dict[str, float] = weights_cfg["etf_pillar_weights"]

    with st.sidebar:
        st.header("Bộ lọc & Cấu hình")
        market_filter = st.radio(
            "Thị trường",
            options=["All", "VN", "INTL"],
            index=0,
            horizontal=True,
        )
        asset_type_filter = st.multiselect(
            "Loại tài sản",
            options=["stock", "etf"],
            default=["stock", "etf"],
            format_func=lambda x: "Cổ phiếu (Stock)" if x == "stock" else "Quỹ ETF",
        )

        st.divider()
        fx_rate = st.number_input(
            "USD/VND (chỉ hiển thị)",
            min_value=1000.0,
            max_value=100000.0,
            value=DEFAULT_FX_RATE,
            step=100.0,
        )
        st.caption(f"Nguồn: {FX_RATE_SOURCE} · Ngày: {FX_RATE_AS_OF}")

        st.divider()
        use_sandbox = st.checkbox("Sandbox tỷ trọng giả lập", value=False)
        custom_stock_weights: Optional[dict[str, float]] = None
        custom_etf_weights: Optional[dict[str, float]] = None
        if use_sandbox:
            custom_stock_weights = {
                "quality": st.slider("Stock: Quality", 0, 100, int(default_stock_w["quality"] * 100)),
                "financial_health": st.slider(
                    "Stock: Financial Health", 0, 100, int(default_stock_w["financial_health"] * 100)
                ),
                "valuation": st.slider(
                    "Stock: Valuation", 0, 100, int(default_stock_w["valuation"] * 100)
                ),
                "liquidity_stability": st.slider(
                    "Stock: Liquidity", 0, 100, int(default_stock_w["liquidity_stability"] * 100)
                ),
            }
            custom_etf_weights = {
                "cost_efficiency": st.slider(
                    "ETF: Cost", 0, 100, int(default_etf_w["cost_efficiency"] * 100)
                ),
                "liquidity_scale": st.slider(
                    "ETF: Liquidity", 0, 100, int(default_etf_w["liquidity_scale"] * 100)
                ),
                "diversification_tracking": st.slider(
                    "ETF: Diversification", 0, 100, int(default_etf_w["diversification_tracking"] * 100)
                ),
                "valuation_yield": st.slider(
                    "ETF: Valuation", 0, 100, int(default_etf_w["valuation_yield"] * 100)
                ),
            }

        data_mode = os.getenv("DATA_MODE", "mock").strip().lower()
        llm_provider = os.getenv("LLM_PROVIDER", "mock").strip().lower()
        force_refresh = False
        if data_mode in {"live", "auto"}:
            force_refresh = st.button("Làm mới dữ liệu live (bỏ qua cache)")
        st.divider()
        st.caption(f"DATA_MODE: `{data_mode}` · LLM_PROVIDER: `{llm_provider}`")

    snapshots = load_watchlist_snapshots(
        data_mode=data_mode,
        force_refresh=force_refresh,
    )
    filtered = [
        s
        for s in snapshots
        if (market_filter == "All" or s.market == market_filter)
        and s.asset_type in asset_type_filter
    ]
    if not filtered:
        st.warning("Không có mã nào khớp bộ lọc hiện tại.")
        return

    memos: list[ScoredAssetMemo] = []
    for snap in filtered:
        cw = custom_stock_weights if snap.asset_type == "stock" else custom_etf_weights
        memos.append(score_asset(snap, weights_config=weights_cfg, custom_weights=cw))

    if not use_sandbox:
        save_score_snapshots(memos)

    macro = load_macro_snapshot(data_mode=data_mode, force_refresh=force_refresh)

    tech_summaries: dict[str, TechnicalSummary] = {}
    tech_dfs: dict[str, pd.DataFrame] = {}
    for snap in filtered:
        summary, df = load_technicals(
            symbol=snap.symbol,
            market=snap.market,
            currency=snap.currency,
            data_mode=data_mode,
            force_refresh=force_refresh,
        )
        tech_summaries[snap.symbol] = summary
        tech_dfs[snap.symbol] = df

    tab_macro, tab_tech, tab_picks, tab_chat = st.tabs(
        [
            "Macro Pulse",
            "Technical & Flow Scanner",
            "Daily Actionable Picks",
            "AI Copilot Chat",
        ]
    )

    with tab_macro:
        _render_macro_tab(macro=macro, fx_rate=fx_rate)
    with tab_tech:
        _render_technical_tab(
            memos=memos,
            tech_summaries=tech_summaries,
            tech_dfs=tech_dfs,
        )
    with tab_picks:
        _render_picks_tab(
            memos=memos,
            tech_summaries=tech_summaries,
            macro=macro,
            fx_rate=fx_rate,
            use_sandbox=use_sandbox,
        )
    with tab_chat:
        _render_copilot_tab(
            memos=memos,
            tech_summaries=tech_summaries,
            macro=macro,
            llm_provider=llm_provider,
        )


if __name__ == "__main__":
    main()
