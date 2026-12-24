"""Local SQLite persistence for score history, personal notes, filters, alerts, and portfolio.

Uses `DB_PATH` from environment (default: `data/app.db`, ignored by `.gitignore`).
Tables:
- `score_history`: deterministic scoring snapshots keyed by `(run_date, symbol, market)`.
- `user_notes`: personal research notes keyed by `(symbol, market)`.
- `saved_filters`: reusable screener filter presets.
- `watchlist_alerts`: personal watch price targets and alert conditions per `(symbol, market)`.
- `portfolio_positions`: simulated portfolio positions per `(symbol, market)` (simulation only).
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from src.models import ScoredAssetMemo

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "app.db"


def resolve_db_path(db_path: Optional[Path | str] = None) -> Path:
    """Resolve the SQLite file path from argument or `DB_PATH` env var."""
    if db_path is not None:
        return Path(db_path)
    env_val = os.getenv("DB_PATH", "").strip()
    if not env_val:
        return DEFAULT_DB_PATH
    path = Path(env_val)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _connect(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[Path | str] = None) -> Path:
    """Create SQLite schema tables if they do not exist and return DB path."""
    path = resolve_db_path(db_path)
    with _connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS score_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                market TEXT NOT NULL,
                total_score REAL NOT NULL,
                research_status TEXT NOT NULL,
                confidence_level TEXT NOT NULL,
                completeness_ratio REAL NOT NULL,
                red_flag_count INTEGER NOT NULL,
                source TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                UNIQUE(run_date, symbol, market)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_score_history_symbol_date
            ON score_history (symbol, market, run_date DESC)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_notes (
                symbol TEXT NOT NULL,
                market TEXT NOT NULL,
                note TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (symbol, market)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS saved_filters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                criteria_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist_alerts (
                symbol TEXT NOT NULL,
                market TEXT NOT NULL,
                watch_price REAL,
                condition_note TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (symbol, market)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS portfolio_positions (
                symbol TEXT NOT NULL,
                market TEXT NOT NULL,
                weight_pct REAL NOT NULL DEFAULT 0.0,
                quantity REAL NOT NULL DEFAULT 0.0,
                avg_cost REAL NOT NULL DEFAULT 0.0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (symbol, market)
            )
            """
        )
    return path


