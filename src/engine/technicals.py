"""Pure Python OHLCV technical analysis & flow scanner with daily caching.

Computes:
- `MA20`, `MA50`, `MA200`
- `Bollinger Bands (20, 2)` (`BB_UPPER`, `BB_MID`, `BB_LOWER`)
- `RSI(14)` (Wilder smoothing)
- `MACD(12, 26, 9)` (`macd`, `macd_signal`, `macd_hist`)
- 20-session support/resistance zone (`support_20d`, `resistance_20d`)
- `volume_ratio_20d` (latest volume / 20-session average volume)

Supports multi-timeframe slicing (`1D`, `1W`, `1M`, `3M`, `6M`, `1Y`, `3Y`, `5Y`)
while fetching sufficient history to compute `MA200` cleanly before slicing.
Strict invariant: missing inputs stay `None` — never fabricated or set to 0.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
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

# Timeframe -> (yfinance fetch period, approximate daily bars to display after computing indicators)
TIMEFRAME_CONFIG: dict[str, tuple[str, int]] = {
    "1D": ("1y", 2),
    "1W": ("1y", 7),
    "1M": ("1y", 22),
    "3M": ("1y", 65),
    "6M": ("2y", 130),
    "1Y": ("2y", 252),
    "3Y": ("5y", 756),
    "5Y": ("10y", 1260),
}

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
    ma100: Optional[float] = None
    ma200: Optional[float] = None
    atr14: Optional[float] = None
    bb_upper: Optional[float] = None
    bb_lower: Optional[float] = None
    technical_score: Optional[float] = None
    short_term_trend: str = "Thiếu dữ liệu"
    medium_term_trend: str = "Thiếu dữ liệu"
    long_term_trend: str = "Thiếu dữ liệu"
    pattern_flag: Optional[str] = None
    explanations: list[dict[str, str]] = field(default_factory=list)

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
    fetch_period: str = "6mo",
) -> Optional[Path]:
    if not cache_dir.exists():
        return None
    safe_p = _safe_filename(fetch_period)
    pattern = f"OHLCV_{_safe_filename(market)}_{_safe_filename(symbol)}_{safe_p}_*.json"
    candidates = sorted(cache_dir.glob(pattern), reverse=True)
    if candidates:
        return candidates[0]
    # Backwards-compatible fallback to v2 cache naming without period suffix.
    legacy = sorted(
        cache_dir.glob(f"OHLCV_{_safe_filename(market)}_{_safe_filename(symbol)}_2*.json"),
        reverse=True,
    )
    return legacy[0] if legacy else None


def _read_cached_ohlcv(
    symbol: str,
    market: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_days: int = DEFAULT_TTL_DAYS,
    now: Optional[datetime] = None,
    fetch_period: str = "6mo",
) -> tuple[Optional[pd.DataFrame], Optional[str]]:
    cache_file = _find_latest_ohlcv_cache(
        symbol, market, cache_dir=cache_dir, fetch_period=fetch_period
    )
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
    fetch_period: str = "6mo",
) -> Path:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    cache_dir.mkdir(parents=True, exist_ok=True)
    safe_p = _safe_filename(fetch_period)
    path = (
        cache_dir
        / f"OHLCV_{_safe_filename(market)}_{_safe_filename(symbol)}_{safe_p}_{current_time.date().isoformat()}.json"
    )
    serial = df.copy()
    serial["Date"] = pd.to_datetime(serial["Date"]).dt.strftime("%Y-%m-%d")
    payload = {
        "cached_at": current_time.isoformat(),
        "symbol": symbol.upper(),
        "market": market.upper(),
        "period": fetch_period,
        "source": source,
        "rows": serial[["Date", "Open", "High", "Low", "Close", "Volume"]].to_dict(
            orient="records"
        ),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _default_yf_history(yf_symbol: str, period: str = "2y") -> pd.DataFrame:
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
    """Append MA20, MA50, MA200, Bollinger(20,2), RSI(14), MACD, 20d S/R, and volume ratio."""
    if df is None or df.empty:
        return pd.DataFrame()

    out = df.copy().sort_values("Date").reset_index(drop=True)
    for col in ("Open", "High", "Low", "Close", "Volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    close = out["Close"]
    out["MA20"] = close.rolling(window=20, min_periods=20).mean()
    out["MA50"] = close.rolling(window=50, min_periods=50).mean()
    out["MA100"] = close.rolling(window=100, min_periods=100).mean()
    out["MA200"] = close.rolling(window=200, min_periods=200).mean()

    # ATR(14)
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            out["High"] - out["Low"],
            (out["High"] - prev_close).abs(),
            (out["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["ATR14"] = tr.rolling(window=14, min_periods=14).mean()

    # Bollinger Bands (20, 2)
    std20 = close.rolling(window=20, min_periods=20).std()
    out["BB_MID"] = out["MA20"]
    out["BB_UPPER"] = out["MA20"] + 2.0 * std20
    out["BB_LOWER"] = out["MA20"] - 2.0 * std20

    # RSI(14) using Wilder's exponential smoothing.
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, float("nan"))
    rsi = 100.0 - (100.0 / (1.0 + rs))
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


def compute_technical_score(
    last_close: Optional[float],
    ma20: Optional[float],
    ma50: Optional[float],
    ma200: Optional[float],
    rsi14: Optional[float],
    macd_hist: Optional[float],
) -> Optional[float]:
    """Deterministic 0-100 technical health score; returns None if data is missing."""
    parts: list[float] = []
    if last_close is not None and ma20 is not None:
        parts.append(80.0 if last_close >= ma20 else 35.0)
    if last_close is not None and ma50 is not None:
        parts.append(85.0 if last_close >= ma50 else 30.0)
    if last_close is not None and ma200 is not None:
        parts.append(85.0 if last_close >= ma200 else 35.0)
    if rsi14 is not None:
        if 45.0 <= rsi14 <= 65.0:
            parts.append(85.0)
        elif 30.0 <= rsi14 < 45.0 or 65.0 < rsi14 <= 72.0:
            parts.append(62.0)
        else:
            parts.append(40.0)
    if macd_hist is not None:
        parts.append(78.0 if macd_hist > 0 else 42.0)
    if not parts:
        return None
    return round(sum(parts) / len(parts), 1)


def explain_technicals(
    last_close: Optional[float],
    ma20: Optional[float],
    ma50: Optional[float],
    ma200: Optional[float],
    rsi14: Optional[float],
    macd_hist: Optional[float],
    volume_ratio_20d: Optional[float],
) -> list[dict[str, str]]:
    """Generate plain-Vietnamese beginner explanations for each technical indicator."""
    items: list[dict[str, str]] = []

    if last_close is not None and ma50 is not None:
        above50 = last_close >= ma50
        above200 = (last_close >= ma200) if ma200 is not None else None
        if above50 and above200 is True:
            reading = "Giá nằm trên cả MA50 và MA200 — cấu trúc xu hướng trung và dài hạn tích cực."
            watch = "Theo dõi khả năng giữ vững vùng MA20/MA50 trong các nhịp rung lắc."
        elif above50:
            reading = "Giá đang nằm trên MA50 — xu hướng trung hạn giữ nhịp ổn định."
            watch = "Quan sát phản ứng tại kháng cự 20 phiên gần nhất."
        else:
            reading = "Giá đang ở dưới MA50 — xu hướng trung hạn suy yếu."
            watch = "Chờ giá tạo đáy cân bằng hoặc lấy lại MA50 kèm khối lượng cải thiện."
        items.append({"indicator": "Xu hướng (MA20/MA50/MA200)", "reading": reading, "watch_next": watch})

    if rsi14 is not None:
        if rsi14 > 70:
            reading = f"RSI(14) = {rsi14:.1f} (quá mua) — đà tăng mạnh nhưng dễ gặp nhịp chốt lời ngắn hạn."
            watch = "Tránh mua đuổi giá cao; quan sát nhịp hạ nhiệt về vùng 55–65."
        elif rsi14 < 30:
            reading = f"RSI(14) = {rsi14:.1f} (quá bán) — áp lực bán ngắn hạn đang ở mức cao."
            watch = "Kiểm tra xem có rủi ro cơ bản/tin xấu hay không trước khi kỳ vọng nhịp hồi kỹ thuật."
        else:
            reading = f"RSI(14) = {rsi14:.1f} (vùng cân bằng) — động lượng chưa quá nóng cũng chưa quá yếu."
            watch = "Theo dõi hướng bứt phá của RSI vượt 60 hoặc rớt xuống dưới 40."
        items.append({"indicator": "Động lượng RSI(14)", "reading": reading, "watch_next": watch})

    if macd_hist is not None:
        if macd_hist > 0:
            reading = f"MACD Histogram dương ({macd_hist:+.3f}) — động lượng tăng đang chiếm ưu thế."
            watch = "Theo dõi xem Histogram có tiếp tục mở rộng hay thu hẹp dần."
        else:
            reading = f"MACD Histogram âm ({macd_hist:+.3f}) — áp lực điều chỉnh ngắn hạn còn hiện hữu."
            watch = "Quan sát tín hiệu Histogram thu hẹp dần về 0 để xác nhận suy yếu đà giảm."
        items.append({"indicator": "MACD (12, 26, 9)", "reading": reading, "watch_next": watch})

    if volume_ratio_20d is not None:
        if volume_ratio_20d >= 1.5:
            reading = f"Khối lượng gấp {volume_ratio_20d:.2f}x trung bình 20 phiên — dòng tiền tham gia nổi bật."
            watch = "Xác nhận xem khối lượng lớn đi kèm nến tăng (tích cực) hay nến giảm (áp lực xả)."
        elif volume_ratio_20d <= 0.65:
            reading = f"Khối lượng chỉ bằng {volume_ratio_20d:.2f}x trung bình 20 phiên — giao dịch trầm lắng."
            watch = "Chờ thanh khoản cải thiện khi giá tiếp cận vùng hỗ trợ/kháng cự."
        else:
            reading = f"Khối lượng ở mức bình thường ({volume_ratio_20d:.2f}x trung bình 20 phiên)."
            watch = "Theo dõi sự đột biến khối lượng làm tín hiệu xác nhận xu hướng."
        items.append({"indicator": "Dòng tiền / Khối lượng", "reading": reading, "watch_next": watch})

    return items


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
            ma200=None,
            bb_upper=None,
            bb_lower=None,
            technical_score=None,
            explanations=[],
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
    ma100 = _opt_float(last.get("MA100"), 2)
    ma200 = _opt_float(last.get("MA200"), 2)
    atr14 = _opt_float(last.get("ATR14"), 2)
    bb_upper = _opt_float(last.get("BB_UPPER"), 2)
    bb_lower = _opt_float(last.get("BB_LOWER"), 2)
    rsi14 = _opt_float(last.get("RSI14"), 2)
    macd = _opt_float(last.get("MACD"), 4)
    macd_signal = _opt_float(last.get("MACD_SIGNAL"), 4)
    macd_hist = _opt_float(last.get("MACD_HIST"), 4)
    support_20d = _opt_float(last.get("SUPPORT_20D"), 2)
    resistance_20d = _opt_float(last.get("RESISTANCE_20D"), 2)
    volume_ratio_20d = _opt_float(last.get("VOLUME_RATIO_20D"), 2)

    short_trend = (
        "Tăng (trên MA20)" if (last_close is not None and ma20 is not None and last_close >= ma20)
        else ("Giảm (dưới MA20)" if (last_close is not None and ma20 is not None) else "Thiếu dữ liệu")
    )
    med_trend = (
        "Tăng (trên MA50)" if (last_close is not None and ma50 is not None and last_close >= ma50)
        else ("Giảm (dưới MA50)" if (last_close is not None and ma50 is not None) else "Thiếu dữ liệu")
    )
    long_trend = (
        "Tăng (trên MA200)" if (last_close is not None and ma200 is not None and last_close >= ma200)
        else ("Giảm (dưới MA200)" if (last_close is not None and ma200 is not None) else "Thiếu dữ liệu")
    )
    pattern_flag: Optional[str] = None
    if last_close is not None and resistance_20d is not None and volume_ratio_20d is not None:
        if last_close >= resistance_20d * 0.99 and volume_ratio_20d >= 1.4:
            pattern_flag = "Breakout"
    if pattern_flag is None and last_close is not None and ma20 is not None and ma50 is not None:
        if last_close >= ma50 and abs(last_close - ma20) / ma20 <= 0.025:
            pattern_flag = "Pullback"

    signal = classify_technical_signal(
        last_close=last_close,
        ma20=ma20,
        ma50=ma50,
        rsi14=rsi14,
    )
    tech_score = compute_technical_score(
        last_close=last_close,
        ma20=ma20,
        ma50=ma50,
        ma200=ma200,
        rsi14=rsi14,
        macd_hist=macd_hist,
    )
    explanations = explain_technicals(
        last_close=last_close,
        ma20=ma20,
        ma50=ma50,
        ma200=ma200,
        rsi14=rsi14,
        macd_hist=macd_hist,
        volume_ratio_20d=volume_ratio_20d,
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
        ma100=ma100,
        ma200=ma200,
        atr14=atr14,
        bb_upper=bb_upper,
        bb_lower=bb_lower,
        technical_score=tech_score,
        short_term_trend=short_trend,
        medium_term_trend=med_trend,
        long_term_trend=long_trend,
        pattern_flag=pattern_flag,
        explanations=explanations,
    )


def load_technicals(
    symbol: str,
    market: str,
    currency: str,
    data_mode: str = "auto",
    period: str = "6mo",
    timeframe: Optional[str] = None,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_days: int = DEFAULT_TTL_DAYS,
    force_refresh: bool = False,
    history_fetcher: Optional[HistoryFetcher] = None,
    now: Optional[datetime] = None,
) -> tuple[TechnicalSummary, pd.DataFrame]:
    """Load cached/live OHLCV data and compute technical summary + indicator DataFrame.

    When `timeframe` is supplied (e.g. `"1M"`, `"6M"`, `"1Y"`, `"3Y"`, `"5Y"`),
    fetches enough history to compute `MA200`, then slices the returned DataFrame
    to the requested display window.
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

    display_bars: Optional[int] = None
    fetch_period = period
    if timeframe is not None:
        tf_key = timeframe.strip().upper()
        if tf_key in TIMEFRAME_CONFIG:
            fetch_period, display_bars = TIMEFRAME_CONFIG[tf_key]

    if not force_refresh:
        cached_df, cached_src = _read_cached_ohlcv(
            symbol=symbol,
            market=market,
            cache_dir=cache_dir,
            ttl_days=ttl_days,
            now=now,
            fetch_period=fetch_period,
        )
        if cached_df is not None and cached_src is not None:
            ind_df = add_technical_indicators(cached_df)
            summary = summarize_technicals(
                symbol=symbol,
                market=market,
                currency=currency,
                df=ind_df,
                source=cached_src,
            )
            sliced = ind_df.tail(display_bars).reset_index(drop=True) if display_bars else ind_df
            return summary, sliced

    fetcher = history_fetcher or _default_yf_history
    yf_sym = _yf_ticker_symbol(symbol, market)
    try:
        raw_df = fetcher(yf_sym, fetch_period)
        if raw_df is None or raw_df.empty:
            raise ValueError(f"No OHLCV rows returned for {yf_sym}")
        _write_cached_ohlcv(
            symbol=symbol,
            market=market,
            df=raw_df,
            source="live:yfinance",
            cache_dir=cache_dir,
            now=now,
            fetch_period=fetch_period,
        )
        ind_df = add_technical_indicators(raw_df)
        summary = summarize_technicals(
            symbol=symbol,
            market=market,
            currency=currency,
            df=ind_df,
            source="live:yfinance",
        )
        sliced = ind_df.tail(display_bars).reset_index(drop=True) if display_bars else ind_df
        return summary, sliced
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
