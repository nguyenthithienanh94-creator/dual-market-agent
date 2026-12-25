"""Plotly financial chart builders for Dual-Market Watchlist Agent v3 (Streamlit)."""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.engine.technicals import TechnicalSummary


def _theme_colors(is_dark: bool) -> dict[str, str]:
    if is_dark:
        return {
            "bg": "#111827",
            "paper": "#111827",
            "text": "#E2E8F0",
            "muted": "#94A3B8",
            "grid": "rgba(148, 163, 184, 0.10)",
        }
    return {
        "bg": "#FFFFFF",
        "paper": "#FFFFFF",
        "text": "#0F172A",
        "muted": "#475569",
        "grid": "rgba(15, 23, 42, 0.08)",
    }


def build_deep_candlestick_chart(
    symbol: str,
    currency: str,
    df: pd.DataFrame,
    tech: TechnicalSummary,
    is_dark: bool = True,
    show_ma20: bool = True,
    show_ma50: bool = True,
    show_ma100: bool = False,
    show_ma200: bool = True,
    show_bb: bool = False,
    show_sr: bool = True,
    show_volume: bool = True,
    show_rsi: bool = True,
    show_macd: bool = False,
) -> go.Figure:
    """Build multi-pane interactive Plotly candlestick + overlays + Volume/RSI/MACD."""
    tc = _theme_colors(is_dark)

    rows = 1
    row_heights = [0.62]
    titles = [f"{symbol} — Biểu đồ giá ({currency})"]
    vol_row = rsi_row = macd_row = None

    if show_volume:
        rows += 1
        vol_row = rows
        row_heights.append(0.16)
        titles.append("Khối lượng giao dịch")
    if show_rsi:
        rows += 1
        rsi_row = rows
        row_heights.append(0.18)
        titles.append("RSI (14)")
    if show_macd:
        rows += 1
        macd_row = rows
        row_heights.append(0.20)
        titles.append("MACD (12, 26, 9)")

    total_h = sum(row_heights)
    norm_heights = [h / total_h for h in row_heights]

    fig = make_subplots(
        rows=rows,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=norm_heights,
        subplot_titles=titles,
    )

    fig.add_trace(
        go.Candlestick(
            x=df["Date"],
            open=df["Open"],
            high=df["High"],
            low=df["Low"],
            close=df["Close"],
            name="OHLC",
            increasing_line_color="#10B981",
            decreasing_line_color="#EF4444",
        ),
        row=1,
        col=1,
    )

    if show_ma20 and "MA20" in df.columns and df["MA20"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["MA20"],
                name="MA20",
                line=dict(color="#3B82F6", width=1.6),
            ),
            row=1,
            col=1,
        )
    if show_ma50 and "MA50" in df.columns and df["MA50"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["MA50"],
                name="MA50",
                line=dict(color="#F59E0B", width=1.8),
            ),
            row=1,
            col=1,
        )
    if show_ma100 and "MA100" in df.columns and df["MA100"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["MA100"],
                name="MA100",
                line=dict(color="#06B6D4", width=1.6),
            ),
            row=1,
            col=1,
        )
    if show_ma200 and "MA200" in df.columns and df["MA200"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["MA200"],
                name="MA200",
                line=dict(color="#A855F7", width=1.8),
            ),
            row=1,
            col=1,
        )
    if show_bb and "BB_UPPER" in df.columns and df["BB_UPPER"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["BB_UPPER"],
                name="BB Upper",
                line=dict(color="rgba(148,163,184,0.7)", width=1, dash="dash"),
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["BB_LOWER"],
                name="BB Lower",
                line=dict(color="rgba(148,163,184,0.7)", width=1, dash="dash"),
                fill="tonexty",
                fillcolor="rgba(148,163,184,0.06)",
            ),
            row=1,
            col=1,
        )

    if show_sr and tech.support_20d is not None:
        fig.add_hline(
            y=tech.support_20d,
            line_dash="dot",
            line_color="#10B981",
            annotation_text=f"Hỗ trợ 20p: {tech.support_20d:,.2f}",
            annotation_position="bottom left",
            row=1,
            col=1,
        )
    if show_sr and tech.resistance_20d is not None:
        fig.add_hline(
            y=tech.resistance_20d,
            line_dash="dot",
            line_color="#EF4444",
            annotation_text=f"Kháng cự 20p: {tech.resistance_20d:,.2f}",
            annotation_position="top left",
            row=1,
            col=1,
        )

    if vol_row is not None and "Volume" in df.columns:
        bar_colors = [
            "rgba(16,185,129,0.45)" if (c >= o) else "rgba(239,68,68,0.45)"
            for o, c in zip(df["Open"].fillna(0), df["Close"].fillna(0))
        ]
        fig.add_trace(
            go.Bar(x=df["Date"], y=df["Volume"], name="Volume", marker_color=bar_colors),
            row=vol_row,
            col=1,
        )

    if rsi_row is not None and "RSI14" in df.columns and df["RSI14"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["RSI14"],
                name="RSI(14)",
                line=dict(color="#8B5CF6", width=1.8),
            ),
            row=rsi_row,
            col=1,
        )
        fig.add_hline(y=70, line_dash="dash", line_color="#EF4444", row=rsi_row, col=1)
        fig.add_hline(y=30, line_dash="dash", line_color="#10B981", row=rsi_row, col=1)
        fig.update_yaxes(range=[0, 100], row=rsi_row, col=1)

    if macd_row is not None and "MACD" in df.columns and df["MACD"].notna().any():
        fig.add_trace(
            go.Bar(
                x=df["Date"],
                y=df["MACD_HIST"],
                name="MACD Hist",
                marker_color="rgba(59,130,246,0.45)",
            ),
            row=macd_row,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["MACD"],
                name="MACD",
                line=dict(color="#10B981", width=1.5),
            ),
            row=macd_row,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=df["Date"],
                y=df["MACD_SIGNAL"],
                name="Signal",
                line=dict(color="#F59E0B", width=1.5),
            ),
            row=macd_row,
            col=1,
        )

    fig.update_layout(
        height=460 + (rows - 1) * 125,
        paper_bgcolor=tc["paper"],
        plot_bgcolor=tc["bg"],
        font=dict(color=tc["text"], size=11),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=16, r=16, t=48, b=16),
    )
    fig.update_xaxes(gridcolor=tc["grid"], showgrid=True)
    fig.update_yaxes(gridcolor=tc["grid"], showgrid=True)
    return fig


