"""International market (USD) live connector backed by `yfinance`.

Strict invariants:
- Maps Yahoo Finance fields to `AssetSnapshot` with `market="INTL"` and `currency="USD"`.
- Any field missing or invalid from Yahoo Finance remains `None` (never fabricated or set to 0).
- Supports dependency injection of a custom ticker factory for deterministic unit testing.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Optional

from src.connectors.base import ratio_to_pct, to_optional_float, to_optional_int
from src.models import (
    AssetSnapshot,
    EtfMetrics,
    Exchange,
    FundamentalMetrics,
    PriceMetrics,
)

TickerFactory = Callable[[str], Any]


def _default_ticker_factory(symbol: str) -> Any:
    import yfinance as yf  # Imported lazily so mock mode has zero hard network dependency

    return yf.Ticker(symbol)


def _positive_or_none(value: object) -> Optional[float]:
    num = to_optional_float(value)
    if num is None or num <= 0:
        return None
    return num


def _non_negative_or_none(value: object) -> Optional[float]:
    num = to_optional_float(value)
    if num is None or num < 0:
        return None
    return num


def _debt_to_equity_ratio(value: object) -> Optional[float]:
    """Yahoo Finance reports `debtToEquity` as percentage (e.g. 145.0 -> 1.45)."""
    num = _non_negative_or_none(value)
    if num is None:
        return None
    return round(num / 100.0, 4)


def _map_yfinance_info(
    info: dict[str, Any],
    asset_cfg: dict[str, Any],
    as_of: Optional[datetime] = None,
    source_label: str = "live:yfinance",
    market: str = "INTL",
    currency: str = "USD",
) -> AssetSnapshot:
    """Convert a Yahoo Finance `.info` dict into a validated `AssetSnapshot`."""
    current_price = _positive_or_none(
        info.get("currentPrice")
        if info.get("currentPrice") is not None
        else info.get("regularMarketPrice")
    )
    prev_close = _positive_or_none(info.get("regularMarketPreviousClose"))
    price_change_1d_pct: Optional[float] = None
    if current_price is not None and prev_close is not None:
        price_change_1d_pct = round(((current_price - prev_close) / prev_close) * 100.0, 2)

    avg_vol = _non_negative_or_none(info.get("averageVolume"))
    avg_daily_value: Optional[float] = None
    if current_price is not None and avg_vol is not None:
        avg_daily_value = round(current_price * avg_vol, 2)

    price = PriceMetrics(
        current_price=current_price,
        price_change_1d_pct=price_change_1d_pct,
        return_1y_pct=ratio_to_pct(info.get("52WeekChange")),
        high_52w=_positive_or_none(info.get("fiftyTwoWeekHigh")),
        low_52w=_positive_or_none(info.get("fiftyTwoWeekLow")),
        avg_daily_volume=avg_vol,
        avg_daily_value=avg_daily_value,
        beta=to_optional_float(info.get("beta")),
    )

    asset_type = asset_cfg["asset_type"]
    fundamentals: Optional[FundamentalMetrics] = None
    etf_metrics: Optional[EtfMetrics] = None

    if info.get("trailingAnnualDividendYield") is not None:
        div_yield_pct = _non_negative_or_none(
            ratio_to_pct(info.get("trailingAnnualDividendYield"))
        )
    elif info.get("dividendYield") is not None:
        # In current yfinance, `dividendYield` is already expressed in percent (e.g. 1.10 = 1.10%).
        div_yield_pct = _non_negative_or_none(
            to_optional_float(info.get("dividendYield"))
        )
    else:
        div_yield_pct = None

    if asset_type == "stock":
        fundamentals = FundamentalMetrics(
            market_cap=_non_negative_or_none(info.get("marketCap")),
            pe_ratio=to_optional_float(info.get("trailingPE")),
            pb_ratio=to_optional_float(info.get("priceToBook")),
            ev_ebitda=to_optional_float(info.get("enterpriseToEbitda")),
            roe_pct=ratio_to_pct(info.get("returnOnEquity")),
            roa_pct=ratio_to_pct(info.get("returnOnAssets")),
            net_margin_pct=ratio_to_pct(info.get("profitMargins")),
            revenue_growth_yoy_pct=ratio_to_pct(info.get("revenueGrowth")),
            eps_growth_yoy_pct=ratio_to_pct(info.get("earningsGrowth")),
            debt_to_equity=_debt_to_equity_ratio(info.get("debtToEquity")),
            current_ratio=_non_negative_or_none(info.get("currentRatio")),
            dividend_yield_pct=div_yield_pct,
            free_cash_flow=to_optional_float(info.get("freeCashflow")),
        )
    else:
        if info.get("netExpenseRatio") is not None:
            # In current yfinance, `netExpenseRatio` is already expressed in percent (e.g. 0.03 = 0.03%).
            expense_ratio_pct = _non_negative_or_none(
                to_optional_float(info.get("netExpenseRatio"))
            )
        elif info.get("annualReportExpenseRatio") is not None:
            expense_ratio_pct = _non_negative_or_none(
                ratio_to_pct(info.get("annualReportExpenseRatio"))
            )
        else:
            expense_ratio_pct = None

        etf_metrics = EtfMetrics(
            expense_ratio_pct=expense_ratio_pct,
            aum=_non_negative_or_none(info.get("totalAssets")),
            holdings_count=to_optional_int(info.get("holdingsCount")),
            tracking_error_pct=None,  # Yahoo Finance .info does not reliably expose tracking error.
            dividend_yield_pct=div_yield_pct,
            pe_ratio=to_optional_float(info.get("trailingPE")),
        )

    exchange: Exchange = asset_cfg["exchange"]
    return AssetSnapshot(
        symbol=asset_cfg["symbol"],
        name=asset_cfg.get("name") or str(info.get("shortName") or asset_cfg["symbol"]),
        market=market,  # type: ignore[arg-type]
        exchange=exchange,
        currency=currency,  # type: ignore[arg-type]
        asset_type=asset_type,
        sector=asset_cfg.get("sector") or info.get("sector"),
        user_note=asset_cfg.get("user_note"),
        as_of=as_of or datetime.now(timezone.utc),
        source=source_label,
        price=price,
        fundamentals=fundamentals,
        etf_metrics=etf_metrics,
    )


def fetch_intl_snapshot(
    asset_cfg: dict[str, Any],
    ticker_factory: Optional[TickerFactory] = None,
    as_of: Optional[datetime] = None,
) -> AssetSnapshot:
    """Fetch a single INTL (USD) asset snapshot from Yahoo Finance via `yfinance`."""
    symbol = asset_cfg["symbol"]
    factory = ticker_factory or _default_ticker_factory
    ticker = factory(symbol)
    info = ticker.info or {}
    if not isinstance(info, dict) or not info:
        raise RuntimeError(f"Empty yfinance payload for INTL symbol '{symbol}'.")

    return _map_yfinance_info(
        info=info,
        asset_cfg=asset_cfg,
        as_of=as_of,
        source_label="live:yfinance",
        market="INTL",
        currency="USD",
    )
