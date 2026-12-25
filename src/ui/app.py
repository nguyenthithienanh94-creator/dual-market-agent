"""Dual-Market Watchlist Agent v4 — 10-Page Dual-Market Intelligence Platform (Streamlit).

10 Pages (Bloomberg Terminal + TradingView + Finviz inspired):
1. Market Overview
2. Global Macro Intelligence (incl. Live RSS News Feed)
3. Industry Dashboard (Sector-first analysis)
4. Stock & ETF Screener (Full Market Universe + Watchlist Screener)
5. AI Discovery Radar (Proactive Universe Scan + 3-Horizon Ranking)
6. Deep Stock Analysis (Any Watchlist or Universe symbol + 3-Horizon Scores + MA100/ATR14)
7. My Watchlist (Multi-Watchlist Manager + Alerts & Notes)
8. Portfolio Lab (Positions w/ Buy Date & Strategy + HHI + Macro Alignment)
9. AI Research Copilot (3 Modes: Research / Beginner / Challenge)
10. Learning Center (Glossary + 3-Horizon Guide + Data Integrity Badges)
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

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Guard against stale modules cached in sys.modules during Streamlit Cloud hot-reload
_cached_db = sys.modules.get("src.storage.db")
if _cached_db is not None and not hasattr(_cached_db, "list_news_articles"):
    for _mod_name in list(sys.modules):
        if _mod_name.startswith("src.") and _mod_name != "src.ui.app":
            del sys.modules[_mod_name]

from src.agent.copilot import CopilotMode, answer_copilot_question  # noqa: E402
from src.agent.memo_generator import STATUS_LABELS_VI, attach_narrative  # noqa: E402
from src.connectors.base import classify_source_badge, read_cached_snapshot, write_cached_snapshot  # noqa: E402
from src.connectors.intl_yfinance import fetch_intl_snapshot  # noqa: E402
from src.connectors.loader import load_watchlist_snapshots  # noqa: E402
from src.connectors.news_rss import fetch_latest_news  # noqa: E402
from src.connectors.universe_providers import (  # noqa: E402
    ensure_universe_initialized,
    search_universe,
    sync_us_universe_from_nasdaqtrader,
)
from src.connectors.vn_connector import fetch_vn_snapshot  # noqa: E402
from src.connectors.watchlist_manager import add_watchlist_asset, remove_watchlist_asset  # noqa: E402
from src.engine.discovery_radar import run_discovery_scan  # noqa: E402
from src.engine.industry import build_industry_dashboard  # noqa: E402
from src.engine.macro import MacroSnapshot, load_macro_snapshot  # noqa: E402
from src.engine.multi_horizon import score_multi_horizon  # noqa: E402
from src.engine.portfolio import simulate_portfolio  # noqa: E402
from src.engine.scorer import load_scoring_weights, score_asset  # noqa: E402
from src.engine.screener import (  # noqa: E402
    build_screener_row,
    classify_valuation_band,
    export_screener_csv,
    filter_screener_rows,
)
from src.engine.technicals import TechnicalSummary, load_technicals  # noqa: E402
from src.models import AssetSnapshot, DEFAULT_DISCLAIMER, PriceMetrics, ScoredAssetMemo  # noqa: E402
from src.storage.db import (  # noqa: E402
    add_item_to_watchlist_group,
    create_watchlist_group,
    delete_portfolio_position,
    delete_screener_filter,
    get_score_history,
    get_universe_stats,
    get_user_note,
    list_all_user_notes,
    list_portfolio_positions,
    list_screener_filters,
    list_watchlist_alerts,
    list_watchlist_groups,
    remove_item_from_watchlist_group,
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
    try:
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)


DEFAULT_FX_RATE = float(_get_setting("USD_VND_DISPLAY_RATE", "25400"))
FX_RATE_SOURCE = _get_setting("USD_VND_DISPLAY_RATE_SOURCE", "Cấu hình tĩnh (.env / Secrets)")
FX_RATE_AS_OF = _get_setting("USD_VND_DISPLAY_RATE_AS_OF", "2026-12-25")

PAGES = [
    "Market Overview",
    "Global Macro Intelligence",
    "Industry Dashboard",
    "Stock & ETF Screener",
    "AI Discovery Radar",
    "Deep Stock Analysis",
    "My Watchlist",
    "Portfolio Lab",
    "AI Research Copilot",
    "Learning Center",
]


def _inject_css(is_dark: bool) -> None:
    if is_dark:
        bg, surface, elevated, border, text, muted = (
            "#0B0F19", "#111827", "#1E293B", "#1F2937", "#F8FAFC", "#94A3B8"
        )
    else:
        bg, surface, elevated, border, text, muted = (
            "#F8FAFC", "#FFFFFF", "#F1F5F9", "#E2E8F0", "#0F172A", "#475569"
        )

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');
        html, body, [class*="css"] {{ font-family: 'Inter', -apple-system, sans-serif; }}
        .stApp {{ background-color: {bg}; color: {text}; }}
        section[data-testid="stSidebar"] {{ background-color: {surface}; border-right: 1px solid {border}; }}
        .block-container {{ padding-top: 1.4rem; padding-bottom: 2.5rem; max-width: 1500px; }}
        .t-card {{ background-color: {surface}; border: 1px solid {border}; border-radius: 10px; padding: 14px 16px; margin-bottom: 10px; }}
        .t-header-strip {{
            background-color: {surface}; border: 1px solid {border}; border-radius: 10px;
            padding: 10px 16px; margin-bottom: 16px; display: flex; flex-wrap: wrap;
            justify-content: space-between; align-items: center; gap: 10px;
        }}
        .t-mono {{ font-family: 'JetBrains Mono', ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        .t-muted {{ color: {muted}; font-size: 0.80rem; }}
        .t-regime-on {{ background: linear-gradient(135deg, rgba(16,185,129,0.14), rgba(5,150,105,0.04)); border: 1px solid rgba(16,185,129,0.35); border-left: 5px solid #10B981; border-radius: 10px; padding: 16px 20px; margin-bottom: 14px; }}
        .t-regime-neutral {{ background: linear-gradient(135deg, rgba(245,158,11,0.14), rgba(217,119,6,0.04)); border: 1px solid rgba(245,158,11,0.35); border-left: 5px solid #F59E0B; border-radius: 10px; padding: 16px 20px; margin-bottom: 14px; }}
        .t-regime-off {{ background: linear-gradient(135deg, rgba(239,68,68,0.14), rgba(220,38,38,0.04)); border: 1px solid rgba(239,68,68,0.35); border-left: 5px solid #EF4444; border-radius: 10px; padding: 16px 20px; margin-bottom: 14px; }}
        .t-badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.72rem; font-weight: 600; font-family: 'JetBrains Mono', monospace; border: 1px solid {border}; background: {elevated}; color: {text}; }}
        .t-badge-green {{ background: rgba(16,185,129,0.16); border-color: rgba(16,185,129,0.4); color: #10B981; }}
        .t-badge-amber {{ background: rgba(245,158,11,0.16); border-color: rgba(245,158,11,0.4); color: #F59E0B; }}
        .t-badge-red {{ background: rgba(239,68,68,0.16); border-color: rgba(239,68,68,0.4); color: #EF4444; }}
        .t-badge-blue {{ background: rgba(59,130,246,0.16); border-color: rgba(59,130,246,0.4); color: #3B82F6; }}
        div[data-testid="stMetric"] {{ background-color: {surface}; border: 1px solid {border}; border-radius: 10px; padding: 12px 14px; }}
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
def _load_watchlist_bundle(
    data_mode: str,
    refresh_nonce: int,
) -> tuple[
    list[ScoredAssetMemo],
    dict[str, TechnicalSummary],
    dict[str, pd.DataFrame],
    MacroSnapshot,
    list[dict[str, Any]],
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
    known_syms = {s.symbol for s in snapshots}
    news = fetch_latest_news(
        data_mode=data_mode,
        known_symbols=known_syms,
        force_refresh=force,
        limit=30,
    )
    return memos, tech_summaries, tech_dfs, macro, news


def _fmt_price(value: Optional[float], currency: str) -> str:
    if value is None:
        return "N/A"
    return f"{value:,.0f} VND" if currency == "VND" else f"${value:,.2f} USD"


def _fmt_converted(value: Optional[float], currency: str, fx_rate: float) -> str:
    if value is None or fx_rate <= 0:
        return "N/A"
    return f"≈ {value * fx_rate:,.0f} VND" if currency == "USD" else f"≈ ${value / fx_rate:,.2f} USD"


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


def _data_status_badge(source: str) -> str:
    s = (source or "").lower()
    if s.startswith("live"):
        return "LIVE / DELAYED"
    if s.startswith("cached"):
        return "CACHED"
    if s.startswith("mock"):
        return "MOCK / DEMO"
    return "UNAVAILABLE"


def _load_single_universe_memo(
    rec: dict[str, Any],
    data_mode: str,
) -> ScoredAssetMemo:
    """Fetch & score any arbitrary symbol from Market Universe on demand."""
    weights_cfg = load_scoring_weights()
    symbol, market = rec["symbol"], rec["market"]
    if data_mode == "mock":
        snap = AssetSnapshot(
            symbol=symbol,
            name=rec["company_name"],
            market=market,
            exchange=rec["exchange"],
            currency=rec["currency"],
            asset_type=rec["asset_type"],
            sector=rec["sector"],
            source="mock:universe_demo",
            price=PriceMetrics(),
        )
        return score_asset(snap, weights_config=weights_cfg)

    cached = read_cached_snapshot(symbol=symbol, market=market)
    if cached is not None:
        return score_asset(cached, weights_config=weights_cfg)

    asset_cfg = {
        "symbol": symbol,
        "name": rec["company_name"],
        "exchange": rec["exchange"],
        "asset_type": rec["asset_type"],
        "sector": rec["sector"],
        "user_note": "",
    }
    try:
        snap = fetch_intl_snapshot(asset_cfg) if market == "INTL" else fetch_vn_snapshot(asset_cfg)
        write_cached_snapshot(snap)
        return score_asset(snap, weights_config=weights_cfg)
    except Exception:
        snap = AssetSnapshot(
            symbol=symbol,
            name=rec["company_name"],
            market=market,
            exchange=rec["exchange"],
            currency=rec["currency"],
            asset_type=rec["asset_type"],
            sector=rec["sector"],
            source="unavailable",
            price=PriceMetrics(),
        )
        return score_asset(snap, weights_config=weights_cfg)


# ============================================================================
# PAGE 1 — MARKET OVERVIEW
# ============================================================================
def _render_overview(
    memos: list[ScoredAssetMemo],
    tech_map: dict[str, TechnicalSummary],
    macro: MacroSnapshot,
    news: list[dict[str, Any]],
    is_dark: bool,
    fx_rate: float,
) -> None:
    st.subheader("Market Overview — Chỉ số, Hàng hóa & Tỷ giá")
    g_inds = macro.global_indicators
    for i in range(0, len(g_inds), 4):
        cols = st.columns(4)
        for col, ind in zip(cols, g_inds[i : i + 4]):
            val_txt = f"{ind.value:,.2f} {ind.unit}".strip() if ind.value is not None else "N/A"
            delta_txt = f"{ind.change_1d_pct:+.2f}%" if ind.change_1d_pct is not None else None
            col.metric(
                label=ind.label,
                value=val_txt,
                delta=delta_txt,
                help=f"Trạng thái: {_data_status_badge(ind.source)} | Nguồn: {ind.source} | Ngày: {ind.as_of_date or 'N/A'}",
            )

    regime_cls = {"Risk-On": "t-regime-on", "Risk-Off": "t-regime-off"}.get(macro.regime, "t-regime-neutral")
    rows = [build_screener_row(m, tech_map.get(m.snapshot.symbol)) for m in memos]
    adv = sum(1 for r in rows if (r["price_change_1d_pct"] or 0) > 0)
    dec = sum(1 for r in rows if (r["price_change_1d_pct"] or 0) < 0)
    flat = len(rows) - adv - dec
    ma20_k = [r for r in rows if r["above_ma20"] is not None]
    ma50_k = [r for r in rows if r["above_ma50"] is not None]

    c1, c2 = st.columns([2, 1])
    with c1:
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
    with c2:
        ma20_p = f"{(sum(1 for r in ma20_k if r['above_ma20']) / len(ma20_k) * 100):.0f}%" if ma20_k else "N/A"
        ma50_p = f"{(sum(1 for r in ma50_k if r['above_ma50']) / len(ma50_k) * 100):.0f}%" if ma50_k else "N/A"
        st.markdown(
            f"""
            <div class="t-card">
                <div style="font-weight:600;font-size:0.86rem;margin-bottom:10px;">Market Breadth (My Watchlist)</div>
                <div style="display:flex;justify-content:space-between;text-align:center;margin-bottom:10px;">
                    <div><div class="t-mono" style="color:#10B981;font-size:1.25rem;font-weight:700;">{adv}</div><div class="t-muted">Tăng</div></div>
                    <div><div class="t-mono" style="color:#EF4444;font-size:1.25rem;font-weight:700;">{dec}</div><div class="t-muted">Giảm</div></div>
                    <div><div class="t-mono" style="font-size:1.25rem;font-weight:700;">{flat}</div><div class="t-muted">Đứng giá</div></div>
                </div>
                <div class="t-mono" style="font-size:0.80rem;line-height:1.7;">
                    <div>Trên MA20: <b>{ma20_p}</b> · Trên MA50: <b>{ma50_p}</b></div>
                    <div>Tỷ giá hiển thị: <b>{fx_rate:,.0f} VND/USD</b></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.subheader("Watchlist Sector Heatmap")
    if rows:
        st.plotly_chart(build_sector_heatmap_chart(rows, is_dark=is_dark), use_container_width=True)

    st.subheader("Tin tức vĩ mô & thị trường mới nhất (RSS công khai)")
    if not news:
        st.info("Chưa có tin RSS (chuyển DATA_MODE sang `auto` hoặc bấm Làm mới dữ liệu để tải CNBC / Fed / VnExpress / CafeF).")
    else:
        for art in news[:5]:
            sent_cls = "t-badge-green" if art["sentiment"] == "positive" else ("t-badge-red" if art["sentiment"] == "negative" else "t-badge")
            st.markdown(
                f"""
                <div class="t-card">
                    <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                        <a href="{art['url']}" target="_blank" style="color:#3B82F6;font-weight:600;text-decoration:none;font-size:0.90rem;">{art['title']}</a>
                        <span class="t-badge {sent_cls}">{art['sentiment'].upper()} · {art['importance']}</span>
                    </div>
                    <div class="t-muted" style="margin:4px 0;">
                        Nguồn: <b>{art['source']}</b> · Xuất bản: <code>{art['published_at'][:16]}</code> · Ngành: {', '.join(art['affected_sectors'])} · Tầm ảnh hưởng: {art['horizon']}
                    </div>
                    <div style="font-size:0.82rem;">{art['summary']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


# ============================================================================
# PAGE 2 — GLOBAL MACRO INTELLIGENCE & LIVE NEWS
# ============================================================================
def _render_macro(macro: MacroSnapshot, news: list[dict[str, Any]]) -> None:
    st.subheader(f"Global & Vietnam Macro Intelligence — Regime: {macro.regime}")
    st.write(macro.summary)
    st.caption(f"Mức độ không chắc chắn: **{macro.uncertainty_level}**")

    s_col, p_col = st.columns(2)
    with s_col:
        st.markdown("**Yếu tố hỗ trợ (1–3 tháng & 6–12 tháng)**")
        for x in (macro.supporting_factors or ["Chưa có yếu tố hỗ trợ nổi bật."]):
            st.success(x)
    with p_col:
        st.markdown("**Yếu tố áp lực & rủi ro cần theo dõi**")
        for x in (macro.pressure_factors or ["Chưa ghi nhận yếu tố áp lực mạnh."]):
            st.error(x)

    g_col, v_col = st.columns(2)
    with g_col:
        st.subheader("Global Macro, Hàng hóa & Benchmarks")
        st.dataframe(
            pd.DataFrame(
                [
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
            ),
            use_container_width=True,
            hide_index=True,
        )
    with v_col:
        st.subheader(f"Vietnam Macro (cập nhật: {macro.vn_macro_as_of})")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Chỉ số": ind.label,
                        "Giá trị": f"{ind.value:,.2f} {ind.unit}".strip() if ind.value is not None else "N/A",
                        "Trạng thái": ind.data_status.upper(),
                        "Nguồn": ind.source,
                        "Ghi chú": ind.note,
                    }
                    for ind in macro.vn_indicators
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

    st.divider()
    st.subheader("Bản tin Vĩ mô, Chính sách & Địa chính trị (RSS thực tế)")
    st.caption("Chỉ hiển thị tiêu đề + tóm tắt từ RSS công khai (snippet_only=True), kèm ngày xuất bản và link bài gốc — không bịa nguồn.")
    f1, f2 = st.columns(2)
    reg_filter = f1.selectbox("Lọc khu vực", ["All", "VN", "US"])
    sent_filter = f2.selectbox("Lọc tác động", ["All", "positive", "negative", "neutral"])
    filtered_news = [
        n
        for n in news
        if (reg_filter == "All" or n["region"] == reg_filter)
        and (sent_filter == "All" or n["sentiment"] == sent_filter)
    ]
    if not filtered_news:
        st.info("Không có bài viết khớp bộ lọc.")
    else:
        for art in filtered_news[:15]:
            sent_cls = "t-badge-green" if art["sentiment"] == "positive" else ("t-badge-red" if art["sentiment"] == "negative" else "t-badge")
            st.markdown(
                f"""
                <div class="t-card">
                    <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                        <a href="{art['url']}" target="_blank" style="color:#3B82F6;font-weight:600;text-decoration:none;">{art['title']}</a>
                        <span class="t-badge {sent_cls}">{art['sentiment'].upper()} · {art['importance']}</span>
                    </div>
                    <div class="t-muted" style="margin:4px 0;">
                        <b>{art['source']}</b> ({art['region']}) · Xuất bản: <code>{art['published_at']}</code> · Ngành: {', '.join(art['affected_sectors'])} · Thời hạn: {art['horizon']}
                    </div>
                    <div style="font-size:0.82rem;">{art['summary']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.subheader("Sự kiện kinh tế cần theo dõi")
    st.dataframe(pd.DataFrame(macro.economic_events), use_container_width=True, hide_index=True)


# ============================================================================
# PAGE 3 — INDUSTRY DASHBOARD
# ============================================================================
def _render_industry(
    macro: MacroSnapshot,
    news: list[dict[str, Any]],
    scored_rows: list[dict[str, Any]],
) -> None:
    st.subheader("Industry Dashboard — Phân tích Ngành trước, Cổ phiếu sau")
    st.caption("Kết hợp bối cảnh Market Regime, biến động lãi suất/hàng hóa, tin tức RSS theo ngành và Market Universe.")

    universe_all = search_universe(limit=5000)
    industries = build_industry_dashboard(macro, universe_all, news_articles=news, scored_rows=scored_rows)

    for i in range(0, len(industries), 2):
        cols = st.columns(2)
        for col, ind in zip(cols, industries[i : i + 2]):
            badge_cls = "t-badge-green" if ind["outlook_score"] >= 2 else ("t-badge-red" if ind["outlook_score"] <= -1 else "t-badge-amber")
            drv_html = "".join(f"<li>{d}</li>" for d in ind["drivers"])
            rsk_html = "".join(f"<li>{r}</li>" for r in ind["risks"])
            notable_str = ", ".join(ind["notable_symbols"]) if ind["notable_symbols"] else "—"
            with col:
                st.markdown(
                    f"""
                    <div class="t-card">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                            <strong style="font-size:0.98rem;">{ind['sector']}</strong>
                            <span class="t-badge {badge_cls}">{ind['outlook']}</span>
                        </div>
                        <div class="t-muted" style="margin:4px 0 8px 0;">
                            Chu kỳ: {ind['cycle_stage']} · Số mã trong Universe: <b>{ind['universe_count']}</b> · Tin RSS: <b>{ind['news_count']}</b> ({ind['news_sentiment']})
                        </div>
                        <div style="font-size:0.80rem;">
                            <b style="color:#10B981;">Động lực tăng trưởng:</b><ul style="margin:2px 0 6px 16px;">{drv_html}</ul>
                            <b style="color:#EF4444;">Rủi ro ngành:</b><ul style="margin:2px 0 6px 16px;">{rsk_html}</ul>
                            <div><b>Mã tiêu biểu:</b> <code class="t-mono">{notable_str}</code></div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


# ============================================================================
# PAGE 4 — STOCK & ETF SCREENER (FULL MARKET UNIVERSE + WATCHLIST)
# ============================================================================
def _render_screener(
    memos: list[ScoredAssetMemo],
    tech_map: dict[str, TechnicalSummary],
    market_filter: str,
) -> None:
    st.subheader("Stock & ETF Screener — Toàn bộ Market Universe & Watchlist")
    tab_uni, tab_quant = st.tabs(["Khám phá toàn bộ Market Universe", "Lọc định lượng My Watchlist"])

    with tab_uni:
        stats = get_universe_stats()
        u1, u2, u3, u4 = st.columns([1, 1, 1, 1.4])
        u1.metric("Tổng mã trong Universe", f"{stats['total']:,}")
        u2.metric("Việt Nam (HOSE/HNX/UPCOM)", f"{stats['by_market'].get('VN', 0):,}")
        u3.metric("Quốc tế (NYSE/NASDAQ/ETF)", f"{stats['by_market'].get('INTL', 0):,}")
        with u4:
            st.write("")
            if st.button("Đồng bộ toàn bộ mã US từ NASDAQ Trader", use_container_width=True):
                with st.spinner("Đang tải danh sách chính thức từ nasdaqtrader.com..."):
                    res = sync_us_universe_from_nasdaqtrader()
                st.success(f"Đã đồng bộ {res['synced']:,} mã US từ `{res['source']}` vào SQLite.")
                st.rerun()

        f1, f2, f3, f4, f5 = st.columns([2, 1, 1, 1, 1])
        q = f1.text_input("Tìm kiếm toàn thị trường (mã, tên công ty, ngành)", placeholder="vd: TCB, SSI, VHM, AMD, SPY, SCHD...")
        mkt_u = f2.selectbox("Thị trường", ["All", "VN", "INTL"], key="u_mkt")
        exch_u = f3.selectbox("Sàn", ["All", *stats["exchanges"]], key="u_exch")
        sec_u = f4.selectbox("Ngành", ["All", *stats["sectors"]], key="u_sec")
        type_u = f5.selectbox("Loại", ["All", "stock", "etf"], key="u_type")

        uni_rows = search_universe(search=q, market=mkt_u, exchange=exch_u, sector=sec_u, asset_type=type_u, limit=200)
        st.caption(f"Hiển thị {len(uni_rows)} mã đầu tiên (tối đa 200 dòng/lần để đảm bảo tốc độ — không tải lịch sử giá hàng loạt).")
        if uni_rows:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Mã": r["symbol"],
                            "Tên công ty": r["company_name"],
                            "Thị trường": r["market"],
                            "Sàn": r["exchange"],
                            "Tiền tệ": r["currency"],
                            "Ngành": r["sector"],
                            "Loại": r["asset_type"].upper(),
                            "Nguồn": r["data_source"],
                            "Cập nhật": r["last_updated"],
                        }
                        for r in uni_rows
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

            a1, a2, a3 = st.columns([2, 1, 1])
            pick_opt = a1.selectbox(
                "Chọn 1 mã từ kết quả trên để phân tích sâu hoặc thêm vào Watchlist",
                options=[f"{r['market']}:{r['symbol']} — {r['company_name']}" for r in uni_rows[:100]],
            )
            chosen_mkt, chosen_sym = pick_opt.split(" — ")[0].split(":")
            chosen_rec = next(r for r in uni_rows if r["symbol"] == chosen_sym and r["market"] == chosen_mkt)
            if a2.button("Thêm vào My Watchlist", use_container_width=True):
                try:
                    add_watchlist_asset(
                        symbol=chosen_rec["symbol"],
                        name=chosen_rec["company_name"],
                        market=chosen_rec["market"],
                        exchange=chosen_rec["exchange"],
                        asset_type=chosen_rec["asset_type"],
                        sector=chosen_rec["sector"],
                    )
                    st.cache_data.clear()
                    st.success(f"Đã thêm {chosen_sym} vào My Watchlist!")
                except ValueError as exc:
                    st.warning(str(exc))
            if a3.button("Phân tích Deep Analysis", use_container_width=True):
                st.session_state["deep_target_rec"] = chosen_rec
                st.session_state["selected_symbol"] = chosen_sym
                st.info(f"Đã chọn `{chosen_sym}` — hãy chuyển sang trang **Deep Stock Analysis** ở menu trái để xem chi tiết.")

    with tab_quant:
        all_rows = [build_screener_row(m, tech_map.get(m.snapshot.symbol)) for m in memos]
        sectors = ["All", *sorted({r["sector"] for r in all_rows})]
        saved_filters = list_screener_filters()
        if saved_filters:
            p1, p2, p3 = st.columns([3, 1, 1])
            pmap = {f["name"]: f for f in saved_filters}
            cp = p1.selectbox("Preset đã lưu", ["(Không dùng)", *pmap.keys()])
            if cp != "(Không dùng)" and p2.button("Nạp"):
                st.session_state["scr_preset"] = pmap[cp]["criteria"]
            if cp != "(Không dùng)" and p3.button("Xóa"):
                delete_screener_filter(pmap[cp]["id"])
                st.rerun()

        preset = st.session_state.get("scr_preset", {})
        c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
        search = c1.text_input("Tìm trong Watchlist", value=preset.get("search", ""))
        atype = c2.selectbox("Loại", ["All", "stock", "etf"])
        sec = c3.selectbox("Ngành", sectors)
        vband = c4.selectbox("Định giá", ["All", "Undervalued", "Fairly Valued", "Overvalued", "Insufficient Data"])

        n1, n2, n3, n4, n5 = st.columns(5)
        max_pe = n1.number_input("P/E ≤ (0=bỏ)", min_value=0.0, value=float(preset.get("max_pe") or 0.0), step=1.0)
        min_roe = n2.number_input("ROE ≥ % (0=bỏ)", min_value=0.0, value=float(preset.get("min_roe") or 0.0), step=1.0)
        max_de = n3.number_input("D/E ≤ (0=bỏ)", min_value=0.0, value=float(preset.get("max_de") or 0.0), step=0.2)
        min_sc = n4.number_input("Điểm ≥", min_value=0.0, max_value=100.0, value=float(preset.get("min_score") or 0.0), step=5.0)
        above50 = n5.checkbox("Trên MA50", value=bool(preset.get("above_ma50", False)))

        criteria = {
            "market": market_filter, "asset_type": atype, "sector": sec, "search": search,
            "valuation_band": vband, "max_pe": max_pe if max_pe > 0 else None,
            "min_roe": min_roe if min_roe > 0 else None, "max_de": max_de if max_de > 0 else None,
            "min_score": min_sc if min_sc > 0 else None, "above_ma50": True if above50 else None,
        }
        filtered = filter_screener_rows(all_rows, criteria)

        s1, s2, s3 = st.columns([2, 1, 1])
        fname = s1.text_input("Tên preset mới")
        if s2.button("Lưu bộ lọc", use_container_width=True) and fname.strip():
            save_screener_filter(fname.strip(), criteria)
            st.success("Đã lưu preset.")
            st.rerun()
        s3.download_button("Xuất CSV", export_screener_csv(filtered), "screener_v4.csv", "text/csv", use_container_width=True)

        if filtered:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Mã": r["symbol"], "TT": r["market"], "Ngành": r["sector"],
                            "Trạng thái DL": _data_status_badge(r["source"]),
                            "Giá gốc": _fmt_price(r["current_price"], r["currency"]),
                            "Điểm": r["total_score"], "P/E": r["pe_ratio"], "ROE %": r["roe_pct"],
                            "RSI(14)": r["rsi14"], "Định giá": r["valuation_band"],
                            "Kỹ thuật": r["technical_signal"], "Cờ đỏ": r["red_flag_count"],
                        }
                        for r in filtered
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )


# ============================================================================
# PAGE 5 — AI DISCOVERY RADAR (PROACTIVE UNIVERSE SCANNER)
# ============================================================================
def _render_discovery_radar(
    macro: MacroSnapshot,
    news: list[dict[str, Any]],
    data_mode: str,
) -> None:
    st.subheader(f"AI Discovery Radar — Chủ động quét cơ hội từ Market Universe ({macro.regime})")
    st.caption("Quét theo lô có kiểm soát (tối đa 16 mã/lần, dùng cache ngày) để phát hiện mã tiềm năng theo 3 chiến lược — KHÔNG tự động thêm vào Watchlist.")

    stats = get_universe_stats()
    c1, c2, c3, c4 = st.columns([1, 1.5, 1, 1.2])
    scan_mkt = c1.selectbox("Thị trường quét", ["VN", "INTL", "All"], key="rad_mkt")
    scan_sec = c2.selectbox("Ưu tiên ngành", ["All", *stats["sectors"]], key="rad_sec")
    batch_size = c3.slider("Số mã quét/lần", min_value=4, max_value=16, value=10, step=2)
    run_btn = c4.button("Chạy quét Discovery Radar", type="primary", use_container_width=True)

    if run_btn:
        candidates = search_universe(market=scan_mkt, sector=scan_sec, limit=batch_size)
        with st.spinner(f"Đang quét {len(candidates)} mã từ Market Universe ({scan_mkt}/{scan_sec})..."):
            st.session_state["discovery_result"] = run_discovery_scan(
                universe_candidates=candidates,
                macro=macro,
                news_articles=news,
                data_mode=data_mode,
                max_scan=batch_size,
            )

    res = st.session_state.get("discovery_result")
    if not res:
        st.info("Bấm **Chạy quét Discovery Radar** để hệ thống quét chủ động các mã ngoài Watchlist và xếp hạng theo 3 chân trời (Ngắn hạn / Trung hạn / Dài hạn).")
        return

    st.success(f"Đã quét **{res['scanned_count']} mã** lúc `{res['scanned_at']}` theo Market Regime **{res['macro_regime']}**.")
    bucket_names = list(res["buckets"].keys())
    tabs = st.tabs([f"{b} ({len(res['buckets'][b])})" for b in bucket_names])

    for tab, bname in zip(tabs, bucket_names):
        with tab:
            items = res["buckets"][bname]
            if not items:
                st.info("Chưa có mã nào thuộc nhóm này trong lô quét vừa rồi.")
                continue
            for item in items:
                col_info, col_act = st.columns([4, 1])
                with col_info:
                    st.markdown(
                        f"""
                        <div class="t-card">
                            <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;">
                                <strong class="t-mono" style="color:#3B82F6;font-size:1rem;">{item['symbol']} · {item['market']} ({item['exchange']})</strong>
                                <span class="t-badge t-badge-blue">{item['candidate_tier']}</span>
                            </div>
                            <div class="t-muted" style="margin:3px 0 6px 0;">
                                {item['name']} · Ngành: <b>{item['sector']}</b> · Giá: <b>{_fmt_price(item['price'], item['currency'])}</b> · Trạng thái DL: <code>{_data_status_badge(item['source'])}</code> ({item['as_of_date']})
                            </div>
                            <div class="t-mono" style="font-size:0.82rem;margin-bottom:6px;">
                                Short-term: <b>{item['short_term_score'] if item['short_term_score'] is not None else 'N/A'}</b> ·
                                Medium-term: <b>{item['medium_term_score'] if item['medium_term_score'] is not None else 'N/A'}</b> ·
                                Long-term: <b>{item['long_term_score'] if item['long_term_score'] is not None else 'N/A'}</b> ·
                                Rủi ro: <b>{item['risk_level']}</b> · Kỹ thuật: <b>{item['technical_signal']}</b>
                            </div>
                            <div style="font-size:0.80rem;">
                                <b>Động lực chính:</b> {', '.join(item['explanation']['top_contributors'])} |
                                <b>Điểm trừ / Rủi ro:</b> {', '.join(item['explanation']['top_drags'])}
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with col_act:
                    st.write("")
                    if st.button(f"+ Watchlist ({item['symbol']})", key=f"add_rad_{bname}_{item['symbol']}", use_container_width=True):
                        try:
                            add_watchlist_asset(
                                symbol=item["symbol"],
                                name=item["name"],
                                market=item["market"],
                                exchange=item["exchange"],
                                asset_type=item["asset_type"],
                                sector=item["sector"],
                            )
                            st.cache_data.clear()
                            st.success(f"Đã thêm {item['symbol']}.")
                        except ValueError as exc:
                            st.warning(str(exc))


# ============================================================================
# PAGE 6 — DEEP STOCK ANALYSIS (ANY WATCHLIST OR UNIVERSE SYMBOL + 3-HORIZON)
# ============================================================================
def _render_deep_analysis(
    memos: list[ScoredAssetMemo],
    macro: MacroSnapshot,
    news: list[dict[str, Any]],
    data_mode: str,
    is_dark: bool,
    fx_rate: float,
    glossary: dict[str, dict[str, str]],
) -> None:
    st.subheader("Deep Stock Analysis — Phân tích chuyên sâu (Watchlist hoặc bất kỳ mã nào trong Universe)")

    wl_by_sym = {m.snapshot.symbol: m for m in memos}
    uni_list = search_universe(limit=500)
    all_choices = [f"{r['market']}:{r['symbol']} — {r['company_name']}" for r in uni_list]
    default_sym = st.session_state.get("selected_symbol", memos[0].snapshot.symbol if memos else "FPT")
    default_idx = next((i for i, opt in enumerate(all_choices) if f":{default_sym} —" in opt), 0)

    c1, c2 = st.columns([2, 3])
    picked = c1.selectbox("Chọn mã từ Watchlist hoặc Market Universe", options=all_choices, index=default_idx)
    p_mkt, p_sym = picked.split(" — ")[0].split(":")
    st.session_state["selected_symbol"] = p_sym
    timeframe = c2.radio("Khung thời gian", ["1D", "1W", "1M", "3M", "6M", "1Y", "3Y", "5Y"], index=4, horizontal=True)

    rec = next(r for r in uni_list if r["symbol"] == p_sym and r["market"] == p_mkt)
    base_memo = wl_by_sym.get(p_sym)
    if base_memo is None or base_memo.snapshot.market != p_mkt:
        with st.spinner(f"Đang tải dữ liệu cho {p_sym} ({p_mkt})..."):
            base_memo = _load_single_universe_memo(rec, data_mode=data_mode)
    memo = attach_narrative(base_memo)
    s = memo.snapshot
    f, e = s.fundamentals, s.etf_metrics

    tech, tech_df = load_technicals(s.symbol, s.market, s.currency, data_mode=data_mode, timeframe=timeframe)
    ind_list = build_industry_dashboard(macro, uni_list, news_articles=news)
    ind_info = next((x for x in ind_list if x["sector"] == (s.sector or "")), None)
    mh = score_multi_horizon(
        memo=memo,
        macro=macro,
        tech=tech,
        industry_outlook_score=ind_info["outlook_score"] if ind_info else 0,
        news_articles=news,
    )

    # Header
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
                        <span class="t-badge t-badge-green">{_data_status_badge(s.source)}</span>
                        <span class="t-badge t-badge-amber">{mh['candidate_tier']}</span>
                    </div>
                    <div class="t-muted" style="margin-top:6px;">Nguồn: <code>{s.source}</code> · Cập nhật: <code>{s.as_of.strftime('%Y-%m-%d')}</code></div>
                </div>
                <div style="text-align:right;">
                    <div class="t-mono" style="font-size:1.55rem;font-weight:700;">{_fmt_price(s.price.current_price, s.currency)}</div>
                    <div class="t-mono" style="font-size:0.84rem;">
                        1D: <b>{_fmt_pct(s.price.price_change_1d_pct, True)}</b> · <span class="t-muted">{_fmt_converted(s.price.current_price, s.currency, fx_rate)}</span>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 3-Horizon Scores
    st.subheader("Hệ thống chấm điểm 3 chân trời đầu tư (0–100)")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Short-term (Ngày–Tuần)", f"{mh['short_term_score']}" if mh["short_term_score"] is not None else "Insufficient Data")
    m2.metric("Medium-term (Tuần–Tháng)", f"{mh['medium_term_score']}" if mh["medium_term_score"] is not None else "Insufficient Data")
    m3.metric("Long-term (1–3+ Năm)", f"{mh['long_term_score']}" if mh["long_term_score"] is not None else "Insufficient Data")
    m4.metric("Mức độ Rủi ro", f"{mh['risk_level']} ({mh['risk_score']}/100)")
    m5.metric("Độ tin cậy dữ liệu", f"{mh['confidence_level'].upper()} ({memo.data_quality.completeness_ratio * 100:.0f}%)")

    with st.expander("Giải thích vì sao có điểm số này (Động lực, Điểm trừ & Khi nào đánh giá lại)", expanded=True):
        st.write(f"- **Đóng góp tích cực nhất:** {', '.join(mh['explanation']['top_contributors'])}")
        st.write(f"- **Yếu tố kéo điểm xuống:** {', '.join(mh['explanation']['top_drags'])}")
        st.write(f"- **Tương thích Vĩ mô / Kỹ thuật / Cơ bản:** `{mh['macro_alignment']}` · `{mh['technical_alignment']}` · `{mh['fundamental_quality']}`")
        st.write(f"- **Điều kiện thay đổi đánh giá:** {mh['explanation']['what_changes_rating']}")
        st.write(f"- **Thời điểm cần đánh giá lại:** {mh['explanation']['re_evaluate_when']}")

    # Interactive Chart with MA20/50/100/200, BB, ATR, RSI, MACD
    st.subheader("Biểu đồ kỹ thuật tương tác (MA20/50/100/200 · Bollinger · ATR · RSI · MACD)")
    ic = st.columns(9)
    s_ma20 = ic[0].checkbox("MA20", True)
    s_ma50 = ic[1].checkbox("MA50", True)
    s_ma100 = ic[2].checkbox("MA100", False)
    s_ma200 = ic[3].checkbox("MA200", True)
    s_bb = ic[4].checkbox("Bollinger", False)
    s_sr = ic[5].checkbox("S/R 20p", True)
    s_vol = ic[6].checkbox("Volume", True)
    s_rsi = ic[7].checkbox("RSI(14)", True)
    s_macd = ic[8].checkbox("MACD", False)

    t1, t2, t3, t4, t5 = st.columns(5)
    t1.metric("Xu hướng ngắn hạn", tech.short_term_trend)
    t2.metric("Xu hướng trung hạn", tech.medium_term_trend)
    t3.metric("Xu hướng dài hạn", tech.long_term_trend)
    t4.metric("ATR(14)", _fmt_num(tech.atr14, 2))
    t5.metric("Mẫu hình / Tín hiệu", tech.pattern_flag or tech.signal_label)

    if tech_df.empty:
        st.warning("Chưa có dữ liệu OHLCV để vẽ biểu đồ (không vẽ biểu đồ giả).")
    else:
        st.plotly_chart(
            build_deep_candlestick_chart(
                s.symbol, s.currency, tech_df, tech, is_dark=is_dark,
                show_ma20=s_ma20, show_ma50=s_ma50, show_ma100=s_ma100, show_ma200=s_ma200,
                show_bb=s_bb, show_sr=s_sr, show_volume=s_vol, show_rsi=s_rsi, show_macd=s_macd,
            ),
            use_container_width=True,
        )

    # Fundamentals & Risk
    col_l, col_r = st.columns(2)
    with col_l:
        st.subheader("Cơ bản & Định giá")
        if s.asset_type == "stock" and f:
            st.dataframe(
                pd.DataFrame(
                    [
                        ("Market Cap", _fmt_cap(f.market_cap, s.currency)),
                        ("P/E · P/B · EV/EBITDA", f"{_fmt_num(f.pe_ratio, 1)} · {_fmt_num(f.pb_ratio, 2)} · {_fmt_num(f.ev_ebitda, 1)}"),
                        ("ROE · ROA · Biên LN ròng", f"{_fmt_pct(f.roe_pct)} · {_fmt_pct(f.roa_pct)} · {_fmt_pct(f.net_margin_pct)}"),
                        ("Tăng trưởng DT / EPS YoY", f"{_fmt_pct(f.revenue_growth_yoy_pct, True)} / {_fmt_pct(f.eps_growth_yoy_pct, True)}"),
                        ("Debt/Equity · Current Ratio", f"{_fmt_num(f.debt_to_equity, 2)} · {_fmt_num(f.current_ratio, 2)}"),
                        ("Free Cash Flow · Div Yield", f"{_fmt_cap(f.free_cash_flow, s.currency)} · {_fmt_pct(f.dividend_yield_pct)}"),
                    ],
                    columns=["Chỉ số", "Giá trị"],
                ),
                use_container_width=True,
                hide_index=True,
            )
        elif e:
            st.dataframe(
                pd.DataFrame(
                    [
                        ("AUM", _fmt_cap(e.aum, s.currency)),
                        ("Expense Ratio", _fmt_pct(e.expense_ratio_pct)),
                        ("Dividend Yield · P/E", f"{_fmt_pct(e.dividend_yield_pct)} · {_fmt_num(e.pe_ratio, 1)}"),
                        ("Holdings · Tracking Error", f"{e.holdings_count or 'N/A'} · {_fmt_pct(e.tracking_error_pct)}"),
                    ],
                    columns=["Chỉ số ETF", "Giá trị"],
                ),
                use_container_width=True,
                hide_index=True,
            )
        st.plotly_chart(build_pillar_bar_chart([p.model_dump() for p in memo.pillar_scores], is_dark=is_dark), use_container_width=True)

    with col_r:
        st.subheader(f"Phân tích Rủi ro & Cờ đỏ ({len(memo.red_flags)})")
        if ind_info:
            st.info(f"**Bối cảnh ngành ({ind_info['sector']}):** {ind_info['outlook']} — {ind_info['cycle_stage']}")
        if not memo.red_flags:
            st.success("Chưa kích hoạt cờ đỏ tự động.")
        else:
            for rf in memo.red_flags:
                (st.error if rf.severity == "critical" else st.warning)(f"**{rf.title}** — {rf.explanation}")
        if memo.data_quality.missing_fields:
            st.info(f"Rủi ro dữ liệu (`None`): `{', '.join(memo.data_quality.missing_fields)}`")
        if memo.narrative:
            st.markdown(f"**Nhận định nghiên cứu** (`{memo.narrative.generated_by}`)")
            st.write(memo.narrative.summary)
            for inv in memo.narrative.invalidation_triggers:
                st.write(f"- *Điều kiện sai:* {inv}")

    # Notes & History
    st.divider()
    c_h, c_n = st.columns(2)
    with c_h:
        st.subheader("Lịch sử điểm (SQLite)")
        hist = get_score_history(s.symbol, s.market)
        if hist:
            st.dataframe(pd.DataFrame(hist)[["run_date", "total_score", "confidence_level", "red_flag_count", "source"]], use_container_width=True, hide_index=True)
        else:
            st.info("Chưa có lịch sử điểm lưu cho mã này.")
    with c_n:
        st.subheader("Ghi chú & Cảnh báo giá")
        saved = get_user_note(s.symbol, s.market)
        nt = st.text_area("Ghi chú nghiên cứu", value=saved["note"] if saved else "", height=90, key=f"dn_{s.market}_{s.symbol}")
        if st.button("Lưu ghi chú", key=f"sdn_{s.market}_{s.symbol}"):
            save_user_note(s.symbol, s.market, nt.strip())
            st.success("Đã lưu ghi chú.")
        a1, a2, a3 = st.columns([1, 2, 1])
        wp = a1.number_input(f"Giá theo dõi ({s.currency})", min_value=0.0, value=0.0, step=100.0 if s.currency == "VND" else 1.0, key=f"dwp_{s.symbol}")
        cn = a2.text_input("Điều kiện", key=f"dcn_{s.symbol}")
        if a3.button("Đặt cảnh báo", key=f"dal_{s.symbol}"):
            save_watchlist_alert(s.symbol, s.market, wp if wp > 0 else None, cn)
            st.success("Đã lưu cảnh báo.")


# ============================================================================
# PAGE 7 — MY WATCHLIST (MULTI-WATCHLISTS)
# ============================================================================
def _render_watchlist(memos: list[ScoredAssetMemo]) -> None:
    st.subheader("My Watchlist — Quản lý danh sách theo dõi cá nhân & nhiều nhóm Watchlist")
    t_main, t_groups = st.tabs(["Watchlist chính (đồng bộ chấm điểm)", "Nhiều Watchlist tùy chỉnh (SQLite)"])

    with t_main:
        with st.form("add_wl_v4"):
            c1, c2, c3, c4, c5, c6 = st.columns(6)
            sym = c1.text_input("Mã (vd: TCB, SSI, AMD)")
            name = c2.text_input("Tên công ty")
            mkt = c3.selectbox("Thị trường", ["VN", "INTL"])
            exch = c4.selectbox("Sàn", ["HOSE", "HNX", "UPCOM", "NASDAQ", "NYSE", "AMEX", "ETF_US"])
            atype = c5.selectbox("Loại", ["stock", "etf"])
            sec = c6.text_input("Ngành", value="Ngân hàng")
            if st.form_submit_button("Thêm vào Watchlist"):
                try:
                    add_watchlist_asset(sym, name, mkt, exch, atype, sec)
                    st.cache_data.clear()
                    st.success(f"Đã thêm {sym.upper()}.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        notes = list_all_user_notes()
        alerts = list_watchlist_alerts()
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Mã": m.snapshot.symbol,
                        "TT": m.snapshot.market,
                        "Sàn": m.snapshot.exchange,
                        "Ngành": m.snapshot.sector or "General",
                        "Trạng thái DL": _data_status_badge(m.snapshot.source),
                        "Giá gốc": _fmt_price(m.snapshot.price.current_price, m.snapshot.currency),
                        "Điểm": m.total_score,
                        "Cảnh báo": _fmt_price(alerts[(m.snapshot.symbol, m.snapshot.market)]["watch_price"], m.snapshot.currency)
                        if (m.snapshot.symbol, m.snapshot.market) in alerts
                        else "—",
                        "Ghi chú": notes[(m.snapshot.symbol, m.snapshot.market)]["note"]
                        if (m.snapshot.symbol, m.snapshot.market) in notes
                        else (m.snapshot.user_note or "—"),
                    }
                    for m in memos
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
        d1, d2 = st.columns([2, 1])
        rm_opt = d1.selectbox("Chọn mã để xóa khỏi Watchlist chính", [f"{m.snapshot.market}:{m.snapshot.symbol}" for m in memos])
        if d2.button("Xóa mã"):
            m_k, s_k = rm_opt.split(":")
            remove_watchlist_asset(s_k, m_k)
            st.cache_data.clear()
            st.rerun()

    with t_groups:
        with st.form("create_grp_form"):
            g1, g2 = st.columns([1, 2])
            gname = g1.text_input("Tên Watchlist mới (vd: Cổ tức dài hạn, Lướt sóng ngắn hạn)")
            gdesc = g2.text_input("Mô tả chiến lược")
            if st.form_submit_button("Tạo Watchlist"):
                try:
                    create_watchlist_group(gname, gdesc)
                    st.success(f"Đã tạo nhóm '{gname}'.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        groups = list_watchlist_groups()
        if not groups:
            st.info("Chưa có nhóm Watchlist tùy chỉnh nào. Tạo nhóm mới ở trên để phân loại theo chiến lược.")
        else:
            for g in groups:
                with st.expander(f"{g['name']} ({len(g['items'])} mã) — {g['description']}", expanded=True):
                    a1, a2, a3 = st.columns([1, 1, 1])
                    add_s = a1.text_input("Mã", key=f"gs_{g['id']}").upper()
                    add_m = a2.selectbox("Thị trường", ["VN", "INTL"], key=f"gm_{g['id']}")
                    if a3.button("Thêm vào nhóm", key=f"gb_{g['id']}") and add_s:
                        add_item_to_watchlist_group(g["id"], add_s, add_m)
                        st.rerun()
                    if g["items"]:
                        st.write("Danh sách mã:", ", ".join(f"`{it['symbol']} ({it['market']})`" for it in g["items"]))
                        r1, r2 = st.columns([2, 1])
                        rm_it = r1.selectbox("Gỡ mã khỏi nhóm", [f"{it['market']}:{it['symbol']}" for it in g["items"]], key=f"gr_{g['id']}")
                        if r2.button("Gỡ", key=f"grb_{g['id']}"):
                            mk, sy = rm_it.split(":")
                            remove_item_from_watchlist_group(g["id"], sy, mk)
                            st.rerun()


# ============================================================================
# PAGE 8 — PORTFOLIO LAB
# ============================================================================
def _render_portfolio(
    memos: list[ScoredAssetMemo],
    tech_dfs: dict[str, pd.DataFrame],
    macro: MacroSnapshot,
    fx_rate: float,
    is_dark: bool,
) -> None:
    st.subheader("Portfolio Lab — Mô phỏng danh mục & Quản trị rủi ro (Không đặt lệnh)")
    st.caption(f"Bối cảnh hiện tại: **Market Regime = {macro.regime}** (gợi ý cổ phiếu tham khảo: {macro.suggested_equity_pct}). Khối VND và USD luôn tách riêng ở tầng tính toán.")
    memos_by_sym = {m.snapshot.symbol: m for m in memos}

    with st.form("pos_v4_form"):
        p1, p2, p3, p4 = st.columns(4)
        sym = p1.selectbox("Mã", [m.snapshot.symbol for m in memos])
        w = p2.number_input("Tỷ trọng giả lập (%)", 0.0, 100.0, 20.0, 5.0)
        qty = p3.number_input("Số lượng", 0.0, value=0.0, step=10.0)
        cost = p4.number_input("Giá vốn gốc", 0.0, value=0.0, step=100.0)
        p5, p6, p7 = st.columns([1, 1, 2])
        bdate = p5.text_input("Ngày mua (YYYY-MM-DD)", value="2026-12-25")
        strat = p6.selectbox("Chiến lược", ["Short-term", "Medium-term", "Long-term"])
        pnote = p7.text_input("Ghi chú vị thế")
        if st.form_submit_button("Lưu vị thế"):
            save_portfolio_position(sym, memos_by_sym[sym].snapshot.market, w, qty, cost, bdate, strat, pnote)
            st.success(f"Đã lưu vị thế {sym}.")
            st.rerun()

    raw_pos = list_portfolio_positions()
    raw_by_sym = {p["symbol"]: p for p in raw_pos}
    sim = simulate_portfolio(raw_pos, memos_by_sym, ohlcv_by_symbol=tech_dfs, usd_vnd_display_rate=fx_rate)
    if not sim["positions"]:
        st.info("Chưa có vị thế nào. Thêm 2–5 mã ở trên để tính PnL, HHI Concentration Risk, Macro Alignment và tương quan.")
        return

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Khối VN (VND gốc)", _fmt_price(sim["native_totals"]["VN"]["total_value"], "VND"))
    k2.metric("Khối INTL (USD gốc)", _fmt_price(sim["native_totals"]["INTL"]["total_value"], "USD"))
    k3.metric("Concentration (HHI)", f"{sim['risk_metrics']['hhi']} · Top3: {sim['risk_metrics']['top3_weight_pct']}%", help=sim["risk_metrics"]["concentration_level"])
    k4.metric("Điểm TB danh mục", f"{sim['risk_metrics']['weighted_research_score']}/100")

    ch1, ch2 = st.columns(2)
    with ch1:
        st.plotly_chart(build_portfolio_donut(sim["allocation_by_sector"], is_dark=is_dark), use_container_width=True)
    with ch2:
        if len(sim["simulated_curve"]) >= 2:
            st.line_chart(pd.DataFrame(sim["simulated_curve"]).set_index("date"))
        else:
            st.info("Cần tối thiểu 2 mã có dữ liệu OHLCV live/cached để vẽ đường hiệu suất giả lập.")

    if sim["correlation_matrix"]:
        st.markdown("**Ma trận tương quan lợi suất**")
        st.plotly_chart(build_correlation_heatmap(sim["correlation_matrix"], is_dark=is_dark), use_container_width=True)

    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Mã": p["symbol"], "TT": f"{p['market']}/{p['currency']}", "Tỷ trọng %": p["effective_weight_pct"],
                    "SL": p["quantity"], "Giá gốc": _fmt_price(p["current_price"], p["currency"]),
                    "PnL %": _fmt_pct(p["pnl_pct"], True),
                    "Chiến lược": raw_by_sym.get(p["symbol"], {}).get("strategy", "—"),
                    "Ngày mua": raw_by_sym.get(p["symbol"], {}).get("buy_date", "—"),
                    "Cờ đỏ": p["red_flag_count"],
                }
                for p in sim["positions"]
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )
    r1, r2 = st.columns([2, 1])
    rm_p = r1.selectbox("Xóa vị thế", [f"{p['market']}:{p['symbol']}" for p in sim["positions"]])
    if r2.button("Xóa vị thế đã chọn"):
        mk, sy = rm_p.split(":")
        delete_portfolio_position(sy, mk)
        st.rerun()


# ============================================================================
# PAGE 9 — AI RESEARCH COPILOT
# ============================================================================
def _render_copilot(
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
    mode = mode_map[st.radio("Chế độ AI", list(mode_map.keys()), horizontal=True)]
    st.caption(f"Provider: `{llm_provider}` · Phân tách rõ **Facts · Analysis · Assumptions** (chỉ đọc JSON đã tính sẵn).")

    if "v4_chat" not in st.session_state:
        st.session_state["v4_chat"] = [
            {"role": "assistant", "content": "Chào bạn! Hãy chọn chế độ và hỏi về bất kỳ mã nào, vĩ mô hoặc ngành.", "producer": "system"}
        ]

    q1, q2, q3, q4 = st.columns(4)
    qq = None
    if q1.button("Phân tích FPT"):
        qq = "Phân tích toàn diện cổ phiếu FPT theo dữ liệu hiện có."
    if q2.button("So sánh FPT & MWG"):
        qq = "So sánh FPT và MWG về cơ bản, kỹ thuật và rủi ro."
    if q3.button("Giải thích P/E & P/B"):
        qq = "Giải thích P/E và P/B cho người mới kèm ví dụ."
    if q4.button("Phản biện HPG"):
        qq = "Những rủi ro nào tôi chưa chú ý ở HPG và điều kiện nào khiến luận điểm sai?"

    for m in st.session_state["v4_chat"]:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("producer") and m["producer"] != "system":
                st.caption(f"Mode: `{m.get('mode')}` · Producer: `{m['producer']}`")

    typed = st.chat_input("Nhập câu hỏi nghiên cứu...")
    prompt = qq or typed
    if prompt:
        st.session_state["v4_chat"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        ans, prod = answer_copilot_question(prompt, memos, tech_map, macro, provider=llm_provider, mode=mode)
        st.session_state["v4_chat"].append({"role": "assistant", "content": ans, "producer": prod, "mode": mode})
        with st.chat_message("assistant"):
            st.markdown(ans)
            st.caption(f"Mode: `{mode}` · Producer: `{prod}`")


# ============================================================================
# PAGE 10 — LEARNING CENTER
# ============================================================================
def _render_learning_center(glossary: dict[str, dict[str, str]]) -> None:
    st.subheader("Learning Center — Kiến thức đầu tư, Mô hình 3 chân trời & Trạng thái dữ liệu")

    st.markdown("### 1. Bảng giải thích trạng thái dữ liệu (Data Integrity Badges)")
    st.dataframe(
        pd.DataFrame(
            [
                ("LIVE / DELAYED", "Dữ liệu lấy từ nguồn công khai thực (Yahoo Finance / NASDAQ Trader / RSS); dữ liệu miễn phí có thể trễ ~15 phút."),
                ("CACHED", "Dữ liệu thực đã lưu cache theo ngày tại data/raw/ (TTL 1 ngày) giúp tải nhanh và tránh giới hạn request."),
                ("MOCK / DEMO", "Dữ liệu mẫu giả lập để kiểm thử offline — KHÔNG phải giá thị trường thực."),
                ("UNAVAILABLE", "Nguồn dữ liệu không trả về giá trị (giữ nguyên None, không tự bịa số hoặc điền 0)."),
            ],
            columns=["Trạng thái", "Ý nghĩa thực tế"],
        ),
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("### 2. Hướng dẫn 3 mô hình chấm điểm đầu tư (0–100)")
    st.dataframe(
        pd.DataFrame(
            [
                ("Model 1: Short-term Opportunity", "Vài ngày – vài tuần", "Macro/Sự kiện 25% · Kỹ thuật 30% · Volume/Dòng tiền 20% · Tin tức/Catalyst 15% · Rủi ro 10%"),
                ("Model 2: Swing / Medium-term", "Vài tuần – vài tháng", "Macro & Ngành 30% · Cơ bản 20% · Kỹ thuật 25% · Định giá 10% · Catalyst 5% · Rủi ro 10%"),
                ("Model 3: Long-term Investment", "1 – 3+ năm", "Macro & Chu kỳ ngành 30% · Cơ bản 30% · Định giá 20% · Kỹ thuật 5% · Catalyst 5% · Rủi ro 10%"),
            ],
            columns=["Mô hình", "Khung thời gian", "Trọng số cấu hình mặc định"],
        ),
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("### 3. Cấu hình AI thật (Gemini / OpenAI) trên Streamlit Cloud")
    st.code(
        'DATA_MODE = "auto"\nLLM_PROVIDER = "gemini"\nGEMINI_API_KEY = "AIza..."\nUSD_VND_DISPLAY_RATE = "25400"',
        language="toml",
    )
    st.caption("Vào Streamlit Cloud → App Settings → Secrets để dán cấu hình trên. Không bao giờ commit API key lên GitHub.")

    st.markdown("### 4. Từ điển thuật ngữ tài chính cho người mới")
    q = st.text_input("Tìm thuật ngữ (P/E, P/B, ROE, ROA, RSI, MACD, Bollinger, HHI...)")
    for _, term in glossary.items():
        if not q or q.lower() in term["title"].lower() or q.lower() in term["short"].lower():
            st.markdown(
                f"""
                <div class="t-card">
                    <div style="font-weight:600;color:#3B82F6;font-size:0.92rem;">{term['title']}</div>
                    <div style="font-size:0.84rem;margin:4px 0;"><b>Tóm tắt:</b> {term['short']}</div>
                    <div class="t-muted" style="margin-bottom:6px;">{term['detail']}</div>
                    <div style="font-size:0.80rem;color:#10B981;">Ví dụ: {term['example']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def main() -> None:
    st.set_page_config(page_title="Dual-Market Intelligence Platform v4", layout="wide")
    ensure_universe_initialized(sync_us_live=False)
    glossary = _load_glossary()

    if "refresh_nonce" not in st.session_state:
        st.session_state["refresh_nonce"] = 0

    with st.sidebar:
        st.markdown("### DUAL-MARKET v4")
        st.caption("AI Stock Intelligence Platform")
        page = st.radio("Điều hướng (10 khu vực)", options=PAGES, label_visibility="collapsed")
        st.divider()

        is_dark = st.toggle("Dark Mode (Terminal)", value=True)
        market_filter = st.radio("Thị trường", options=["All", "VN", "INTL"], horizontal=True)
        default_mode = _get_setting("DATA_MODE", "auto").strip().lower()
        mode_opts = ["auto", "live", "mock"]
        data_mode = st.selectbox("DATA_MODE", mode_opts, index=mode_opts.index(default_mode) if default_mode in mode_opts else 0)
        fx_rate = st.number_input("Tỷ giá hiển thị USD/VND", 1000.0, 100000.0, DEFAULT_FX_RATE, 100.0)

        if st.button("Làm mới dữ liệu & Tin RSS", use_container_width=True):
            st.session_state["refresh_nonce"] += 1
            st.cache_data.clear()

        llm_provider = _get_setting("LLM_PROVIDER", "mock").strip().lower()
        uni_stats = get_universe_stats()
        st.divider()
        st.caption(f"Universe: `{uni_stats['total']:,}` mã · DATA: `{data_mode}` · AI: `{llm_provider}`")
        st.caption(DEFAULT_DISCLAIMER)

    _inject_css(is_dark=is_dark)

    memos_all, tech_map, tech_dfs, macro, news = _load_watchlist_bundle(
        data_mode=data_mode,
        refresh_nonce=st.session_state["refresh_nonce"],
    )
    memos = [m for m in memos_all if market_filter == "All" or m.snapshot.market == market_filter]
    scored_rows = [build_screener_row(m, tech_map.get(m.snapshot.symbol)) for m in memos_all]

    st.markdown(
        f"""
        <div class="t-header-strip">
            <div>
                <strong style="font-size:1.05rem;">{page}</strong>
                <span class="t-muted" style="margin-left:10px;">Dual-Market Intelligence Platform v4</span>
            </div>
            <div class="t-mono" style="font-size:0.78rem;display:flex;gap:8px;flex-wrap:wrap;">
                <span class="t-badge t-badge-green">DATA: {data_mode.upper()}</span>
                <span class="t-badge t-badge-blue">REGIME: {macro.regime}</span>
                <span class="t-badge">UNIVERSE: {uni_stats['total']:,} MÃ</span>
                <span class="t-badge">AI: {llm_provider.upper()}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if page == "Market Overview":
        _render_overview(memos, tech_map, macro, news, is_dark=is_dark, fx_rate=fx_rate)
    elif page == "Global Macro Intelligence":
        _render_macro(macro, news)
    elif page == "Industry Dashboard":
        _render_industry(macro, news, scored_rows)
    elif page == "Stock & ETF Screener":
        _render_screener(memos_all, tech_map, market_filter=market_filter)
    elif page == "AI Discovery Radar":
        _render_discovery_radar(macro, news, data_mode=data_mode)
    elif page == "Deep Stock Analysis":
        _render_deep_analysis(memos_all, macro, news, data_mode=data_mode, is_dark=is_dark, fx_rate=fx_rate, glossary=glossary)
    elif page == "My Watchlist":
        _render_watchlist(memos_all)
    elif page == "Portfolio Lab":
        _render_portfolio(memos_all, tech_dfs, macro, fx_rate=fx_rate, is_dark=is_dark)
    elif page == "AI Research Copilot":
        _render_copilot(memos_all, tech_map, macro, llm_provider=llm_provider)
    elif page == "Learning Center":
        _render_learning_center(glossary)


if __name__ == "__main__":
    main()
