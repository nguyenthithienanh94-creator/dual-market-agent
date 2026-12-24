export function formatNativePrice(value: number | null | undefined, currency: string): string {
  if (value === null || value === undefined || Number.isNaN(value)) return 'N/A';
  if (currency === 'VND') {
    return `${Math.round(value).toLocaleString('en-US')} VND`;
  }
  return `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatDisplayConverted(
  value: number | null | undefined,
  currency: string,
  fxRate: number
): string {
  if (value === null || value === undefined || fxRate <= 0) return 'N/A';
  if (currency === 'USD') {
    return `≈ ${Math.round(value * fxRate).toLocaleString('en-US')} VND`;
  }
  return `≈ $${(value / fxRate).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatCompactCap(value: number | null | undefined, currency: string): string {
  if (value === null || value === undefined) return 'N/A';
  if (currency === 'VND') {
    if (value >= 1e12) return `${(value / 1e12).toFixed(1)} nghìn tỷ VND`;
    if (value >= 1e9) return `${(value / 1e9).toFixed(0)} tỷ VND`;
    return `${Math.round(value).toLocaleString('en-US')} VND`;
  }
  if (value >= 1e12) return `$${(value / 1e12).toFixed(2)}T`;
  if (value >= 1e9) return `$${(value / 1e9).toFixed(1)}B`;
  if (value >= 1e6) return `$${(value / 1e6).toFixed(1)}M`;
  return `$${value.toLocaleString('en-US')}`;
}

export function formatPct(value: number | null | undefined, signed = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) return 'N/A';
  const sign = signed && value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)}%`;
}

export function formatNum(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return 'N/A';
  return value.toFixed(decimals);
}

export const STATUS_LABELS_VI: Record<string, string> = {
  strong_watchlist: 'Ưu tiên theo dõi',
  monitor: 'Theo dõi thêm',
  caution: 'Thận trọng',
  insufficient_data: 'Thiếu dữ liệu',
};

export function statusBadgeClass(status: string): string {
  switch (status) {
    case 'strong_watchlist':
      return 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30';
    case 'monitor':
      return 'bg-blue-500/15 text-blue-400 border-blue-500/30';
    case 'caution':
      return 'bg-rose-500/15 text-rose-400 border-rose-500/30';
    default:
      return 'bg-amber-500/15 text-amber-400 border-amber-500/30';
  }
}

export function sourceBadgeClass(badge: string): string {
  switch (badge) {
    case 'live':
      return 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30';
    case 'cached':
      return 'bg-sky-500/15 text-sky-400 border-sky-500/30';
    default:
      return 'bg-slate-500/15 text-slate-400 border-slate-500/30';
  }
}
