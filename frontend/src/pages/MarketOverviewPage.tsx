import React, { useEffect, useState } from 'react';
import {
  Activity,
  ArrowUpRight,
  ArrowDownRight,
  Globe,
  ShieldAlert,
  TrendingUp,
  Layers,
} from 'lucide-react';
import { api, type GlossaryTerm, type MacroIndicator } from '../lib/api';
import { formatNativePrice, formatPct, sourceBadgeClass } from '../lib/format';
import { GlossaryTooltip } from '../components/GlossaryTooltip';

interface Props {
  market: string;
  refreshTick: number;
  glossary: Record<string, GlossaryTerm>;
  onSelectSymbol: (symbol: string) => void;
}

export const MarketOverviewPage: React.FC<Props> = ({
  market,
  refreshTick,
  glossary,
  onSelectSymbol,
}) => {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [heatmapMarket, setHeatmapMarket] = useState<'ALL' | 'VN' | 'INTL'>('ALL');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getOverview(market, refreshTick > 0)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [market, refreshTick]);

  if (loading) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="h-24 terminal-card" />
          ))}
        </div>
        <div className="h-36 terminal-card" />
        <div className="h-64 terminal-card" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="terminal-card p-6 border-rose-500/40 text-rose-400 text-sm">
        Không tải được tổng quan thị trường: {error || 'Unknown error'}
      </div>
    );
  }

  const macro = data.macro;
  const breadth = data.breadth;
  const heatmapItems = (data.heatmap || []).filter(
    (item: any) => heatmapMarket === 'ALL' || item.market === heatmapMarket
  );

  // Group heatmap by sector
  const bySector: Record<string, any[]> = {};
  heatmapItems.forEach((item: any) => {
    const sec = item.sector || 'Other';
    if (!bySector[sec]) bySector[sec] = [];
    bySector[sec].push(item);
  });

  const regimeColors =
    macro.regime === 'Risk-On'
      ? 'border-l-emerald-500 bg-emerald-500/5'
      : macro.regime === 'Risk-Off'
      ? 'border-l-rose-500 bg-rose-500/5'
      : 'border-l-amber-500 bg-amber-500/5';

  const regimeBadge =
    macro.regime === 'Risk-On'
      ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40'
      : macro.regime === 'Risk-Off'
      ? 'bg-rose-500/20 text-rose-400 border-rose-500/40'
      : 'bg-amber-500/20 text-amber-400 border-amber-500/40';

  const tileColor = (chg: number | null) => {
    if (chg === null) return 'bg-slate-500/15 border-slate-500/30 text-terminal-text';
    if (chg >= 2) return 'bg-emerald-500/30 border-emerald-500/50 text-emerald-200';
    if (chg > 0) return 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300';
    if (chg <= -2) return 'bg-rose-500/30 border-rose-500/50 text-rose-200';
    if (chg < 0) return 'bg-rose-500/15 border-rose-500/30 text-rose-300';
    return 'bg-slate-500/15 border-slate-500/30 text-terminal-text';
  };

  return (
    <div className="space-y-5">
      {/* Global & VN Market Indices Strip */}
      <div>
        <div className="flex items-center justify-between mb-2.5">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-terminal-muted">
            <Globe className="w-4 h-4 text-blue-400" />
            <span>Chỉ số thị trường & Tỷ giá</span>
          </div>
          <span className="text-[11px] text-terminal-muted">
            Mỗi chỉ số ghi rõ nguồn & ngày cập nhật
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {(macro.global_indicators as MacroIndicator[]).map((ind) => {
            const pos = (ind.change_1d_pct ?? 0) > 0;
            const neg = (ind.change_1d_pct ?? 0) < 0;
            return (
              <div key={ind.key} className="terminal-card p-3.5">
                <div className="flex items-center justify-between text-[11px] text-terminal-muted mb-1">
                  <span className="truncate font-medium">{ind.label}</span>
                  <span className="font-mono text-[10px] opacity-80">{ind.as_of_date || 'N/A'}</span>
                </div>
                <div className="flex items-baseline justify-between gap-2">
                  <div className="text-base font-mono font-semibold tabular-nums">
                    {ind.value !== null
                      ? `${ind.value.toLocaleString('en-US', { maximumFractionDigits: 2 })}`
                      : 'N/A'}
                    <span className="text-[11px] text-terminal-muted ml-1">{ind.unit}</span>
                  </div>
                  {ind.change_1d_pct !== null && (
                    <span
                      className={`inline-flex items-center text-xs font-mono tabular-nums ${
                        pos ? 'text-emerald-400' : neg ? 'text-rose-400' : 'text-terminal-muted'
                      }`}
                    >
                      {pos ? <ArrowUpRight className="w-3.5 h-3.5" /> : neg ? <ArrowDownRight className="w-3.5 h-3.5" /> : null}
                      {formatPct(ind.change_1d_pct, true)}
                    </span>
                  )}
                </div>
                <div className="text-[10px] text-terminal-muted mt-1 truncate">
                  Nguồn: {ind.source}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Market Regime + Breadth Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className={`lg:col-span-2 terminal-card border-l-4 p-5 ${regimeColors}`}>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <div className="flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-blue-400" />
              <span className="text-sm font-semibold">
                <GlossaryTooltip termKey="MARKET_REGIME" glossary={glossary} label="Market Regime" />
              </span>
              <span className={`px-2.5 py-0.5 text-xs font-mono font-semibold rounded-full border ${regimeBadge}`}>
                {macro.regime} ({macro.regime_score >= 0 ? `+${macro.regime_score}` : macro.regime_score})
              </span>
            </div>
            <div className="flex items-center gap-3 text-xs font-mono">
              <span>
                Cổ phiếu tham khảo: <strong className="text-emerald-400">{macro.suggested_equity_pct}</strong>
              </span>
              <span>
                Tiền mặt: <strong className="text-amber-400">{macro.suggested_cash_pct}</strong>
              </span>
            </div>
          </div>
          <p className="text-xs text-terminal-text leading-relaxed mb-3">{macro.summary}</p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
            {(macro.drivers || []).slice(0, 4).map((d: string, i: number) => (
              <div key={i} className="flex items-start gap-1.5 text-terminal-muted">
                <span className="w-1.5 h-1.5 rounded-full bg-blue-400 mt-1.5 shrink-0" />
                <span>{d}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Market Breadth */}
        <div className="terminal-card p-5 flex flex-col justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-terminal-muted mb-3">
            <Activity className="w-4 h-4 text-emerald-400" />
            <span>Market Breadth (Watchlist)</span>
          </div>
          <div className="grid grid-cols-3 gap-2 text-center mb-3">
            <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/20">
              <div className="text-lg font-mono font-semibold text-emerald-400 tabular-nums">{breadth.advancing}</div>
              <div className="text-[11px] text-terminal-muted">Mã tăng</div>
            </div>
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/20">
              <div className="text-lg font-mono font-semibold text-rose-400 tabular-nums">{breadth.declining}</div>
              <div className="text-[11px] text-terminal-muted">Mã giảm</div>
            </div>
            <div className="p-2.5 rounded-lg bg-slate-500/10 border border-slate-500/20">
              <div className="text-lg font-mono font-semibold tabular-nums">{breadth.unchanged}</div>
              <div className="text-[11px] text-terminal-muted">Đứng giá</div>
            </div>
          </div>
          <div className="space-y-1.5 text-xs font-mono">
            <div className="flex justify-between">
              <span className="text-terminal-muted font-sans">Tỷ lệ trên MA20</span>
              <span>{breadth.above_ma20_pct !== null ? `${breadth.above_ma20_pct}%` : 'N/A'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-terminal-muted font-sans">Tỷ lệ trên MA50</span>
              <span>{breadth.above_ma50_pct !== null ? `${breadth.above_ma50_pct}%` : 'N/A'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-terminal-muted font-sans">Vol tương đối (TB20p)</span>
              <span>{breadth.avg_relative_volume !== null ? `${breadth.avg_relative_volume}x` : 'N/A'}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Market Heatmap by Sector */}
      <div className="terminal-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-blue-400" />
            <h3 className="text-sm font-semibold">Watchlist Sector Heatmap</h3>
            <span className="text-xs text-terminal-muted">(Nhấn vào mã để mở Deep Analysis)</span>
          </div>
          <div className="inline-flex rounded-lg border border-terminal-border p-0.5 text-xs">
            {(['ALL', 'VN', 'INTL'] as const).map((m) => (
              <button
                key={m}
                onClick={() => setHeatmapMarket(m)}
                className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                  heatmapMarket === m
                    ? 'bg-blue-600 text-white'
                    : 'text-terminal-muted hover:text-terminal-text'
                }`}
              >
                {m === 'ALL' ? 'Tất cả' : m === 'VN' ? 'VN (VND)' : 'INTL (USD)'}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {Object.entries(bySector).map(([sector, items]) => (
            <div key={sector} className="p-3 rounded-lg bg-terminal-bg border border-terminal-border">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-terminal-muted mb-2">
                {sector}
              </div>
              <div className="grid grid-cols-2 gap-2">
                {items.map((item) => (
                  <button
                    key={`${item.market}-${item.symbol}`}
                    onClick={() => onSelectSymbol(item.symbol)}
                    className={`p-2.5 rounded-lg border text-left transition-transform hover:scale-[1.02] ${tileColor(
                      item.change_1d_pct
                    )}`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-bold text-xs">{item.symbol}</span>
                      <span className="text-[10px] font-mono opacity-80">{item.market}</span>
                    </div>
                    <div className="font-mono text-xs tabular-nums mt-1">
                      {formatNativePrice(item.price, item.currency)}
                    </div>
                    <div className="flex items-center justify-between mt-1 text-[11px] font-mono tabular-nums">
                      <span>{formatPct(item.change_1d_pct, true)}</span>
                      <span className="opacity-85">Score {item.total_score}</span>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Macro Intelligence Snapshot */}
      <div className="terminal-card p-5">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <TrendingUp className="w-4 h-4 text-amber-400" />
            <h3 className="text-sm font-semibold">Macro Intelligence (Việt Nam & Toàn cầu)</h3>
          </div>
          <span className="text-[11px] text-terminal-muted">
            Cập nhật cấu hình: {macro.vn_macro_as_of}
          </span>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[...(macro.vn_indicators || []).slice(0, 4), ...(macro.global_macro_config || []).slice(0, 4)].map(
            (ind: MacroIndicator) => (
              <div key={ind.key} className="p-3 rounded-lg bg-terminal-bg border border-terminal-border">
                <div className="flex items-center justify-between text-[11px] text-terminal-muted mb-1">
                  <span className="truncate">{ind.label}</span>
                  <span className={`px-1.5 py-0.5 rounded text-[9px] uppercase border ${sourceBadgeClass(ind.data_status === 'actual' ? 'live' : 'mock')}`}>
                    {ind.data_status}
                  </span>
                </div>
                <div className="font-mono text-sm font-semibold tabular-nums">
                  {ind.value !== null ? `${ind.value} ${ind.unit}` : 'N/A'}
                </div>
                <div className="text-[10px] text-terminal-muted mt-1 truncate">{ind.source}</div>
              </div>
            )
          )}
        </div>
      </div>
    </div>
  );
};
