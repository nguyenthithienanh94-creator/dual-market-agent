"""Pydantic v2 data contracts for Dual-Market Watchlist Agent.

Core invariants enforced by these models:
1. Research-only copilot: no buy/sell signals, no price predictions.
2. Deterministic scoring: all ratios, pillar scores (0-100), and red flags are
   computed in Python; LLM output is strictly isolated in `ResearchNarrative`.
3. Strict market/currency separation:
   - VN market -> VND currency and HOSE/HNX/UPCOM exchanges only.
   - INTL market -> USD currency and international exchanges only.
4. No fabricated data: missing metrics remain `None`, are recorded in
   `data_quality.missing_fields`, and downgrade `confidence_level`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

MarketType = Literal["VN", "INTL"]
Currency = Literal["VND", "USD"]
Exchange = Literal["HOSE", "HNX", "UPCOM", "NYSE", "NASDAQ", "AMEX", "ETF_US", "OTHER"]
AssetType = Literal["stock", "etf"]
ConfidenceLevel = Literal["high", "medium", "low"]
RedFlagSeverity = Literal["warning", "critical"]
ResearchStatus = Literal[
    "strong_watchlist",
    "monitor",
    "caution",
    "insufficient_data",
]

VN_EXCHANGES: frozenset[str] = frozenset({"HOSE", "HNX", "UPCOM"})
INTL_EXCHANGES: frozenset[str] = frozenset({"NYSE", "NASDAQ", "AMEX", "ETF_US", "OTHER"})

DEFAULT_DISCLAIMER = (
    "Nội dung chỉ phục vụ mục đích nghiên cứu và học tập, không phải khuyến nghị "
    "mua/bán hay dự đoán giá chứng khoán."
)


class DataQuality(BaseModel):
    """Tracks data completeness and confidence without fabricating missing values."""

    model_config = ConfigDict(extra="forbid")

    missing_fields: list[str] = Field(
        default_factory=list,
        description="Dot-separated paths of expected fields that are None/unavailable.",
    )
    completeness_ratio: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Fraction of required scoring fields present (0.0 to 1.0).",
    )
    confidence_level: ConfidenceLevel = Field(
        default="high",
        description="Downgraded automatically when required fields are missing.",
    )
    notes: list[str] = Field(
        default_factory=list,
        description="Human-readable notes explaining data gaps or caveats.",
    )


class PriceMetrics(BaseModel):
    """Market price and liquidity metrics in the asset's native currency."""

    model_config = ConfigDict(extra="forbid")

    current_price: Optional[float] = Field(default=None, gt=0)
    price_change_1d_pct: Optional[float] = None
    return_1y_pct: Optional[float] = None
    high_52w: Optional[float] = Field(default=None, gt=0)
    low_52w: Optional[float] = Field(default=None, gt=0)
    avg_daily_volume: Optional[float] = Field(default=None, ge=0)
    avg_daily_value: Optional[float] = Field(
        default=None,
        ge=0,
        description="Average daily traded value in native currency (VND or USD).",
    )
    beta: Optional[float] = None


class FundamentalMetrics(BaseModel):
    """Company fundamental metrics for individual equities (None when unavailable)."""

    model_config = ConfigDict(extra="forbid")

    market_cap: Optional[float] = Field(
        default=None,
        ge=0,
        description="Market capitalization in native currency (VND or USD).",
    )
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    ev_ebitda: Optional[float] = None
    roe_pct: Optional[float] = None
    roa_pct: Optional[float] = None
    net_margin_pct: Optional[float] = None
    revenue_growth_yoy_pct: Optional[float] = None
    eps_growth_yoy_pct: Optional[float] = None
    debt_to_equity: Optional[float] = Field(default=None, ge=0)
    current_ratio: Optional[float] = Field(default=None, ge=0)
    dividend_yield_pct: Optional[float] = Field(default=None, ge=0)
    free_cash_flow: Optional[float] = Field(
        default=None,
        description="Trailing 12M free cash flow in native currency (VND or USD).",
    )


class EtfMetrics(BaseModel):
    """ETF-specific metrics (None when unavailable)."""

    model_config = ConfigDict(extra="forbid")

    expense_ratio_pct: Optional[float] = Field(default=None, ge=0)
    aum: Optional[float] = Field(
        default=None,
        ge=0,
        description="Assets under management in native currency (VND or USD).",
    )
    holdings_count: Optional[int] = Field(default=None, ge=0)
    tracking_error_pct: Optional[float] = Field(default=None, ge=0)
    dividend_yield_pct: Optional[float] = Field(default=None, ge=0)
    pe_ratio: Optional[float] = None


