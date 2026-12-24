import React, { useEffect, useState } from 'react';
import { Briefcase, Plus, Trash2, PieChart as PieIcon, ListChecks } from 'lucide-react';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
  LineChart,
  Line,
  XAxis,
  YAxis,
} from 'recharts';
import { api, type GlossaryTerm, type ScreenerRow } from '../lib/api';
import { formatNativePrice, formatPct } from '../lib/format';
import { GlossaryTooltip } from '../components/GlossaryTooltip';

interface Props {
  glossary: Record<string, GlossaryTerm>;
  onSelectSymbol: (symbol: string) => void;
  onWatchlistChanged: () => void;
}

const COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ec4899', '#14b8a6', '#ef4444'];

export const WatchlistPortfolioPage: React.FC<Props> = ({
  glossary,
  onSelectSymbol,
  onWatchlistChanged,
}) => {
  const [subTab, setSubTab] = useState<'watchlist' | 'portfolio'>('watchlist');
  const [items, setItems] = useState<ScreenerRow[]>([]);
  const [portfolioData, setPortfolioData] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  // Add Watchlist form
  const [newSym, setNewSym] = useState('');
  const [newName, setNewName] = useState('');
  const [newMkt, setNewMkt] = useState<'VN' | 'INTL'>('VN');
  const [newExch, setNewExch] = useState('HOSE');
  const [newType, setNewType] = useState<'stock' | 'etf'>('stock');
  const [newSector, setNewSector] = useState('');

  // Add Portfolio position form
  const [posSym, setPosSym] = useState('FPT');
  const [posWeight, setPosWeight] = useState('25');
  const [posQty, setPosQty] = useState('0');
  const [posCost, setPosCost] = useState('0');

  const refreshAll = () => {
    api.getWatchlist().then((r) => {
      setItems(r.items);
      if (r.items.length > 0 && !r.items.some((x) => x.symbol === posSym)) {
        setPosSym(r.items[0].symbol);
      }
    });
    api.getPortfolio().then((r) => setPortfolioData(r));
  };

  useEffect(() => {
    refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleAddWatchlist = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.addWatchlist({
        symbol: newSym,
        name: newName,
        market: newMkt,
        exchange: newExch,
        asset_type: newType,
        sector: newSector || 'General',
        user_note: '',
      });
      setNewSym('');
      setNewName('');
      setNewSector('');
      setMsg('Đã thêm mã vào Watchlist.');
      onWatchlistChanged();
      refreshAll();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleRemoveWatchlist = async (market: string, symbol: string) => {
    await api.deleteWatchlist(market, symbol);
    onWatchlistChanged();
    refreshAll();
  };

  const handleSavePosition = async (e: React.FormEvent) => {
    e.preventDefault();
    const asset = items.find((i) => i.symbol === posSym);
    if (!asset) return;
    await api.savePosition({
      symbol: asset.symbol,
      market: asset.market,
      weight_pct: Number(posWeight) || 0,
      quantity: Number(posQty) || 0,
      avg_cost: Number(posCost) || 0,
    });
    setMsg(`Đã cập nhật vị thế giả lập cho ${asset.symbol}.`);
    refreshAll();
  };

  const handleDeletePosition = async (market: string, symbol: string) => {
    await api.deletePosition(market, symbol);
    refreshAll();
  };

  const sim = portfolioData?.simulation;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="inline-flex rounded-lg border border-terminal-border p-1 bg-terminal-surface text-xs">
          <button
            onClick={() => setSubTab('watchlist')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-medium ${
              subTab === 'watchlist' ? 'bg-blue-600 text-white' : 'text-terminal-muted'
            }`}
          >
            <ListChecks className="w-3.5 h-3.5" /> Watchlist Manager ({items.length})
          </button>
          <button
            onClick={() => setSubTab('portfolio')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-medium ${
              subTab === 'portfolio' ? 'bg-blue-600 text-white' : 'text-terminal-muted'
            }`}
          >
            <Briefcase className="w-3.5 h-3.5" /> Portfolio Simulator (Giả lập)
          </button>
        </div>
        {msg && <span className="text-xs text-emerald-400">{msg}</span>}
        {error && <span className="text-xs text-rose-400">{error}</span>}
      </div>

      {subTab === 'watchlist' ? (
        <div className="space-y-4">
          <form onSubmit={handleAddWatchlist} className="terminal-card p-4 space-y-3">
            <div className="text-xs font-semibold">Thêm mã mới vào Watchlist (tự động khóa chuẩn VN/VND · INTL/USD)</div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-2 text-xs">
              <input
                required
                value={newSym}
                onChange={(e) => setNewSym(e.target.value.toUpperCase())}
                placeholder="Mã (vd: VNM, AMD)"
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border font-mono"
              />
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Tên doanh nghiệp"
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border"
              />
              <select
                value={newMkt}
                onChange={(e) => {
                  const m = e.target.value as 'VN' | 'INTL';
                  setNewMkt(m);
                  setNewExch(m === 'VN' ? 'HOSE' : 'NASDAQ');
                }}
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border"
              >
                <option value="VN">VN (VND)</option>
                <option value="INTL">INTL (USD)</option>
              </select>
              <select
                value={newExch}
                onChange={(e) => setNewExch(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border"
              >
                {newMkt === 'VN' ? (
                  <>
                    <option value="HOSE">HOSE</option>
                    <option value="HNX">HNX</option>
                    <option value="UPCOM">UPCOM</option>
                  </>
                ) : (
                  <>
                    <option value="NASDAQ">NASDAQ</option>
                    <option value="NYSE">NYSE</option>
                    <option value="AMEX">AMEX</option>
                    <option value="ETF_US">ETF_US</option>
                  </>
                )}
              </select>
              <select
                value={newType}
                onChange={(e) => setNewType(e.target.value as 'stock' | 'etf')}
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border"
              >
                <option value="stock">Stock</option>
                <option value="etf">ETF</option>
              </select>
              <input
                value={newSector}
                onChange={(e) => setNewSector(e.target.value)}
                placeholder="Ngành"
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border"
              />
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-medium"
              >
                <Plus className="w-3.5 h-3.5" /> Thêm mã
              </button>
            </div>
          </form>

          <div className="terminal-card overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-terminal-elevated/60 text-terminal-muted border-b border-terminal-border">
                <tr>
                  <th className="px-3 py-2.5">Mã</th>
                  <th className="px-3 py-2.5">TT / Sàn</th>
                  <th className="px-3 py-2.5">Ngành</th>
                  <th className="px-3 py-2.5 text-right">Giá gốc</th>
                  <th className="px-3 py-2.5 text-right">Điểm</th>
                  <th className="px-3 py-2.5">Giá cảnh báo</th>
                  <th className="px-3 py-2.5">Ghi chú</th>
                  <th className="px-3 py-2.5 text-center">Xóa</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-terminal-border">
                {items.map((it) => (
                  <tr key={`${it.market}-${it.symbol}`} className="hover:bg-terminal-elevated/30">
                    <td
                      onClick={() => onSelectSymbol(it.symbol)}
                      className="px-3 py-2.5 font-mono font-semibold text-blue-400 cursor-pointer"
                    >
                      {it.symbol}
                    </td>
                    <td className="px-3 py-2.5 font-mono">
                      {it.market} · {it.exchange}
                    </td>
                    <td className="px-3 py-2.5 text-terminal-muted">{it.sector}</td>
                    <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                      {formatNativePrice(it.current_price, it.currency)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono font-semibold">{it.total_score}</td>
                    <td className="px-3 py-2.5 font-mono text-amber-400">
                      {it.alert?.watch_price ? formatNativePrice(it.alert.watch_price, it.currency) : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-terminal-muted truncate max-w-[220px]">
                      {it.saved_note || '—'}
                    </td>
                    <td className="px-3 py-2.5 text-center">
                      <button
                        onClick={() => handleRemoveWatchlist(it.market, it.symbol)}
                        className="p-1 text-terminal-muted hover:text-rose-400"
                        title="Xóa khỏi watchlist"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="terminal-card p-4 space-y-3">
            <div className="text-xs text-amber-400">
              Công cụ mô phỏng rủi ro & phân bổ — không thực hiện giao dịch thật. Tiền tệ VND và USD luôn tính tách biệt ở lớp gốc.
            </div>
            <form onSubmit={handleSavePosition} className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
              <select
                value={posSym}
                onChange={(e) => setPosSym(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border font-mono"
              >
                {items.map((it) => (
                  <option key={it.symbol} value={it.symbol}>
                    {it.symbol} ({it.market}/{it.currency})
                  </option>
                ))}
              </select>
              <input
                type="number"
                step="any"
                value={posWeight}
                onChange={(e) => setPosWeight(e.target.value)}
                placeholder="Tỷ trọng giả lập (%)"
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border font-mono"
              />
              <input
                type="number"
                step="any"
                value={posQty}
                onChange={(e) => setPosQty(e.target.value)}
                placeholder="Số lượng (tùy chọn)"
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border font-mono"
              />
              <input
                type="number"
                step="any"
                value={posCost}
                onChange={(e) => setPosCost(e.target.value)}
                placeholder="Giá vốn gốc (tùy chọn)"
                className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border font-mono"
              />
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-medium"
              >
                <Plus className="w-3.5 h-3.5" /> Lưu vị thế
              </button>
            </form>
          </div>

          {sim && sim.positions.length > 0 ? (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                <div className="terminal-card p-4">
                  <div className="text-terminal-muted">Khối VN (VND gốc)</div>
                  <div className="text-base font-mono font-semibold mt-1">
                    {formatNativePrice(sim.native_totals.VN.total_value, 'VND')}
                  </div>
                </div>
                <div className="terminal-card p-4">
                  <div className="text-terminal-muted">Khối INTL (USD gốc)</div>
                  <div className="text-base font-mono font-semibold mt-1">
                    {formatNativePrice(sim.native_totals.INTL.total_value, 'USD')}
                  </div>
                </div>
                <div className="terminal-card p-4">
                  <div className="text-terminal-muted">
                    <GlossaryTooltip termKey="CONCENTRATION_RISK" glossary={glossary} label="Concentration (HHI)" />
                  </div>
                  <div className="text-base font-mono font-semibold mt-1">
                    {sim.risk_metrics.hhi} · Top 3: {sim.risk_metrics.top3_weight_pct}%
                  </div>
                  <div className="text-[11px] text-amber-400">{sim.risk_metrics.concentration_level}</div>
                </div>
                <div className="terminal-card p-4">
                  <div className="text-terminal-muted">Điểm nghiên cứu TB danh mục</div>
                  <div className="text-base font-mono font-semibold mt-1 text-blue-400">
                    {sim.risk_metrics.weighted_research_score} / 100
                  </div>
                  <div className="text-[11px] text-terminal-muted">
                    Tổng cờ đỏ: {sim.risk_metrics.total_red_flags}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="terminal-card p-4">
                  <div className="flex items-center gap-2 text-xs font-semibold mb-2">
                    <PieIcon className="w-4 h-4 text-blue-400" /> Phân bổ theo ngành (%)
                  </div>
                  <div className="h-56">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={sim.allocation_by_sector}
                          dataKey="weight_pct"
                          nameKey="sector"
                          innerRadius={50}
                          outerRadius={85}
                        >
                          {sim.allocation_by_sector.map((_: any, idx: number) => (
                            <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="terminal-card p-4">
                  <div className="text-xs font-semibold mb-2">
                    Hiệu suất giả lập danh mục (Base = 100, dựa trên OHLCV thực)
                  </div>
                  {(sim.simulated_curve || []).length >= 2 ? (
                    <div className="h-56">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={sim.simulated_curve}>
                          <XAxis dataKey="date" tick={{ fontSize: 10 }} />
                          <YAxis domain={['auto', 'auto']} tick={{ fontSize: 10 }} width={36} />
                          <Tooltip />
                          <Line type="monotone" dataKey="index" stroke="#10b981" dot={false} strokeWidth={2} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <div className="h-56 flex items-center justify-center text-xs text-terminal-muted">
                      Cần tối thiểu 2 mã có lịch sử OHLCV live/cached để vẽ đường hiệu suất giả lập.
                    </div>
                  )}
                </div>
              </div>

              <div className="terminal-card overflow-x-auto">
                <table className="w-full text-xs text-left font-mono">
                  <thead className="bg-terminal-elevated/60 text-terminal-muted border-b border-terminal-border">
                    <tr>
                      <th className="px-3 py-2">Mã</th>
                      <th className="px-3 py-2">TT</th>
                      <th className="px-3 py-2 text-right">Tỷ trọng %</th>
                      <th className="px-3 py-2 text-right">SL</th>
                      <th className="px-3 py-2 text-right">Giá gốc</th>
                      <th className="px-3 py-2 text-right">PnL %</th>
                      <th className="px-3 py-2 text-right">Điểm</th>
                      <th className="px-3 py-2 text-center">Xóa</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-terminal-border">
                    {sim.positions.map((p: any) => (
                      <tr key={`${p.market}-${p.symbol}`}>
                        <td className="px-3 py-2 font-semibold text-blue-400">{p.symbol}</td>
                        <td className="px-3 py-2">{p.market}/{p.currency}</td>
                        <td className="px-3 py-2 text-right">{p.effective_weight_pct}%</td>
                        <td className="px-3 py-2 text-right">{p.quantity}</td>
                        <td className="px-3 py-2 text-right">{formatNativePrice(p.current_price, p.currency)}</td>
                        <td className={`px-3 py-2 text-right ${(p.pnl_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                          {formatPct(p.pnl_pct, true)}
                        </td>
                        <td className="px-3 py-2 text-right">{p.total_score}</td>
                        <td className="px-3 py-2 text-center">
                          <button
                            onClick={() => handleDeletePosition(p.market, p.symbol)}
                            className="text-terminal-muted hover:text-rose-400"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="terminal-card p-8 text-center text-xs text-terminal-muted">
              Chưa có vị thế giả lập nào. Hãy thêm 2–5 mã ở khung trên để phân tích phân bổ, HHI Concentration Risk và tương quan.
            </div>
          )}
        </div>
      )}
    </div>
  );
};
