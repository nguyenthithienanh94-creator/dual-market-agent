"""Pluggable Market Universe providers for Vietnam (HOSE/HNX/UPCOM/ETF) & International (US NYSE/NASDAQ/ETF).

Strict integrity & performance design:
- Never scrapes behind CAPTCHA, login, or WAF blocks.
- US Universe syncs directly from official public NASDAQ Trader symbol directories
  (`nasdaqlisted.txt` and `otherlisted.txt`).
- VN Universe seeds 91+ listed HOSE/HNX/UPCOM/ETF symbols from `config/vn_universe_seed.json`
  and exposes a clean `UniverseProvider` Protocol for plugging in licensed SSI/MBS/vnstock APIs.
- Only stores lightweight catalog metadata in SQLite `market_universe` — NEVER downloads
  full historical prices for thousands of symbols on startup.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

from src.storage.db import get_universe_stats, query_market_universe, upsert_universe_assets

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VN_SEED_PATH = PROJECT_ROOT / "config" / "vn_universe_seed.json"

NASDAQ_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
OTHER_LISTED_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"

TextFetcher = Callable[[str], str]

# Curated US sector metadata enrichment for popular mega-caps & ETFs
_US_SECTOR_HINTS: dict[str, tuple[str, str]] = {
    "AAPL": ("Công nghệ", "Consumer Electronics"),
    "MSFT": ("Công nghệ", "Enterprise Software & Cloud"),
    "NVDA": ("Công nghệ", "Semiconductors & AI"),
    "AMZN": ("Bán lẻ", "E-Commerce & Cloud"),
    "GOOGL": ("Công nghệ", "Internet & AI"),
    "META": ("Công nghệ", "Digital Platforms"),
    "TSLA": ("Tiêu dùng", "Electric Vehicles"),
    "AVGO": ("Công nghệ", "Semiconductors"),
    "AMD": ("Công nghệ", "Semiconductors"),
    "NFLX": ("Tiêu dùng", "Streaming Media"),
    "JPM": ("Ngân hàng", "Global Investment Banking"),
    "BAC": ("Ngân hàng", "Commercial Banking"),
    "GS": ("Chứng khoán", "Investment Banking"),
    "JNJ": ("Y tế", "Pharmaceuticals"),
    "UNH": ("Y tế", "Managed Healthcare"),
    "LLY": ("Y tế", "Pharmaceuticals"),
    "XOM": ("Dầu khí", "Integrated Oil & Gas"),
    "CVX": ("Dầu khí", "Integrated Oil & Gas"),
    "WMT": ("Bán lẻ", "Discount Retail"),
    "COST": ("Bán lẻ", "Warehouse Clubs"),
    "KO": ("Tiêu dùng", "Beverages"),
    "PG": ("Tiêu dùng", "Household Products"),
    "NEE": ("Điện", "Renewable Utilities"),
    "VOO": ("ETF", "S&P 500 Broad Market ETF"),
    "SPY": ("ETF", "S&P 500 Broad Market ETF"),
    "QQQ": ("ETF", "Nasdaq-100 Growth ETF"),
    "VTI": ("ETF", "US Total Stock Market ETF"),
    "SCHD": ("ETF", "US Dividend Equity ETF"),
    "GLD": ("ETF", "Gold Commodity ETF"),
    "TLT": ("ETF", "US 20+ Year Treasury Bond ETF"),
    "XLK": ("ETF", "US Technology Sector ETF"),
    "XLF": ("ETF", "US Financials Sector ETF"),
    "XLE": ("ETF", "US Energy Sector ETF"),
    "VNM": ("ETF", "VanEck Vietnam ETF"),
}


class UniverseProvider(Protocol):
    provider_name: str

    def fetch_universe(self) -> list[dict[str, Any]]:
        ...


def _default_text_fetcher(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "DualMarketWatchlistAgent/4.0"},
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def load_vn_seed_universe(seed_path: Path = DEFAULT_VN_SEED_PATH) -> list[dict[str, Any]]:
    raw = json.loads(seed_path.read_text(encoding="utf-8"))
    as_of = str(raw.get("as_of_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    source = str(raw.get("source") or "seed:vn_exchanges")
    records: list[dict[str, Any]] = []
    for item in raw.get("assets", []):
        records.append(
            {
                "symbol": item["symbol"],
                "company_name": item["company_name"],
                "exchange": item["exchange"],
                "country": "VN",
                "market": "VN",
                "currency": "VND",
                "sector": item.get("sector", "General"),
                "industry": item.get("industry", item.get("sector", "General")),
                "asset_type": item.get("asset_type", "stock"),
                "data_source": source,
                "last_updated": as_of,
            }
        )
    return records


def load_us_seed_universe() -> list[dict[str, Any]]:
    """Lightweight offline US fallback seed (used only if NASDAQ Trader is unreachable)."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    records: list[dict[str, Any]] = []
    for sym, (sector, industry) in _US_SECTOR_HINTS.items():
        is_etf = sector == "ETF"
        exchange = "NYSE" if sym in {"VOO", "SPY", "VTI", "SCHD", "GLD", "XLK", "XLF", "XLE", "VNM", "JPM", "BAC", "GS", "JNJ", "UNH", "LLY", "XOM", "CVX", "WMT", "KO", "PG", "NEE"} else "NASDAQ"
        records.append(
            {
                "symbol": sym,
                "company_name": f"{sym} ({industry})",
                "exchange": exchange,
                "country": "US",
                "market": "INTL",
                "currency": "USD",
                "sector": sector,
                "industry": industry,
                "asset_type": "etf" if is_etf else "stock",
                "data_source": "seed:us_curated",
                "last_updated": today,
            }
        )
    return records


