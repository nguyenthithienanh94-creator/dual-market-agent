import React, { useEffect, useState } from 'react';
import { Download, Filter, Save, Search, Trash2, ArrowUpDown } from 'lucide-react';
import { api, type GlossaryTerm, type ScreenerRow } from '../lib/api';
import {
  formatNativePrice,
  formatNum,
  formatPct,
  sourceBadgeClass,
  statusBadgeClass,
  STATUS_LABELS_VI,
} from '../lib/format';
import { GlossaryTooltip } from '../components/GlossaryTooltip';

interface Props {
  market: string;
  refreshTick: number;
  glossary: Record<string, GlossaryTerm>;
  onSelectSymbol: (symbol: string) => void;
}

const DEFAULT_CRITERIA = {
  asset_type: 'All',
  sector: 'All',
  valuation_band: 'All',
  search: '',
  max_pe: '',
  max_pb: '',
  min_roe: '',
  min_roa: '',
  max_de: '',
  min_current_ratio: '',
  min_div_yield: '',
  min_rsi: '',
  max_rsi: '',
  min_score: '',
  above_ma20: false,
  above_ma50: false,
  volume_surge: false,
  positive_fcf: false,
  macd_bullish: false,
  near_52w_high: false,
  near_52w_low: false,
  sort_by: 'total_score',
  descending: true,
};