def save_score_snapshot(
    memo: ScoredAssetMemo,
    run_date: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> None:
    """Insert or update a single scored snapshot for `(run_date, symbol, market)`."""
    path = init_db(db_path)
    effective_date = run_date or memo.snapshot.as_of.strftime("%Y-%m-%d")
    recorded_at = datetime.now(timezone.utc).isoformat()

    with _connect(path) as conn:
        conn.execute(
            """
            INSERT INTO score_history (
                run_date, symbol, market, total_score, research_status,
                confidence_level, completeness_ratio, red_flag_count,
                source, recorded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_date, symbol, market) DO UPDATE SET
                total_score = excluded.total_score,
                research_status = excluded.research_status,
                confidence_level = excluded.confidence_level,
                completeness_ratio = excluded.completeness_ratio,
                red_flag_count = excluded.red_flag_count,
                source = excluded.source,
                recorded_at = excluded.recorded_at
            """,
            (
                effective_date,
                memo.snapshot.symbol.upper(),
                memo.snapshot.market,
                float(memo.total_score),
                memo.research_status,
                memo.data_quality.confidence_level,
                float(memo.data_quality.completeness_ratio),
                len(memo.red_flags),
                memo.snapshot.source,
                recorded_at,
            ),
        )


def save_score_snapshots(
    memos: Iterable[ScoredAssetMemo],
    run_date: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> int:
    """Persist multiple scored snapshots; return number of snapshots saved."""
    count = 0
    for memo in memos:
        save_score_snapshot(memo, run_date=run_date, db_path=db_path)
        count += 1
    return count


def get_score_history(
    symbol: str,
    market: Optional[str] = None,
    limit: int = 30,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return historical score snapshots ordered from newest to oldest `run_date`."""
    path = init_db(db_path)
    norm_symbol = symbol.strip().upper()
    with _connect(path) as conn:
        if market:
            rows = conn.execute(
                """
                SELECT run_date, symbol, market, total_score, research_status,
                       confidence_level, completeness_ratio, red_flag_count,
                       source, recorded_at
                FROM score_history
                WHERE symbol = ? AND market = ?
                ORDER BY run_date DESC, id DESC
                LIMIT ?
                """,
                (norm_symbol, market.strip().upper(), int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT run_date, symbol, market, total_score, research_status,
                       confidence_level, completeness_ratio, red_flag_count,
                       source, recorded_at
                FROM score_history
                WHERE symbol = ?
                ORDER BY run_date DESC, id DESC
                LIMIT ?
                """,
                (norm_symbol, int(limit)),
            ).fetchall()
    return [dict(r) for r in rows]


def save_user_note(
    symbol: str,
    market: str,
    note: str,
    db_path: Optional[Path | str] = None,
) -> None:
    """Insert or update a personal research note for `(symbol, market)`."""
    path = init_db(db_path)
    updated_at = datetime.now(timezone.utc).isoformat()
    with _connect(path) as conn:
        conn.execute(
            """
            INSERT INTO user_notes (symbol, market, note, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(symbol, market) DO UPDATE SET
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (symbol.strip().upper(), market.strip().upper(), note, updated_at),
        )


def get_user_note(
    symbol: str,
    market: str,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, str]]:
    """Fetch the latest personal research note for `(symbol, market)` if present."""
    path = init_db(db_path)
    with _connect(path) as conn:
        row = conn.execute(
            """
            SELECT symbol, market, note, updated_at
            FROM user_notes
            WHERE symbol = ? AND market = ?
            """,
            (symbol.strip().upper(), market.strip().upper()),
        ).fetchone()
    if row is None:
        return None
    return {
        "symbol": str(row["symbol"]),
        "market": str(row["market"]),
        "note": str(row["note"]),
        "updated_at": str(row["updated_at"]),
    }


def list_all_user_notes(db_path: Optional[Path | str] = None) -> dict[tuple[str, str], dict[str, str]]:
    path = init_db(db_path)
    with _connect(path) as conn:
        rows = conn.execute("SELECT symbol, market, note, updated_at FROM user_notes").fetchall()
    return {
        (str(r["symbol"]), str(r["market"])): {
            "symbol": str(r["symbol"]),
            "market": str(r["market"]),
            "note": str(r["note"]),
            "updated_at": str(r["updated_at"]),
        }
        for r in rows
    }


# --- Screener Saved Filters ---

def save_screener_filter(
    name: str,
    criteria: dict[str, Any],
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    path = init_db(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Tên bộ lọc không được để trống.")
    with _connect(path) as conn:
        conn.execute(
            """
            INSERT INTO saved_filters (name, criteria_json, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                criteria_json = excluded.criteria_json,
                created_at = excluded.created_at
            """,
            (clean_name, json.dumps(criteria, ensure_ascii=False), created_at),
        )
        row = conn.execute(
            "SELECT id, name, criteria_json, created_at FROM saved_filters WHERE name = ?",
            (clean_name,),
        ).fetchone()
    return {
        "id": int(row["id"]),
        "name": str(row["name"]),
        "criteria": json.loads(row["criteria_json"]),
        "created_at": str(row["created_at"]),
    }


def list_screener_filters(db_path: Optional[Path | str] = None) -> list[dict[str, Any]]:
    path = init_db(db_path)
    with _connect(path) as conn:
        rows = conn.execute(
            "SELECT id, name, criteria_json, created_at FROM saved_filters ORDER BY created_at DESC"
        ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "name": str(r["name"]),
            "criteria": json.loads(r["criteria_json"]),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def delete_screener_filter(filter_id: int, db_path: Optional[Path | str] = None) -> bool:
    path = init_db(db_path)
    with _connect(path) as conn:
        cur = conn.execute("DELETE FROM saved_filters WHERE id = ?", (int(filter_id),))
        return cur.rowcount > 0


# --- Watchlist Alerts ---

def save_watchlist_alert(
    symbol: str,
    market: str,
    watch_price: Optional[float],
    condition_note: str,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    path = init_db(db_path)
    updated_at = datetime.now(timezone.utc).isoformat()
    sym = symbol.strip().upper()
    mkt = market.strip().upper()
    with _connect(path) as conn:
        conn.execute(
            """
            INSERT INTO watchlist_alerts (symbol, market, watch_price, condition_note, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(symbol, market) DO UPDATE SET
                watch_price = excluded.watch_price,
                condition_note = excluded.condition_note,
                updated_at = excluded.updated_at
            """,
            (sym, mkt, watch_price, condition_note.strip(), updated_at),
        )
    return {
        "symbol": sym,
        "market": mkt,
        "watch_price": watch_price,
        "condition_note": condition_note.strip(),
        "updated_at": updated_at,
    }


def list_watchlist_alerts(db_path: Optional[Path | str] = None) -> dict[tuple[str, str], dict[str, Any]]:
    path = init_db(db_path)
    with _connect(path) as conn:
        rows = conn.execute(
            "SELECT symbol, market, watch_price, condition_note, updated_at FROM watchlist_alerts"
        ).fetchall()
    return {
        (str(r["symbol"]), str(r["market"])): {
            "symbol": str(r["symbol"]),
            "market": str(r["market"]),
            "watch_price": float(r["watch_price"]) if r["watch_price"] is not None else None,
            "condition_note": str(r["condition_note"]),
            "updated_at": str(r["updated_at"]),
        }
        for r in rows
    }


# --- Simulated Portfolio Positions ---

def save_portfolio_position(
    symbol: str,
    market: str,
    weight_pct: float = 0.0,
    quantity: float = 0.0,
    avg_cost: float = 0.0,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    path = init_db(db_path)
    updated_at = datetime.now(timezone.utc).isoformat()
    sym = symbol.strip().upper()
    mkt = market.strip().upper()
    with _connect(path) as conn:
        conn.execute(
            """
            INSERT INTO portfolio_positions (symbol, market, weight_pct, quantity, avg_cost, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, market) DO UPDATE SET
                weight_pct = excluded.weight_pct,
                quantity = excluded.quantity,
                avg_cost = excluded.avg_cost,
                updated_at = excluded.updated_at
            """,
            (sym, mkt, float(weight_pct), float(quantity), float(avg_cost), updated_at),
        )
    return {
        "symbol": sym,
        "market": mkt,
        "weight_pct": float(weight_pct),
        "quantity": float(quantity),
        "avg_cost": float(avg_cost),
        "updated_at": updated_at,
    }


def list_portfolio_positions(db_path: Optional[Path | str] = None) -> list[dict[str, Any]]:
    path = init_db(db_path)
    with _connect(path) as conn:
        rows = conn.execute(
            """
            SELECT symbol, market, weight_pct, quantity, avg_cost, updated_at
            FROM portfolio_positions
            ORDER BY market, symbol
            """
        ).fetchall()
    return [dict(r) for r in rows]


def delete_portfolio_position(
    symbol: str,
    market: str,
    db_path: Optional[Path | str] = None,
) -> bool:
    path = init_db(db_path)
    with _connect(path) as conn:
        cur = conn.execute(
            "DELETE FROM portfolio_positions WHERE symbol = ? AND market = ?",
            (symbol.strip().upper(), market.strip().upper()),
        )
        return cur.rowcount > 0
