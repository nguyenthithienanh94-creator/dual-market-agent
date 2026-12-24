import React, { useEffect, useState } from 'react';
import { Compass, AlertTriangle, CheckCircle2, ArrowRight } from 'lucide-react';
import { api } from '../lib/api';
import { formatNativePrice, sourceBadgeClass, statusBadgeClass, STATUS_LABELS_VI } from '../lib/format';

interface Props {
  market: string;
  refreshTick: number;
  onSelectSymbol: (symbol: string) => void;
}

export const DailyRadarPage: React.FC<Props> = ({ market, refreshTick, onSelectSymbol }) => {
  const [radar, setRadar] = useState<any>(null);
  const [activeGroup, setActiveGroup] = useState<string>('all');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    api
      .getRadar(market, refreshTick > 0)
      .then((res) => setRadar(res.radar))
      .finally(() => setLoading(false));
  }, [market, refreshTick]);

  if (loading || !radar) {
    return <div className="h-96 terminal-card animate-pulse" />;
  }

  const groups = radar.groups || [];
  const visibleGroups =
    activeGroup === 'all' ? groups : groups.filter((g: any) => g.key === activeGroup);

  return (
    <div className="space-y-5">
      <div className="terminal-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Compass className="w-5 h-5 text-blue-400" />
          <div>
            <h2 className="text-sm font-semibold">Daily Research & Opportunity Radar</h2>
            <p className="text-xs text-terminal-muted">
              Tổng hợp tự động theo 6 nhóm nghiên cứu · Market Regime: <strong>{radar.macro_regime}</strong>
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5 text-xs">
          <button
            onClick={() => setActiveGroup('all')}
            className={`px-2.5 py-1 rounded-full border ${
              activeGroup === 'all'
                ? 'bg-blue-600 text-white border-blue-500'
                : 'border-terminal-border text-terminal-muted'
            }`}
          >
            Tất cả 6 nhóm
          </button>
          {groups.map((g: any) => (
            <button
              key={g.key}
              onClick={() => setActiveGroup(g.key)}
              className={`px-2.5 py-1 rounded-full border ${
                activeGroup === g.key
                  ? 'bg-blue-600 text-white border-blue-500'
                  : 'border-terminal-border text-terminal-muted'
              }`}
            >
              {g.title} ({g.count})
            </button>
          ))}
        </div>
      </div>

      {visibleGroups.map((group: any) => (
        <div key={group.key} className="space-y-3">
          <div className="flex items-baseline justify-between">
            <div>
              <h3 className="text-sm font-semibold">
                {group.title} <span className="font-mono text-xs text-blue-400">({group.count})</span>
              </h3>
              <p className="text-xs text-terminal-muted">{group.subtitle}</p>
            </div>
          </div>

          {group.cards.length === 0 ? (
            <div className="terminal-card p-4 text-xs text-terminal-muted">
              Hôm nay chưa có mã nào thuộc nhóm này.
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {group.cards.map((card: any) => (
                <div key={`${group.key}-${card.symbol}`} className="terminal-card p-4 space-y-3 text-xs">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm font-bold text-blue-400">{card.symbol}</span>
                        <span className="font-medium truncate max-w-[180px]">{card.name}</span>
                        <span className={`px-1.5 py-0.5 rounded text-[10px] uppercase border ${sourceBadgeClass(card.source_badge)}`}>
                          {card.source_badge}
                        </span>
                      </div>
                      <div className="text-[11px] text-terminal-muted font-mono mt-0.5">
                        {card.market} · {card.exchange} · {formatNativePrice(card.current_price, card.currency)}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-mono text-base font-bold">{card.total_score}/100</div>
                      <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] border ${statusBadgeClass(card.research_status)}`}>
                        {STATUS_LABELS_VI[card.research_status] || card.research_status}
                      </span>
                    </div>
                  </div>

                  <div className="p-2.5 rounded-lg bg-blue-500/10 border border-blue-500/20">
                    <span className="font-semibold text-blue-300">Lý do vào danh sách: </span>
                    <span>{card.why_selected}</span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <div className="p-2.5 rounded-lg bg-emerald-500/5 border border-emerald-500/20">
                      <div className="font-semibold text-emerald-400 flex items-center gap-1 mb-1">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Tích cực
                      </div>
                      <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                        {card.positives.map((p: string, i: number) => (
                          <li key={i}>{p}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="p-2.5 rounded-lg bg-rose-500/5 border border-rose-500/20">
                      <div className="font-semibold text-rose-400 flex items-center gap-1 mb-1">
                        <AlertTriangle className="w-3.5 h-3.5" /> Rủi ro / Tiêu cực
                      </div>
                      <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                        {card.negatives.map((n: string, i: number) => (
                          <li key={i}>{n}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-[11px] font-mono">
                    <div className="p-2 rounded bg-terminal-bg border border-terminal-border">
                      <div className="text-terminal-muted font-sans">Kỹ thuật</div>
                      <div className="font-semibold truncate">{card.technical_signal}</div>
                    </div>
                    <div className="p-2 rounded bg-terminal-bg border border-terminal-border">
                      <div className="text-terminal-muted font-sans">Định giá</div>
                      <div className="font-semibold">{card.valuation_band}</div>
                    </div>
                    <div className="p-2 rounded bg-terminal-bg border border-terminal-border">
                      <div className="text-terminal-muted font-sans">Cờ đỏ / Tin cậy</div>
                      <div className="font-semibold uppercase">
                        {card.risk_count} · {card.confidence_level}
                      </div>
                    </div>
                  </div>

                  <div className="space-y-1 text-[11px]">
                    <div>
                      <span className="text-terminal-muted">Vùng theo dõi: </span>
                      <code className="text-emerald-400">{card.watch_zone}</code>
                    </div>
                    <div>
                      <span className="text-terminal-muted">Điều kiện mất hiệu lực: </span>
                      <span className="text-rose-300">{card.invalidation_trigger}</span>
                    </div>
                  </div>

                  <button
                    onClick={() => onSelectSymbol(card.symbol)}
                    className="inline-flex items-center gap-1 text-blue-400 hover:text-blue-300 font-medium"
                  >
                    Mở hồ sơ Deep Analysis <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
};
