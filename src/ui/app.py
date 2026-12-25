"""Dual-Market Watchlist Agent v3 — Full 7-Page Fintech Terminal on Streamlit.

Designed for both Streamlit Community Cloud auto-deploy and local runs:
1. Market Overview (8 Indices & FX, Market Regime, Breadth, Sector Heatmap, Macro)
2. Stock Discovery & Screener (Multi-filter Fundamental/Technical/Valuation + Presets + CSV)
3. Stock Deep Analysis (Corporate Profile, Interactive Chart 1D-5Y + 8 indicators, Peers, Risk, Score, SQLite)
4. Macro & Economic Intelligence (Global + VN Macro with Actual/Reference/Unavailable badges + Events)
5. Watchlist & Portfolio Lab (Watchlist CRUD + Currency-Safe Portfolio Simulator with HHI & Correlation)
6. Daily Research & Opportunity Radar (6 Groups with 9-Point Research Cards)
7. AI Research Copilot (3 Modes: Research / Beginner / Challenge + Facts/Analysis/Assumptions)
"""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

# Ensure repo root is importable when launched via `streamlit run src/ui/app.py`.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent.copilot import CopilotMode, answer_copilot_question  # noqa: E402
from src.agent.memo_generator import (  # noqa: E402
    CONFIDENCE_LABELS_VI,
    STATUS_LABELS_VI,
    attach_narrative,
)
from src.connectors.base import classify_source_badge  # noqa: E402
from src.connectors.loader import load_watchlist_snapshots  # noqa: E402
from src.connectors.watchlist_manager import (  # noqa: E402
    add_watchlist_asset,
    remove_watchlist_asset,
)
from src.engine.macro import MacroIndicator, MacroSnapshot, load_macro_snapshot  # noqa: E402
from src.engine.portfolio import simulate_portfolio  # noqa: E402
from src.engine.radar import build_opportunity_radar  # noqa: E402
from src.engine.scorer import load_scoring_weights, score_asset  # noqa: E402
from src.engine.screener import (  # noqa: E402
    build_screener_row,
    classify_valuation_band,
    export_screener_csv,
    filter_screener_rows,
)
from src.engine.technicals import TechnicalSummary, load_technicals  # noqa: E402
from src.models import DEFAULT_DISCLAIMER, ScoredAssetMemo  # noqa: E402
from src.storage.db import (  # noqa: E402
    delete_portfolio_position,
    delete_screener_filter,
    get_score_history,
    get_user_note,
    list_all_user_notes,
    list_portfolio_positions,
    list_screener_filters,
    list_watchlist_alerts,
    save_portfolio_position,
    save_score_snapshots,
    save_screener_filter,
    save_user_note,
    save_watchlist_alert,
)
from src.ui.charts import (  # noqa: E402
    build_correlation_heatmap,
    build_deep_candlestick_chart,
    build_pillar_bar_chart,
    build_portfolio_donut,
    build_sector_heatmap_chart,
)

load_dotenv(PROJECT_ROOT / ".env")
GLOSSARY_PATH = PROJECT_ROOT / "config" / "glossary.json"


def _get_setting(key: str, default: str) -> str:
    """Read setting from Streamlit secrets (if deployed on Streamlit Cloud) or env."""
    try:
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)


DEFAULT_FX_RATE = float(_get_setting("USD_VND_DISPLAY_RATE", "25400"))
FX_RATE_SOURCE = _get_setting(
    "USD_VND_DISPLAY_RATE_SOURCE",
    "Cấu hình tĩnh (.env / Streamlit Secrets)",
)
FX_RATE_AS_OF = _get_setting("USD_VND_DISPLAY_RATE_AS_OF", "2026-12-24")

PAGES = [
    "Market Overview",
    "Stock Screener",
    "Deep Analysis",
    "Macro Intelligence",
    "Watchlist & Portfolio",
    "Daily Radar",
    "AI Copilot",
]


