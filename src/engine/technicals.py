"""Pure Python OHLCV technical analysis & flow scanner with daily caching.

Computes:
- `MA20`, `MA50`
- `RSI(14)` (Wilder smoothing / rolling standard fallback)
- `MACD(12, 26, 9)` (`macd`, `macd_signal`, `macd_hist`)
- 20-session support/resistance zone (`support_20d`, `resistance_20d`)
- `volume_ratio_20d` (latest volume / 20-session average volume)

Classifies deterministic technical signal labels:
- `Trên nền giá / Tích lũy`
- `Quá bán (RSI < 30)`
- `Quá mua (RSI > 70)`
- `Gãy xu hướng (dưới MA50)`
- `Thiếu dữ liệu`

Strict invariant: missing inputs stay `None` — never fabricated or set to 0.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_TTL_DAYS = 1

SIGNAL_ACCUMULATION = "Trên nền giá / Tích lũy"
SIGNAL_OVERSOLD = "Quá bán (RSI < 30)"
SIGNAL_OVERBOUGHT = "Quá mua (RSI > 70)"
SIGNAL_BREAKDOWN = "Gãy xu hướng (dưới MA50)"
SIGNAL_MISSING = "Thiếu dữ liệu"

HistoryFetcher = Callable[[str, str], pd.DataFrame]


@dataclass
class TechnicalSummary:
    """Computed snapshot of latest technical & volume-flow indicators."""

    symbol: str
    market: str
    currency: str
    as_of_date: Optional[str]
    source: str
    bars_count: int
    last_close: Optional[float]
    ma20: Optional[float]
    ma50: Optional[float]
    rsi14: Optional[float]
    macd: Optional[float]
    macd_signal: Optional[float]
    macd_hist: Optional[float]
    support_20d: Optional[float]
    resistance_20d: Optional[float]
    volume_ratio_20d: Optional[float]
    signal_label: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_filename(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value.strip().upper())


def _yf_ticker_symbol(symbol: str, market: str) -> str:
    norm = symbol.strip().upper()
    if market == "VN" and not norm.endswith(".VN"):
        return f"{norm}.VN"
    return norm


def _find_latest_ohlcv_cache(
    symbol: str,
    market: str,
    cache_dir: Path,
) -> Optional[Path]:
    if not cache_dir.exists():
        return None
    pattern = f"OHLCV_{_safe_filename(market)}_{_safe_filename(symbol)}_*.json"
    candidates = sorted(cache_dir.glob(pattern), reverse=True)
    return candidates[0] if candidates else None


def _read_cached_ohlcv(
    symbol: str,
    market: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_days: int = DEFAULT_TTL_DAYS,
    now: Optional[datetime] = None,
) -> tuple[Optional[pd.DataFrame], Optional[str]]:
    cache_file = _find_latest_ohlcv_cache(symbol, market, cache_dir=cache_dir)
    if cache_file is None:
        return None, None

    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        cached_at_raw = payload.get("cached_at")
        rows = payload.get("rows")
        if not cached_at_raw or not isinstance(rows, list) or not rows:
            return None, None

        cached_at = datetime.fromisoformat(cached_at_raw)
        if cached_at.tzinfo is None:
            cached_at = cached_at.replace(tzinfo=timezone.utc)
        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)

        age_seconds = (current_time - cached_at).total_seconds()
        if age_seconds < 0 or age_seconds > ttl_days * 86400:
            return None, None

        df = pd.DataFrame(rows)
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.sort_values("Date").reset_index(drop=True)
        src = str(payload.get("source", "yfinance"))
        return df, f"cached:{src}"
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return None, None


def _write_cached_ohlcv(
    symbol: str,
    market: str,
    df: pd.DataFrame,
    source: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    now: Optional[datetime] = None,
) -> Path:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    cache_dir.mkdir(parents=True, exist_ok=True)
    path = (
        cache_dir
        / f"OHLCV_{_safe_filename(market)}_{_safe_filename(symbol)}_{current_time.date().isoformat()}.json"
    )
    serial = df.copy()
    serial["Date"] = pd.to_datetime(serial["Date"]).dt.strftime("%Y-%m-%d")
    payload = {
        "cached_at": current_time.isoformat(),
        "symbol": symbol.upper(),
        "market": market.upper(),
        "source": source,
        "rows": serial[["Date", "Open", "High", "Low", "Close", "Volume"]].to_dict(
            orient="records"
        ),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _default_yf_history(yf_symbol: str, period: str = "6mo") -> pd.DataFrame:
    import yfinance as yf

    hist = yf.Ticker(yf_symbol).history(period=period, auto_adjust=False)
    if hist is None or hist.empty:
        return pd.DataFrame()
    df = hist.reset_index()
    date_col = "Date" if "Date" in df.columns else df.columns[0]
    out = pd.DataFrame(
        {
            "Date": pd.to_datetime(df[date_col]).dt.tz_localize(None),
            "Open": pd.to_numeric(df["Open"], errors="coerce"),
            "High": pd.to_numeric(df["High"], errors="coerce"),
            "Low": pd.to_numeric(df["Low"], errors="coerce"),
            "Close": pd.to_numeric(df["Close"], errors="coerce"),
            "Volume": pd.to_numeric(df["Volume"], errors="coerce"),
        }
    )
    return out.dropna(subset=["Close"]).sort_values("Date").reset_index(drop=True)


def _opt_float(value: Any, decimals: int = 2) -> Optional[float]:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num or num in (float("inf"), float("-inf")):
        return None
    return round(num, decimals)


def add_technical_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Append MA20, MA50, RSI(14), MACD(12,26,9), 20d S/R, and volume ratio columns."""
    if df is None or df.empty:
        return pd.DataFrame()

    out = df.copy().sort_values("Date").reset_index(drop=True)
    for col in ("Open", "High", "Low", "Close", "Volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    close = out["Close"]
    out["MA20"] = close.rolling(window=20, min_periods=20).mean()
    out["MA50"] = close.rolling(window=50, min_periods=50).mean()

    # RSI(14) using Wilder's exponential smoothing.
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, float("nan"))
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # When avg_loss == 0 and avg_gain > 0 -> RSI = 100; both 0 -> 50.
    rsi = rsi.where(avg_loss != 0.0, other=100.0)
    rsi = rsi.where(~((avg_loss == 0.0) & (avg_gain == 0.0)), other=50.0)
    rsi = rsi.where(close.index >= 14, other=float("nan"))
    out["RSI14"] = rsi

    # MACD(12, 26, 9)
    ema12 = close.ewm(span=12, min_periods=12, adjust=False).mean()
    ema26 = close.ewm(span=26, min_periods=26, adjust=False).mean()
    out["MACD"] = ema12 - ema26
    out["MACD_SIGNAL"] = out["MACD"].ewm(span=9, min_periods=9, adjust=False).mean()
    out["MACD_HIST"] = out["MACD"] - out["MACD_SIGNAL"]

    # 20-session support / resistance zone.
    out["SUPPORT_20D"] = out["Low"].rolling(window=20, min_periods=20).min()
    out["RESISTANCE_20D"] = out["High"].rolling(window=20, min_periods=20).max()

    # Volume vs 20-session average.
    vol_avg20 = out["Volume"].rolling(window=20, min_periods=20).mean()
    out["VOLUME_AVG20"] = vol_avg20
    out["VOLUME_RATIO_20D"] = out["Volume"] / vol_avg20.replace(0.0, float("nan"))

    return out


