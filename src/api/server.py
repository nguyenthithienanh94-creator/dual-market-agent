"""FastAPI backend for Dual-Market Watchlist Agent v3.

Reuses 100% of existing Python core modules:
- `src/connectors/*` (daily cache, yfinance INTL/VN, mock fallback, watchlist CRUD)
- `src/engine/*` (scoring, red flags, technicals, macro, screener, portfolio, radar)
- `src/agent/*` (memo_generator, 3-mode AI Copilot)
- `src/storage/db.py` (SQLite score history, notes, saved filters, alerts, portfolio)

Also serves the built React frontend (`frontend/dist`) statically when present so
local Windows/macOS/Linux users can run the entire v3 platform with 1 command.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal, Optional

import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.agent.copilot import CopilotMode, answer_copilot_question
from src.agent.memo_generator import attach_narrative
from src.connectors.base import classify_source_badge
from src.connectors.loader import load_watchlist_snapshots
from src.connectors.watchlist_manager import add_watchlist_asset, remove_watchlist_asset
from src.engine.macro import load_macro_snapshot
from src.engine.portfolio import simulate_portfolio
from src.engine.radar import build_opportunity_radar
from src.engine.scorer import load_scoring_weights, score_asset
from src.engine.screener import (
    build_screener_row,
    classify_valuation_band,
    export_screener_csv,
    filter_screener_rows,
)
from src.engine.technicals import TechnicalSummary, load_technicals
from src.models import DEFAULT_DISCLAIMER, ScoredAssetMemo
from src.storage.db import (
    delete_portfolio_position,
    delete_screener_filter,
    get_score_history,
    get_user_note,
    list_all_user_notes,
    list_portfolio_positions,
    list_screener_filters,
    list_watchlist_alerts,
    save_portfolio_position,
    save_score_snapshots,
    save_screener_filter,
    save_user_note,
    save_watchlist_alert,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

GLOSSARY_PATH = PROJECT_ROOT / "config" / "glossary.json"
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"


def _get_runtime_settings() -> dict[str, Any]:
    return {
        "data_mode": os.getenv("DATA_MODE", "mock").strip().lower(),
        "llm_provider": os.getenv("LLM_PROVIDER", "mock").strip().lower(),
        "usd_vnd_display_rate": float(os.getenv("USD_VND_DISPLAY_RATE", "25400")),
        "usd_vnd_source": os.getenv(
            "USD_VND_DISPLAY_RATE_SOURCE",
            "Cấu hình tĩnh (.env / mặc định)",
        ),
        "usd_vnd_as_of": os.getenv("USD_VND_DISPLAY_RATE_AS_OF", "2026-12-24"),
        "disclaimer": DEFAULT_DISCLAIMER,
    }


def _load_scored_bundle(
    force_refresh: bool = False,
    include_technicals: bool = True,
    timeframe: str = "6M",
) -> tuple[list[ScoredAssetMemo], dict[str, TechnicalSummary], dict[str, pd.DataFrame]]:
    settings = _get_runtime_settings()
    mode = settings["data_mode"]
    weights_cfg = load_scoring_weights()
    snapshots = load_watchlist_snapshots(data_mode=mode, force_refresh=force_refresh)
    memos = [score_asset(snap, weights_config=weights_cfg) for snap in snapshots]
    save_score_snapshots(memos)

    tech_summaries: dict[str, TechnicalSummary] = {}
    tech_dfs: dict[str, pd.DataFrame] = {}

    if include_technicals and snapshots:
        def _worker(snap_item):
            return snap_item.symbol, load_technicals(
                symbol=snap_item.symbol,
                market=snap_item.market,
                currency=snap_item.currency,
                data_mode=mode,
                timeframe=timeframe,
                force_refresh=force_refresh,
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            for sym, (summary, df) in pool.map(_worker, snapshots):
                tech_summaries[sym] = summary
                tech_dfs[sym] = df

    return memos, tech_summaries, tech_dfs


def _serialize_ohlcv_series(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    records: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        def _num(col: str, dec: int = 2) -> Optional[float]:
            val = row.get(col)
            if val is None or pd.isna(val):
                return None
            return round(float(val), dec)

        records.append(
            {
                "time": pd.to_datetime(row["Date"]).strftime("%Y-%m-%d"),
                "open": _num("Open"),
                "high": _num("High"),
                "low": _num("Low"),
                "close": _num("Close"),
                "volume": _num("Volume", 0),
                "ma20": _num("MA20"),
                "ma50": _num("MA50"),
                "ma200": _num("MA200"),
                "bb_upper": _num("BB_UPPER"),
                "bb_lower": _num("BB_LOWER"),
                "rsi14": _num("RSI14"),
                "macd": _num("MACD", 4),
                "macd_signal": _num("MACD_SIGNAL", 4),
                "macd_hist": _num("MACD_HIST", 4),
            }
        )
    return records


# --- Request Schemas ---

class AddWatchlistRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    name: str = ""
    market: Literal["VN", "INTL"]
    exchange: str
    asset_type: Literal["stock", "etf"] = "stock"
    sector: str = "General"
    user_note: str = ""


class NoteRequest(BaseModel):
    note: str = ""


class AlertRequest(BaseModel):
    watch_price: Optional[float] = Field(default=None, gt=0)
    condition_note: str = ""


class SaveFilterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    criteria: dict[str, Any] = Field(default_factory=dict)


class PortfolioPositionRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    market: Literal["VN", "INTL"]
    weight_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    quantity: float = Field(default=0.0, ge=0.0)
    avg_cost: float = Field(default=0.0, ge=0.0)


class SimulatePortfolioRequest(BaseModel):
    positions: list[PortfolioPositionRequest]
    usd_vnd_display_rate: Optional[float] = Field(default=None, gt=0)


class CopilotChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    mode: CopilotMode = "research"


# --- FastAPI App ---

app = FastAPI(
    title="Dual-Market Watchlist Agent v3 API",
    version="3.0.0",
    description="Deterministic dual-market (VN/VND & INTL/USD) stock research API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "version": "3.0.0", **_get_runtime_settings()}


@app.get("/api/v1/meta")
def get_meta() -> dict[str, Any]:
    return _get_runtime_settings()


@app.get("/api/v1/glossary")
def get_glossary() -> dict[str, Any]:
    if not GLOSSARY_PATH.exists():
        return {"terms": {}}
    return json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))


@app.get("/api/v1/overview")
def get_overview(
    market: str = Query(default="All"),
    force_refresh: bool = Query(default=False),
) -> dict[str, Any]:
    settings = _get_runtime_settings()
    memos, tech_map, _ = _load_scored_bundle(force_refresh=force_refresh, include_technicals=True)
    macro = load_macro_snapshot(data_mode=settings["data_mode"], force_refresh=force_refresh)

    filtered = [m for m in memos if market == "All" or m.snapshot.market == market]
    rows = [build_screener_row(m, tech_map.get(m.snapshot.symbol)) for m in filtered]

    advancing = sum(1 for r in rows if (r["price_change_1d_pct"] or 0) > 0)
    declining = sum(1 for r in rows if (r["price_change_1d_pct"] or 0) < 0)
    unchanged = len(rows) - advancing - declining
    ma20_known = [r for r in rows if r["above_ma20"] is not None]
    ma50_known = [r for r in rows if r["above_ma50"] is not None]
    vol_known = [r["volume_ratio_20d"] for r in rows if r["volume_ratio_20d"] is not None]

    breadth = {
        "total_assets": len(rows),
        "advancing": advancing,
        "declining": declining,
        "unchanged": unchanged,
        "above_ma20_pct": round(
            (sum(1 for r in ma20_known if r["above_ma20"]) / len(ma20_known)) * 100.0, 1
        ) if ma20_known else None,
        "above_ma50_pct": round(
            (sum(1 for r in ma50_known if r["above_ma50"]) / len(ma50_known)) * 100.0, 1
        ) if ma50_known else None,
        "avg_relative_volume": round(sum(vol_known) / len(vol_known), 2) if vol_known else None,
    }

    heatmap = [
        {
            "symbol": r["symbol"],
            "name": r["name"],
            "market": r["market"],
            "currency": r["currency"],
            "sector": r["sector"],
            "price": r["current_price"],
            "change_1d_pct": r["price_change_1d_pct"],
            "return_1y_pct": r["return_1y_pct"],
            "total_score": r["total_score"],
            "research_status": r["research_status"],
            "red_flag_count": r["red_flag_count"],
            "source_badge": r["source_badge"],
        }
        for r in rows
    ]

    return {
        "meta": settings,
        "macro": macro.to_dict(),
        "breadth": breadth,
        "heatmap": heatmap,
        "top_assets": sorted(rows, key=lambda x: x["total_score"], reverse=True),
    }


@app.get("/api/v1/screener")
def get_screener(
    market: str = Query(default="All"),
    asset_type: str = Query(default="All"),
    sector: str = Query(default="All"),
    search: str = Query(default=""),
    valuation_band: str = Query(default="All"),
    min_pe: Optional[float] = Query(default=None),
    max_pe: Optional[float] = Query(default=None),
    max_pb: Optional[float] = Query(default=None),
    min_roe: Optional[float] = Query(default=None),
    min_roa: Optional[float] = Query(default=None),
    min_rev_growth: Optional[float] = Query(default=None),
    min_eps_growth: Optional[float] = Query(default=None),
    max_de: Optional[float] = Query(default=None),
    min_current_ratio: Optional[float] = Query(default=None),
    min_div_yield: Optional[float] = Query(default=None),
    min_rsi: Optional[float] = Query(default=None),
    max_rsi: Optional[float] = Query(default=None),
    min_score: Optional[float] = Query(default=None),
    max_red_flags: Optional[int] = Query(default=None),
    positive_fcf: Optional[bool] = Query(default=None),
    above_ma20: Optional[bool] = Query(default=None),
    above_ma50: Optional[bool] = Query(default=None),
    volume_surge: Optional[bool] = Query(default=None),
    macd_bullish: Optional[bool] = Query(default=None),
    near_52w_high: Optional[bool] = Query(default=None),
    near_52w_low: Optional[bool] = Query(default=None),
    sort_by: str = Query(default="total_score"),
    descending: bool = Query(default=True),
    force_refresh: bool = Query(default=False),
) -> dict[str, Any]:
    memos, tech_map, _ = _load_scored_bundle(force_refresh=force_refresh, include_technicals=True)
    all_rows = [build_screener_row(m, tech_map.get(m.snapshot.symbol)) for m in memos]
    sectors = sorted({r["sector"] for r in all_rows})
    criteria = {
        "market": market,
        "asset_type": asset_type,
        "sector": sector,
        "search": search,
        "valuation_band": valuation_band,
        "min_pe": min_pe,
        "max_pe": max_pe,
        "max_pb": max_pb,
        "min_roe": min_roe,
        "min_roa": min_roa,
        "min_rev_growth": min_rev_growth,
        "min_eps_growth": min_eps_growth,
        "max_de": max_de,
        "min_current_ratio": min_current_ratio,
        "min_div_yield": min_div_yield,
        "min_rsi": min_rsi,
        "max_rsi": max_rsi,
        "min_score": min_score,
        "max_red_flags": max_red_flags,
        "positive_fcf": positive_fcf,
        "above_ma20": above_ma20,
        "above_ma50": above_ma50,
        "volume_surge": volume_surge,
        "macd_bullish": macd_bullish,
        "near_52w_high": near_52w_high,
        "near_52w_low": near_52w_low,
        "sort_by": sort_by,
        "descending": descending,
    }
    filtered = filter_screener_rows(all_rows, criteria)
    return {
        "total": len(filtered),
        "sectors": sectors,
        "rows": filtered,
        "saved_filters": list_screener_filters(),
    }


@app.get("/api/v1/screener/export.csv")
def export_screener(market: str = Query(default="All")) -> PlainTextResponse:
    memos, tech_map, _ = _load_scored_bundle(force_refresh=False, include_technicals=True)
    rows = [
        build_screener_row(m, tech_map.get(m.snapshot.symbol))
        for m in memos
        if market == "All" or m.snapshot.market == market
    ]
    csv_text = export_screener_csv(rows)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=dual_market_screener.csv"},
    )


@app.get("/api/v1/screener/filters")
def get_saved_filters() -> list[dict[str, Any]]:
    return list_screener_filters()


@app.post("/api/v1/screener/filters")
def create_saved_filter(payload: SaveFilterRequest) -> dict[str, Any]:
    try:
        return save_screener_filter(name=payload.name, criteria=payload.criteria)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/v1/screener/filters/{filter_id}")
def remove_saved_filter(filter_id: int) -> dict[str, bool]:
    deleted = delete_screener_filter(filter_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ lọc.")
    return {"deleted": True}


@app.get("/api/v1/assets/{symbol}")
def get_asset_deep_analysis(
    symbol: str,
    timeframe: str = Query(default="6M"),
    force_refresh: bool = Query(default=False),
) -> dict[str, Any]:
    settings = _get_runtime_settings()
    memos, _, _ = _load_scored_bundle(force_refresh=force_refresh, include_technicals=False)
    target = next((m for m in memos if m.snapshot.symbol.upper() == symbol.strip().upper()), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy mã '{symbol}' trong watchlist.")

    target = attach_narrative(target)
    s = target.snapshot
    tech_summary, tech_df = load_technicals(
        symbol=s.symbol,
        market=s.market,
        currency=s.currency,
        data_mode=settings["data_mode"],
        timeframe=timeframe,
        force_refresh=force_refresh,
    )

    # Risk score (100 minus weighted red-flag & data-quality penalty, clamped 0..100)
    crit_cnt = sum(1 for rf in target.red_flags if rf.severity == "critical")
    warn_cnt = sum(1 for rf in target.red_flags if rf.severity == "warning")
    dq_pen = 0 if target.data_quality.confidence_level == "high" else (12 if target.data_quality.confidence_level == "medium" else 25)
    risk_score = max(0.0, round(100.0 - crit_cnt * 25.0 - warn_cnt * 12.0 - dq_pen, 1))

    # Peer comparison within same market & asset_type
    peers = [
        {
            "symbol": m.snapshot.symbol,
            "name": m.snapshot.name,
            "total_score": m.total_score,
            "pe_ratio": (
                m.snapshot.fundamentals.pe_ratio
                if m.snapshot.fundamentals
                else (m.snapshot.etf_metrics.pe_ratio if m.snapshot.etf_metrics else None)
            ),
            "pb_ratio": m.snapshot.fundamentals.pb_ratio if m.snapshot.fundamentals else None,
            "roe_pct": m.snapshot.fundamentals.roe_pct if m.snapshot.fundamentals else None,
            "valuation_band": classify_valuation_band(m),
        }
        for m in memos
        if m.snapshot.market == s.market and m.snapshot.asset_type == s.asset_type
    ]

    alerts = list_watchlist_alerts()
    val_pillar = next((p.score for p in target.pillar_scores if "valuation" in p.pillar), None)

    return {
        "meta": settings,
        "timeframe": timeframe.upper(),
        "source_badge": classify_source_badge(s.source),
        "valuation_band": classify_valuation_band(target),
        "memo": target.model_dump(mode="json"),
        "score_summary": {
            "overall_score": target.total_score,
            "fundamental_score": target.total_score,
            "technical_score": tech_summary.technical_score,
            "valuation_score": val_pillar,
            "risk_score": risk_score,
        },
        "technicals": tech_summary.to_dict(),
        "chart_series": _serialize_ohlcv_series(tech_df),
        "peers": peers,
        "score_history": get_score_history(symbol=s.symbol, market=s.market),
        "user_note": get_user_note(symbol=s.symbol, market=s.market),
        "alert": alerts.get((s.symbol, s.market)),
    }


@app.get("/api/v1/macro")
def get_macro(force_refresh: bool = Query(default=False)) -> dict[str, Any]:
    settings = _get_runtime_settings()
    macro = load_macro_snapshot(data_mode=settings["data_mode"], force_refresh=force_refresh)
    return {"meta": settings, "macro": macro.to_dict()}


@app.get("/api/v1/watchlist")
def get_watchlist(force_refresh: bool = Query(default=False)) -> dict[str, Any]:
    memos, tech_map, _ = _load_scored_bundle(force_refresh=force_refresh, include_technicals=True)
    notes = list_all_user_notes()
    alerts = list_watchlist_alerts()
    items = []
    for m in memos:
        s = m.snapshot
        row = build_screener_row(m, tech_map.get(s.symbol))
        note_rec = notes.get((s.symbol, s.market))
        row["saved_note"] = note_rec["note"] if note_rec else (s.user_note or "")
        row["note_updated_at"] = note_rec["updated_at"] if note_rec else None
        row["alert"] = alerts.get((s.symbol, s.market))
        items.append(row)
    return {"items": items}


@app.post("/api/v1/watchlist")
def add_to_watchlist(payload: AddWatchlistRequest) -> dict[str, Any]:
    try:
        added = add_watchlist_asset(
            symbol=payload.symbol,
            name=payload.name,
            market=payload.market,
            exchange=payload.exchange,
            asset_type=payload.asset_type,
            sector=payload.sector,
            user_note=payload.user_note,
        )
        return {"added": added}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/v1/watchlist/{market}/{symbol}")
def delete_from_watchlist(market: str, symbol: str) -> dict[str, bool]:
    removed = remove_watchlist_asset(symbol=symbol, market=market)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy '{symbol}' trong {market}.")
    return {"deleted": True}


@app.put("/api/v1/watchlist/{market}/{symbol}/note")
def upsert_note(market: str, symbol: str, payload: NoteRequest) -> dict[str, Any]:
    save_user_note(symbol=symbol, market=market, note=payload.note)
    return {"note": get_user_note(symbol=symbol, market=market)}


@app.put("/api/v1/watchlist/{market}/{symbol}/alert")
def upsert_alert(market: str, symbol: str, payload: AlertRequest) -> dict[str, Any]:
    return {
        "alert": save_watchlist_alert(
            symbol=symbol,
            market=market,
            watch_price=payload.watch_price,
            condition_note=payload.condition_note,
        )
    }


@app.get("/api/v1/portfolio")
def get_portfolio() -> dict[str, Any]:
    settings = _get_runtime_settings()
    positions = list_portfolio_positions()
    memos, _, tech_dfs = _load_scored_bundle(force_refresh=False, include_technicals=True)
    memos_by_sym = {m.snapshot.symbol: m for m in memos}
    sim = simulate_portfolio(
        positions=positions,
        memos_by_symbol=memos_by_sym,
        ohlcv_by_symbol=tech_dfs,
        usd_vnd_display_rate=settings["usd_vnd_display_rate"],
    )
    return {"meta": settings, "positions_raw": positions, "simulation": sim}


@app.post("/api/v1/portfolio/positions")
def upsert_portfolio_position(payload: PortfolioPositionRequest) -> dict[str, Any]:
    saved = save_portfolio_position(
        symbol=payload.symbol,
        market=payload.market,
        weight_pct=payload.weight_pct,
        quantity=payload.quantity,
        avg_cost=payload.avg_cost,
    )
    return {"position": saved}


@app.delete("/api/v1/portfolio/positions/{market}/{symbol}")
def remove_portfolio_position(market: str, symbol: str) -> dict[str, bool]:
    deleted = delete_portfolio_position(symbol=symbol, market=market)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy vị thế.")
    return {"deleted": True}


@app.post("/api/v1/portfolio/simulate")
def run_portfolio_simulation(payload: SimulatePortfolioRequest) -> dict[str, Any]:
    settings = _get_runtime_settings()
    rate = payload.usd_vnd_display_rate or settings["usd_vnd_display_rate"]
    memos, _, tech_dfs = _load_scored_bundle(force_refresh=False, include_technicals=True)
    memos_by_sym = {m.snapshot.symbol: m for m in memos}
    return simulate_portfolio(
        positions=[p.model_dump() for p in payload.positions],
        memos_by_symbol=memos_by_sym,
        ohlcv_by_symbol=tech_dfs,
        usd_vnd_display_rate=rate,
    )


@app.get("/api/v1/radar")
def get_radar(
    market: str = Query(default="All"),
    force_refresh: bool = Query(default=False),
) -> dict[str, Any]:
    settings = _get_runtime_settings()
    memos, tech_map, _ = _load_scored_bundle(force_refresh=force_refresh, include_technicals=True)
    macro = load_macro_snapshot(data_mode=settings["data_mode"], force_refresh=force_refresh)
    filtered = [m for m in memos if market == "All" or m.snapshot.market == market]
    return {
        "meta": settings,
        "radar": build_opportunity_radar(filtered, tech_map, macro),
    }


@app.post("/api/v1/copilot/chat")
def copilot_chat(payload: CopilotChatRequest) -> dict[str, Any]:
    settings = _get_runtime_settings()
    memos, tech_map, _ = _load_scored_bundle(force_refresh=False, include_technicals=True)
    macro = load_macro_snapshot(data_mode=settings["data_mode"], force_refresh=False)
    answer, producer = answer_copilot_question(
        question=payload.question,
        memos=memos,
        technicals_by_symbol=tech_map,
        macro=macro,
        provider=settings["llm_provider"],
        mode=payload.mode,
    )
    return {
        "mode": payload.mode,
        "producer": producer,
        "answer": answer,
    }


# --- Static Frontend SPA Serving (for single-command local launch) ---
if (FRONTEND_DIST_DIR / "assets").exists():
    app.mount(
        "/assets",
        StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")),
        name="frontend-assets",
    )


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found.")
    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return PlainTextResponse(
        "Dual-Market Watchlist Agent v3 API is running. "
        "Build the frontend (`cd frontend && npm install && npm run build`) "
        "or run the Vite dev server (`npm run dev`).",
        status_code=200,
    )