def _parse_nasdaq_listed(text: str, today: str, max_items: int = 2500) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    lines = text.splitlines()
    for line in lines[1:]:
        if line.startswith("File Creation Time"):
            break
        parts = line.split("|")
        if len(parts) < 7:
            continue
        sym = parts[0].strip().upper()
        name = parts[1].strip()
        is_test = parts[3].strip().upper() == "Y"
        is_etf = parts[6].strip().upper() == "Y"
        if not sym or is_test or not sym.isalnum() or len(sym) > 6:
            continue
        sector, industry = _US_SECTOR_HINTS.get(
            sym, ("ETF", "US ETF") if is_etf else ("General", "US Equity")
        )
        records.append(
            {
                "symbol": sym,
                "company_name": name,
                "exchange": "NASDAQ",
                "country": "US",
                "market": "INTL",
                "currency": "USD",
                "sector": sector,
                "industry": industry,
                "asset_type": "etf" if is_etf else "stock",
                "data_source": "live:nasdaqtrader",
                "last_updated": today,
            }
        )
        if len(records) >= max_items:
            break
    return records


def _parse_other_listed(text: str, today: str, max_items: int = 2500) -> list[dict[str, Any]]:
    exchange_map = {"N": "NYSE", "A": "AMEX", "P": "NYSE", "Z": "ETF_US"}
    records: list[dict[str, Any]] = []
    lines = text.splitlines()
    for line in lines[1:]:
        if line.startswith("File Creation Time"):
            break
        parts = line.split("|")
        if len(parts) < 7:
            continue
        sym = parts[0].strip().upper()
        name = parts[1].strip()
        exch_code = parts[2].strip().upper()
        is_etf = parts[4].strip().upper() == "Y"
        is_test = parts[6].strip().upper() == "Y"
        if not sym or is_test or not sym.isalnum() or len(sym) > 6:
            continue
        exchange = exchange_map.get(exch_code, "NYSE")
        sector, industry = _US_SECTOR_HINTS.get(
            sym, ("ETF", "US ETF") if is_etf else ("General", "US Equity")
        )
        records.append(
            {
                "symbol": sym,
                "company_name": name,
                "exchange": exchange,
                "country": "US",
                "market": "INTL",
                "currency": "USD",
                "sector": sector,
                "industry": industry,
                "asset_type": "etf" if is_etf else "stock",
                "data_source": "live:nasdaqtrader",
                "last_updated": today,
            }
        )
        if len(records) >= max_items:
            break
    return records


def sync_us_universe_from_nasdaqtrader(
    text_fetcher: Optional[TextFetcher] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Sync real official NASDAQ + NYSE/AMEX/ETF symbols into SQLite `market_universe`."""
    fetcher = text_fetcher or _default_text_fetcher
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    records: list[dict[str, Any]] = []
    errors: list[str] = []

    for label, url, parser in (
        ("NASDAQ", NASDAQ_LISTED_URL, _parse_nasdaq_listed),
        ("NYSE/AMEX/ETF", OTHER_LISTED_URL, _parse_other_listed),
    ):
        try:
            raw = fetcher(url)
            records.extend(parser(raw, today=today))
        except Exception as exc:
            errors.append(f"{label}: {exc}")

    if not records:
        records = load_us_seed_universe()
        saved = upsert_universe_assets(records, db_path=db_path)
        return {"synced": saved, "source": "seed:us_curated_fallback", "errors": errors}

    saved = upsert_universe_assets(records, db_path=db_path)
    return {"synced": saved, "source": "live:nasdaqtrader", "errors": errors}


def ensure_universe_initialized(
    sync_us_live: bool = False,
    vn_provider: Optional[UniverseProvider] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Ensure SQLite `market_universe` has VN + US symbols populated."""
    stats = get_universe_stats(db_path=db_path)
    if stats["total"] == 0:
        vn_records = vn_provider.fetch_universe() if vn_provider else load_vn_seed_universe()
        upsert_universe_assets(vn_records, db_path=db_path)
        if sync_us_live:
            sync_us_universe_from_nasdaqtrader(db_path=db_path)
        else:
            upsert_universe_assets(load_us_seed_universe(), db_path=db_path)
    return get_universe_stats(db_path=db_path)


def search_universe(
    search: str = "",
    market: str = "All",
    exchange: str = "All",
    sector: str = "All",
    asset_type: str = "All",
    limit: int = 100,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    ensure_universe_initialized(db_path=db_path)
    return query_market_universe(
        search=search,
        market=market,
        exchange=exchange,
        sector=sector,
        asset_type=asset_type,
        limit=limit,
        db_path=db_path,
    )
