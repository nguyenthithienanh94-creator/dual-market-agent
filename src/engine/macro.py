"""Macro Pulse & deterministic Market Regime evaluator (v3).

Combines:
- Global/FX market benchmarks from `yfinance` (cached daily in `data/raw/`):
  `DXY`, `US10Y`, `SP500`, `NASDAQ`, `DOW`, `VIX`, `VNINDEX`, `USDVND`.
- Configurable Global Macro (`Fed Funds`, `US CPI`, `US Core PCE`) and
  Vietnam Macro (`GDP`, `CPI`, `PMI`, `IIP`, `Retail Sales`, `Export/Import`,
  `Credit Growth`, `SBV Refinancing Rate`) from `config/macro_snapshot.json`
  with explicit `data_status` (`actual` | `reference` | `unavailable`), source, and date.

Evaluates Market Regime purely by Python rules (`Risk-On` | `Neutral` | `Risk-Off`)
with supporting factors, pressure factors, uncertainty level, and upcoming events.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MACRO_CONFIG_PATH = PROJECT_ROOT / "config" / "macro_snapshot.json"
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_TTL_DAYS = 1

GLOBAL_BENCHMARKS: dict[str, dict[str, str]] = {
    "VNINDEX": {"ticker": "E1VFVN30.VN", "label": "VN30 ETF Proxy (E1VFVN30)", "unit": "VND"},
    "SP500": {"ticker": "^GSPC", "label": "S&P 500", "unit": "điểm"},
    "NASDAQ": {"ticker": "^IXIC", "label": "Nasdaq Composite", "unit": "điểm"},
    "DOW": {"ticker": "^DJI", "label": "Dow Jones", "unit": "điểm"},
    "DXY": {"ticker": "DX-Y.NYB", "label": "DXY (US Dollar Index)", "unit": "điểm"},
    "US10Y": {"ticker": "^TNX", "label": "US 10Y Treasury Yield", "unit": "%"},
    "VIX": {"ticker": "^VIX", "label": "VIX (Biến động)", "unit": "điểm"},
    "USDVND": {"ticker": "USDVND=X", "label": "Tỷ giá USD/VND", "unit": "VND"},
    "GOLD": {"ticker": "GC=F", "label": "Giá Vàng (Gold Futures)", "unit": "USD/oz"},
    "OIL": {"ticker": "CL=F", "label": "Dầu thô WTI", "unit": "USD/bbl"},
    "COPPER": {"ticker": "HG=F", "label": "Giá Đồng (Copper)", "unit": "USD/lb"},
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
    data_status: str = "actual"  # "actual" | "reference" | "unavailable"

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
    global_macro_config: list[MacroIndicator] = field(default_factory=list)
    supporting_factors: list[str] = field(default_factory=list)
    pressure_factors: list[str] = field(default_factory=list)
    uncertainty_level: str = "Trung bình"
    economic_events: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "regime": self.regime,
            "regime_score": self.regime_score,
            "suggested_equity_pct": self.suggested_equity_pct,
            "suggested_cash_pct": self.suggested_cash_pct,
            "summary": self.summary,
            "drivers": list(self.drivers),
            "supporting_factors": list(self.supporting_factors),
            "pressure_factors": list(self.pressure_factors),
            "uncertainty_level": self.uncertainty_level,
            "global_indicators": [x.to_dict() for x in self.global_indicators],
            "global_macro_config": [x.to_dict() for x in self.global_macro_config],
            "vn_indicators": [x.to_dict() for x in self.vn_indicators],
            "vn_macro_as_of": self.vn_macro_as_of,
            "vn_macro_source": self.vn_macro_source,
            "economic_events": list(self.economic_events),
        }


def _parse_config_section(
    section: dict[str, Any],
    default_as_of: str,
) -> list[MacroIndicator]:
    indicators: list[MacroIndicator] = []
    for key, item in section.items():
        val = item.get("value")
        num = float(val) if isinstance(val, (int, float)) else None
        note_parts = [str(item.get("period", "")).strip(), str(item.get("note", "")).strip()]
        status = str(item.get("data_status", "reference" if num is not None else "unavailable"))
        indicators.append(
            MacroIndicator(
                key=key,
                label=str(item.get("label", key)),
                value=num,
                change_1d_pct=None,
                unit=str(item.get("unit", "")),
                as_of_date=default_as_of,
                source=str(item.get("source", "config:macro_snapshot.json")),
                note=" · ".join(p for p in note_parts if p),
                data_status=status,
            )
        )
    return indicators


def load_vn_macro_config(
    config_path: Path = DEFAULT_MACRO_CONFIG_PATH,
) -> tuple[list[MacroIndicator], str, str]:
    """Load configurable VN macro indicators from `config/macro_snapshot.json`."""
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    as_of_date = str(raw.get("as_of_date", "N/A"))
    source = str(raw.get("source", "config/macro_snapshot.json"))
    vn_indicators = _parse_config_section(raw.get("vn_macro", {}), as_of_date)
    return vn_indicators, as_of_date, source


def load_macro_config_full(
    config_path: Path = DEFAULT_MACRO_CONFIG_PATH,
) -> tuple[list[MacroIndicator], list[MacroIndicator], list[dict[str, str]], str, str]:
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    as_of_date = str(raw.get("as_of_date", "N/A"))
    source = str(raw.get("source", "config/macro_snapshot.json"))
    global_cfg = _parse_config_section(raw.get("global_macro", {}), as_of_date)
    vn_cfg = _parse_config_section(raw.get("vn_macro", {}), as_of_date)
    events = list(raw.get("economic_events", []))
    return global_cfg, vn_cfg, events, as_of_date, source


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
    regime, score, eq_pct, cash_pct, summary, drivers, _, _, _ = _evaluate_regime_detailed(
        global_indicators=global_indicators,
        vn_indicators=vn_indicators,
    )
    return regime, score, eq_pct, cash_pct, summary, drivers


def _evaluate_regime_detailed(
    global_indicators: list[MacroIndicator],
    vn_indicators: list[MacroIndicator],
) -> tuple[str, int, str, str, str, list[str], list[str], list[str], str]:
    by_key = {ind.key: ind for ind in [*global_indicators, *vn_indicators]}
    score = 0
    drivers: list[str] = []
    supporting: list[str] = []
    pressures: list[str] = []

    us10y = by_key.get("US10Y")
    if us10y and us10y.value is not None:
        if us10y.value < 4.0:
            score += 1
            msg = f"Lợi suất US10Y ({us10y.value:.2f}%) ở mức dễ chịu (< 4.0%)."
            drivers.append(msg)
            supporting.append(msg)
        elif us10y.value > 4.6:
            score -= 1
            msg = f"Lợi suất US10Y ({us10y.value:.2f}%) cao (> 4.6%), gây áp lực định giá cổ phiếu."
            drivers.append(msg)
            pressures.append(msg)
        else:
            drivers.append(f"Lợi suất US10Y ({us10y.value:.2f}%) ở vùng trung tính (4.0%–4.6%).")

    dxy = by_key.get("DXY")
    if dxy and dxy.value is not None:
        if dxy.value < 102.0:
            score += 1
            msg = f"DXY ({dxy.value:.2f}) dịu lại (< 102), giảm áp lực tỷ giá thị trường mới nổi."
            drivers.append(msg)
            supporting.append(msg)
        elif dxy.value > 106.0:
            score -= 1
            msg = f"DXY ({dxy.value:.2f}) mạnh (> 106), gây sức ép lên tỷ giá VND."
            drivers.append(msg)
            pressures.append(msg)
        else:
            drivers.append(f"DXY ({dxy.value:.2f}) ở vùng trung tính.")

    vix = by_key.get("VIX")
    if vix and vix.value is not None:
        if vix.value < 18.0:
            score += 1
            msg = f"Chỉ số biến động VIX ({vix.value:.1f}) thấp (< 18), tâm lý thị trường ổn định."
            drivers.append(msg)
            supporting.append(msg)
        elif vix.value > 25.0:
            score -= 1
            msg = f"Chỉ số biến động VIX ({vix.value:.1f}) tăng cao (> 25), rủi ro dao động mạnh."
            drivers.append(msg)
            pressures.append(msg)

    sp500 = by_key.get("SP500")
    if sp500 and sp500.change_1d_pct is not None:
        if sp500.change_1d_pct >= 0.5:
            score += 1
            msg = f"S&P 500 phiên gần nhất tích cực ({sp500.change_1d_pct:+.2f}%)."
            drivers.append(msg)
            supporting.append(msg)
        elif sp500.change_1d_pct <= -1.0:
            score -= 1
            msg = f"S&P 500 phiên gần nhất điều chỉnh mạnh ({sp500.change_1d_pct:+.2f}%)."
            drivers.append(msg)
            pressures.append(msg)

    vnindex = by_key.get("VNINDEX")
    if vnindex and vnindex.change_1d_pct is not None:
        if vnindex.change_1d_pct >= 0.5:
            score += 1
            msg = f"VN-Index phiên gần nhất tăng ({vnindex.change_1d_pct:+.2f}%)."
            drivers.append(msg)
            supporting.append(msg)
        elif vnindex.change_1d_pct <= -1.0:
            score -= 1
            msg = f"VN-Index phiên gần nhất giảm ({vnindex.change_1d_pct:+.2f}%)."
            drivers.append(msg)
            pressures.append(msg)

    pmi = by_key.get("pmi")
    if pmi and pmi.value is not None:
        if pmi.value >= 50.0:
            score += 1
            msg = f"PMI Việt Nam ({pmi.value:.1f}) ≥ 50 — khu vực sản xuất mở rộng."
            drivers.append(msg)
            supporting.append(msg)
        else:
            score -= 1
            msg = f"PMI Việt Nam ({pmi.value:.1f}) < 50 — sản xuất thu hẹp."
            drivers.append(msg)
            pressures.append(msg)

    gdp = by_key.get("gdp_yoy_pct")
    if gdp and gdp.value is not None:
        if gdp.value >= 6.0:
            score += 1
            msg = f"Tăng trưởng GDP VN ({gdp.value:.1f}% YoY) tích cực (≥ 6.0%)."
            drivers.append(msg)
            supporting.append(msg)
        elif gdp.value < 4.5:
            score -= 1
            msg = f"Tăng trưởng GDP VN ({gdp.value:.1f}% YoY) chậm (< 4.5%)."
            drivers.append(msg)
            pressures.append(msg)

    available_live = sum(1 for g in global_indicators if g.value is not None)
    if available_live < 3:
        uncertainty = "Cao (thiếu nhiều dữ liệu benchmark live)"
    elif supporting and pressures:
        uncertainty = "Trung bình (tín hiệu đan xen giữa hỗ trợ và áp lực)"
    else:
        uncertainty = "Thấp (các tín hiệu vĩ mô tương đối đồng thuận)"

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

    return regime, score, eq_pct, cash_pct, summary, drivers, supporting, pressures, uncertainty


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

    global_cfg, vn_indicators, events, vn_as_of, vn_source = load_macro_config_full(
        config_path=config_path
    )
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
                    data_status="unavailable",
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
                    data_status="actual",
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
                    data_status="actual",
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
                    data_status="unavailable",
                )
            )

    (
        regime,
        regime_score,
        eq_pct,
        cash_pct,
        summary,
        drivers,
        supporting,
        pressures,
        uncertainty,
    ) = _evaluate_regime_detailed(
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
        global_macro_config=global_cfg,
        supporting_factors=supporting,
        pressure_factors=pressures,
        uncertainty_level=uncertainty,
        economic_events=events,
    )
