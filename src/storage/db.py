"""Local SQLite persistence for v4: Universe, Multi-Watchlists, News, Score History, Notes, Alerts, Portfolio.

Uses `DB_PATH` from environment (default: `data/app.db`, ignored by `.gitignore`).
100% backwards-compatible with all v1/v2/v3 tables & function signatures.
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


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db(db_path: Optional[Path | str] = None) -> Path:
    """Create SQLite schema tables & indexes if they do not exist."""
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
                buy_date TEXT NOT NULL DEFAULT '',
                strategy TEXT NOT NULL DEFAULT 'Medium-term',
                note TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (symbol, market)
            )
            """
        )
        # Safe schema migration for existing v3 databases
        _ensure_column(conn, "portfolio_positions", "buy_date", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "portfolio_positions", "strategy", "TEXT NOT NULL DEFAULT 'Medium-term'")
        _ensure_column(conn, "portfolio_positions", "note", "TEXT NOT NULL DEFAULT ''")

        # --- v4: Market Universe Database ---
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS market_universe (
                symbol TEXT NOT NULL,
                company_name TEXT NOT NULL,
                exchange TEXT NOT NULL,
                country TEXT NOT NULL,
                market TEXT NOT NULL,
                currency TEXT NOT NULL,
                sector TEXT NOT NULL,
                industry TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                data_source TEXT NOT NULL,
                last_updated TEXT NOT NULL,
                PRIMARY KEY (symbol, market)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_universe_market ON market_universe (market)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_universe_exchange ON market_universe (exchange)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_universe_sector ON market_universe (sector)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_universe_type ON market_universe (asset_type)")

        # --- v4: Multiple Custom Watchlists ---
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist_items (
                watchlist_id INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                market TEXT NOT NULL,
                added_at TEXT NOT NULL,
                PRIMARY KEY (watchlist_id, symbol, market),
                FOREIGN KEY (watchlist_id) REFERENCES watchlists(id) ON DELETE CASCADE
            )
            """
        )

        # --- v4: News Intelligence Store ---
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS news_articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                source TEXT NOT NULL,
                published_at TEXT NOT NULL,
                event_date TEXT NOT NULL,
                region TEXT NOT NULL,
                affected_sectors TEXT NOT NULL,
                affected_symbols TEXT NOT NULL,
                summary TEXT NOT NULL,
                sentiment TEXT NOT NULL,
                importance TEXT NOT NULL,
                horizon TEXT NOT NULL,
                snippet_only INTEGER NOT NULL DEFAULT 1,
                fetched_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_news_published ON news_articles (published_at DESC)"
        )
    return path


# --- Score History ---

def save_score_snapshot(
    memo: ScoredAssetMemo,
    run_date: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> None:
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


# --- User Notes ---

def save_user_note(
    symbol: str,
    market: str,
    note: str,
    db_path: Optional[Path | str] = None,
) -> None:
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
    path = init_db(db_path)
    with _connect(path) as conn:
        row = conn.execute(
            "SELECT symbol, market, note, updated_at FROM user_notes WHERE symbol = ? AND market = ?",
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
    buy_date: str = "",
    strategy: str = "Medium-term",
    note: str = "",
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    path = init_db(db_path)
    updated_at = datetime.now(timezone.utc).isoformat()
    sym = symbol.strip().upper()
    mkt = market.strip().upper()
    with _connect(path) as conn:
        conn.execute(
            """
            INSERT INTO portfolio_positions (
                symbol, market, weight_pct, quantity, avg_cost,
                buy_date, strategy, note, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, market) DO UPDATE SET
                weight_pct = excluded.weight_pct,
                quantity = excluded.quantity,
                avg_cost = excluded.avg_cost,
                buy_date = excluded.buy_date,
                strategy = excluded.strategy,
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (
                sym,
                mkt,
                float(weight_pct),
                float(quantity),
                float(avg_cost),
                buy_date.strip(),
                strategy.strip() or "Medium-term",
                note.strip(),
                updated_at,
            ),
        )
    return {
        "symbol": sym,
        "market": mkt,
        "weight_pct": float(weight_pct),
        "quantity": float(quantity),
        "avg_cost": float(avg_cost),
        "buy_date": buy_date.strip(),
        "strategy": strategy.strip() or "Medium-term",
        "note": note.strip(),
        "updated_at": updated_at,
    }


