import React, { useEffect, useState } from 'react';
import { Calendar, Globe, Landmark, ShieldAlert, TrendingDown, TrendingUp } from 'lucide-react';
import { api, type MacroIndicator, type MacroSnapshot } from '../lib/api';
import { formatPct } from '../lib/format';

interface Props {
  refreshTick: number;
}

export const MacroPage: React.FC<Props> = ({ refreshTick }) => {
  const [macro, setMacro] = useState<MacroSnapshot | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    api
      .getMacro(refreshTick > 0)
      .then((res) => setMacro(res.macro))
      .finally(() => setLoading(false));
  }, [refreshTick]);

  if (loading || !macro) {
    return <div className="h-96 terminal-card animate-pulse" />;
  }

  const statusPill = (status: string) => {
    if (status === 'actual')
      return 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30';
    if (status === 'reference')
      return 'bg-amber-500/15 text-amber-400 border-amber-500/30';
    return 'bg-slate-500/15 text-slate-400 border-slate-500/30';
  };

  const renderRows = (list: MacroIndicator[]) => (
    <div className="divide-y divide-terminal-border">
      {list.map((ind) => (
        <div key={ind.key} className="py-3 flex items-start justify-between gap-3 text-xs">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-medium">{ind.label}</span>
              <span className={`px-1.5 py-0.5 rounded text-[10px] uppercase border ${statusPill(ind.data_status)}`}>
                {ind.data_status}
              </span>
            </div>
            <div className="text-[11px] text-terminal-muted mt-0.5">{ind.note || ind.source}</div>
            <div className="text-[10px] text-terminal-muted font-mono mt-0.5">
              Nguồn: {ind.source} · Ngày: {ind.as_of_date || 'Chưa cập nhật'}
            </div>
          </div>
          <div className="text-right font-mono shrink-0 tabular-nums">
            <div className="font-semibold text-sm">
              {ind.value !== null ? `${ind.value.toLocaleString('en-US', { maximumFractionDigits: 2 })} ${ind.unit}` : 'N/A'}
            </div>
            {ind.change_1d_pct !== null && (
              <div className={`text-[11px] ${ind.change_1d_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                {formatPct(ind.change_1d_pct, true)}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );

  return (
    <div className="space-y-5">
      {/* Regime Analysis Banner */}
      <div className="terminal-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-blue-400" />
            <h2 className="text-base font-semibold">Market Regime Analysis: {macro.regime}</h2>
          </div>
          <div className="text-xs font-mono">
            Mức độ không chắc chắn: <strong className="text-amber-400">{macro.uncertainty_level}</strong>
          </div>
        </div>
        <p className="text-xs text-terminal-muted leading-relaxed">{macro.summary}</p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div className="p-3.5 rounded-lg bg-emerald-500/5 border border-emerald-500/20">
            <div className="flex items-center gap-1.5 font-semibold text-emerald-400 mb-2">
              <TrendingUp className="w-4 h-4" /> Yếu tố đang hỗ trợ thị trường
            </div>
            {macro.supporting_factors.length === 0 ? (
              <p className="text-terminal-muted">Chưa ghi nhận yếu tố hỗ trợ nổi bật.</p>
            ) : (
              <ul className="list-disc pl-4 space-y-1">
                {macro.supporting_factors.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            )}
          </div>
          <div className="p-3.5 rounded-lg bg-rose-500/5 border border-rose-500/20">
            <div className="flex items-center gap-1.5 font-semibold text-rose-400 mb-2">
              <TrendingDown className="w-4 h-4" /> Yếu tố đang gây áp lực
            </div>
            {macro.pressure_factors.length === 0 ? (
              <p className="text-terminal-muted">Chưa ghi nhận yếu tố áp lực mạnh.</p>
            ) : (
              <ul className="list-disc pl-4 space-y-1">
                {macro.pressure_factors.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>

      {/* Global Macro vs Vietnam Macro */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="terminal-card p-5">
          <div className="flex items-center gap-2 mb-2">
            <Globe className="w-4 h-4 text-blue-400" />
            <h3 className="text-sm font-semibold">Global Macro & Benchmarks</h3>
          </div>
          {renderRows([...macro.global_macro_config, ...macro.global_indicators])}
        </div>

        <div className="terminal-card p-5">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <Landmark className="w-4 h-4 text-emerald-400" />
              <h3 className="text-sm font-semibold">Vietnam Macro</h3>
            </div>
            <span className="text-[11px] font-mono text-terminal-muted">{macro.vn_macro_as_of}</span>
          </div>
          {renderRows(macro.vn_indicators)}
        </div>
      </div>

      {/* Economic Events */}
      <div className="terminal-card p-5">
        <div className="flex items-center gap-2 mb-3">
          <Calendar className="w-4 h-4 text-amber-400" />
          <h3 className="text-sm font-semibold">Các sự kiện kinh tế cần theo dõi</h3>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          {(macro.economic_events || []).map((ev, i) => (
            <div key={i} className="p-3 rounded-lg bg-terminal-bg border border-terminal-border flex justify-between gap-3">
              <div>
                <div className="font-semibold">{ev.event}</div>
                <div className="text-[11px] text-terminal-muted mt-0.5">
                  Khu vực: {ev.region} · Lịch: {ev.date}
                </div>
              </div>
              <span className="px-2 py-0.5 h-fit rounded text-[10px] font-semibold bg-amber-500/15 text-amber-400 border border-amber-500/30">
                {ev.impact}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