def classify_technical_signal(
    last_close: Optional[float],
    ma20: Optional[float],
    ma50: Optional[float],
    rsi14: Optional[float],
) -> str:
    """Assign a clear Vietnamese technical label without fabricating missing values."""
    if last_close is None or (rsi14 is None and ma50 is None and ma20 is None):
        return SIGNAL_MISSING
    if rsi14 is not None and rsi14 < 30.0:
        return SIGNAL_OVERSOLD
    if rsi14 is not None and rsi14 > 70.0:
        return SIGNAL_OVERBOUGHT
    if ma50 is not None and last_close < ma50:
        return SIGNAL_BREAKDOWN
    if ma20 is not None or ma50 is not None or rsi14 is not None:
        return SIGNAL_ACCUMULATION
    return SIGNAL_MISSING


def summarize_technicals(
    symbol: str,
    market: str,
    currency: str,
    df: pd.DataFrame,
    source: str = "live:yfinance",
) -> TechnicalSummary:
    """Build a `TechnicalSummary` from an OHLCV DataFrame (with or without indicators)."""
    if df is None or df.empty:
        return TechnicalSummary(
            symbol=symbol,
            market=market,
            currency=currency,
            as_of_date=None,
            source=source,
            bars_count=0,
            last_close=None,
            ma20=None,
            ma50=None,
            rsi14=None,
            macd=None,
            macd_signal=None,
            macd_hist=None,
            support_20d=None,
            resistance_20d=None,
            volume_ratio_20d=None,
            signal_label=SIGNAL_MISSING,
        )

    ind = add_technical_indicators(df) if "RSI14" not in df.columns else df
    last = ind.iloc[-1]
    as_of_date = (
        pd.to_datetime(last["Date"]).strftime("%Y-%m-%d")
        if "Date" in ind.columns and pd.notna(last["Date"])
        else None
    )

    last_close = _opt_float(last.get("Close"), 2)
    ma20 = _opt_float(last.get("MA20"), 2)
    ma50 = _opt_float(last.get("MA50"), 2)
    rsi14 = _opt_float(last.get("RSI14"), 2)
    macd = _opt_float(last.get("MACD"), 4)
    macd_signal = _opt_float(last.get("MACD_SIGNAL"), 4)
    macd_hist = _opt_float(last.get("MACD_HIST"), 4)
    support_20d = _opt_float(last.get("SUPPORT_20D"), 2)
    resistance_20d = _opt_float(last.get("RESISTANCE_20D"), 2)
    volume_ratio_20d = _opt_float(last.get("VOLUME_RATIO_20D"), 2)

    signal = classify_technical_signal(
        last_close=last_close,
        ma20=ma20,
        ma50=ma50,
        rsi14=rsi14,
    )

    return TechnicalSummary(
        symbol=symbol,
        market=market,
        currency=currency,
        as_of_date=as_of_date,
        source=source,
        bars_count=len(ind),
        last_close=last_close,
        ma20=ma20,
        ma50=ma50,
        rsi14=rsi14,
        macd=macd,
        macd_signal=macd_signal,
        macd_hist=macd_hist,
        support_20d=support_20d,
        resistance_20d=resistance_20d,
        volume_ratio_20d=volume_ratio_20d,
        signal_label=signal,
    )


