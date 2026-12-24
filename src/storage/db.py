"""Local SQLite persistence for daily score snapshots and personal notes.

Uses `DB_PATH` from environment (default: `data/app.db`, ignored by `.gitignore`).
Stores:
- `score_history`: deterministic scoring snapshots keyed by `(run_date, symbol, market)`.
- `user_notes`: personal research notes keyed by `(symbol, market)`.
"""

from __future__ import annotations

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
