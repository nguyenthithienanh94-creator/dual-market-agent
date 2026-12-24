"""Unit tests for SQLite score history and personal research notes (`src/storage/db.py`)."""

from __future__ import annotations

from pathlib import Path

from src.connectors.mock_data import load_mock_snapshots
from src.engine.scorer import score_asset
from src.storage.db import (
    get_score_history,
    get_user_note,
    init_db,
    resolve_db_path,
    save_score_snapshot,
    save_score_snapshots,
    save_user_note,
)


def test_resolve_db_path_uses_env_and_init_creates_file(
    tmp_path: Path,
    monkeypatch,
) -> None:
    custom_db = tmp_path / "custom_app.db"
    monkeypatch.setenv("DB_PATH", str(custom_db))
    assert resolve_db_path() == custom_db
    created = init_db()
    assert created == custom_db
    assert custom_db.exists()


def test_save_upsert_and_query_score_history(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    snapshots = {s.symbol: s for s in load_mock_snapshots()}
    fpt_memo = score_asset(snapshots["FPT"])

    save_score_snapshot(fpt_memo, run_date="2026-12-22", db_path=db_path)
    updated_memo = fpt_memo.model_copy(
        update={
            "total_score": 81.5,
            "research_status": "strong_watchlist",
        }
    )
    save_score_snapshot(updated_memo, run_date="2026-12-23", db_path=db_path)

    # Upsert same (run_date, symbol, market) must update instead of duplicating.
    revised_memo = updated_memo.model_copy(update={"total_score": 82.0})
    save_score_snapshot(revised_memo, run_date="2026-12-23", db_path=db_path)

    history = get_score_history(symbol="FPT", market="VN", db_path=db_path)
    assert len(history) == 2
    assert history[0]["run_date"] == "2026-12-23"
    assert history[0]["total_score"] == 82.0
    assert history[0]["research_status"] == "strong_watchlist"
    assert history[0]["confidence_level"] == fpt_memo.data_quality.confidence_level
    assert history[0]["red_flag_count"] == len(fpt_memo.red_flags)
    assert history[0]["source"] == "mock"
    assert history[1]["run_date"] == "2026-12-22"


def test_batch_save_score_snapshots(tmp_path: Path) -> None:
    db_path = tmp_path / "batch.db"
    memos = [score_asset(s) for s in load_mock_snapshots()]
    saved_count = save_score_snapshots(memos, run_date="2026-12-24", db_path=db_path)
    assert saved_count == 10
    voo_hist = get_score_history("VOO", market="INTL", db_path=db_path)
    assert len(voo_hist) == 1
    assert voo_hist[0]["market"] == "INTL"


def test_user_notes_create_update_and_market_isolation(tmp_path: Path) -> None:
    db_path = tmp_path / "notes.db"
    assert get_user_note("FPT", "VN", db_path=db_path) is None

    save_user_note("FPT", "VN", "Ghi chú lần 1", db_path=db_path)
    first = get_user_note("FPT", "VN", db_path=db_path)
    assert first is not None
    assert first["note"] == "Ghi chú lần 1"
    assert first["updated_at"]

    save_user_note("FPT", "VN", "Ghi chú cập nhật", db_path=db_path)
    second = get_user_note("FPT", "VN", db_path=db_path)
    assert second is not None
    assert second["note"] == "Ghi chú cập nhật"

    # Separate market namespace must remain isolated.
    assert get_user_note("FPT", "INTL", db_path=db_path) is None
