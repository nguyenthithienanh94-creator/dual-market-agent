"""Deterministic red-flag detection for stocks and ETFs.

All flags are raised purely by threshold comparisons in Python against
`config/scoring_weights.json`. Missing (`None`) metrics never fabricate a flag;
they are tracked instead via `DataQuality.missing_fields`.
"""

from __future__ import annotations

from typing import Any, Optional

from src.models import AssetSnapshot, RedFlag


def detect_red_flags(
    snapshot: AssetSnapshot,
    computed_metrics: dict[str, Optional[float]],
    weights_config: dict[str, Any],
) -> list[RedFlag]:
    """Return a deterministic list of warning/critical `RedFlag` items."""
    thresholds = weights_config.get("red_flag_thresholds", {})
    flags: list[RedFlag] = []

    # Market-specific liquidity check (strictly native currency: VND for VN, USD for INTL).
    min_adv_map = thresholds.get("market_liquidity_min_avg_daily_value", {})
    min_adv = min_adv_map.get(snapshot.market)
    adv = snapshot.price.avg_daily_value
    if adv is not None and min_adv is not None and adv < float(min_adv):
        flags.append(
            RedFlag(
                code="LOW_LIQUIDITY",
                title="Thanh khoản bình quân thấp",
                severity="warning",
                metric="price.avg_daily_value",
                observed_value=adv,
                threshold=float(min_adv),
                explanation=(
                    f"Giá trị giao dịch bình quân ({adv:,.0f} {snapshot.currency}) thấp hơn "
                    f"ngưỡng tham chiếu ({float(min_adv):,.0f} {snapshot.currency}) cho thị trường {snapshot.market}."
                ),
            )
        )

    if snapshot.asset_type == "stock" and snapshot.fundamentals is not None:
        _detect_stock_flags(
            snapshot=snapshot,
            computed_metrics=computed_metrics,
            cfg=thresholds.get("stock", {}),
            flags=flags,
        )
    elif snapshot.asset_type == "etf" and snapshot.etf_metrics is not None:
        _detect_etf_flags(
            snapshot=snapshot,
            cfg=thresholds.get("etf", {}),
            flags=flags,
        )

    return flags


def _detect_stock_flags(
    snapshot: AssetSnapshot,
    computed_metrics: dict[str, Optional[float]],
    cfg: dict[str, Any],
    flags: list[RedFlag],
) -> None:
    f = snapshot.fundamentals
    assert f is not None

    # Valuation / Earnings
    pe = f.pe_ratio
    if pe is not None:
        neg_below = float(cfg.get("negative_earnings_pe_below", 0.0))
        extreme_pe = float(cfg.get("extreme_pe_critical", 60.0))
        high_pe = float(cfg.get("high_pe_warning", 35.0))
        if pe < neg_below:
            flags.append(
                RedFlag(
                    code="NEGATIVE_EARNINGS",
                    title="Lợi nhuận âm (P/E âm)",
                    severity="critical",
                    metric="fundamentals.pe_ratio",
                    observed_value=pe,
                    threshold=neg_below,
                    explanation=f"P/E ở mức {pe:.1f} cho thấy doanh nghiệp đang có EPS âm.",
                )
            )
        elif pe >= extreme_pe:
            flags.append(
                RedFlag(
                    code="EXTREME_PE",
                    title="Định giá P/E rất cao",
                    severity="critical",
                    metric="fundamentals.pe_ratio",
                    observed_value=pe,
                    threshold=extreme_pe,
                    explanation=f"P/E = {pe:.1f} vượt ngưỡng cảnh báo nghiêm trọng ({extreme_pe:.1f}).",
                )
            )
        elif pe >= high_pe:
            flags.append(
                RedFlag(
                    code="HIGH_PE",
                    title="Định giá P/E cao",
                    severity="warning",
                    metric="fundamentals.pe_ratio",
                    observed_value=pe,
                    threshold=high_pe,
                    explanation=f"P/E = {pe:.1f} cao hơn ngưỡng tham chiếu ({high_pe:.1f}); biên an toàn mỏng hơn.",
                )
            )

    # Leverage
    de = f.debt_to_equity
    if de is not None:
        extreme_de = float(cfg.get("extreme_debt_to_equity_critical", 3.0))
        high_de = float(cfg.get("high_debt_to_equity_warning", 1.5))
        if de >= extreme_de:
            flags.append(
                RedFlag(
                    code="EXTREME_LEVERAGE",
                    title="Đòn bẩy nợ vay rất cao",
                    severity="critical",
                    metric="fundamentals.debt_to_equity",
                    observed_value=de,
                    threshold=extreme_de,
                    explanation=f"Debt/Equity = {de:.2f} vượt ngưỡng nghiêm trọng ({extreme_de:.2f}).",
                )
            )
        elif de >= high_de:
            flags.append(
                RedFlag(
                    code="HIGH_LEVERAGE",
                    title="Đòn bẩy nợ vay cần lưu ý",
                    severity="warning",
                    metric="fundamentals.debt_to_equity",
                    observed_value=de,
                    threshold=high_de,
                    explanation=f"Debt/Equity = {de:.2f} vượt ngưỡng ({high_de:.2f}); cần theo dõi chi phí lãi vay.",
                )
            )

    # Short-term solvency
    cr = f.current_ratio
    min_cr = float(cfg.get("low_current_ratio_warning", 1.0))
    if cr is not None and cr < min_cr:
        flags.append(
            RedFlag(
                code="LOW_CURRENT_RATIO",
                title="Thanh khoản ngắn hạn thấp",
                severity="warning",
                metric="fundamentals.current_ratio",
                observed_value=cr,
                threshold=min_cr,
                explanation=f"Current ratio = {cr:.2f} dưới mức {min_cr:.2f}.",
            )
        )

    # Profitability
    roe = f.roe_pct
    min_roe = float(cfg.get("low_roe_warning_pct", 8.0))
    if roe is not None and roe < min_roe:
        flags.append(
            RedFlag(
                code="LOW_ROE",
                title="Hiệu quả sinh lời trên vốn (ROE) thấp",
                severity="warning",
                metric="fundamentals.roe_pct",
                observed_value=roe,
                threshold=min_roe,
                explanation=f"ROE = {roe:.1f}% thấp hơn ngưỡng tham chiếu ({min_roe:.1f}%).",
            )
        )

    # Revenue contraction
    rev_growth = f.revenue_growth_yoy_pct
    min_rev = float(cfg.get("negative_revenue_growth_warning_pct", -5.0))
    if rev_growth is not None and rev_growth <= min_rev:
        flags.append(
            RedFlag(
                code="NEGATIVE_REVENUE_GROWTH",
                title="Doanh thu suy giảm",
                severity="warning",
                metric="fundamentals.revenue_growth_yoy_pct",
                observed_value=rev_growth,
                threshold=min_rev,
                explanation=f"Tăng trưởng doanh thu YoY = {rev_growth:.1f}% thấp hơn hoặc bằng {min_rev:.1f}%.",
            )
        )

    # Drawdown & volatility
    dd = computed_metrics.get("drawdown_from_52w_high_pct")
    dd_warn = float(cfg.get("deep_52w_drawdown_warning_pct", -30.0))
    if dd is not None and dd <= dd_warn:
        flags.append(
            RedFlag(
                code="DEEP_52W_DRAWDOWN",
                title="Sụt giảm sâu từ đỉnh 52 tuần",
                severity="warning",
                metric="computed.drawdown_from_52w_high_pct",
                observed_value=dd,
                threshold=dd_warn,
                explanation=f"Giá hiện tại thấp hơn đỉnh 52 tuần {abs(dd):.1f}%.",
            )
        )

    beta = snapshot.price.beta
    max_beta = float(cfg.get("high_beta_warning", 1.6))
    if beta is not None and beta >= max_beta:
        flags.append(
            RedFlag(
                code="HIGH_BETA",
                title="Biến động cao hơn thị trường (Beta lớn)",
                severity="warning",
                metric="price.beta",
                observed_value=beta,
                threshold=max_beta,
                explanation=f"Beta = {beta:.2f} vượt ngưỡng ({max_beta:.2f}); rủi ro dao động mạnh.",
            )
        )


