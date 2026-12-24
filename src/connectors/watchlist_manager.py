"""Safe CRUD manager for `config/watchlist.json`.

Enforces strict separation between VN (VND, HOSE/HNX/UPCOM) and
INTL (USD, NYSE/NASDAQ/AMEX/ETF_US/OTHER) whenever users add or remove symbols.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from src.connectors.mock_data import DEFAULT_WATCHLIST_PATH
from src.models import INTL_EXCHANGES, VN_EXCHANGES


def read_watchlist(path: Path = DEFAULT_WATCHLIST_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_watchlist(data: dict[str, Any], path: Path = DEFAULT_WATCHLIST_PATH) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def add_watchlist_asset(
    symbol: str,
    name: str,
    market: str,
    exchange: str,
    asset_type: str = "stock",
    sector: str = "General",
    user_note: str = "",
    path: Path = DEFAULT_WATCHLIST_PATH,
) -> dict[str, Any]:
    """Validate and add a new asset to `config/watchlist.json`."""
    norm_symbol = symbol.strip().upper()
    norm_market = market.strip().upper()
    norm_exchange = exchange.strip().upper()
    norm_type = asset_type.strip().lower()

    if not norm_symbol or len(norm_symbol) > 20:
        raise ValueError("Mã chứng khoán phải có từ 1 đến 20 ký tự.")
    if norm_market not in {"VN", "INTL"}:
        raise ValueError("Thị trường chỉ chấp nhận 'VN' hoặc 'INTL'.")
    if norm_type not in {"stock", "etf"}:
        raise ValueError("Loại tài sản chỉ chấp nhận 'stock' hoặc 'etf'.")
    if norm_market == "VN" and norm_exchange not in VN_EXCHANGES:
        raise ValueError(f"Sàn VN phải thuộc {sorted(VN_EXCHANGES)}.")
    if norm_market == "INTL" and norm_exchange not in INTL_EXCHANGES:
        raise ValueError(f"Sàn INTL phải thuộc {sorted(INTL_EXCHANGES)}.")

    data = read_watchlist(path)
    assets: list[dict[str, Any]] = data["markets"][norm_market]["assets"]
    if any(a["symbol"].upper() == norm_symbol for a in assets):
        raise ValueError(f"Mã '{norm_symbol}' đã tồn tại trong thị trường {norm_market}.")

    new_item = {
        "symbol": norm_symbol,
        "name": name.strip() or norm_symbol,
        "exchange": norm_exchange,
        "asset_type": norm_type,
        "sector": sector.strip() or "General",
        "user_note": user_note.strip(),
    }
    assets.append(new_item)
    _write_watchlist(data, path)
    return new_item


def remove_watchlist_asset(
    symbol: str,
    market: str,
    path: Path = DEFAULT_WATCHLIST_PATH,
) -> bool:
    """Remove an asset from `config/watchlist.json`; return True if removed."""
    norm_symbol = symbol.strip().upper()
    norm_market = market.strip().upper()
    if norm_market not in {"VN", "INTL"}:
        return False

    data = read_watchlist(path)
    assets: list[dict[str, Any]] = data["markets"][norm_market]["assets"]
    before = len(assets)
    data["markets"][norm_market]["assets"] = [
        a for a in assets if a["symbol"].upper() != norm_symbol
    ]
    if len(data["markets"][norm_market]["assets"]) == before:
        return False
    _write_watchlist(data, path)
    return True


def find_watchlist_asset(
    symbol: str,
    market: Optional[str] = None,
    path: Path = DEFAULT_WATCHLIST_PATH,
) -> Optional[dict[str, Any]]:
    norm_symbol = symbol.strip().upper()
    data = read_watchlist(path)
    for mkt_key, mkt_cfg in data.get("markets", {}).items():
        if market and mkt_key != market.strip().upper():
            continue
        for asset in mkt_cfg.get("assets", []):
            if asset["symbol"].upper() == norm_symbol:
                return {**asset, "market": mkt_key, "currency": mkt_cfg["currency"]}
    return None
