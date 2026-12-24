import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  FileText,
  History,
  LineChart as LineIcon,
  Save,
  Shield,
} from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  BarChart,
  Bar,
} from 'recharts';
import { api, type GlossaryTerm } from '../lib/api';
import {
  formatCompactCap,
  formatDisplayConverted,
  formatNativePrice,
  formatNum,
  formatPct,
  sourceBadgeClass,
  statusBadgeClass,
  STATUS_LABELS_VI,
} from '../lib/format';
import { CandlestickChart } from '../components/CandlestickChart';
import { GlossaryTooltip } from '../components/GlossaryTooltip';

interface Props {
  symbol: string;
  availableSymbols: string[];
  onChangeSymbol: (symbol: string) => void;
  isDark: boolean;
  fxRate: number;
  glossary: Record<string, GlossaryTerm>;
}

const TIMEFRAMES = ['1D', '1W', '1M', '3M', '6M', '1Y', '3Y', '5Y'];

export const DeepAnalysisPage: React.FC<Props> = ({
  symbol,
  availableSymbols,
  onChangeSymbol,
  isDark,
  fxRate,
  glossary,
}) => {
  const [timeframe, setTimeframe] = useState('6M');
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Indicator toggles
  const [showMA20, setShowMA20] = useState(true);
  const [showMA50, setShowMA50] = useState(true);
  const [showMA200, setShowMA200] = useState(true);
  const [showBB, setShowBB] = useState(false);
  const [showVolume, setShowVolume] = useState(true);
  const [showSR, setShowSR] = useState(true);
  const [showRSI, setShowRSI] = useState(true);
  const [showMACD, setShowMACD] = useState(false);

  // Note & Alert state
  const [noteText, setNoteText] = useState('');
  const [watchPrice, setWatchPrice] = useState('');
  const [alertNote, setAlertNote] = useState('');
  const [saveMsg, setSaveMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getAssetDetail(symbol, timeframe)
      .then((res) => {
        if (!active) return;
        setData(res);
        setNoteText(res.user_note?.note ?? res.memo.snapshot.user_note ?? '');
        setWatchPrice(res.alert?.watch_price ? String(res.alert.watch_price) : '');
        setAlertNote(res.alert?.condition_note ?? '');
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
  }, [symbol, timeframe]);

  if (loading) {
    return <div className="h-96 terminal-card animate-pulse" />;
  }
  if (error || !data) {
    return (
      <div className="terminal-card p-6 border-rose-500/40 text-rose-400 text-sm">
        Không tải được hồ sơ mã {symbol}: {error}
      </div>
    );
  }

  const memo = data.memo;
  const s = memo.snapshot;
  const f = s.fundamentals;
  const e = s.etf_metrics;
  const tech = data.technicals;
  const scoreSummary = data.score_summary;
  const nar = memo.narrative;

  const handleSaveNote = async () => {
    await api.saveNote(s.market, s.symbol, noteText);
    setSaveMsg('Đã lưu ghi chú cá nhân vào SQLite.');
    setTimeout(() => setSaveMsg(null), 2500);
  };

  const handleSaveAlert = async () => {
    const wp = watchPrice.trim() ? Number(watchPrice) : null;
    await api.saveAlert(s.market, s.symbol, wp, alertNote);
    setSaveMsg('Đã lưu mức giá theo dõi & điều kiện cảnh báo.');
    setTimeout(() => setSaveMsg(null), 2500);
  };

  return (
    <div className="space-y-5">
      {/* A. Stock Header */}
      <div className="terminal-card p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={s.symbol}
                onChange={(ev) => onChangeSymbol(ev.target.value)}
                className="font-mono text-lg font-bold bg-terminal-elevated border border-terminal-border rounded-lg px-2.5 py-1 text-blue-400"
              >
                {availableSymbols.map((sym) => (
                  <option key={sym} value={sym}>
                    {sym}
                  </option>
                ))}
              </select>
              <span className="text-base font-semibold">{s.name}</span>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-terminal-elevated border border-terminal-border">
                {s.market} · {s.exchange} · {s.currency}
              </span>
              <span className={`px-2 py-0.5 rounded text-[11px] uppercase border ${sourceBadgeClass(data.source_badge)}`}>
                {data.source_badge}
              </span>
              <span className={`px-2 py-0.5 rounded text-[11px] border ${statusBadgeClass(memo.research_status)}`}>
                {STATUS_LABELS_VI[memo.research_status] || memo.research_status}
              </span>
            </div>
            <div className="text-xs text-terminal-muted">
              Ngành: <strong>{s.sector || 'General'}</strong> · Nguồn: <code>{s.source}</code> · Cập nhật:{' '}
              <code>{String(s.as_of).slice(0, 10)}</code>
            </div>
          </div>

          <div className="text-right">
            <div className="text-2xl font-mono font-bold tabular-nums">
              {formatNativePrice(s.price.current_price, s.currency)}
            </div>
            <div className="flex items-center justify-end gap-2 text-xs font-mono">
              <span className={(s.price.price_change_1d_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                {formatPct(s.price.price_change_1d_pct, true)} (1D)
              </span>
              <span className="text-terminal-muted">
                {formatDisplayConverted(s.price.current_price, s.currency, fxRate)}
              </span>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mt-4 pt-4 border-t border-terminal-border text-xs">
          <div>
            <div className="text-terminal-muted">{s.asset_type === 'etf' ? 'AUM' : 'Market Cap'}</div>
            <div className="font-mono font-semibold mt-0.5">
              {formatCompactCap(f ? f.market_cap : e?.aum, s.currency)}
            </div>
          </div>
          <div>
            <div className="text-terminal-muted">
              <GlossaryTooltip termKey="PE" glossary={glossary} label="P/E" />
            </div>
            <div className="font-mono font-semibold mt-0.5">{formatNum(f ? f.pe_ratio : e?.pe_ratio, 1)}</div>
          </div>
          <div>
            <div className="text-terminal-muted">
              <GlossaryTooltip termKey="PB" glossary={glossary} label="P/B" />
            </div>
            <div className="font-mono font-semibold mt-0.5">{formatNum(f?.pb_ratio, 2)}</div>
          </div>
          <div>
            <div className="text-terminal-muted">
              <GlossaryTooltip termKey="ROE" glossary={glossary} label="ROE" />
            </div>
            <div className="font-mono font-semibold mt-0.5">
              {f?.roe_pct !== null && f?.roe_pct !== undefined ? `${f.roe_pct.toFixed(1)}%` : 'N/A'}
            </div>
          </div>
          <div>
            <div className="text-terminal-muted">Định giá tương đối</div>
            <div className="font-semibold mt-0.5 text-blue-400">{data.valuation_band}</div>
          </div>
          <div>
            <div className="text-terminal-muted">
              <GlossaryTooltip termKey="DATA_QUALITY" glossary={glossary} label="Độ tin cậy" />
            </div>
            <div className="font-mono font-semibold uppercase mt-0.5">
              {memo.data_quality.confidence_level} ({Math.round(memo.data_quality.completeness_ratio * 100)}%)
            </div>
          </div>
        </div>
      </div>

      {/* B. Interactive TradingView Chart */}
      <div className="terminal-card p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <LineIcon className="w-4 h-4 text-blue-400" />
            <h3 className="text-sm font-semibold">Biểu đồ kỹ thuật tương tác (TradingView Engine)</h3>
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                className={`px-2 py-1 text-xs font-mono rounded-md border transition-colors ${
                  timeframe === tf
                    ? 'bg-blue-600 text-white border-blue-500'
                    : 'border-terminal-border text-terminal-muted hover:text-terminal-text'
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
        </div>

        {/* Indicator Toggles */}
        <div className="flex flex-wrap gap-2 text-xs">
          {[
            ['MA20', showMA20, setShowMA20],
            ['MA50', showMA50, setShowMA50],
            ['MA200', showMA200, setShowMA200],
            ['Bollinger', showBB, setShowBB],
            ['Hỗ trợ/Kháng cự', showSR, setShowSR],
            ['Volume', showVolume, setShowVolume],
            ['RSI(14)', showRSI, setShowRSI],
            ['MACD', showMACD, setShowMACD],
          ].map(([label, val, setter]: any) => (
            <button
              key={label}
              onClick={() => setter(!val)}
              className={`px-2.5 py-1 rounded-full border transition-colors ${
                val
                  ? 'bg-blue-500/20 border-blue-500 text-blue-300'
                  : 'border-terminal-border text-terminal-muted'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <CandlestickChart
          series={data.chart_series || []}
          currency={s.currency}
          isDark={isDark}
          showMA20={showMA20}
          showMA50={showMA50}
          showMA200={showMA200}
          showBB={showBB}
          showVolume={showVolume}
          showSR={showSR}
          showRSI={showRSI}
          showMACD={showMACD}
          support20d={tech.support_20d}
          resistance20d={tech.resistance_20d}
        />
      </div>

      {/* G. Research Scores & E. Technical Summary */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="terminal-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Research Score Breakdown (Python Engine)</h3>
            <span className="font-mono text-lg font-bold text-blue-400">
              {scoreSummary.overall_score.toFixed(1)} / 100
            </span>
          </div>
          <div className="grid grid-cols-4 gap-2 text-center text-xs">
            <div className="p-2.5 rounded-lg bg-terminal-bg border border-terminal-border">
              <div className="font-mono font-semibold">{scoreSummary.fundamental_score}</div>
              <div className="text-[10px] text-terminal-muted">Fundamental</div>
            </div>
            <div className="p-2.5 rounded-lg bg-terminal-bg border border-terminal-border">
              <div className="font-mono font-semibold">{scoreSummary.technical_score ?? 'N/A'}</div>
              <div className="text-[10px] text-terminal-muted">Technical</div>
            </div>
            <div className="p-2.5 rounded-lg bg-terminal-bg border border-terminal-border">
              <div className="font-mono font-semibold">{scoreSummary.valuation_score ?? 'N/A'}</div>
              <div className="text-[10px] text-terminal-muted">Valuation</div>
            </div>
            <div className="p-2.5 rounded-lg bg-terminal-bg border border-terminal-border">
              <div className="font-mono font-semibold">{scoreSummary.risk_score}</div>
              <div className="text-[10px] text-terminal-muted">Risk Health</div>
            </div>
          </div>

          <div className="h-44">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={memo.pillar_scores} layout="vertical" margin={{ left: 20, right: 16 }}>
                <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 10 }} />
                <YAxis type="category" dataKey="pillar" width={125} tick={{ fontSize: 10 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: isDark ? '#0f172a' : '#fff',
                    border: '1px solid #334155',
                    fontSize: 11,
                  }}
                />
                <Bar dataKey="score" fill="#3b82f6" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* E. Plain-Vietnamese Technical Summary */}
        <div className="terminal-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Giải thích kỹ thuật dễ hiểu</h3>
            <span className="px-2 py-0.5 text-xs rounded-full bg-blue-500/15 text-blue-400 border border-blue-500/30">
              {tech.signal_label}
            </span>
          </div>
          {(tech.explanations || []).length === 0 ? (
            <p className="text-xs text-terminal-muted">
              Chưa đủ dữ liệu OHLCV để phân tích kỹ thuật chi tiết.
            </p>
          ) : (
            <div className="space-y-2.5">
              {tech.explanations.map((ex: any, i: number) => (
                <div key={i} className="p-3 rounded-lg bg-terminal-bg border border-terminal-border text-xs">
                  <div className="font-semibold text-blue-400 mb-0.5">{ex.indicator}</div>
                  <p className="mb-1">{ex.reading}</p>
                  <p className="text-[11px] text-terminal-muted">Cần quan sát tiếp: {ex.watch_next}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* C & D. Fundamentals, Valuation & Peer Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="terminal-card p-5 space-y-3">
          <h3 className="text-sm font-semibold">
            {s.asset_type === 'etf' ? 'Chỉ số ETF & Chi phí' : 'Nền tảng cơ bản & Định giá'}
          </h3>
          <div className="grid grid-cols-2 gap-2.5 text-xs">
            {s.asset_type === 'stock' && f ? (
              <>
                <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                  <span className="text-terminal-muted">P/E · P/B · EV/EBITDA</span>
                  <span className="font-mono">
                    {formatNum(f.pe_ratio, 1)} · {formatNum(f.pb_ratio, 1)} · {formatNum(f.ev_ebitda, 1)}
                  </span>
                </div>
                <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                  <span className="text-terminal-muted">ROE · ROA</span>
                  <span className="font-mono">
                    {formatPct(f.roe_pct)} · {formatPct(f.roa_pct)}
                  </span>
                </div>
                <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                  <span className="text-terminal-muted">Biên lợi nhuận ròng</span>
                  <span className="font-mono">{formatPct(f.net_margin_pct)}</span>
                </div>
                <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                  <span className="text-terminal-muted">Tăng trưởng DT / EPS</span>
                  <span className="font-mono">
                    {formatPct(f.revenue_growth_yoy_pct, true)} / {formatPct(f.eps_growth_yoy_pct, true)}
                  </span>
                </div>
                <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                  <span className="text-terminal-muted">Debt/Equity · Current Ratio</span>
                  <span className="font-mono">
                    {formatNum(f.debt_to_equity, 2)} · {formatNum(f.current_ratio, 2)}
                  </span>
                </div>
                <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                  <span className="text-terminal-muted">Free Cash Flow · Div Yield</span>
                  <span className="font-mono">
                    {formatCompactCap(f.free_cash_flow, s.currency)} · {formatPct(f.dividend_yield_pct)}
                  </span>
                </div>
              </>
            ) : (
              e && (
                <>
                  <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                    <span className="text-terminal-muted">
                      <GlossaryTooltip termKey="EXPENSE_RATIO" glossary={glossary} label="Expense Ratio" />
                    </span>
                    <span className="font-mono">{formatPct(e.expense_ratio_pct)}</span>
                  </div>
                  <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                    <span className="text-terminal-muted">AUM</span>
                    <span className="font-mono">{formatCompactCap(e.aum, s.currency)}</span>
                  </div>
                  <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                    <span className="text-terminal-muted">Số mã nắm giữ</span>
                    <span className="font-mono">{e.holdings_count ?? 'N/A'}</span>
                  </div>
                  <div className="p-2.5 rounded bg-terminal-bg border border-terminal-border flex justify-between">
                    <span className="text-terminal-muted">Tracking Error · Div Yield</span>
                    <span className="font-mono">
                      {formatPct(e.tracking_error_pct)} · {formatPct(e.dividend_yield_pct)}
                    </span>
                  </div>
                </>
              )
            )}
          </div>

          {/* Peer Comparison */}
          <div className="pt-2">
            <div className="text-xs font-semibold text-terminal-muted mb-2">
              So sánh cùng thị trường ({s.market} · {s.asset_type.toUpperCase()})
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono">
                <thead className="text-terminal-muted border-b border-terminal-border">
                  <tr>
                    <th className="py-1.5 text-left">Mã</th>
                    <th className="py-1.5 text-right">Điểm</th>
                    <th className="py-1.5 text-right">P/E</th>
                    <th className="py-1.5 text-right">P/B</th>
                    <th className="py-1.5 text-right">ROE</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-terminal-border">
                  {(data.peers || []).map((p: any) => (
                    <tr
                      key={p.symbol}
                      onClick={() => onChangeSymbol(p.symbol)}
                      className={`cursor-pointer hover:bg-terminal-elevated/40 ${
                        p.symbol === s.symbol ? 'bg-blue-500/10 text-blue-400 font-semibold' : ''
                      }`}
                    >
                      <td className="py-1.5">{p.symbol}</td>
                      <td className="py-1.5 text-right">{p.total_score}</td>
                      <td className="py-1.5 text-right">{formatNum(p.pe_ratio, 1)}</td>
                      <td className="py-1.5 text-right">{formatNum(p.pb_ratio, 1)}</td>
                      <td className="py-1.5 text-right">{p.roe_pct !== null ? `${p.roe_pct.toFixed(1)}%` : 'N/A'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* F. Risk Analysis & AI Narrative */}
        <div className="terminal-card p-5 space-y-4">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <Shield className="w-4 h-4 text-rose-400" />
              <h3 className="text-sm font-semibold">Risk Analysis & Red Flags ({memo.red_flags.length})</h3>
            </div>
            {memo.red_flags.length === 0 ? (
              <div className="flex items-center gap-2 text-xs text-emerald-400 p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/20">
                <CheckCircle2 className="w-4 h-4" /> Chưa kích hoạt cờ đỏ tự động nào.
              </div>
            ) : (
              <div className="space-y-2">
                {memo.red_flags.map((rf: any) => (
                  <div
                    key={rf.code}
                    className={`p-2.5 rounded-lg border text-xs ${
                      rf.severity === 'critical'
                        ? 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                        : 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                    }`}
                  >
                    <div className="flex items-center gap-1.5 font-semibold">
                      <AlertTriangle className="w-3.5 h-3.5" />
                      <span>{rf.title}</span>
                    </div>
                    <div className="text-[11px] opacity-90 mt-0.5">{rf.explanation}</div>
                  </div>
                ))}
              </div>
            )}
            {memo.data_quality.missing_fields.length > 0 && (
              <div className="mt-2 p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/20 text-[11px] text-amber-300">
                Data Quality Risk — Thiếu dữ liệu (giữ nguyên None):{' '}
                <code>{memo.data_quality.missing_fields.join(', ')}</code>
              </div>
            )}
          </div>

          {nar && (
            <div className="pt-3 border-t border-terminal-border space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5 text-blue-400" /> Nhận định nghiên cứu
                </span>
                <span className="font-mono text-[10px] text-terminal-muted">{nar.generated_by}</span>
              </div>
              <p className="text-terminal-muted leading-relaxed">{nar.summary}</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div className="p-2.5 rounded bg-emerald-500/5 border border-emerald-500/20">
                  <div className="font-semibold text-emerald-400 mb-1">Điểm tích cực</div>
                  <ul className="list-disc pl-4 space-y-1 text-[11px]">
                    {nar.bull_points.map((x: string, i: number) => (
                      <li key={i}>{x}</li>
                    ))}
                  </ul>
                </div>
                <div className="p-2.5 rounded bg-rose-500/5 border border-rose-500/20">
                  <div className="font-semibold text-rose-400 mb-1">Phản biện & Điều kiện sai</div>
                  <ul className="list-disc pl-4 space-y-1 text-[11px]">
                    {nar.invalidation_triggers.map((x: string, i: number) => (
                      <li key={i}>{x}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* SQLite Score History + Personal Notes & Price Alert */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="terminal-card p-5 space-y-3">
          <div className="flex items-center gap-2">
            <History className="w-4 h-4 text-blue-400" />
            <h3 className="text-sm font-semibold">Lịch sử điểm số (SQLite)</h3>
          </div>
          {(data.score_history || []).length >= 2 && (
            <div className="h-36">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={[...data.score_history].reverse()}>
                  <XAxis dataKey="run_date" tick={{ fontSize: 10 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 10 }} width={30} />
                  <Tooltip />
                  <Line type="monotone" dataKey="total_score" stroke="#3b82f6" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead className="text-terminal-muted border-b border-terminal-border">
                <tr>
                  <th className="py-1.5 text-left">Ngày</th>
                  <th className="py-1.5 text-right">Điểm</th>
                  <th className="py-1.5 text-left pl-3">Tin cậy</th>
                  <th className="py-1.5 text-right">Cờ đỏ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-terminal-border">
                {(data.score_history || []).slice(0, 8).map((h: any, idx: number) => (
                  <tr key={idx}>
                    <td className="py-1.5">{h.run_date}</td>
                    <td className="py-1.5 text-right font-semibold">{h.total_score}</td>
                    <td className="py-1.5 pl-3 uppercase">{h.confidence_level}</td>
                    <td className="py-1.5 text-right">{h.red_flag_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="terminal-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Ghi chú cá nhân & Cảnh báo giá theo dõi</h3>
            {saveMsg && <span className="text-xs text-emerald-400">{saveMsg}</span>}
          </div>
          <textarea
            value={noteText}
            onChange={(ev) => setNoteText(ev.target.value)}
            rows={4}
            placeholder="Ghi lại luận điểm nghiên cứu, điều cần kiểm tra ở kỳ BCTC tới..."
            className="w-full p-2.5 text-xs rounded-lg bg-terminal-bg border border-terminal-border focus:outline-none focus:border-blue-500"
          />
          <button
            onClick={handleSaveNote}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-500 text-white"
          >
            <Save className="w-3.5 h-3.5" /> Lưu ghi chú
          </button>

          <div className="pt-3 border-t border-terminal-border grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
            <input
              type="number"
              step="any"
              value={watchPrice}
              onChange={(ev) => setWatchPrice(ev.target.value)}
              placeholder={`Giá theo dõi (${s.currency})`}
              className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border font-mono"
            />
            <input
              value={alertNote}
              onChange={(ev) => setAlertNote(ev.target.value)}
              placeholder="Điều kiện cảnh báo..."
              className="px-2.5 py-1.5 rounded-lg bg-terminal-bg border border-terminal-border"
            />
            <button
              onClick={handleSaveAlert}
              className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border border-terminal-border hover:bg-terminal-elevated"
            >
              <Bell className="w-3.5 h-3.5 text-amber-400" /> Đặt cảnh báo
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
