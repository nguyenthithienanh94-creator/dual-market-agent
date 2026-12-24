export interface GlossaryTerm {
  title: string;
  short: string;
  detail: string;
  example: string;
}

export interface RuntimeMeta {
  data_mode: string;
  llm_provider: string;
  usd_vnd_display_rate: number;
  usd_vnd_source: string;
  usd_vnd_as_of: string;
  disclaimer: string;
}

export interface MacroIndicator {
  key: string;
  label: string;
  value: number | null;
  change_1d_pct: number | null;
  unit: string;
  as_of_date: string | null;
  source: string;
  note: string;
  data_status: 'actual' | 'reference' | 'unavailable';
}

export interface MacroSnapshot {
  regime: 'Risk-On' | 'Neutral' | 'Risk-Off';
  regime_score: number;
  suggested_equity_pct: string;
  suggested_cash_pct: string;
  summary: string;
  drivers: string[];
  supporting_factors: string[];
  pressure_factors: string[];
  uncertainty_level: string;
  global_indicators: MacroIndicator[];
  global_macro_config: MacroIndicator[];
  vn_indicators: MacroIndicator[];
  vn_macro_as_of: string;
  vn_macro_source: string;
  economic_events: { date: string; region: string; event: string; impact: string }[];
}

export interface ScreenerRow {
  symbol: string;
  name: string;
  market: 'VN' | 'INTL';
  exchange: string;
  currency: 'VND' | 'USD';
  asset_type: 'stock' | 'etf';
  sector: string;
  source: string;
  source_badge: 'live' | 'cached' | 'mock';
  as_of_date: string;
  current_price: number | null;
  price_change_1d_pct: number | null;
  return_1y_pct: number | null;
  market_cap: number | null;
  pe_ratio: number | null;
  pb_ratio: number | null;
  ev_ebitda: number | null;
  roe_pct: number | null;
  roa_pct: number | null;
  revenue_growth_yoy_pct: number | null;
  eps_growth_yoy_pct: number | null;
  debt_to_equity: number | null;
  current_ratio: number | null;
  free_cash_flow: number | null;
  dividend_yield_pct: number | null;
  expense_ratio_pct: number | null;
  total_score: number;
  research_status: string;
  confidence_level: 'high' | 'medium' | 'low';
  completeness_ratio: number;
  red_flag_count: number;
  valuation_band: string;
  technical_signal: string;
  technical_score: number | null;
  rsi14: number | null;
  macd_hist: number | null;
  above_ma20: boolean | null;
  above_ma50: boolean | null;
  volume_surge: boolean | null;
  volume_ratio_20d: number | null;
  near_52w_high: boolean;
  near_52w_low: boolean;
  saved_note?: string;
  note_updated_at?: string | null;
  alert?: { watch_price: number | null; condition_note: string; updated_at: string } | null;
}

export interface ChartPoint {
  time: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  ma20: number | null;
  ma50: number | null;
  ma200: number | null;
  bb_upper: number | null;
  bb_lower: number | null;
  rsi14: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_hist: number | null;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    let msg = text;
    try {
      const parsed = JSON.parse(text);
      msg = parsed.detail || text;
    } catch {
      // keep raw
    }
    throw new Error(msg || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getMeta: () => request<RuntimeMeta>('/api/v1/meta'),
  getGlossary: () => request<{ terms: Record<string, GlossaryTerm> }>('/api/v1/glossary'),
  getOverview: (market = 'All', forceRefresh = false) =>
    request<any>(`/api/v1/overview?market=${encodeURIComponent(market)}&force_refresh=${forceRefresh}`),
  getScreener: (params: Record<string, string | number | boolean | null | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '' && v !== false) {
        qs.set(k, String(v));
      }
    });
    return request<{ total: number; sectors: string[]; rows: ScreenerRow[]; saved_filters: any[] }>(
      `/api/v1/screener?${qs.toString()}`
    );
  },
  saveFilter: (name: string, criteria: Record<string, any>) =>
    request<any>('/api/v1/screener/filters', {
      method: 'POST',
      body: JSON.stringify({ name, criteria }),
    }),
  deleteFilter: (id: number) =>
    request<any>(`/api/v1/screener/filters/${id}`, { method: 'DELETE' }),
  getAssetDetail: (symbol: string, timeframe = '6M', forceRefresh = false) =>
    request<any>(
      `/api/v1/assets/${encodeURIComponent(symbol)}?timeframe=${encodeURIComponent(timeframe)}&force_refresh=${forceRefresh}`
    ),
  getMacro: (forceRefresh = false) =>
    request<{ meta: RuntimeMeta; macro: MacroSnapshot }>(
      `/api/v1/macro?force_refresh=${forceRefresh}`
    ),
  getWatchlist: (forceRefresh = false) =>
    request<{ items: ScreenerRow[] }>(`/api/v1/watchlist?force_refresh=${forceRefresh}`),
  addWatchlist: (payload: {
    symbol: string;
    name: string;
    market: 'VN' | 'INTL';
    exchange: string;
    asset_type: 'stock' | 'etf';
    sector: string;
    user_note: string;
  }) =>
    request<any>('/api/v1/watchlist', { method: 'POST', body: JSON.stringify(payload) }),
  deleteWatchlist: (market: string, symbol: string) =>
    request<any>(`/api/v1/watchlist/${encodeURIComponent(market)}/${encodeURIComponent(symbol)}`, {
      method: 'DELETE',
    }),
  saveNote: (market: string, symbol: string, note: string) =>
    request<any>(
      `/api/v1/watchlist/${encodeURIComponent(market)}/${encodeURIComponent(symbol)}/note`,
      { method: 'PUT', body: JSON.stringify({ note }) }
    ),
  saveAlert: (market: string, symbol: string, watch_price: number | null, condition_note: string) =>
    request<any>(
      `/api/v1/watchlist/${encodeURIComponent(market)}/${encodeURIComponent(symbol)}/alert`,
      { method: 'PUT', body: JSON.stringify({ watch_price, condition_note }) }
    ),
  getPortfolio: () => request<any>('/api/v1/portfolio'),
  savePosition: (payload: {
    symbol: string;
    market: 'VN' | 'INTL';
    weight_pct: number;
    quantity: number;
    avg_cost: number;
  }) =>
    request<any>('/api/v1/portfolio/positions', { method: 'POST', body: JSON.stringify(payload) }),
  deletePosition: (market: string, symbol: string) =>
    request<any>(
      `/api/v1/portfolio/positions/${encodeURIComponent(market)}/${encodeURIComponent(symbol)}`,
      { method: 'DELETE' }
    ),
  getRadar: (market = 'All', forceRefresh = false) =>
    request<any>(`/api/v1/radar?market=${encodeURIComponent(market)}&force_refresh=${forceRefresh}`),
  copilotChat: (question: string, mode: 'research' | 'beginner' | 'challenge') =>
    request<{ mode: string; producer: string; answer: string }>('/api/v1/copilot/chat', {
      method: 'POST',
      body: JSON.stringify({ question, mode }),
    }),
};
