"""Shared cache helpers and connector base utilities.

Stores daily JSON snapshot caches under `data/raw/` with a configurable TTL
(default 1 day) to avoid redundant API calls and rate limiting.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from src.models import AssetSnapshot

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_TTL_DAYS = 1


def _safe_filename_part(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value.strip().upper())


def build_cache_path(
    symbol: str,
    market: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    as_of_date: Optional[date] = None,
) -> Path:
    """Return the daily JSON cache file path for a given symbol and market."""
    day = as_of_date or datetime.now(timezone.utc).date()
    safe_market = _safe_filename_part(market)
    safe_symbol = _safe_filename_part(symbol)
    return cache_dir / f"{safe_market}_{safe_symbol}_{day.isoformat()}.json"


def _find_latest_cache_file(
    symbol: str,
    market: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> Optional[Path]:
    """Find the most recent dated cache file matching market + symbol."""
    if not cache_dir.exists():
        return None
    safe_market = _safe_filename_part(market)
    safe_symbol = _safe_filename_part(symbol)
    pattern = f"{safe_market}_{safe_symbol}_*.json"
    candidates = sorted(cache_dir.glob(pattern), reverse=True)
    return candidates[0] if candidates else None


def read_cached_snapshot(
    symbol: str,
    market: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_days: int = DEFAULT_TTL_DAYS,
    now: Optional[datetime] = None,
) -> Optional[AssetSnapshot]:
    """Read a valid cached `AssetSnapshot` if within TTL; otherwise return None."""
    cache_file = _find_latest_cache_file(symbol, market, cache_dir=cache_dir)
    if cache_file is None:
        return None

    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        fetched_at_raw = payload.get("cached_at")
        snapshot_data = payload.get("snapshot")
        if not fetched_at_raw or not isinstance(snapshot_data, dict):
            return None

        fetched_at = datetime.fromisoformat(fetched_at_raw)
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)

        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)

        age_seconds = (current_time - fetched_at).total_seconds()
        if age_seconds < 0 or age_seconds > ttl_days * 86400:
            return None

        snapshot = AssetSnapshot.model_validate(snapshot_data)
        original_source = snapshot.source
        if not original_source.startswith("cached"):
            updated_source = f"cached:{original_source}"
        else:
            updated_source = original_source
        return snapshot.model_copy(update={"source": updated_source})
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def write_cached_snapshot(
    snapshot: AssetSnapshot,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    now: Optional[datetime] = None,
) -> Path:
    """Persist an `AssetSnapshot` to a dated JSON file under `data/raw/`."""
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = build_cache_path(
        symbol=snapshot.symbol,
        market=snapshot.market,
        cache_dir=cache_dir,
        as_of_date=current_time.date(),
    )
    payload = {
        "cached_at": current_time.isoformat(),
        "symbol": snapshot.symbol,
        "market": snapshot.market,
        "snapshot": snapshot.model_dump(mode="json"),
    }
    cache_file.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cache_file


def to_optional_float(value: object) -> Optional[float]:
    """Convert numeric values safely to float; return None for missing/NaN/inf."""
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num or num in (float("inf"), float("-inf")):
        return None
    return num


def to_optional_int(value: object) -> Optional[int]:
    """Convert numeric values safely to int; return None when unavailable."""
    num = to_optional_float(value)
    if num is None:
        return None
    return int(round(num))


def ratio_to_pct(value: object) -> Optional[float]:
    """Convert a decimal ratio (e.g. 0.15) to percentage (15.0); preserve None."""
    num = to_optional_float(value)
    if num is None:
        return None
    return round(num * 100.0, 4)


def classify_source_badge(source: str) -> str:
    """Map raw connector source string to a normalized UI badge label."""
    src = (source or "mock").strip().lower()
    if src.startswith("cached"):
        return "cached"
    if src.startswith("live"):
        return "live"
    return "mock"