export const ScreenerPage: React.FC<Props> = ({
  market,
  refreshTick,
  glossary,
  onSelectSymbol,
}) => {
  const [criteria, setCriteria] = useState<any>(DEFAULT_CRITERIA);
  const [rows, setRows] = useState<ScreenerRow[]>([]);
  const [sectors, setSectors] = useState<string[]>([]);
  const [savedFilters, setSavedFilters] = useState<any[]>([]);
  const [filterName, setFilterName] = useState('');
  const [loading, setLoading] = useState(true);

  const loadData = () => {
    setLoading(true);
    api
      .getScreener({ ...criteria, market, force_refresh: refreshTick > 0 })
      .then((res) => {
        setRows(res.rows);
        setSectors(res.sectors);
        setSavedFilters(res.saved_filters || []);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [market, refreshTick, criteria]);

  const toggleSort = (col: string) => {
    setCriteria((prev: any) => ({
      ...prev,
      sort_by: col,
      descending: prev.sort_by === col ? !prev.descending : true,
    }));
  };

  const handleSavePreset = async () => {
    if (!filterName.trim()) return;
    await api.saveFilter(filterName.trim(), criteria);
    setFilterName('');
    loadData();
  };

  const handleDeletePreset = async (id: number) => {
    await api.deleteFilter(id);
    loadData();
  };

  return (
    <div className="space-y-4">
      {/* Filter Controls Card */}
      <div className="terminal-card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Filter className="w-4 h-4 text-blue-400" />
            <h2 className="text-sm font-semibold">Stock & ETF Discovery Screener</h2>
            <span className="text-xs text-terminal-muted">({rows.length} mã khớp điều kiện)</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setCriteria(DEFAULT_CRITERIA)}
              className="px-2.5 py-1.5 text-xs rounded-lg border border-terminal-border hover:bg-terminal-elevated"
            >
              Đặt lại bộ lọc
            </button>
            <a
              href={`/api/v1/screener/export.csv?market=${encodeURIComponent(market)}`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-500 text-white"
            >
              <Download className="w-3.5 h-3.5" />
              Xuất CSV
            </a>
          </div>
        </div>

        {/* Row 1: Search & Selects */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs">
          <div className="relative lg:col-span-2">
            <Search className="w-3.5 h-3.5 text-terminal-muted absolute left-3 top-2.5" />
            <input
              value={criteria.search}
              onChange={(e) => setCriteria({ ...criteria, search: e.target.value })}
              placeholder="Tìm mã, tên công ty hoặc ngành..."
              className="w-full pl-8 pr-3 py-2 rounded-lg bg-terminal-bg border border-terminal-border focus:outline-none focus:border-blue-500"
            />
          </div>
          <select
            value={criteria.asset_type}
            onChange={(e) => setCriteria({ ...criteria, asset_type: e.target.value })}
            className="px-2.5 py-2 rounded-lg bg-terminal-bg border border-terminal-border"
          >
            <option value="All">Tất cả loại (Stock & ETF)</option>
            <option value="stock">Chỉ Cổ phiếu (Stock)</option>
            <option value="etf">Chỉ Quỹ ETF</option>
          </select>
          <select
            value={criteria.sector}
            onChange={(e) => setCriteria({ ...criteria, sector: e.target.value })}
            className="px-2.5 py-2 rounded-lg bg-terminal-bg border border-terminal-border"
          >
            <option value="All">Tất cả ngành</option>
            {sectors.map((sec) => (
              <option key={sec} value={sec}>
                {sec}
              </option>
            ))}
          </select>
          <select
            value={criteria.valuation_band}
            onChange={(e) => setCriteria({ ...criteria, valuation_band: e.target.value })}
            className="px-2.5 py-2 rounded-lg bg-terminal-bg border border-terminal-border"
          >
            <option value="All">Định giá: Tất cả</option>
            <option value="Undervalued">Undervalued (Thấp tương đối)</option>
            <option value="Fairly Valued">Fairly Valued (Hợp lý)</option>
            <option value="Overvalued">Overvalued (Cao tương đối)</option>
            <option value="Insufficient Data">Thiếu dữ liệu định giá</option>
          </select>
        </div>

        {/* Row 2: Numeric Fundamental & RSI bounds */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-xs">
          {[
            ['max_pe', 'P/E ≤'],
            ['max_pb', 'P/B ≤'],
            ['min_roe', 'ROE ≥ %'],
            ['min_roa', 'ROA ≥ %'],
            ['max_de', 'D/E ≤'],
            ['min_current_ratio', 'CR ≥'],
            ['min_div_yield', 'Div ≥ %'],
            ['min_score', 'Điểm ≥'],
          ].map(([key, placeholder]) => (
            <input
              key={key}
              type="number"
              step="any"
              value={criteria[key]}
              onChange={(e) => setCriteria({ ...criteria, [key]: e.target.value })}
              placeholder={placeholder}
              className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border font-mono"
            />
          ))}
        </div>

        {/* Row 3: Technical Toggles */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {[
            ['above_ma20', 'Trên MA20'],
            ['above_ma50', 'Trên MA50'],
            ['macd_bullish', 'MACD > 0'],
            ['volume_surge', 'Volume ≥ 1.5x'],
            ['positive_fcf', 'FCF Dương'],
            ['near_52w_high', 'Gần đỉnh 52W'],
            ['near_52w_low', 'Gần đáy 52W'],
          ].map(([key, label]) => (
            <button
              key={key}
              onClick={() => setCriteria({ ...criteria, [key]: !criteria[key] })}
              className={`px-2.5 py-1 rounded-full border transition-colors ${
                criteria[key]
                  ? 'bg-blue-500/20 border-blue-500 text-blue-300'
                  : 'border-terminal-border text-terminal-muted hover:text-terminal-text'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Row 4: Save / Apply Filter Presets */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-terminal-border text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-terminal-muted">Bộ lọc đã lưu:</span>
            {savedFilters.length === 0 && (
              <span className="text-terminal-muted italic">Chưa có</span>
            )}
            {savedFilters.map((f) => (
              <span
                key={f.id}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-terminal-elevated border border-terminal-border"
              >
                <button
                  onClick={() => setCriteria({ ...DEFAULT_CRITERIA, ...f.criteria })}
                  className="hover:text-blue-400"
                >
                  {f.name}
                </button>
                <button
                  onClick={() => handleDeletePreset(f.id)}
                  className="text-terminal-muted hover:text-rose-400"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
          <div className="flex items-center gap-1.5">
            <input
              value={filterName}
              onChange={(e) => setFilterName(e.target.value)}
              placeholder="Tên bộ lọc..."
              className="px-2.5 py-1 rounded-lg bg-terminal-bg border border-terminal-border w-40"
            />
            <button
              onClick={handleSavePreset}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-terminal-border hover:bg-terminal-elevated"
            >
              <Save className="w-3.5 h-3.5" /> Lưu
            </button>
          </div>
        </div>
      </div>

      {/* Results Table */}
      <div className="terminal-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-terminal-elevated/60 text-terminal-muted border-b border-terminal-border">
              <tr>
                <th className="px-3 py-2.5 font-semibold">Mã / Ngành</th>
                <th className="px-3 py-2.5 font-semibold">TT · Nguồn</th>
                <th className="px-3 py-2.5 font-semibold text-right">Giá gốc</th>
                <th
                  className="px-3 py-2.5 font-semibold text-right cursor-pointer hover:text-terminal-text"
                  onClick={() => toggleSort('total_score')}
                >
                  <span className="inline-flex items-center gap-1">
                    Điểm <ArrowUpDown className="w-3 h-3" />
                  </span>
                </th>
                <th
                  className="px-3 py-2.5 font-semibold text-right cursor-pointer hover:text-terminal-text"
                  onClick={() => toggleSort('pe_ratio')}
                >
                  <GlossaryTooltip termKey="PE" glossary={glossary} label="P/E" />
                </th>
                <th className="px-3 py-2.5 font-semibold text-right">
                  <GlossaryTooltip termKey="PB" glossary={glossary} label="P/B" />
                </th>
                <th
                  className="px-3 py-2.5 font-semibold text-right cursor-pointer hover:text-terminal-text"
                  onClick={() => toggleSort('roe_pct')}
                >
                  <GlossaryTooltip termKey="ROE" glossary={glossary} label="ROE" />
                </th>
                <th className="px-3 py-2.5 font-semibold text-right">
                  <GlossaryTooltip termKey="DE" glossary={glossary} label="D/E" />
                </th>
                <th className="px-3 py-2.5 font-semibold text-right">
                  <GlossaryTooltip termKey="RSI14" glossary={glossary} label="RSI(14)" />
                </th>
                <th className="px-3 py-2.5 font-semibold">Định giá</th>
                <th className="px-3 py-2.5 font-semibold">Kỹ thuật</th>
                <th className="px-3 py-2.5 font-semibold text-center">Cờ đỏ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-terminal-border">
              {loading ? (
                <tr>
                  <td colSpan={12} className="px-4 py-8 text-center text-terminal-muted">
                    Đang lọc dữ liệu watchlist...
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={12} className="px-4 py-8 text-center text-terminal-muted">
                    Không có mã nào khớp bộ lọc hiện tại (các mã thiếu trường lọc sẽ không bị điền giả).
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr
                    key={`${r.market}-${r.symbol}`}
                    onClick={() => onSelectSymbol(r.symbol)}
                    className="hover:bg-terminal-elevated/40 cursor-pointer transition-colors"
                  >
                    <td className="px-3 py-2.5">
                      <div className="font-mono font-semibold text-blue-400">{r.symbol}</div>
                      <div className="text-[11px] text-terminal-muted truncate max-w-[160px]">
                        {r.sector}
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-1">
                        <span className="font-mono text-[11px]">{r.market}</span>
                        <span className={`px-1.5 py-0.5 rounded text-[10px] uppercase border ${sourceBadgeClass(r.source_badge)}`}>
                          {r.source_badge}
                        </span>
                      </div>
                      <div className="text-[10px] text-terminal-muted font-mono">{r.as_of_date}</div>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                      <div>{formatNativePrice(r.current_price, r.currency)}</div>
                      <div
                        className={`text-[10px] ${
                          (r.price_change_1d_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {formatPct(r.price_change_1d_pct, true)}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                      <div className="font-semibold">{r.total_score.toFixed(1)}</div>
                      <span className={`inline-block mt-0.5 px-1.5 py-0.5 rounded text-[10px] border ${statusBadgeClass(r.research_status)}`}>
                        {STATUS_LABELS_VI[r.research_status] || r.research_status}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">{formatNum(r.pe_ratio, 1)}</td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">{formatNum(r.pb_ratio, 1)}</td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                      {r.roe_pct !== null ? `${r.roe_pct.toFixed(1)}%` : 'N/A'}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">{formatNum(r.debt_to_equity, 2)}</td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">{formatNum(r.rsi14, 1)}</td>
                    <td className="px-3 py-2.5 text-[11px]">{r.valuation_band}</td>
                    <td className="px-3 py-2.5 text-[11px]">{r.technical_signal}</td>
                    <td className="px-3 py-2.5 text-center font-mono">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] ${
                          r.red_flag_count >= 2
                            ? 'bg-rose-500/20 text-rose-400'
                            : r.red_flag_count === 1
                            ? 'bg-amber-500/20 text-amber-400'
                            : 'bg-emerald-500/15 text-emerald-400'
                        }`}
                      >
                        {r.red_flag_count}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <div className="px-4 py-2 text-[11px] text-terminal-muted border-t border-terminal-border">
          Điểm cao chỉ là tín hiệu ưu tiên nghiên cứu, không mặc định là khuyến nghị mua.
        </div>
      </div>
    </div>
  );
};