def load_technicals(
    symbol: str,
    market: str,
    currency: str,
    data_mode: str = "auto",
    period: str = "6mo",
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_days: int = DEFAULT_TTL_DAYS,
    force_refresh: bool = False,
    history_fetcher: Optional[HistoryFetcher] = None,
    now: Optional[datetime] = None,
) -> tuple[TechnicalSummary, pd.DataFrame]:
    """Load cached/live OHLCV data and compute technical summary + indicator DataFrame.

    When `data_mode == "mock"` (and no custom `history_fetcher` is passed), returns
    an empty DataFrame with `signal_label = "Thiếu dữ liệu"` rather than fabricating prices.
    """
    mode = (data_mode or "auto").strip().lower()
    if mode == "mock" and history_fetcher is None:
        summary = summarize_technicals(
            symbol=symbol,
            market=market,
            currency=currency,
            df=pd.DataFrame(),
            source="mock:no_ohlcv",
        )
        return summary, pd.DataFrame()

    if not force_refresh:
        cached_df, cached_src = _read_cached_ohlcv(
            symbol=symbol,
            market=market,
            cache_dir=cache_dir,
            ttl_days=ttl_days,
            now=now,
        )
        if cached_df is not None and cached_src is not None:
            ind_df = add_technical_indicators(cached_df)
            return (
                summarize_technicals(
                    symbol=symbol,
                    market=market,
                    currency=currency,
                    df=ind_df,
                    source=cached_src,
                ),
                ind_df,
            )

    fetcher = history_fetcher or _default_yf_history
    yf_sym = _yf_ticker_symbol(symbol, market)
    try:
        raw_df = fetcher(yf_sym, period)
        if raw_df is None or raw_df.empty:
            raise ValueError(f"No OHLCV rows returned for {yf_sym}")
        _write_cached_ohlcv(
            symbol=symbol,
            market=market,
            df=raw_df,
            source="live:yfinance",
            cache_dir=cache_dir,
            now=now,
        )
        ind_df = add_technical_indicators(raw_df)
        return (
            summarize_technicals(
                symbol=symbol,
                market=market,
                currency=currency,
                df=ind_df,
                source="live:yfinance",
            ),
            ind_df,
        )
    except Exception:
        return (
            summarize_technicals(
                symbol=symbol,
                market=market,
                currency=currency,
                df=pd.DataFrame(),
                source="unavailable",
            ),
            pd.DataFrame(),
        )
