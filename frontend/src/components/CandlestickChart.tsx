import React, { useEffect, useRef } from 'react';
import { createChart, ColorType, LineStyle } from 'lightweight-charts';
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ReferenceLine,
} from 'recharts';
import type { ChartPoint } from '../lib/api';

interface Props {
  series: ChartPoint[];
  currency: string;
  isDark: boolean;
  showMA20: boolean;
  showMA50: boolean;
  showMA200: boolean;
  showBB: boolean;
  showVolume: boolean;
  showSR: boolean;
  showRSI: boolean;
  showMACD: boolean;
  support20d: number | null;
  resistance20d: number | null;
}

export const CandlestickChart: React.FC<Props> = ({
  series,
  currency,
  isDark,
  showMA20,
  showMA50,
  showMA200,
  showBB,
  showVolume,
  showSR,
  showRSI,
  showMACD,
  support20d,
  resistance20d,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || series.length === 0) return;

    const bg = isDark ? '#111827' : '#ffffff';
    const textColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(148,163,184,0.08)' : 'rgba(15,23,42,0.06)';

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: bg },
        textColor,
        fontFamily: 'JetBrains Mono, monospace',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      width: el.clientWidth,
      height: 440,
      rightPriceScale: { borderColor: gridColor },
      timeScale: { borderColor: gridColor, timeVisible: false },
      crosshair: { mode: 1 },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: '#10b981',
      downColor: '#ef4444',
      borderVisible: false,
      wickUpColor: '#10b981',
      wickDownColor: '#ef4444',
    });

    const ohlcData = series
      .filter((p) => p.open !== null && p.high !== null && p.low !== null && p.close !== null)
      .map((p) => ({
        time: p.time,
        open: p.open as number,
        high: p.high as number,
        low: p.low as number,
        close: p.close as number,
      }));
    candleSeries.setData(ohlcData);

    const addOverlayLine = (
      getter: (p: ChartPoint) => number | null,
      color: string,
      width: 1 | 2 = 2,
      style = LineStyle.Solid
    ) => {
      const pts = series
        .filter((p) => getter(p) !== null)
        .map((p) => ({ time: p.time, value: getter(p) as number }));
      if (pts.length === 0) return;
      const line = chart.addLineSeries({
        color,
        lineWidth: width,
        lineStyle: style,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      line.setData(pts);
    };

    if (showMA20) addOverlayLine((p) => p.ma20, '#3b82f6', 2);
    if (showMA50) addOverlayLine((p) => p.ma50, '#f59e0b', 2);
    if (showMA200) addOverlayLine((p) => p.ma200, '#a855f7', 2);
    if (showBB) {
      addOverlayLine((p) => p.bb_upper, 'rgba(148,163,184,0.65)', 1, LineStyle.Dashed);
      addOverlayLine((p) => p.bb_lower, 'rgba(148,163,184,0.65)', 1, LineStyle.Dashed);
    }

    if (showSR && support20d !== null) {
      candleSeries.createPriceLine({
        price: support20d,
        color: '#10b981',
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: 'Hỗ trợ 20p',
      });
    }
    if (showSR && resistance20d !== null) {
      candleSeries.createPriceLine({
        price: resistance20d,
        color: '#ef4444',
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: 'Kháng cự 20p',
      });
    }

    if (showVolume) {
      const volSeries = chart.addHistogramSeries({
        priceFormat: { type: 'volume' },
        priceScaleId: '',
      });
      volSeries.priceScale().applyOptions({
        scaleMargins: { top: 0.82, bottom: 0 },
      });
      volSeries.setData(
        series
          .filter((p) => p.volume !== null)
          .map((p) => ({
            time: p.time,
            value: p.volume as number,
            color:
              p.close !== null && p.open !== null && p.close >= p.open
                ? 'rgba(16,185,129,0.28)'
                : 'rgba(239,68,68,0.28)',
          }))
      );
    }

    chart.timeScale().fitContent();

    const observer = new ResizeObserver(() => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth });
      }
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [series, isDark, showMA20, showMA50, showMA200, showBB, showVolume, showSR, support20d, resistance20d]);

  if (series.length === 0) {
    return (
      <div className="h-80 flex flex-col items-center justify-center rounded-lg border border-dashed border-terminal-border text-terminal-muted text-xs p-6 text-center">
        <p className="font-medium text-terminal-text mb-1">Chưa có dữ liệu biểu đồ OHLCV</p>
        <p>Đặt DATA_MODE=auto hoặc live trong .env để tải lịch sử giá thực (hệ thống không vẽ biểu đồ giả).</p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="relative rounded-lg overflow-hidden border border-terminal-border">
        <div ref={containerRef} className="w-full" />
        <div className="absolute top-2 left-3 flex flex-wrap gap-3 text-[11px] font-mono pointer-events-none">
          <span className="text-terminal-muted">{currency}</span>
          {showMA20 && <span className="text-blue-400">MA20</span>}
          {showMA50 && <span className="text-amber-400">MA50</span>}
          {showMA200 && <span className="text-purple-400">MA200</span>}
          {showBB && <span className="text-slate-400">BB(20,2)</span>}
        </div>
      </div>

      {showRSI && (
        <div className="terminal-card p-3">
          <div className="text-[11px] font-mono text-terminal-muted mb-1">RSI (14) — Quá mua &gt; 70 · Quá bán &lt; 30</div>
          <div className="h-28">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={series}>
                <XAxis dataKey="time" hide />
                <YAxis domain={[0, 100]} ticks={[30, 50, 70]} width={32} tick={{ fontSize: 10 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: isDark ? '#0f172a' : '#fff',
                    border: '1px solid #334155',
                    fontSize: 11,
                  }}
                />
                <ReferenceLine y={70} stroke="#ef4444" strokeDasharray="3 3" />
                <ReferenceLine y={30} stroke="#10b981" strokeDasharray="3 3" />
                <Line type="monotone" dataKey="rsi14" stroke="#8b5cf6" dot={false} strokeWidth={1.6} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {showMACD && (
        <div className="terminal-card p-3">
          <div className="text-[11px] font-mono text-terminal-muted mb-1">MACD (12, 26, 9)</div>
          <div className="h-28">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={series}>
                <XAxis dataKey="time" hide />
                <YAxis width={36} tick={{ fontSize: 10 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: isDark ? '#0f172a' : '#fff',
                    border: '1px solid #334155',
                    fontSize: 11,
                  }}
                />
                <ReferenceLine y={0} stroke="#64748b" />
                <Bar dataKey="macd_hist" fill="#3b82f6" opacity={0.45} />
                <Line type="monotone" dataKey="macd" stroke="#10b981" dot={false} strokeWidth={1.5} />
                <Line type="monotone" dataKey="macd_signal" stroke="#f59e0b" dot={false} strokeWidth={1.5} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
};
