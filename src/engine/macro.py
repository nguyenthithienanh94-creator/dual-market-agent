"""Macro Pulse & deterministic Market Regime evaluator.

Combines:
- Global/FX benchmarks from `yfinance` (cached daily in `data/raw/`):
  `DXY` (`DX-Y.NYB`), `US10Y` (`^TNX`), `S&P 500` (`^GSPC`),
  `VN-Index` (`^VNINDEX`), and `USD/VND` (`USDVND=X`).
- Configurable Vietnam macro indicators (`GDP`, `IIP`, `PMI`, `CPI`) from
  `config/macro_snapshot.json` with explicit `as_of_date`.

Evaluates Market Regime purely by Python rules:
- `Risk-On`
- `Neutral`
- `Risk-Off`
with suggested reference equity / cash allocation ranges (research only, not advice).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MACRO_CONFIG_PATH = PROJECT_ROOT / "config" / "macro_snapshot.json"
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_TTL_DAYS = 1

GLOBAL_BENCHMARKS: dict[str, dict[str, str]] = {
    "DXY": {"ticker": "DX-Y.NYB", "label": "DXY (US Dollar Index)", "unit": "điểm"},
    "US10Y": {"ticker": "^TNX", "label": "US 10Y Treasury Yield", "unit": "%"},
    "SP500": {"ticker": "^GSPC", "label": "S&P 500", "unit": "điểm"},
    "VNINDEX": {"ticker": "^VNINDEX", "label": "VN-Index", "unit": "điểm"},
    "USDVND": {"ticker": "USDVND=X", "label": "Tỷ giá USD/VND", "unit": "VND"},
}

BenchmarkFetcher = Callable[[str], dict[str, Any]]


@dataclass
class MacroIndicator:
    key: str
    label: str
    value: Optional[float]
    change_1d_pct: Optional[float]
    unit: str
    as_of_date: Optional[str]
    source: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MacroSnapshot:
    regime: str  # "Risk-On" | "Neutral" | "Risk-Off"
    regime_score: int
    suggested_equity_pct: str
    suggested_cash_pct: str
    summary: str
    drivers: list[str]
    global_indicators: list[MacroIndicator]
    vn_indicators: list[MacroIndicator]
    vn_macro_as_of: str
    vn_macro_source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "regime": self.regime,
            "regime_score": self.regime_score,
            "suggested_equity_pct": self.suggested_equity_pct,
            "suggested_cash_pct": self.suggested_cash_pct,
            "summary": self.summary,
            "drivers": list(self.drivers),
            "global_indicators": [x.to_dict() for x in self.global_indicators],
            "vn_indicators": [x.to_dict() for x in self.vn_indicators],
            "vn_macro_as_of": self.vn_macro_as_of,
            "vn_macro_source": self.vn_macro_source,
        }


def load_vn_macro_config(
    config_path: Path = DEFAULT_MACRO_CONFIG_PATH,
) -> tuple[list[MacroIndicator], str, str]:
    """Load configurable VN macro indicators from `config/macro_snapshot.json`."""
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    as_of_date = str(raw.get("as_of_date", "N/A"))
    source = str(raw.get("source", "config/macro_snapshot.json"))
    indicators: list[MacroIndicator] = []
    for key, item in raw.get("vn_macro", {}).items():
        val = item.get("value")
        num = float(val) if isinstance(val, (int, float)) else None
        note_parts = [str(item.get("period", "")).strip(), str(item.get("note", "")).strip()]
        indicators.append(
            MacroIndicator(
                key=key,
                label=str(item.get("label", key)),
                value=num,
                change_1d_pct=None,
                unit=str(item.get("unit", "")),
                as_of_date=as_of_date,
                source="config:macro_snapshot.json",
                note=" · ".join(p for p in note_parts if p),
            )
        )
    return indicators, as_of_date, source


def _read_macro_cache(
    key: str,
    cache_dir: Path,
    ttl_days: int,
    now: datetime,
) -> Optional[dict[str, Any]]:
    if not cache_dir.exists():
        return None
    matches = sorted(cache_dir.glob(f"MACRO_{key}_*.json"), reverse=True)
    if not matches:
        return None
    try:
        payload = json.loads(matches[0].read_text(encoding="utf-8"))
        cached_at = datetime.fromisoformat(payload["cached_at"])
        if cached_at.tzinfo is None:
            cached_at = cached_at.replace(tzinfo=timezone.utc)
        age_seconds = (now - cached_at).total_seconds()
        if age_seconds < 0 or age_seconds > ttl_days * 86400:
            return None
        return payload
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return None


def _write_macro_cache(
    key: str,
    data: dict[str, Any],
    cache_dir: Path,
    now: datetime,
) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"MACRO_{key}_{now.date().isoformat()}.json"
    payload = {"cached_at": now.isoformat(), **data}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _default_benchmark_fetcher(ticker: str) -> dict[str, Any]:
    import yfinance as yf

    hist = yf.Ticker(ticker).history(period="5d", auto_adjust=False)
    if hist is None or hist.empty:
        return {}
    closes = hist["Close"].dropna()
    if closes.empty:
        return {}
    last_val = float(closes.iloc[-1])
    prev_val = float(closes.iloc[-2]) if len(closes) >= 2 else None
    change_pct = (
        round(((last_val - prev_val) / prev_val) * 100.0, 2)
        if prev_val and prev_val != 0
        else None
    )
    as_of_date = closes.index[-1].strftime("%Y-%m-%d")
    return {
        "value": round(last_val, 2),
        "change_1d_pct": change_pct,
        "as_of_date": as_of_date,
    }


def evaluate_market_regime(
    global_indicators: list[MacroIndicator],
    vn_indicators: list[MacroIndicator],
) -> tuple[str, int, str, str, str, list[str]]:
    """Classify Risk-On / Neutral / Risk-Off purely via Python rules."""
    by_key = {ind.key: ind for ind in [*global_indicators, *vn_indicators]}
    score = 0
    drivers: list[str] = []

    us10y = by_key.get("US10Y")
    if us10y and us10y.value is not None:
        if us10y.value < 4.0:
            score += 1
            drivers.append(f"Lợi suất US10Y ({us10y.value:.2f}%) ở mức dễ chịu (< 4.0%).")
        elif us10y.value > 4.6:
            score -= 1
            drivers.append(f"Lợi suất US10Y ({us10y.value:.2f}%) cao (> 4.6%), gây áp lực định giá.")
        else:
            drivers.append(f"Lợi suất US10Y ({us10y.value:.2f}%) ở vùng trung tính (4.0%–4.6%).")

    dxy = by_key.get("DXY")
    if dxy and dxy.value is not None:
        if dxy.value < 102.0:
            score += 1
            drivers.append(f"DXY ({dxy.value:.2f}) dịu lại (< 102), hỗ trợ dòng tiền tài sản rủi ro.")
        elif dxy.value > 106.0:
            score -= 1
            drivers.append(f"DXY ({dxy.value:.2f}) mạnh (> 106), tạo sức ép lên tỷ giá thị trường mới nổi.")
        else:
            drivers.append(f"DXY ({dxy.value:.2f}) ở vùng trung tính.")

    sp500 = by_key.get("SP500")
    if sp500 and sp500.change_1d_pct is not None:
        if sp500.change_1d_pct >= 0.5:
            score += 1
            drivers.append(f"S&P 500 phiên gần nhất tích cực (+{sp500.change_1d_pct:.2f}%).")
        elif sp500.change_1d_pct <= -1.0:
            score -= 1
            drivers.append(f"S&P 500 phiên gần nhất điều chỉnh mạnh ({sp500.change_1d_pct:.2f}%).")

    vnindex = by_key.get("VNINDEX")
    if vnindex and vnindex.change_1d_pct is not None:
        if vnindex.change_1d_pct >= 0.5:
            score += 1
            drivers.append(f"VN-Index phiên gần nhất tăng (+{vnindex.change_1d_pct:.2f}%).")
        elif vnindex.change_1d_pct <= -1.0:
            score -= 1
            drivers.append(f"VN-Index phiên gần nhất giảm ({vnindex.change_1d_pct:.2f}%).")

    pmi = by_key.get("pmi")
    if pmi and pmi.value is not None:
        if pmi.value >= 50.0:
            score += 1
            drivers.append(f"PMI Việt Nam ({pmi.value:.1f}) ≥ 50 — khu vực sản xuất mở rộng.")
        else:
            score -= 1
            drivers.append(f"PMI Việt Nam ({pmi.value:.1f}) < 50 — sản xuất thu hẹp.")

    gdp = by_key.get("gdp_yoy_pct")
    if gdp and gdp.value is not None:
        if gdp.value >= 6.0:
            score += 1
            drivers.append(f"Tăng trưởng GDP VN ({gdp.value:.1f}% YoY) tích cực (≥ 6.0%).")
        elif gdp.value < 4.5:
            score -= 1
            drivers.append(f"Tăng trưởng GDP VN ({gdp.value:.1f}% YoY) chậm (< 4.5%).")

    if score >= 2:
        regime = "Risk-On"
        eq_pct = "70% – 85%"
        cash_pct = "15% – 30%"
        summary = (
            "Bối cảnh vĩ mô nghiêng về tích cực (Risk-On). Có thể ưu tiên theo dõi các mã "
            "cơ bản tốt, điểm cao và đang giữ nền giá kỹ thuật."
        )
    elif score <= -2:
        regime = "Risk-Off"
        eq_pct = "25% – 45%"
        cash_pct = "55% – 75%"
        summary = (
            "Bối cảnh vĩ mô thiên về thận trọng (Risk-Off). Nên ưu tiên giữ tỷ trọng tiền mặt "
            "tham khảo cao hơn và kiểm tra kỹ cờ đỏ/ngưỡng hỗ trợ trước khi hành động."
        )
    else:
        regime = "Neutral"
        eq_pct = "45% – 65%"
        cash_pct = "35% – 55%"
        summary = (
            "Bối cảnh vĩ mô trung tính (Neutral). Phù hợp phân bổ cân bằng, nghiên cứu chọn lọc "
            "từng mã và tuân thủ chặt điều kiện sai (invalidation trigger)."
        )

    if not drivers:
        drivers.append("Thiếu dữ liệu vĩ mô live — đánh giá tạm ở mức trung tính.")

    return regime, score, eq_pct, cash_pct, summary, drivers


def load_macro_snapshot(
    data_mode: str = "auto",
    config_path: Path = DEFAULT_MACRO_CONFIG_PATH,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_days: int = DEFAULT_TTL_DAYS,
    force_refresh: bool = False,
    benchmark_fetcher: Optional[BenchmarkFetcher] = None,
    now: Optional[datetime] = None,
) -> MacroSnapshot:
    """Load combined VN + global macro indicators and compute Market Regime."""
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    vn_indicators, vn_as_of, vn_source = load_vn_macro_config(config_path=config_path)
    global_indicators: list[MacroIndicator] = []
    mode = (data_mode or "auto").strip().lower()
    fetcher = benchmark_fetcher or _default_benchmark_fetcher

    for key, meta in GLOBAL_BENCHMARKS.items():
        if mode == "mock" and benchmark_fetcher is None:
            global_indicators.append(
                MacroIndicator(
                    key=key,
                    label=meta["label"],
                    value=None,
                    change_1d_pct=None,
                    unit=meta["unit"],
                    as_of_date=None,
                    source="mock:disabled",
                    note="Chế độ DATA_MODE=mock không gọi benchmark live.",
                )
            )
            continue

        cached = (
            None
            if force_refresh
            else _read_macro_cache(key, cache_dir=cache_dir, ttl_days=ttl_days, now=current_time)
        )
        if cached is not None:
            global_indicators.append(
                MacroIndicator(
                    key=key,
                    label=meta["label"],
                    value=cached.get("value"),
                    change_1d_pct=cached.get("change_1d_pct"),
                    unit=meta["unit"],
                    as_of_date=cached.get("as_of_date"),
                    source="cached:yfinance",
                )
            )
            continue

        try:
            data = fetcher(meta["ticker"])
            if not data or data.get("value") is None:
                raise ValueError(f"Empty macro payload for {meta['ticker']}")
            _write_macro_cache(key, data, cache_dir=cache_dir, now=current_time)
            global_indicators.append(
                MacroIndicator(
                    key=key,
                    label=meta["label"],
                    value=data.get("value"),
                    change_1d_pct=data.get("change_1d_pct"),
                    unit=meta["unit"],
                    as_of_date=data.get("as_of_date"),
                    source="live:yfinance",
                )
            )
        except Exception:
            global_indicators.append(
                MacroIndicator(
                    key=key,
                    label=meta["label"],
                    value=None,
                    change_1d_pct=None,
                    unit=meta["unit"],
                    as_of_date=None,
                    source="unavailable",
                    note="Không lấy được dữ liệu từ yfinance.",
                )
            )

    regime, regime_score, eq_pct, cash_pct, summary, drivers = evaluate_market_regime(
        global_indicators=global_indicators,
        vn_indicators=vn_indicators,
    )

    return MacroSnapshot(
        regime=regime,
        regime_score=regime_score,
        suggested_equity_pct=eq_pct,
        suggested_cash_pct=cash_pct,
        summary=summary,
        drivers=drivers,
        global_indicators=global_indicators,
        vn_indicators=vn_indicators,
        vn_macro_as_of=vn_as_of,
        vn_macro_source=vn_source,
    )