def _detect_etf_flags(
    snapshot: AssetSnapshot,
    cfg: dict[str, Any],
    flags: list[RedFlag],
) -> None:
    e = snapshot.etf_metrics
    assert e is not None

    er = e.expense_ratio_pct
    if er is not None:
        crit_er = float(cfg.get("extreme_expense_ratio_critical_pct", 1.0))
        warn_er = float(cfg.get("high_expense_ratio_warning_pct", 0.5))
        if er >= crit_er:
            flags.append(
                RedFlag(
                    code="EXTREME_EXPENSE_RATIO",
                    title="Phí quản lý ETF rất cao",
                    severity="critical",
                    metric="etf_metrics.expense_ratio_pct",
                    observed_value=er,
                    threshold=crit_er,
                    explanation=f"Expense ratio = {er:.2f}% vượt ngưỡng nghiêm trọng ({crit_er:.2f}%).",
                )
            )
        elif er >= warn_er:
            flags.append(
                RedFlag(
                    code="HIGH_EXPENSE_RATIO",
                    title="Phí quản lý ETF tương đối cao",
                    severity="warning",
                    metric="etf_metrics.expense_ratio_pct",
                    observed_value=er,
                    threshold=warn_er,
                    explanation=f"Expense ratio = {er:.2f}% cao hơn ngưỡng tối ưu ({warn_er:.2f}%).",
                )
            )

    te = e.tracking_error_pct
    warn_te = float(cfg.get("high_tracking_error_warning_pct", 1.0))
    if te is not None and te >= warn_te:
        flags.append(
            RedFlag(
                code="HIGH_TRACKING_ERROR",
                title="Sai lệch mô phỏng chỉ số cao",
                severity="warning",
                metric="etf_metrics.tracking_error_pct",
                observed_value=te,
                threshold=warn_te,
                explanation=f"Tracking error = {te:.2f}% vượt ngưỡng ({warn_te:.2f}%).",
            )
        )

    holdings = e.holdings_count
    min_holdings = int(cfg.get("low_holdings_count_warning", 20))
    if holdings is not None and holdings < min_holdings:
        flags.append(
            RedFlag(
                code="LOW_DIVERSIFICATION",
                title="Độ đa dạng hóa ETF thấp",
                severity="warning",
                metric="etf_metrics.holdings_count",
                observed_value=float(holdings),
                threshold=float(min_holdings),
                explanation=f"ETF chỉ nắm giữ {holdings} mã (thấp hơn ngưỡng {min_holdings} mã).",
            )
        )