def _inject_terminal_css(is_dark: bool) -> None:
    if is_dark:
        bg, surface, elevated, border, text, muted = (
            "#0B0F19",
            "#111827",
            "#1E293B",
            "#1F2937",
            "#F8FAFC",
            "#94A3B8",
        )
    else:
        bg, surface, elevated, border, text, muted = (
            "#F8FAFC",
            "#FFFFFF",
            "#F1F5F9",
            "#E2E8F0",
            "#0F172A",
            "#475569",
        )

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

        html, body, [class*="css"] {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        }}
        .stApp {{
            background-color: {bg};
            color: {text};
        }}
        section[data-testid="stSidebar"] {{
            background-color: {surface};
            border-right: 1px solid {border};
        }}
        .block-container {{
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1480px;
        }}
        .t-card {{
            background-color: {surface};
            border: 1px solid {border};
            border-radius: 10px;
            padding: 14px 16px;
            margin-bottom: 10px;
        }}
        .t-header-strip {{
            background-color: {surface};
            border: 1px solid {border};
            border-radius: 10px;
            padding: 10px 16px;
            margin-bottom: 16px;
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
        }}
        .t-mono {{
            font-family: 'JetBrains Mono', ui-monospace, monospace;
            font-variant-numeric: tabular-nums;
        }}
        .t-muted {{
            color: {muted};
            font-size: 0.80rem;
        }}
        .t-regime-on {{
            background: linear-gradient(135deg, rgba(16,185,129,0.14), rgba(5,150,105,0.04));
            border: 1px solid rgba(16,185,129,0.35);
            border-left: 5px solid #10B981;
            border-radius: 10px;
            padding: 16px 20px;
            margin-bottom: 14px;
        }}
        .t-regime-neutral {{
            background: linear-gradient(135deg, rgba(245,158,11,0.14), rgba(217,119,6,0.04));
            border: 1px solid rgba(245,158,11,0.35);
            border-left: 5px solid #F59E0B;
            border-radius: 10px;
            padding: 16px 20px;
            margin-bottom: 14px;
        }}
        .t-regime-off {{
            background: linear-gradient(135deg, rgba(239,68,68,0.14), rgba(220,38,38,0.04));
            border: 1px solid rgba(239,68,68,0.35);
            border-left: 5px solid #EF4444;
            border-radius: 10px;
            padding: 16px 20px;
            margin-bottom: 14px;
        }}
        .t-badge {{
            display: inline-block;
            padding: 2px 8px;
            border-radius: 999px;
            font-size: 0.72rem;
            font-weight: 600;
            font-family: 'JetBrains Mono', monospace;
            border: 1px solid {border};
            background: {elevated};
            color: {text};
        }}
        .t-badge-green {{
            background: rgba(16,185,129,0.16);
            border-color: rgba(16,185,129,0.4);
            color: #10B981;
        }}
        .t-badge-amber {{
            background: rgba(245,158,11,0.16);
            border-color: rgba(245,158,11,0.4);
            color: #F59E0B;
        }}
        .t-badge-red {{
            background: rgba(239,68,68,0.16);
            border-color: rgba(239,68,68,0.4);
            color: #EF4444;
        }}
        .t-badge-blue {{
            background: rgba(59,130,246,0.16);
            border-color: rgba(59,130,246,0.4);
            color: #3B82F6;
        }}
        div[data-testid="stMetric"] {{
            background-color: {surface};
            border: 1px solid {border};
            border-radius: 10px;
            padding: 12px 14px;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(ttl=3600, show_spinner=False)
def _load_glossary() -> dict[str, dict[str, str]]:
    if not GLOSSARY_PATH.exists():
        return {}
    return json.loads(GLOSSARY_PATH.read_text(encoding="utf-8")).get("terms", {})


@st.cache_data(ttl=900, show_spinner=False)
def _load_market_bundle(
    data_mode: str,
    refresh_nonce: int,
) -> tuple[
    list[ScoredAssetMemo],
    dict[str, TechnicalSummary],
    dict[str, pd.DataFrame],
    MacroSnapshot,
]:
    force = refresh_nonce > 0
    weights_cfg = load_scoring_weights()
    snapshots = load_watchlist_snapshots(data_mode=data_mode, force_refresh=force)
    memos = [score_asset(snap, weights_config=weights_cfg) for snap in snapshots]
    save_score_snapshots(memos)

    tech_summaries: dict[str, TechnicalSummary] = {}
    tech_dfs: dict[str, pd.DataFrame] = {}

    def _fetch_one(snap_item):
        return snap_item.symbol, load_technicals(
            symbol=snap_item.symbol,
            market=snap_item.market,
            currency=snap_item.currency,
            data_mode=data_mode,
            timeframe="6M",
            force_refresh=force,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        for sym, (summary, df) in pool.map(_fetch_one, snapshots):
            tech_summaries[sym] = summary
            tech_dfs[sym] = df

    macro = load_macro_snapshot(data_mode=data_mode, force_refresh=force)
    return memos, tech_summaries, tech_dfs, macro


def _fmt_price(value: Optional[float], currency: str) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.0f} VND" if currency == "VND" else f"${value:,.2f} USD"


def _fmt_converted(value: Optional[float], currency: str, fx_rate: float) -> str:
    if value is None or fx_rate <= 0:
        return "N/A"
    if currency == "USD":
        return f"≈ {value * fx_rate:,.0f} VND"
    return f"≈ ${value / fx_rate:,.2f} USD"


def _fmt_cap(value: Optional[float], currency: str) -> str:
    if value is None:
        return "N/A"
    if currency == "VND":
        if value >= 1e12:
            return f"{value / 1e12:.1f} nghìn tỷ VND"
        if value >= 1e9:
            return f"{value / 1e9:.0f} tỷ VND"
        return f"{value:,.0f} VND"
    if value >= 1e12:
        return f"${value / 1e12:.2f}T"
    if value >= 1e9:
        return f"${value / 1e9:.1f}B"
    if value >= 1e6:
        return f"${value / 1e6:.1f}M"
    return f"${value:,.0f}"


def _fmt_pct(value: Optional[float], signed: bool = False) -> str:
    if value is None:
        return "N/A"
    return f"{value:+.2f}%" if signed else f"{value:.2f}%"


def _fmt_num(value: Optional[float], dec: int = 2) -> str:
    if value is None:
        return "N/A"
    return f"{value:.{dec}f}"


def _render_page_overview(
    memos: list[ScoredAssetMemo],
    tech_map: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    is_dark: bool,
    fx_rate: float,
) -> None:
    st.subheader("Market Overview — Chỉ số thị trường & Tỷ giá")
    g_inds = macro.global_indicators
    for i in range(0, len(g_inds), 4):
        cols = st.columns(4)
        for col, ind in zip(cols, g_inds[i : i + 4]):
            val_txt = (
                f"{ind.value:,.2f} {ind.unit}".strip()
                if ind.value is not None
                else "N/A"
            )
            delta_txt = f"{ind.change_1d_pct:+.2f}%" if ind.change_1d_pct is not None else None
            col.metric(
                label=ind.label,
                value=val_txt,
                delta=delta_txt,
                help=f"Nguồn: {ind.source} | Ngày: {ind.as_of_date or 'N/A'} | Trạng thái: {ind.data_status}",
            )

    regime_cls = {
        "Risk-On": "t-regime-on",
        "Risk-Off": "t-regime-off",
    }.get(macro.regime, "t-regime-neutral")

    rows = [build_screener_row(m, tech_map.get(m.snapshot.symbol)) for m in memos]
    advancing = sum(1 for r in rows if (r["price_change_1d_pct"] or 0) > 0)
    declining = sum(1 for r in rows if (r["price_change_1d_pct"] or 0) < 0)
    unchanged = len(rows) - advancing - declining
    ma20_known = [r for r in rows if r["above_ma20"] is not None]
    ma50_known = [r for r in rows if r["above_ma50"] is not None]
    vol_known = [r["volume_ratio_20d"] for r in rows if r["volume_ratio_20d"] is not None]

    c_reg, c_br = st.columns([2, 1])
    with c_reg:
        drivers_html = "".join(f"<li>{d}</li>" for d in macro.drivers[:4])
        st.markdown(
            f"""
            <div class="{regime_cls}">
                <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
                    <strong style="font-size:1.05rem;">Market Regime: {macro.regime} ({macro.regime_score:+d})</strong>
                    <span class="t-mono" style="font-size:0.84rem;">
                        Cổ phiếu tham khảo: <b>{macro.suggested_equity_pct}</b> · Tiền mặt: <b>{macro.suggested_cash_pct}</b>
                    </span>
                </div>
                <p style="margin:0 0 8px 0;font-size:0.88rem;">{macro.summary}</p>
                <ul style="margin:0;padding-left:18px;font-size:0.82rem;">{drivers_html}</ul>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_br:
        ma20_pct = (
            f"{(sum(1 for r in ma20_known if r['above_ma20']) / len(ma20_known) * 100):.0f}%"
            if ma20_known
            else "N/A"
        )
        ma50_pct = (
            f"{(sum(1 for r in ma50_known if r['above_ma50']) / len(ma50_known) * 100):.0f}%"
            if ma50_known
            else "N/A"
        )
        avg_vol = f"{(sum(vol_known) / len(vol_known)):.2f}x" if vol_known else "N/A"
        st.markdown(
            f"""
            <div class="t-card">
                <div style="font-weight:600;font-size:0.85rem;margin-bottom:10px;">Market Breadth (Watchlist)</div>
                <div style="display:flex;justify-content:space-between;text-align:center;margin-bottom:10px;">
                    <div><div class="t-mono" style="color:#10B981;font-size:1.25rem;font-weight:700;">{advancing}</div><div class="t-muted">Tăng</div></div>
                    <div><div class="t-mono" style="color:#EF4444;font-size:1.25rem;font-weight:700;">{declining}</div><div class="t-muted">Giảm</div></div>
                    <div><div class="t-mono" style="font-size:1.25rem;font-weight:700;">{unchanged}</div><div class="t-muted">Đứng giá</div></div>
                </div>
                <div class="t-mono" style="font-size:0.80rem;line-height:1.7;">
                    <div>Trên MA20: <b>{ma20_pct}</b></div>
                    <div>Trên MA50: <b>{ma50_pct}</b></div>
                    <div>Vol tương đối TB20p: <b>{avg_vol}</b></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Sector Heatmap
    h_left, h_right = st.columns([3, 1])
    h_left.subheader("Watchlist Sector Heatmap")
    hm_market = h_right.radio(
        "Thị trường Heatmap",
        options=["All", "VN", "INTL"],
        horizontal=True,
        label_visibility="collapsed",
        key="hm_market",
    )
    hm_rows = [r for r in rows if hm_market == "All" or r["market"] == hm_market]
    if hm_rows:
        st.plotly_chart(
            build_sector_heatmap_chart(hm_rows, is_dark=is_dark),
            use_container_width=True,
        )

    st.subheader("Macro Intelligence Snapshot (Việt Nam & Toàn cầu)")
    macro_cards = [*macro.vn_indicators[:4], *macro.global_macro_config[:4]]
    for i in range(0, len(macro_cards), 4):
        cols = st.columns(4)
        for col, ind in zip(cols, macro_cards[i : i + 4]):
            val_txt = f"{ind.value} {ind.unit}".strip() if ind.value is not None else "N/A"
            col.metric(
                label=ind.label,
                value=val_txt,
                help=f"Trạng thái: {ind.data_status} | Nguồn: {ind.source} | Ngày: {ind.as_of_date}\n{ind.note}",
            )
    st.caption(
        f"Tỷ giá quy đổi hiển thị UI: 1 USD = {fx_rate:,.0f} VND "
        f"(nguồn: {FX_RATE_SOURCE}, ngày: {FX_RATE_AS_OF}). Engine tính điểm tách riêng VND và USD."
    )


def _render_page_screener(
    memos: list[ScoredAssetMemo],
    tech_map: dict[str, TechnicalSummary],
    market_filter: str,
) -> None:
    st.subheader("Stock & ETF Discovery Screener")
    all_rows = [build_screener_row(m, tech_map.get(m.snapshot.symbol)) for m in memos]
    sectors = ["All", *sorted({r["sector"] for r in all_rows})]

    saved_filters = list_screener_filters()
    if saved_filters:
        p1, p2, p3 = st.columns([3, 1, 1])
        preset_map = {f["name"]: f for f in saved_filters}
        chosen_preset = p1.selectbox(
            "Áp dụng bộ lọc đã lưu",
            options=["(Không dùng preset)", *preset_map.keys()],
        )
        if chosen_preset != "(Không dùng preset)" and p2.button("Nạp preset"):
            st.session_state["scr_preset"] = preset_map[chosen_preset]["criteria"]
        if chosen_preset != "(Không dùng preset)" and p3.button("Xóa preset"):
            delete_screener_filter(preset_map[chosen_preset]["id"])
            st.rerun()

    preset = st.session_state.get("scr_preset", {})

    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
    search = f1.text_input("Tìm mã, tên công ty hoặc ngành", value=preset.get("search", ""))
    asset_type = f2.selectbox("Loại tài sản", ["All", "stock", "etf"])
    sector = f3.selectbox("Ngành", sectors)
    val_band = f4.selectbox(
        "Định giá tương đối",
        ["All", "Undervalued", "Fairly Valued", "Overvalued", "Insufficient Data"],
    )

    n1, n2, n3, n4, n5, n6 = st.columns(6)
    max_pe = n1.number_input("P/E tối đa (0 = bỏ qua)", min_value=0.0, value=float(preset.get("max_pe") or 0.0), step=1.0)
    max_pb = n2.number_input("P/B tối đa (0 = bỏ qua)", min_value=0.0, value=float(preset.get("max_pb") or 0.0), step=0.5)
    min_roe = n3.number_input("ROE tối thiểu % (0 = bỏ qua)", min_value=0.0, value=float(preset.get("min_roe") or 0.0), step=1.0)
    max_de = n4.number_input("Debt/Equity tối đa (0 = bỏ qua)", min_value=0.0, value=float(preset.get("max_de") or 0.0), step=0.2)
    min_score = n5.number_input("Điểm tối thiểu", min_value=0.0, max_value=100.0, value=float(preset.get("min_score") or 0.0), step=5.0)
    max_flags = n6.number_input("Số cờ đỏ tối đa", min_value=0, max_value=10, value=int(preset.get("max_red_flags", 10)))

    t1, t2, t3, t4, t5, t6 = st.columns(6)
    above_ma20 = t1.checkbox("Trên MA20", value=bool(preset.get("above_ma20", False)))
    above_ma50 = t2.checkbox("Trên MA50", value=bool(preset.get("above_ma50", False)))
    macd_bull = t3.checkbox("MACD > 0", value=bool(preset.get("macd_bullish", False)))
    vol_surge = t4.checkbox("Vol ≥ 1.5x", value=bool(preset.get("volume_surge", False)))
    pos_fcf = t5.checkbox("FCF Dương", value=bool(preset.get("positive_fcf", False)))
    near_high = t6.checkbox("Gần đỉnh 52W", value=bool(preset.get("near_52w_high", False)))

    criteria: dict[str, Any] = {
        "market": market_filter,
        "asset_type": asset_type,
        "sector": sector,
        "search": search,
        "valuation_band": val_band,
        "max_pe": max_pe if max_pe > 0 else None,
        "max_pb": max_pb if max_pb > 0 else None,
        "min_roe": min_roe if min_roe > 0 else None,
        "max_de": max_de if max_de > 0 else None,
        "min_score": min_score if min_score > 0 else None,
        "max_red_flags": max_flags,
        "above_ma20": True if above_ma20 else None,
        "above_ma50": True if above_ma50 else None,
        "macd_bullish": True if macd_bull else None,
        "volume_surge": True if vol_surge else None,
        "positive_fcf": True if pos_fcf else None,
        "near_52w_high": True if near_high else None,
    }
    filtered = filter_screener_rows(all_rows, criteria)

    a1, a2, a3 = st.columns([2, 1, 1])
    new_filter_name = a1.text_input("Lưu bộ lọc hiện tại với tên", placeholder="vd: Cổ phiếu VN chất lượng cao")
    if a2.button("Lưu bộ lọc", use_container_width=True) and new_filter_name.strip():
        save_screener_filter(new_filter_name.strip(), criteria)
        st.success(f"Đã lưu bộ lọc '{new_filter_name.strip()}'.")
        st.rerun()
    a3.download_button(
        label="Xuất CSV",
        data=export_screener_csv(filtered),
        file_name="dual_market_screener.csv",
        mime="text/csv",
        use_container_width=True,
    )

    if not filtered:
        st.info("Không có mã nào khớp bộ lọc hiện tại (các mã thiếu chỉ số lọc sẽ không bị điền giả).")
        return

    df_disp = pd.DataFrame(
        [
            {
                "Mã": r["symbol"],
                "TT": r["market"],
                "Loại": r["asset_type"].upper(),
                "Ngành": r["sector"],
                "Nguồn": r["source_badge"].upper(),
                "Ngày": r["as_of_date"],
                "Giá gốc": _fmt_price(r["current_price"], r["currency"]),
                "Điểm": r["total_score"],
                "P/E": r["pe_ratio"],
                "P/B": r["pb_ratio"],
                "ROE %": r["roe_pct"],
                "D/E": r["debt_to_equity"],
                "RSI(14)": r["rsi14"],
                "Định giá": r["valuation_band"],
                "Kỹ thuật": r["technical_signal"],
                "Cờ đỏ": r["red_flag_count"],
                "Tin cậy": r["confidence_level"].upper(),
            }
            for r in filtered
        ]
    )
    st.dataframe(df_disp, use_container_width=True, hide_index=True)
    st.caption("Lưu ý: Điểm cao chỉ là tín hiệu ưu tiên nghiên cứu, không mặc định là khuyến nghị mua.")


def _render_page_deep_analysis(
    memos: list[ScoredAssetMemo],
    data_mode: str,
    is_dark: bool,
    fx_rate: float,
    glossary: dict[str, dict[str, str]],
) -> None:
    symbols = [m.snapshot.symbol for m in sorted(memos, key=lambda x: x.total_score, reverse=True)]
    default_sym = st.session_state.get("selected_symbol", symbols[0])
    if default_sym not in symbols:
        default_sym = symbols[0]

    top1, top2 = st.columns([2, 3])
    chosen_sym = top1.selectbox(
        "Chọn mã để phân tích chuyên sâu",
        options=symbols,
        index=symbols.index(default_sym),
    )
    st.session_state["selected_symbol"] = chosen_sym
    timeframe = top2.radio(
        "Khung thời gian biểu đồ",
        options=["1D", "1W", "1M", "3M", "6M", "1Y", "3Y", "5Y"],
        index=4,
        horizontal=True,
    )

    memo = attach_narrative(next(m for m in memos if m.snapshot.symbol == chosen_sym))
    s = memo.snapshot
    f = s.fundamentals
    e = s.etf_metrics
    val_band = classify_valuation_band(memo)
    tech, tech_df = load_technicals(
        symbol=s.symbol,
        market=s.market,
        currency=s.currency,
        data_mode=data_mode,
        timeframe=timeframe,
    )

    # A. Corporate Header
    st.markdown(
        f"""
        <div class="t-card">
            <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:12px;">
                <div>
                    <div style="font-size:1.25rem;font-weight:700;">
                        <span class="t-mono" style="color:#3B82F6;">{s.symbol}</span> · {s.name}
                    </div>
                    <div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:6px;">
                        <span class="t-badge">{s.market} · {s.exchange} · {s.currency}</span>
                        <span class="t-badge t-badge-blue">{s.sector or 'General'}</span>
                        <span class="t-badge t-badge-green">{classify_source_badge(s.source).upper()}</span>
                        <span class="t-badge">{STATUS_LABELS_VI.get(memo.research_status, memo.research_status)}</span>
                    </div>
                    <div class="t-muted" style="margin-top:6px;">
                        Nguồn dữ liệu: <code>{s.source}</code> · Cập nhật: <code>{s.as_of.strftime('%Y-%m-%d')}</code>
                    </div>
                </div>
                <div style="text-align:right;">
                    <div class="t-mono" style="font-size:1.55rem;font-weight:700;">{_fmt_price(s.price.current_price, s.currency)}</div>
                    <div class="t-mono" style="font-size:0.85rem;">
                        1D: <b>{_fmt_pct(s.price.price_change_1d_pct, True)}</b> ·
                        <span class="t-muted">{_fmt_converted(s.price.current_price, s.currency, fx_rate)}</span>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    h1, h2, h3, h4, h5, h6 = st.columns(6)
    h1.metric("AUM" if s.asset_type == "etf" else "Market Cap", _fmt_cap(f.market_cap if f else (e.aum if e else None), s.currency))
    h2.metric("P/E", _fmt_num(f.pe_ratio if f else (e.pe_ratio if e else None), 1), help=glossary.get("PE", {}).get("short"))
    h3.metric("P/B", _fmt_num(f.pb_ratio if f else None, 2), help=glossary.get("PB", {}).get("short"))
    h4.metric("ROE", _fmt_pct(f.roe_pct if f else None), help=glossary.get("ROE", {}).get("short"))
    h5.metric("Định giá tương đối", val_band)
    h6.metric(
        "Độ tin cậy",
        f"{memo.data_quality.confidence_level.upper()} ({memo.data_quality.completeness_ratio * 100:.0f}%)",
        help=glossary.get("DATA_QUALITY", {}).get("short"),
    )

    # B. Interactive Chart with 8 indicator toggles
    st.subheader("Biểu đồ kỹ thuật tương tác")
    ic = st.columns(8)
    show_ma20 = ic[0].checkbox("MA20", True)
    show_ma50 = ic[1].checkbox("MA50", True)
    show_ma200 = ic[2].checkbox("MA200", True)
    show_bb = ic[3].checkbox("Bollinger", False)
    show_sr = ic[4].checkbox("Hỗ trợ/KC", True)
    show_vol = ic[5].checkbox("Volume", True)
    show_rsi = ic[6].checkbox("RSI(14)", True)
    show_macd = ic[7].checkbox("MACD", False)

    if tech_df.empty:
        st.warning("Chưa có dữ liệu OHLCV cho mã này (DATA_MODE=mock hoặc nguồn không trả về lịch sử). Không vẽ biểu đồ giả.")
    else:
        fig = build_deep_candlestick_chart(
            symbol=s.symbol,
            currency=s.currency,
            df=tech_df,
            tech=tech,
            is_dark=is_dark,
            show_ma20=show_ma20,
            show_ma50=show_ma50,
            show_ma200=show_ma200,
            show_bb=show_bb,
            show_sr=show_sr,
            show_volume=show_vol,
            show_rsi=show_rsi,
            show_macd=show_macd,
        )
        st.plotly_chart(fig, use_container_width=True)

    # G. Research Scores & E. Technical Explanations
    col_s, col_t = st.columns(2)
    with col_s:
        st.subheader(f"Research Score Breakdown ({memo.total_score:.1f} / 100)")
        crit_cnt = sum(1 for rf in memo.red_flags if rf.severity == "critical")
        warn_cnt = sum(1 for rf in memo.red_flags if rf.severity == "warning")
        dq_pen = 0 if memo.data_quality.confidence_level == "high" else (12 if memo.data_quality.confidence_level == "medium" else 25)
        risk_score = max(0.0, round(100.0 - crit_cnt * 25.0 - warn_cnt * 12.0 - dq_pen, 1))
        val_p = next((p.score for p in memo.pillar_scores if "valuation" in p.pillar), None)

        sc1, sc2, sc3, sc4 = st.columns(4)
        sc1.metric("Fundamental", f"{memo.total_score:.1f}")
        sc2.metric("Technical", f"{tech.technical_score:.1f}" if tech.technical_score is not None else "N/A")
        sc3.metric("Valuation", f"{val_p:.1f}" if val_p is not None else "N/A")
        sc4.metric("Risk Health", f"{risk_score:.1f}")

        st.plotly_chart(
            build_pillar_bar_chart([p.model_dump() for p in memo.pillar_scores], is_dark=is_dark),
            use_container_width=True,
        )

    with col_t:
        st.subheader(f"Giải thích kỹ thuật ({tech.signal_label})")
        if not tech.explanations:
            st.info("Chưa có dữ liệu OHLCV để giải thích các chỉ báo kỹ thuật.")
        else:
            for ex in tech.explanations:
                st.markdown(
                    f"""
                    <div class="t-card">
                        <div style="font-weight:600;color:#3B82F6;font-size:0.84rem;">{ex['indicator']}</div>
                        <div style="font-size:0.84rem;margin:4px 0;">{ex['reading']}</div>
                        <div class="t-muted">Cần quan sát tiếp: {ex['watch_next']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    # C & D. Fundamentals + Peer Comparison | F. Risk & Narrative
    col_f, col_r = st.columns(2)
    with col_f:
        st.subheader("Nền tảng cơ bản & So sánh cùng thị trường")
        if s.asset_type == "stock" and f is not None:
            fund_df = pd.DataFrame(
                [
                    ("P/E", _fmt_num(f.pe_ratio, 1)),
                    ("P/B", _fmt_num(f.pb_ratio, 2)),
                    ("EV/EBITDA", _fmt_num(f.ev_ebitda, 1)),
                    ("ROE / ROA", f"{_fmt_pct(f.roe_pct)} / {_fmt_pct(f.roa_pct)}"),
                    ("Biên lợi nhuận ròng", _fmt_pct(f.net_margin_pct)),
                    ("Tăng trưởng DT / EPS YoY", f"{_fmt_pct(f.revenue_growth_yoy_pct, True)} / {_fmt_pct(f.eps_growth_yoy_pct, True)}"),
                    ("Debt/Equity · Current Ratio", f"{_fmt_num(f.debt_to_equity, 2)} · {_fmt_num(f.current_ratio, 2)}"),
                    ("Free Cash Flow · Div Yield", f"{_fmt_cap(f.free_cash_flow, s.currency)} · {_fmt_pct(f.dividend_yield_pct)}"),
                ],
                columns=["Chỉ số", "Giá trị"],
            )
            st.dataframe(fund_df, use_container_width=True, hide_index=True)
        elif e is not None:
            etf_df = pd.DataFrame(
                [
                    ("Expense Ratio", _fmt_pct(e.expense_ratio_pct)),
                    ("AUM", _fmt_cap(e.aum, s.currency)),
                    ("Số mã nắm giữ", str(e.holdings_count) if e.holdings_count is not None else "N/A"),
                    ("Tracking Error", _fmt_pct(e.tracking_error_pct)),
                    ("Dividend Yield", _fmt_pct(e.dividend_yield_pct)),
                    ("P/E tham chiếu", _fmt_num(e.pe_ratio, 1)),
                ],
                columns=["Chỉ số ETF", "Giá trị"],
            )
            st.dataframe(etf_df, use_container_width=True, hide_index=True)

        peers = [m for m in memos if m.snapshot.market == s.market and m.snapshot.asset_type == s.asset_type]
        peer_df = pd.DataFrame(
            [
                {
                    "Mã": m.snapshot.symbol,
                    "Điểm": m.total_score,
                    "P/E": m.snapshot.fundamentals.pe_ratio if m.snapshot.fundamentals else (m.snapshot.etf_metrics.pe_ratio if m.snapshot.etf_metrics else None),
                    "P/B": m.snapshot.fundamentals.pb_ratio if m.snapshot.fundamentals else None,
                    "ROE %": m.snapshot.fundamentals.roe_pct if m.snapshot.fundamentals else None,
                    "Định giá": classify_valuation_band(m),
                }
                for m in peers
            ]
        )
        st.markdown(f"**So sánh cùng nhóm ({s.market} · {s.asset_type.upper()})**")
        st.dataframe(peer_df, use_container_width=True, hide_index=True)

    with col_r:
        st.subheader(f"Risk Analysis & Red Flags ({len(memo.red_flags)})")
        if not memo.red_flags:
            st.success("Chưa kích hoạt cờ đỏ tự động nào.")
        else:
            for rf in memo.red_flags:
                if rf.severity == "critical":
                    st.error(f"**{rf.title}** — {rf.explanation}")
                else:
                    st.warning(f"**{rf.title}** — {rf.explanation}")
        if memo.data_quality.missing_fields:
            st.info(f"Data Quality Risk — Thiếu dữ liệu (`None`): `{', '.join(memo.data_quality.missing_fields)}`")

        nar = memo.narrative
        if nar is not None:
            st.markdown(f"**Nhận định nghiên cứu** (`{nar.generated_by}`)")
            st.write(nar.summary)
            with st.expander("Xem chi tiết Luận điểm tích cực, Phản biện & Điều kiện sai", expanded=True):
                st.markdown("*Điểm tích cực:*")
                for b in nar.bull_points:
                    st.write(f"- {b}")
                st.markdown("*Phản biện & rủi ro:*")
                for c in nar.bear_counterpoints:
                    st.write(f"- {c}")
                st.markdown("*Điều kiện sai (Invalidation triggers):*")
                for inv in nar.invalidation_triggers:
                    st.write(f"- {inv}")

    # SQLite History & Personal Note / Alert
    st.divider()
    c_hist, c_note = st.columns(2)
    with c_hist:
        st.subheader("Lịch sử điểm số (SQLite)")
        hist_rows = get_score_history(symbol=s.symbol, market=s.market)
        if hist_rows:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Ngày": r["run_date"],
                            "Điểm": r["total_score"],
                            "Tin cậy": r["confidence_level"].upper(),
                            "Cờ đỏ": r["red_flag_count"],
                            "Nguồn": r["source"],
                        }
                        for r in hist_rows
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
            if len(hist_rows) >= 2:
                chart_df = pd.DataFrame(hist_rows)[["run_date", "total_score"]].sort_values("run_date").set_index("run_date")
                st.line_chart(chart_df)
        else:
            st.info("Chưa có lịch sử điểm lưu trong SQLite.")

    with c_note:
        st.subheader("Ghi chú cá nhân & Cảnh báo giá")
        saved_note = get_user_note(symbol=s.symbol, market=s.market)
        default_note = saved_note["note"] if saved_note else (s.user_note or "")
        note_input = st.text_area("Ghi chú nghiên cứu", value=default_note, height=110, key=f"note_{s.market}_{s.symbol}")
        if st.button("Lưu ghi chú", key=f"btn_note_{s.market}_{s.symbol}"):
            save_user_note(s.symbol, s.market, note_input.strip())
            st.success("Đã lưu ghi chú vào SQLite.")

        alerts = list_watchlist_alerts()
        cur_alert = alerts.get((s.symbol, s.market))
        al1, al2, al3 = st.columns([1, 2, 1])
        wp = al1.number_input(
            f"Giá theo dõi ({s.currency})",
            min_value=0.0,
            value=float(cur_alert["watch_price"]) if (cur_alert and cur_alert["watch_price"]) else 0.0,
            step=100.0 if s.currency == "VND" else 1.0,
            key=f"wp_{s.market}_{s.symbol}",
        )
        cnote = al2.text_input(
            "Điều kiện cảnh báo",
            value=cur_alert["condition_note"] if cur_alert else "",
            key=f"cn_{s.market}_{s.symbol}",
        )
        if al3.button("Đặt cảnh báo", key=f"btn_al_{s.market}_{s.symbol}"):
            save_watchlist_alert(s.symbol, s.market, wp if wp > 0 else None, cnote)
            st.success("Đã lưu cảnh báo giá.")


def _render_page_macro(macro: MacroSnapshot) -> None:
    st.subheader(f"Macro & Economic Intelligence — Regime: {macro.regime}")
    st.write(macro.summary)
    st.caption(f"Mức độ không chắc chắn: **{macro.uncertainty_level}**")

    s_col, p_col = st.columns(2)
    with s_col:
        st.markdown("**Yếu tố đang hỗ trợ thị trường**")
        if macro.supporting_factors:
            for x in macro.supporting_factors:
                st.success(x)
        else:
            st.info("Chưa có yếu tố hỗ trợ nổi bật.")
    with p_col:
        st.markdown("**Yếu tố đang gây áp lực**")
        if macro.pressure_factors:
            for x in macro.pressure_factors:
                st.error(x)
        else:
            st.info("Chưa ghi nhận yếu tố áp lực mạnh.")

    st.divider()
    g_col, v_col = st.columns(2)
    with g_col:
        st.subheader("Global Macro & Benchmarks")
        g_rows = [
            {
                "Chỉ số": ind.label,
                "Giá trị": f"{ind.value:,.2f} {ind.unit}".strip() if ind.value is not None else "N/A",
                "1D": _fmt_pct(ind.change_1d_pct, True),
                "Trạng thái": ind.data_status.upper(),
                "Nguồn": ind.source,
                "Ngày": ind.as_of_date or "N/A",
            }
            for ind in [*macro.global_macro_config, *macro.global_indicators]
        ]
        st.dataframe(pd.DataFrame(g_rows), use_container_width=True, hide_index=True)

    with v_col:
        st.subheader(f"Vietnam Macro (cập nhật: {macro.vn_macro_as_of})")
        v_rows = [
            {
                "Chỉ số": ind.label,
                "Giá trị": f"{ind.value:,.2f} {ind.unit}".strip() if ind.value is not None else "N/A",
                "Trạng thái": ind.data_status.upper(),
                "Nguồn": ind.source,
                "Ghi chú": ind.note,
            }
            for ind in macro.vn_indicators
        ]
        st.dataframe(pd.DataFrame(v_rows), use_container_width=True, hide_index=True)

    st.subheader("Sự kiện kinh tế cần theo dõi")
    st.dataframe(pd.DataFrame(macro.economic_events), use_container_width=True, hide_index=True)


def _render_page_portfolio(
    memos: list[ScoredAssetMemo],
    tech_dfs: dict[str, pd.DataFrame],
    fx_rate: float,
    is_dark: bool,
) -> None:
    sub_w, sub_p = st.tabs(["Watchlist Manager", "Portfolio Simulator (Giả lập)"])
    memos_by_sym = {m.snapshot.symbol: m for m in memos}

    with sub_w:
        st.subheader("Thêm mã mới vào Watchlist (khóa chuẩn VN/VND · INTL/USD)")
        with st.form("add_watchlist_form"):
            c1, c2, c3, c4, c5, c6 = st.columns(6)
            sym = c1.text_input("Mã (vd: VNM, AMD)")
            name = c2.text_input("Tên doanh nghiệp")
            mkt = c3.selectbox("Thị trường", ["VN", "INTL"])
            exch = c4.selectbox("Sàn", ["HOSE", "HNX", "UPCOM", "NASDAQ", "NYSE", "AMEX", "ETF_US"])
            atype = c5.selectbox("Loại", ["stock", "etf"])
            sec = c6.text_input("Ngành", value="General")
            submitted = st.form_submit_button("Thêm vào Watchlist")
            if submitted:
                try:
                    add_watchlist_asset(sym, name, mkt, exch, atype, sec)
                    st.cache_data.clear()
                    st.success(f"Đã thêm {sym.upper()} ({mkt}/{exch}).")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        notes = list_all_user_notes()
        alerts = list_watchlist_alerts()
        w_df = pd.DataFrame(
            [
                {
                    "Mã": m.snapshot.symbol,
                    "TT": m.snapshot.market,
                    "Sàn": m.snapshot.exchange,
                    "Ngành": m.snapshot.sector or "General",
                    "Giá gốc": _fmt_price(m.snapshot.price.current_price, m.snapshot.currency),
                    "Điểm": m.total_score,
                    "Giá cảnh báo": (
                        _fmt_price(alerts[(m.snapshot.symbol, m.snapshot.market)]["watch_price"], m.snapshot.currency)
                        if (m.snapshot.symbol, m.snapshot.market) in alerts
                        else "—"
                    ),
                    "Ghi chú": (
                        notes[(m.snapshot.symbol, m.snapshot.market)]["note"]
                        if (m.snapshot.symbol, m.snapshot.market) in notes
                        else (m.snapshot.user_note or "—")
                    ),
                }
                for m in memos
            ]
        )
        st.dataframe(w_df, use_container_width=True, hide_index=True)

        d1, d2 = st.columns([2, 1])
        del_target = d1.selectbox("Xóa mã khỏi Watchlist", options=[f"{m.snapshot.market}:{m.snapshot.symbol}" for m in memos])
        if d2.button("Xóa mã đã chọn"):
            mkt_d, sym_d = del_target.split(":")
            if remove_watchlist_asset(sym_d, mkt_d):
                st.cache_data.clear()
                st.success(f"Đã xóa {sym_d} khỏi {mkt_d}.")
                st.rerun()

    with sub_p:
        st.info("Công cụ mô phỏng phân bổ & rủi ro — không thực hiện giao dịch thật. Khối VND và USD luôn tính tách biệt ở lớp gốc.")
        with st.form("add_pos_form"):
            p1, p2, p3, p4 = st.columns(4)
            pos_sym = p1.selectbox("Chọn mã", options=[m.snapshot.symbol for m in memos])
            pos_w = p2.number_input("Tỷ trọng giả lập (%)", min_value=0.0, max_value=100.0, value=25.0, step=5.0)
            pos_qty = p3.number_input("Số lượng (tùy chọn)", min_value=0.0, value=0.0, step=10.0)
            pos_cost = p4.number_input("Giá vốn gốc (tùy chọn)", min_value=0.0, value=0.0, step=100.0)
            if st.form_submit_button("Lưu vị thế giả lập"):
                target_m = memos_by_sym[pos_sym].snapshot.market
                save_portfolio_position(pos_sym, target_m, pos_w, pos_qty, pos_cost)
                st.success(f"Đã lưu vị thế {pos_sym}.")
                st.rerun()

        raw_pos = list_portfolio_positions()
        sim = simulate_portfolio(raw_pos, memos_by_sym, ohlcv_by_symbol=tech_dfs, usd_vnd_display_rate=fx_rate)
        if not sim["positions"]:
            st.warning("Chưa có vị thế giả lập nào. Hãy thêm 2–5 mã ở trên để tính Concentration Risk (HHI) và tương quan.")
            return

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Khối VN (VND gốc)", _fmt_price(sim["native_totals"]["VN"]["total_value"], "VND"))
        k2.metric("Khối INTL (USD gốc)", _fmt_price(sim["native_totals"]["INTL"]["total_value"], "USD"))
        k3.metric(
            "Concentration (HHI)",
            f"{sim['risk_metrics']['hhi']} (Top3: {sim['risk_metrics']['top3_weight_pct']}%)",
            help=sim["risk_metrics"]["concentration_level"],
        )
        k4.metric("Điểm TB danh mục", f"{sim['risk_metrics']['weighted_research_score']} / 100")

        ch1, ch2 = st.columns(2)
        with ch1:
            st.markdown("**Phân bổ theo ngành (%)**")
            st.plotly_chart(build_portfolio_donut(sim["allocation_by_sector"], is_dark=is_dark), use_container_width=True)
        with ch2:
            st.markdown("**Hiệu suất giả lập (Base = 100 từ OHLCV thực)**")
            if len(sim["simulated_curve"]) >= 2:
                c_df = pd.DataFrame(sim["simulated_curve"]).set_index("date")
                st.line_chart(c_df)
            else:
                st.info("Cần tối thiểu 2 mã có lịch sử OHLCV live/cached để vẽ đường hiệu suất giả lập.")

        if sim["correlation_matrix"]:
            st.markdown("**Ma trận tương quan lợi suất giữa các mã**")
            st.plotly_chart(build_correlation_heatmap(sim["correlation_matrix"], is_dark=is_dark), use_container_width=True)

        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Mã": p["symbol"],
                        "TT": f"{p['market']}/{p['currency']}",
                        "Tỷ trọng %": p["effective_weight_pct"],
                        "SL": p["quantity"],
                        "Giá gốc": _fmt_price(p["current_price"], p["currency"]),
                        "PnL %": _fmt_pct(p["pnl_pct"], True),
                        "Điểm": p["total_score"],
                        "Cờ đỏ": p["red_flag_count"],
                    }
                    for p in sim["positions"]
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
        rm1, rm2 = st.columns([2, 1])
        rm_choice = rm1.selectbox("Xóa vị thế giả lập", options=[f"{p['market']}:{p['symbol']}" for p in sim["positions"]])
        if rm2.button("Xóa vị thế"):
            mkt_r, sym_r = rm_choice.split(":")
            delete_portfolio_position(sym_r, mkt_r)
            st.rerun()


def _render_page_radar(
    memos: list[ScoredAssetMemo],
    tech_map: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
) -> None:
    radar = build_opportunity_radar(memos, tech_map, macro)
    st.subheader(f"Daily Research & Opportunity Radar — Regime: {radar['macro_regime']}")
    groups = radar["groups"]
    group_labels = ["Tất cả 6 nhóm", *[f"{g['title']} ({g['count']})" for g in groups]]
    selected_label = st.selectbox("Lọc theo nhóm cơ hội", options=group_labels)

    for g in groups:
        if selected_label != "Tất cả 6 nhóm" and not selected_label.startswith(g["title"]):
            continue
        st.markdown(f"### {g['title']} ({g['count']})")
        st.caption(g["subtitle"])
        if not g["cards"]:
            st.info("Hôm nay chưa có mã nào thuộc nhóm này.")
            continue
        for i in range(0, len(g["cards"]), 2):
            cols = st.columns(2)
            for col, card in zip(cols, g["cards"][i : i + 2]):
                pos_html = "".join(f"<li>{x}</li>" for x in card["positives"])
                neg_html = "".join(f"<li>{x}</li>" for x in card["negatives"])
                with col:
                    st.markdown(
                        f"""
                        <div class="t-card">
                            <div style="display:flex;justify-content:space-between;align-items:center;">
                                <strong class="t-mono" style="color:#3B82F6;font-size:1rem;">{card['symbol']} · {card['market']}</strong>
                                <span class="t-badge t-badge-blue">{card['total_score']}/100</span>
                            </div>
                            <div class="t-muted" style="margin:3px 0 8px 0;">
                                {card['name']} · {_fmt_price(card['current_price'], card['currency'])} · {card['valuation_band']} · {card['technical_signal']}
                            </div>
                            <div style="font-size:0.83rem;margin-bottom:8px;"><b>Lý do vào nhóm:</b> {card['why_selected']}</div>
                            <div style="font-size:0.80rem;">
                                <b style="color:#10B981;">Tích cực:</b><ul style="margin:2px 0 6px 16px;">{pos_html}</ul>
                                <b style="color:#EF4444;">Rủi ro / Tiêu cực:</b><ul style="margin:2px 0 6px 16px;">{neg_html}</ul>
                                <div><b>Vùng theo dõi:</b> <code>{card['watch_zone']}</code></div>
                                <div><b>Điều kiện mất hiệu lực:</b> <span style="color:#F59E0B;">{card['invalidation_trigger']}</span></div>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )


def _render_page_copilot(
    memos: list[ScoredAssetMemo],
    tech_map: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    llm_provider: str,
) -> None:
    st.subheader("AI Research Copilot — 3 Chế độ phân tích")
    mode_map: dict[str, CopilotMode] = {
        "Research Mode (Chuyên sâu)": "research",
        "Beginner Mode (Dễ hiểu + Ví dụ)": "beginner",
        "Challenge Mode (Phản biện & Tìm rủi ro)": "challenge",
    }
    chosen_label = st.radio("Chọn chế độ AI", options=list(mode_map.keys()), horizontal=True)
    mode: CopilotMode = mode_map[chosen_label]
    st.caption(f"Provider: `{llm_provider}` · Phân tách rõ **Facts · Analysis · Assumptions** (chỉ đọc JSON tính sẵn).")

    if "v3_chat" not in st.session_state:
        st.session_state["v3_chat"] = [
            {
                "role": "assistant",
                "content": "Chào bạn! Hãy chọn chế độ phân tích phía trên và hỏi về bất kỳ mã nào trong watchlist hoặc bối cảnh vĩ mô.",
                "producer": "system",
            }
        ]

    q1, q2, q3, q4 = st.columns(4)
    quick_q: Optional[str] = None
    if q1.button("Phân tích FPT"):
        quick_q = "Phân tích toàn diện cổ phiếu FPT theo dữ liệu hiện có."
    if q2.button("So sánh FPT & MWG"):
        quick_q = "So sánh FPT và MWG về cơ bản, kỹ thuật và rủi ro."
    if q3.button("Giải thích P/E & P/B"):
        quick_q = "Giải thích P/E và P/B cho người mới kèm ví dụ."
    if q4.button("Phản biện HPG"):
        quick_q = "Những rủi ro nào tôi chưa chú ý ở HPG và điều kiện nào khiến luận điểm sai?"

    for m in st.session_state["v3_chat"]:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("producer") and m["producer"] != "system":
                st.caption(f"Mode: `{m.get('mode')}` · Producer: `{m['producer']}`")

    typed = st.chat_input("Hỏi về mã trong watchlist (vd: Vì sao VCB hạ độ tin cậy? So sánh VOO và QQQ?)...")
    prompt = quick_q or typed
    if prompt:
        st.session_state["v3_chat"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        ans, producer = answer_copilot_question(
            question=prompt,
            memos=memos,
            technicals_by_symbol=tech_map,
            macro=macro,
            provider=llm_provider,
            mode=mode,
        )
        st.session_state["v3_chat"].append(
            {"role": "assistant", "content": ans, "producer": producer, "mode": mode}
        )
        with st.chat_message("assistant"):
            st.markdown(ans)
            st.caption(f"Mode: `{mode}` · Producer: `{producer}`")


def main() -> None:
    st.set_page_config(
        page_title="Dual-Market Watchlist Agent v3",
        layout="wide",
    )

    glossary = _load_glossary()
    if "refresh_nonce" not in st.session_state:
        st.session_state["refresh_nonce"] = 0

    with st.sidebar:
        st.markdown("### DUAL-MARKET v3")
        st.caption("AI Stock Research Terminal")

        page = st.radio("Điều hướng", options=PAGES, label_visibility="collapsed")
        st.divider()

        is_dark = st.toggle("Dark Mode (Fintech Terminal)", value=True)
        market_filter = st.radio("Thị trường", options=["All", "VN", "INTL"], horizontal=True)

        default_mode = _get_setting("DATA_MODE", "auto").strip().lower()
        mode_opts = ["auto", "mock", "live"]
        data_mode = st.selectbox(
            "Chế độ dữ liệu (DATA_MODE)",
            options=mode_opts,
            index=mode_opts.index(default_mode) if default_mode in mode_opts else 0,
        )
        fx_rate = st.number_input(
            "Tỷ giá hiển thị USD/VND",
            min_value=1000.0,
            max_value=100000.0,
            value=DEFAULT_FX_RATE,
            step=100.0,
        )

        if st.button("Làm mới dữ liệu (bỏ qua cache)", use_container_width=True):
            st.session_state["refresh_nonce"] += 1
            st.cache_data.clear()

        with st.expander("Learning Center — Từ điển tài chính"):
            q_term = st.text_input("Tìm thuật ngữ", placeholder="P/E, ROE, RSI, HHI...", key="gl_q")
            for _, term in glossary.items():
                if not q_term or q_term.lower() in term["title"].lower() or q_term.lower() in term["short"].lower():
                    st.markdown(f"**{term['title']}**")
                    st.caption(f"{term['short']} — *Ví dụ:* {term['example']}")

        llm_provider = _get_setting("LLM_PROVIDER", "mock").strip().lower()
        st.divider()
        st.caption(f"DATA: `{data_mode}` · AI: `{llm_provider}`")
        st.caption(DEFAULT_DISCLAIMER)

    _inject_terminal_css(is_dark=is_dark)

    memos_all, tech_map, tech_dfs, macro = _load_market_bundle(
        data_mode=data_mode,
        refresh_nonce=st.session_state["refresh_nonce"],
    )
    memos = [m for m in memos_all if market_filter == "All" or m.snapshot.market == market_filter]

    # Top Terminal Header Strip
    st.markdown(
        f"""
        <div class="t-header-strip">
            <div>
                <strong style="font-size:1.05rem;">{page}</strong>
                <span class="t-muted" style="margin-left:10px;">Dual-Market Watchlist Agent v3</span>
            </div>
            <div class="t-mono" style="font-size:0.78rem;display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
                <span class="t-badge t-badge-green">MODE: {data_mode.upper()}</span>
                <span class="t-badge t-badge-blue">REGIME: {macro.regime}</span>
                <span class="t-badge">FX HIỂN THỊ: {fx_rate:,.0f} VND</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not memos:
        st.warning("Không có mã nào khớp bộ lọc thị trường hiện tại.")
        return

    if page == "Market Overview":
        _render_page_overview(memos, tech_map, macro, is_dark=is_dark, fx_rate=fx_rate)
    elif page == "Stock Screener":
        _render_page_screener(memos_all, tech_map, market_filter=market_filter)
    elif page == "Deep Analysis":
        _render_page_deep_analysis(memos_all, data_mode=data_mode, is_dark=is_dark, fx_rate=fx_rate, glossary=glossary)
    elif page == "Macro Intelligence":
        _render_page_macro(macro)
    elif page == "Watchlist & Portfolio":
        _render_page_portfolio(memos_all, tech_dfs=tech_dfs, fx_rate=fx_rate, is_dark=is_dark)
    elif page == "Daily Radar":
        _render_page_radar(memos, tech_map, macro)
    elif page == "AI Copilot":
        _render_page_copilot(memos_all, tech_map, macro, llm_provider=llm_provider)


if __name__ == "__main__":
    main()