def build_sector_heatmap_chart(
    rows: list[dict[str, Any]],
    is_dark: bool = True,
) -> go.Figure:
    """Build a Finviz-style Sector Treemap colored by 1D performance."""
    tc = _theme_colors(is_dark)
    labels: list[str] = ["Watchlist"]
    parents: list[str] = [""]
    values: list[float] = [0.0]
    colors: list[float] = [0.0]
    custom_text: list[str] = [""]

    sectors = sorted({r["sector"] for r in rows})
    for sec in sectors:
        labels.append(sec)
        parents.append("Watchlist")
        values.append(0.0)
        colors.append(0.0)
        custom_text.append(sec)

    for r in rows:
        chg = r["price_change_1d_pct"] if r["price_change_1d_pct"] is not None else 0.0
        labels.append(f"{r['symbol']} ({r['market']})")
        parents.append(r["sector"])
        values.append(max(20.0, float(r["total_score"])))
        colors.append(float(chg))
        chg_txt = f"{chg:+.2f}%" if r["price_change_1d_pct"] is not None else "N/A"
        custom_text.append(f"Score: {r['total_score']:.1f}<br>1D: {chg_txt}<br>{r['currency']}")

    fig = go.Figure(
        go.Treemap(
            labels=labels,
            parents=parents,
            values=values,
            text=custom_text,
            textinfo="label+text",
            marker=dict(
                colors=colors,
                colorscale=[
                    [0.0, "#991B1B"],
                    [0.35, "#DC2626"],
                    [0.5, "#334155"],
                    [0.65, "#059669"],
                    [1.0, "#10B981"],
                ],
                cmid=0.0,
                cmin=-4.0,
                cmax=4.0,
                line=dict(width=1, color=tc["bg"]),
            ),
            hovertemplate="<b>%{label}</b><br>%{text}<extra></extra>",
        )
    )
    fig.update_layout(
        height=400,
        paper_bgcolor=tc["paper"],
        font=dict(color="#F8FAFC", size=12),
        margin=dict(l=8, r=8, t=12, b=8),
    )
    return fig


def build_pillar_bar_chart(
    pillar_scores: list[dict[str, Any]],
    is_dark: bool = True,
) -> go.Figure:
    tc = _theme_colors(is_dark)
    names = [p["pillar"] for p in pillar_scores]
    scores = [p["score"] for p in pillar_scores]
    bar_colors = [
        "#10B981" if sc >= 70 else ("#F59E0B" if sc >= 50 else "#EF4444") for sc in scores
    ]
    fig = go.Figure(
        go.Bar(
            x=scores,
            y=names,
            orientation="h",
            marker_color=bar_colors,
            text=[f"{sc:.1f}" for sc in scores],
            textposition="outside",
        )
    )
    fig.update_layout(
        height=230,
        paper_bgcolor=tc["paper"],
        plot_bgcolor=tc["bg"],
        font=dict(color=tc["text"], size=11),
        xaxis=dict(range=[0, 108], gridcolor=tc["grid"]),
        yaxis=dict(autorange="reversed"),
        margin=dict(l=12, r=24, t=12, b=16),
    )
    return fig


def build_portfolio_donut(
    sector_rows: list[dict[str, Any]],
    is_dark: bool = True,
) -> go.Figure:
    tc = _theme_colors(is_dark)
    fig = go.Figure(
        go.Pie(
            labels=[r["sector"] for r in sector_rows],
            values=[r["weight_pct"] for r in sector_rows],
            hole=0.52,
            textinfo="label+percent",
        )
    )
    fig.update_layout(
        height=310,
        paper_bgcolor=tc["paper"],
        font=dict(color=tc["text"], size=11),
        showlegend=False,
        margin=dict(l=8, r=8, t=12, b=8),
    )
    return fig


def build_correlation_heatmap(
    corr_matrix: dict[str, dict[str, Optional[float]]],
    is_dark: bool = True,
) -> go.Figure:
    tc = _theme_colors(is_dark)
    symbols = list(corr_matrix.keys())
    z = [[corr_matrix[r].get(c) for c in symbols] for r in symbols]
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=symbols,
            y=symbols,
            zmin=-1,
            zmax=1,
            colorscale="RdBu",
            text=[[f"{v:.2f}" if v is not None else "N/A" for v in row] for row in z],
            texttemplate="%{text}",
        )
    )
    fig.update_layout(
        height=300,
        paper_bgcolor=tc["paper"],
        plot_bgcolor=tc["bg"],
        font=dict(color=tc["text"], size=11),
        margin=dict(l=16, r=16, t=16, b=16),
    )
    return fig