class AssetSnapshot(BaseModel):
    """Normalized raw snapshot of a single VN or INTL asset prior to scoring."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(..., min_length=1, max_length=20)
    name: str = Field(..., min_length=1)
    market: MarketType
    exchange: Exchange
    currency: Currency
    asset_type: AssetType
    sector: Optional[str] = None
    user_note: Optional[str] = None
    as_of: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source: str = Field(
        default="mock",
        description="Origin of the snapshot (e.g., 'mock', 'yfinance', 'vnstock').",
    )

    price: PriceMetrics = Field(default_factory=PriceMetrics)
    fundamentals: Optional[FundamentalMetrics] = None
    etf_metrics: Optional[EtfMetrics] = None
    data_quality: DataQuality = Field(default_factory=DataQuality)

    @model_validator(mode="after")
    def validate_market_currency_and_exchange(self) -> "AssetSnapshot":
        """Enforce strict separation between VN (VND) and INTL (USD) markets."""
        if self.market == "VN":
            if self.currency != "VND":
                raise ValueError("VN market assets must use currency='VND'.")
            if self.exchange not in VN_EXCHANGES:
                raise ValueError(
                    f"VN market exchange must be one of {sorted(VN_EXCHANGES)}, got '{self.exchange}'."
                )
        elif self.market == "INTL":
            if self.currency != "USD":
                raise ValueError("INTL market assets must use currency='USD'.")
            if self.exchange not in INTL_EXCHANGES:
                raise ValueError(
                    f"INTL market exchange must be one of {sorted(INTL_EXCHANGES)}, got '{self.exchange}'."
                )

        if self.asset_type == "stock" and self.fundamentals is None:
            self.fundamentals = FundamentalMetrics()
        if self.asset_type == "etf" and self.etf_metrics is None:
            self.etf_metrics = EtfMetrics()

        return self


class PillarScore(BaseModel):
    """Deterministic score breakdown for a single scoring pillar."""

    model_config = ConfigDict(extra="forbid")

    pillar: str = Field(..., min_length=1)
    score: float = Field(..., ge=0.0, le=100.0)
    weight: float = Field(..., ge=0.0, le=1.0)
    weighted_points: float = Field(..., ge=0.0, le=100.0)
    metrics_used: list[str] = Field(default_factory=list)
    missing_metrics: list[str] = Field(default_factory=list)


class RedFlag(BaseModel):
    """Deterministic risk or anomaly flag raised purely by Python rules."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    severity: RedFlagSeverity
    metric: str = Field(..., min_length=1)
    observed_value: Optional[float] = None
    threshold: Optional[float] = None
    explanation: str = Field(..., min_length=1)


class ResearchNarrative(BaseModel):
    """Qualitative research memo generated by LLM from pre-computed JSON only."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1)
    bull_points: list[str] = Field(
        default_factory=list,
        description="Constructive observations grounded in computed metrics.",
    )
    bear_counterpoints: list[str] = Field(
        default_factory=list,
        description="Critical counterarguments and risks based on metrics/red flags.",
    )
    invalidation_triggers: list[str] = Field(
        default_factory=list,
        description="Concrete conditions under which the research thesis would break.",
    )
    beginner_questions: list[str] = Field(
        default_factory=list,
        description="Follow-up due-diligence questions for a beginner investor.",
    )
    disclaimer: str = Field(default=DEFAULT_DISCLAIMER)
    generated_by: str = Field(
        default="deterministic_fallback",
        description="Identifier of narrative producer (e.g., 'llm:gemini-2.5-flash').",
    )


class ScoredAssetMemo(BaseModel):
    """Complete deterministic scoring output + optional LLM research narrative."""

    model_config = ConfigDict(extra="forbid")

    snapshot: AssetSnapshot
    total_score: float = Field(..., ge=0.0, le=100.0)
    research_status: ResearchStatus
    pillar_scores: list[PillarScore] = Field(default_factory=list)
    red_flags: list[RedFlag] = Field(default_factory=list)
    computed_metrics: dict[str, Optional[float]] = Field(
        default_factory=dict,
        description="Derived ratios computed in Python (e.g., drawdown_from_52w_high_pct).",
    )
    data_quality: DataQuality
    narrative: Optional[ResearchNarrative] = None
    scored_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    engine_version: str = Field(default="0.1.0")
