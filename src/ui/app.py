"""Single-page Streamlit dashboard for Dual-Market Watchlist Agent (MVP)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

# Ensure repo root is importable when launched via `streamlit run src/ui/app.py`.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent.memo_generator import (  # noqa: E402
    CONFIDENCE_LABELS_VI,
    STATUS_LABELS_VI,
    attach_narrative,
)
from src.connectors.base import classify_source_badge  # noqa: E402
from src.connectors.loader import load_watchlist_snapshots  # noqa: E402
from src.engine.scorer import load_scoring_weights, score_asset  # noqa: E402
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
FX_RATE_AS_OF = os.getenv("USD_VND_DISPLAY_RATE_AS_OF", "2026-12-23")


def _format_native_price(value: Optional[float], currency: str) -> str:
    if value is None:
        return "N/A (thiếu dữ liệu)"
    if currency == "VND":
        return f"{value:,.0f} VND"
    return f"${value:,.2f} USD"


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


def _build_ranking_rows(
    memos: list[ScoredAssetMemo],
    fx_rate: float,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for m in sorted(memos, key=lambda x: x.total_score, reverse=True):
        s = m.snapshot
        price = s.price.current_price
        converted = (
            f"{price * fx_rate:,.0f} VND"
            if (price is not None and s.currency == "USD")
            else (f"${price / fx_rate:,.2f} USD" if price is not None else "N/A")
        )
        rows.append(
            {
                "Mã": s.symbol,
                "Thị trường": s.market,
                "Sàn": s.exchange,
                "Loại": s.asset_type.upper(),
                "Nguồn": classify_source_badge(s.source),
                "Ngày dữ liệu": s.as_of.strftime("%Y-%m-%d"),
                "Tiền tệ gốc": s.currency,
                "Giá gốc": _format_native_price(price, s.currency),
                "Quy đổi hiển thị": converted,
                "Điểm (0-100)": m.total_score,
                "Trạng thái nghiên cứu": STATUS_LABELS_VI.get(
                    m.research_status, m.research_status
                ),
                "Độ tin cậy": CONFIDENCE_LABELS_VI.get(
                    m.data_quality.confidence_level, m.data_quality.confidence_level
                ).capitalize(),
                "Hoàn thiện (%)": round(m.data_quality.completeness_ratio * 100.0, 0),
                "Số cờ đỏ": len(m.red_flags),
            }
        )
    return rows


def main() -> None:
    st.set_page_config(
        page_title="Dual-Market Watchlist Agent",
        layout="wide",
    )

    st.title("Dual-Market Watchlist Agent — Research Copilot")
    st.caption(DEFAULT_DISCLAIMER)

    weights_cfg = load_scoring_weights()
    default_stock_w: dict[str, float] = weights_cfg["stock_pillar_weights"]
    default_etf_w: dict[str, float] = weights_cfg["etf_pillar_weights"]

    # --- Sidebar controls ---
    with st.sidebar:
        st.header("Bộ lọc & Cấu hình hiển thị")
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
        st.subheader("Tỷ giá quy đổi hiển thị")
        fx_rate = st.number_input(
            "USD/VND (chỉ dùng ở lớp hiển thị)",
            min_value=1000.0,
            max_value=100000.0,
            value=DEFAULT_FX_RATE,
            step=100.0,
        )
        st.caption(
            f"Nguồn tỷ giá: **{FX_RATE_SOURCE}** · Ngày tham chiếu: **{FX_RATE_AS_OF}**. "
            "Không dùng tỷ giá này để trộn lẫn tiền tệ khi chấm điểm."
        )

        st.divider()
        st.subheader("Sandbox tỷ trọng giả lập")
        use_sandbox = st.checkbox("Bật tùy chỉnh tỷ trọng", value=False)

        custom_stock_weights: Optional[dict[str, float]] = None
        custom_etf_weights: Optional[dict[str, float]] = None
        if use_sandbox:
            st.markdown("**Cổ phiếu (Stock)**")
            custom_stock_weights = {
                "quality": st.slider("Quality", 0, 100, int(default_stock_w["quality"] * 100)),
                "financial_health": st.slider(
                    "Financial Health",
                    0,
                    100,
                    int(default_stock_w["financial_health"] * 100),
                ),
                "valuation": st.slider(
                    "Valuation", 0, 100, int(default_stock_w["valuation"] * 100)
                ),
                "liquidity_stability": st.slider(
                    "Liquidity & Stability",
                    0,
                    100,
                    int(default_stock_w["liquidity_stability"] * 100),
                ),
            }
            st.caption("Tự động chuẩn hóa tổng trọng số về 100%.")

            st.markdown("**Quỹ ETF**")
            custom_etf_weights = {
                "cost_efficiency": st.slider(
                    "Cost Efficiency",
                    0,
                    100,
                    int(default_etf_w["cost_efficiency"] * 100),
                ),
                "liquidity_scale": st.slider(
                    "Liquidity & Scale",
                    0,
                    100,
                    int(default_etf_w["liquidity_scale"] * 100),
                ),
                "diversification_tracking": st.slider(
                    "Diversification & Tracking",
                    0,
                    100,
                    int(default_etf_w["diversification_tracking"] * 100),
                ),
                "valuation_yield": st.slider(
                    "Valuation & Yield",
                    0,
                    100,
                    int(default_etf_w["valuation_yield"] * 100),
                ),
            }

        data_mode = os.getenv("DATA_MODE", "mock").strip().lower()
        llm_provider = os.getenv("LLM_PROVIDER", "mock").strip().lower()
        force_refresh = False
        if data_mode in {"live", "auto"}:
            force_refresh = st.button("Làm mới dữ liệu live (bỏ qua cache)")
        st.divider()
        st.caption(f"Chế độ dữ liệu: `{data_mode}` · Narrative: `{llm_provider}`")

    # --- Load & score ---
    snapshots = load_watchlist_snapshots(
        data_mode=data_mode,
        force_refresh=force_refresh,
    )
    filtered_snapshots = [
        s
        for s in snapshots
        if (market_filter == "All" or s.market == market_filter)
        and s.asset_type in asset_type_filter
    ]

    if not filtered_snapshots:
        st.warning("Không có mã nào khớp bộ lọc hiện tại.")
        return

    memos: list[ScoredAssetMemo] = []
    for snap in filtered_snapshots:
        cw = custom_stock_weights if snap.asset_type == "stock" else custom_etf_weights
        memos.append(score_asset(snap, weights_config=weights_cfg, custom_weights=cw))

    # Only persist official default-weight runs (skip sandbox experiments).
    if not use_sandbox:
        save_score_snapshots(memos)

    # --- Summary metrics ---
    total_flags = sum(len(m.red_flags) for m in memos)
    low_conf_count = sum(1 for m in memos if m.data_quality.confidence_level != "high")
    avg_score = sum(m.total_score for m in memos) / len(memos)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Số mã theo dõi", len(memos))
    c2.metric("Điểm trung bình", f"{avg_score:.1f} / 100")
    c3.metric("Tổng số cờ đỏ", total_flags)
    c4.metric("Mã thiếu dữ liệu / hạ tin cậy", low_conf_count)

    if use_sandbox:
        st.info("Đang chạy **Sandbox tỷ trọng giả lập** — điểm số sẽ thay đổi theo thanh trượt bên trái.")

    # --- Ranking table ---
    st.subheader("Bảng xếp hạng nghiên cứu")
    ranking_df = pd.DataFrame(_build_ranking_rows(memos, fx_rate=fx_rate))
    st.dataframe(ranking_df, use_container_width=True, hide_index=True)

    # --- Red flags overview ---
    st.subheader("Tổng hợp cờ đỏ (tính bằng quy tắc Python)")
    flag_rows: list[dict[str, object]] = []
    for m in memos:
        for rf in m.red_flags:
            flag_rows.append(
                {
                    "Mã": m.snapshot.symbol,
                    "Thị trường": m.snapshot.market,
                    "Mức độ": "NGHIÊM TRỌNG" if rf.severity == "critical" else "Cảnh báo",
                    "Mã cờ": rf.code,
                    "Cờ đỏ": rf.title,
                    "Giải thích": rf.explanation,
                }
            )
    if flag_rows:
        st.dataframe(pd.DataFrame(flag_rows), use_container_width=True, hide_index=True)
    else:
        st.success("Không có cờ đỏ nào được kích hoạt trong nhóm mã đang lọc.")

    # --- Asset detail view ---
    st.divider()
    st.subheader("Chi tiết mã & Báo cáo nghiên cứu")
    symbol_options = [m.snapshot.symbol for m in sorted(memos, key=lambda x: x.total_score, reverse=True)]
    selected_symbol = st.selectbox("Chọn mã để xem chi tiết", options=symbol_options)

    selected_memo = next(m for m in memos if m.snapshot.symbol == selected_symbol)
    selected_memo = attach_narrative(selected_memo)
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
    d4.metric(
        "Điểm nghiên cứu",
        f"{selected_memo.total_score:.1f} / 100",
        help=STATUS_LABELS_VI.get(selected_memo.research_status),
    )
    source_badge = classify_source_badge(s.source)
    as_of_date = s.as_of.strftime("%Y-%m-%d")
    st.caption(
        f"Nguồn dữ liệu: **`{source_badge.upper()}`** (`{s.source}`) · "
        f"Ngày cập nhật (`as_of_date`): **`{as_of_date}`** · "
        f"Tỷ giá hiển thị: 1 USD = {fx_rate:,.0f} VND "
        f"(nguồn: {FX_RATE_SOURCE}, ngày: {FX_RATE_AS_OF})."
    )
    if selected_memo.data_quality.notes:
        for note in selected_memo.data_quality.notes:
            st.info(note)

    tab_detail, tab_history = st.tabs(["Chi tiết & Nhận định", "Lịch sử điểm & Ghi chú"])

    with tab_detail:
        left, right = st.columns(2)
        with left:
            st.markdown("**Điểm theo trụ cột**")
            pillar_df = pd.DataFrame(
                [
                    {
                        "Trụ cột": p.pillar,
                        "Điểm (0-100)": p.score,
                        "Trọng số (%)": round(p.weight * 100, 1),
                        "Đóng góp": p.weighted_points,
                        "Thiếu chỉ số": (
                            ", ".join(p.missing_metrics) if p.missing_metrics else "Không"
                        ),
                    }
                    for p in selected_memo.pillar_scores
                ]
            )
            st.dataframe(pillar_df, use_container_width=True, hide_index=True)

            st.markdown("**Chất lượng dữ liệu (Data Quality)**")
            dq = selected_memo.data_quality
            st.write(
                f"- Độ tin cậy: **{CONFIDENCE_LABELS_VI.get(dq.confidence_level, dq.confidence_level).upper()}** "
                f"({dq.completeness_ratio * 100:.0f}% trường dữ liệu)"
            )
            if dq.missing_fields:
                st.warning(
                    f"Các trường thiếu (giữ nguyên `None`): {', '.join(dq.missing_fields)}"
                )
            else:
                st.success("Đầy đủ các trường dữ liệu chấm điểm.")

        with right:
            st.markdown("**Nhận định nghiên cứu (Research Narrative)**")
            nar = selected_memo.narrative
            if nar is not None:
                st.write(nar.summary)
                st.caption(f"Người tạo nhận định: `{nar.generated_by}`")
                st.markdown("*Điểm tích cực (dựa trên số liệu đã tính):*")
                for item in nar.bull_points:
                    st.write(f"- {item}")
                st.markdown("*Phản biện & rủi ro cần lưu ý:*")
                for item in nar.bear_counterpoints:
                    st.write(f"- {item}")
                st.markdown("*Điều kiện sai (Invalidation triggers):*")
                for item in nar.invalidation_triggers:
                    st.write(f"- {item}")
                st.markdown("*Câu hỏi cho người mới tự kiểm tra:*")
                for item in nar.beginner_questions:
                    st.write(f"- {item}")

    with tab_history:
        st.markdown(f"**Lịch sử điểm — {s.symbol} ({s.market})**")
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
            st.info(
                "Chưa có lịch sử điểm cho mã này (chế độ Sandbox không ghi đè lịch sử chính thức)."
            )

        st.divider()
        st.markdown(f"**Ghi chú cá nhân — {s.symbol} ({s.market})**")
        saved_note = get_user_note(symbol=s.symbol, market=s.market)
        default_text = saved_note["note"] if saved_note is not None else (s.user_note or "")
        note_text = st.text_area(
            "Nội dung ghi chú nghiên cứu",
            value=default_text,
            height=120,
            key=f"note_input_{s.market}_{s.symbol}",
        )
        if st.button("Lưu ghi chú", key=f"save_note_{s.market}_{s.symbol}"):
            save_user_note(symbol=s.symbol, market=s.market, note=note_text.strip())
            st.success(f"Đã lưu ghi chú cho {s.symbol} vào cơ sở dữ liệu cục bộ.")
            saved_note = get_user_note(symbol=s.symbol, market=s.market)
        if saved_note is not None:
            st.caption(f"Cập nhật lần cuối: `{saved_note['updated_at']}`")


if __name__ == "__main__":
    main()