def list_portfolio_positions(db_path: Optional[Path | str] = None) -> list[dict[str, Any]]:
    path = init_db(db_path)
    with _connect(path) as conn:
        rows = conn.execute(
            """
            SELECT symbol, market, weight_pct, quantity, avg_cost,
                   buy_date, strategy, note, updated_at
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


# --- v4: Market Universe CRUD ---

def upsert_universe_assets(
    records: Iterable[dict[str, Any]],
    db_path: Optional[Path | str] = None,
) -> int:
    path = init_db(db_path)
    rows = [
        (
            str(r["symbol"]).strip().upper(),
            str(r.get("company_name") or r["symbol"]).strip(),
            str(r.get("exchange") or "OTHER").strip().upper(),
            str(r.get("country") or ("VN" if r.get("market") == "VN" else "US")).strip().upper(),
            str(r["market"]).strip().upper(),
            str(r.get("currency") or ("VND" if r.get("market") == "VN" else "USD")).strip().upper(),
            str(r.get("sector") or "General").strip(),
            str(r.get("industry") or r.get("sector") or "General").strip(),
            str(r.get("asset_type") or "stock").strip().lower(),
            str(r.get("data_source") or "seed").strip(),
            str(r.get("last_updated") or datetime.now(timezone.utc).strftime("%Y-%m-%d")),
        )
        for r in records
    ]
    if not rows:
        return 0
    with _connect(path) as conn:
        conn.executemany(
            """
            INSERT INTO market_universe (
                symbol, company_name, exchange, country, market, currency,
                sector, industry, asset_type, data_source, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, market) DO UPDATE SET
                company_name = excluded.company_name,
                exchange = excluded.exchange,
                country = excluded.country,
                currency = excluded.currency,
                sector = CASE
                    WHEN excluded.sector != 'General' THEN excluded.sector
                    ELSE market_universe.sector
                END,
                industry = CASE
                    WHEN excluded.industry != 'General' THEN excluded.industry
                    ELSE market_universe.industry
                END,
                asset_type = excluded.asset_type,
                data_source = excluded.data_source,
                last_updated = excluded.last_updated
            """,
            rows,
        )
    return len(rows)


def query_market_universe(
    search: str = "",
    market: str = "All",
    exchange: str = "All",
    sector: str = "All",
    asset_type: str = "All",
    limit: int = 100,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    path = init_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if market and market != "All":
        clauses.append("market = ?")
        params.append(market.upper())
    if exchange and exchange != "All":
        clauses.append("exchange = ?")
        params.append(exchange.upper())
    if sector and sector != "All":
        clauses.append("sector = ?")
        params.append(sector)
    if asset_type and asset_type != "All":
        clauses.append("asset_type = ?")
        params.append(asset_type.lower())
    if search.strip():
        q = f"%{search.strip()}%"
        clauses.append("(symbol LIKE ? OR company_name LIKE ? OR sector LIKE ? OR industry LIKE ?)")
        params.extend([q, q, q, q])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT symbol, company_name, exchange, country, market, currency,
               sector, industry, asset_type, data_source, last_updated
        FROM market_universe
        {where_sql}
        ORDER BY market DESC, symbol ASC
        LIMIT ?
    """
    params.append(int(limit))
    with _connect(path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def get_universe_stats(db_path: Optional[Path | str] = None) -> dict[str, Any]:
    path = init_db(db_path)
    with _connect(path) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM market_universe").fetchone()[0])
        by_market = {
            str(r["market"]): int(r["cnt"])
            for r in conn.execute(
                "SELECT market, COUNT(*) AS cnt FROM market_universe GROUP BY market"
            ).fetchall()
        }
        exchanges = [
            str(r["exchange"])
            for r in conn.execute("SELECT DISTINCT exchange FROM market_universe ORDER BY exchange").fetchall()
        ]
        sectors = [
            str(r["sector"])
            for r in conn.execute("SELECT DISTINCT sector FROM market_universe ORDER BY sector").fetchall()
        ]
    return {
        "total": total,
        "by_market": by_market,
        "exchanges": exchanges,
        "sectors": sectors,
    }


# --- v4: Multi-Watchlists ---

def create_watchlist_group(
    name: str,
    description: str = "",
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    path = init_db(db_path)
    clean = name.strip()
    if not clean:
        raise ValueError("Tên watchlist không được để trống.")
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect(path) as conn:
        conn.execute(
            """
            INSERT INTO watchlists (name, description, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET description = excluded.description
            """,
            (clean, description.strip(), created_at),
        )
        row = conn.execute(
            "SELECT id, name, description, created_at FROM watchlists WHERE name = ?",
            (clean,),
        ).fetchone()
    return dict(row)


def list_watchlist_groups(db_path: Optional[Path | str] = None) -> list[dict[str, Any]]:
    path = init_db(db_path)
    with _connect(path) as conn:
        groups = [
            dict(r)
            for r in conn.execute("SELECT id, name, description, created_at FROM watchlists ORDER BY id ASC").fetchall()
        ]
        for g in groups:
            items = conn.execute(
                "SELECT symbol, market, added_at FROM watchlist_items WHERE watchlist_id = ? ORDER BY market, symbol",
                (g["id"],),
            ).fetchall()
            g["items"] = [dict(it) for it in items]
    return groups


def add_item_to_watchlist_group(
    watchlist_id: int,
    symbol: str,
    market: str,
    db_path: Optional[Path | str] = None,
) -> None:
    path = init_db(db_path)
    added_at = datetime.now(timezone.utc).isoformat()
    with _connect(path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO watchlist_items (watchlist_id, symbol, market, added_at)
            VALUES (?, ?, ?, ?)
            """,
            (int(watchlist_id), symbol.strip().upper(), market.strip().upper(), added_at),
        )


def remove_item_from_watchlist_group(
    watchlist_id: int,
    symbol: str,
    market: str,
    db_path: Optional[Path | str] = None,
) -> bool:
    path = init_db(db_path)
    with _connect(path) as conn:
        cur = conn.execute(
            "DELETE FROM watchlist_items WHERE watchlist_id = ? AND symbol = ? AND market = ?",
            (int(watchlist_id), symbol.strip().upper(), market.strip().upper()),
        )
        return cur.rowcount > 0


# --- v4: News Articles Store ---

def save_news_articles(
    articles: Iterable[dict[str, Any]],
    db_path: Optional[Path | str] = None,
) -> int:
    path = init_db(db_path)
    fetched_at = datetime.now(timezone.utc).isoformat()
    rows = [
        (
            str(a["url"]),
            str(a["title"]),
            str(a["source"]),
            str(a["published_at"]),
            str(a.get("event_date") or a["published_at"][:10]),
            str(a.get("region") or "Global"),
            json.dumps(a.get("affected_sectors", []), ensure_ascii=False),
            json.dumps(a.get("affected_symbols", []), ensure_ascii=False),
            str(a.get("summary") or ""),
            str(a.get("sentiment") or "neutral"),
            str(a.get("importance") or "Trung bình"),
            str(a.get("horizon") or "Ngắn hạn 1–4 tuần"),
            1 if a.get("snippet_only", True) else 0,
            fetched_at,
        )
        for a in articles
        if a.get("url") and a.get("title")
    ]
    if not rows:
        return 0
    with _connect(path) as conn:
        conn.executemany(
            """
            INSERT INTO news_articles (
                url, title, source, published_at, event_date, region,
                affected_sectors, affected_symbols, summary, sentiment,
                importance, horizon, snippet_only, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                summary = excluded.summary,
                sentiment = excluded.sentiment,
                importance = excluded.importance,
                fetched_at = excluded.fetched_at
            """,
            rows,
        )
    return len(rows)


def list_news_articles(
    region: str = "All",
    sector: str = "All",
    limit: int = 30,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    path = init_db(db_path)
    with _connect(path) as conn:
        rows = conn.execute(
            """
            SELECT url, title, source, published_at, event_date, region,
                   affected_sectors, affected_symbols, summary, sentiment,
                   importance, horizon, snippet_only, fetched_at
            FROM news_articles
            ORDER BY published_at DESC
            LIMIT 200
            """
        ).fetchall()
    result: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["affected_sectors"] = json.loads(item["affected_sectors"])
        item["affected_symbols"] = json.loads(item["affected_symbols"])
        item["snippet_only"] = bool(item["snippet_only"])
        if region != "All" and item["region"] != region:
            continue
        if sector != "All" and sector not in item["affected_sectors"]:
            continue
        result.append(item)
        if len(result) >= limit:
            break
    return result
