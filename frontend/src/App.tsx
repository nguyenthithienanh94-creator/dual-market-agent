import React, { useEffect, useState } from 'react';
import {
  Activity,
  BookOpen,
  Bot,
  Briefcase,
  Compass,
  Filter,
  Globe,
  LineChart,
  Menu,
  Moon,
  RefreshCw,
  Search,
  Sun,
  X,
} from 'lucide-react';
import { api, type GlossaryTerm, type RuntimeMeta } from './lib/api';
import { GlossaryDrawer } from './components/GlossaryTooltip';
import { MarketOverviewPage } from './pages/MarketOverviewPage';
import { ScreenerPage } from './pages/ScreenerPage';
import { DeepAnalysisPage } from './pages/DeepAnalysisPage';
import { MacroPage } from './pages/MacroPage';
import { WatchlistPortfolioPage } from './pages/WatchlistPortfolioPage';
import { DailyRadarPage } from './pages/DailyRadarPage';
import { CopilotPage } from './pages/CopilotPage';

type PageId =
  | 'overview'
  | 'screener'
  | 'analysis'
  | 'macro'
  | 'portfolio'
  | 'radar'
  | 'copilot';

const NAV_ITEMS: { id: PageId; label: string; icon: React.ComponentType<any> }[] = [
  { id: 'overview', label: 'Market Overview', icon: Activity },
  { id: 'screener', label: 'Stock Screener', icon: Filter },
  { id: 'analysis', label: 'Deep Analysis', icon: LineChart },
  { id: 'macro', label: 'Macro Intelligence', icon: Globe },
  { id: 'portfolio', label: 'Watchlist & Portfolio', icon: Briefcase },
  { id: 'radar', label: 'Daily Radar', icon: Compass },
  { id: 'copilot', label: 'AI Copilot', icon: Bot },
];

export default function App() {
  const [page, setPage] = useState<PageId>('overview');
  const [market, setMarket] = useState<'All' | 'VN' | 'INTL'>('All');
  const [selectedSymbol, setSelectedSymbol] = useState('FPT');
  const [availableSymbols, setAvailableSymbols] = useState<string[]>([
    'FPT', 'VCB', 'HPG', 'MWG', 'E1VFVN30', 'VOO', 'QQQ', 'AAPL', 'MSFT', 'NVDA',
  ]);
  const [meta, setMeta] = useState<RuntimeMeta | null>(null);
  const [glossary, setGlossary] = useState<Record<string, GlossaryTerm>>({});
  const [glossaryOpen, setGlossaryOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const [quickSearch, setQuickSearch] = useState('');
  const [isDark, setIsDark] = useState(() => {
    const saved = localStorage.getItem('dm_theme');
    return saved ? saved === 'dark' : true;
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', isDark);
    localStorage.setItem('dm_theme', isDark ? 'dark' : 'light');
  }, [isDark]);

  const loadBootstrap = () => {
    api.getMeta().then(setMeta).catch(() => {});
    api.getGlossary().then((r) => setGlossary(r.terms || {})).catch(() => {});
    api
      .getWatchlist()
      .then((r) => {
        const syms = r.items.map((x) => x.symbol);
        if (syms.length > 0) {
          setAvailableSymbols(syms);
          if (!syms.includes(selectedSymbol)) setSelectedSymbol(syms[0]);
        }
      })
      .catch(() => {});
  };

  useEffect(() => {
    loadBootstrap();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openDeepAnalysis = (sym: string) => {
    setSelectedSymbol(sym);
    setPage('analysis');
    setMobileMenuOpen(false);
  };

  const handleQuickJump = (e: React.FormEvent) => {
    e.preventDefault();
    const q = quickSearch.trim().toUpperCase();
    if (!q) return;
    const match = availableSymbols.find((s) => s.toUpperCase() === q || s.toUpperCase().includes(q));
    if (match) {
      openDeepAnalysis(match);
      setQuickSearch('');
    }
  };

  const sidebarContent = (
    <div className="flex flex-col h-full">
      <div className="px-4 py-4 border-b border-terminal-border flex items-center justify-between">
        <div>
          <div className="font-mono font-bold text-sm tracking-tight text-blue-400">
            DUAL-MARKET
          </div>
          <div className="text-[11px] text-terminal-muted">AI Stock Research Terminal v3</div>
        </div>
        <button
          onClick={() => setMobileMenuOpen(false)}
          className="lg:hidden p-1 text-terminal-muted"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <nav className="flex-1 p-3 space-y-1">
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
          const active = page === id;
          return (
            <button
              key={id}
              onClick={() => {
                setPage(id);
                setMobileMenuOpen(false);
              }}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors ${
                active
                  ? 'bg-blue-600 text-white shadow-sm'
                  : 'text-terminal-muted hover:text-terminal-text hover:bg-terminal-elevated'
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{label}</span>
            </button>
          );
        })}
      </nav>

      <div className="p-3 border-t border-terminal-border space-y-2">
        <button
          onClick={() => setGlossaryOpen(true)}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-xs font-medium border border-terminal-border hover:bg-terminal-elevated text-blue-400"
        >
          <BookOpen className="w-4 h-4" /> Learning Center
        </button>
        <p className="text-[10px] text-terminal-muted leading-snug">
          Chỉ phục vụ nghiên cứu & học tập — không phải khuyến nghị mua/bán hay dự đoán giá.
        </p>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-terminal-bg text-terminal-text">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-60 shrink-0 bg-terminal-surface border-r border-terminal-border sticky top-0 h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex bg-black/60">
          <div className="w-64 bg-terminal-surface h-full border-r border-terminal-border">
            {sidebarContent}
          </div>
        </div>
      )}

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Terminal Header */}
        <header className="sticky top-0 z-30 h-14 px-4 bg-terminal-surface/95 backdrop-blur border-b border-terminal-border flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="lg:hidden p-1.5 rounded-lg border border-terminal-border"
            >
              <Menu className="w-4 h-4" />
            </button>

            <form onSubmit={handleQuickJump} className="relative hidden sm:block">
              <Search className="w-3.5 h-3.5 text-terminal-muted absolute left-2.5 top-2.5" />
              <input
                value={quickSearch}
                onChange={(e) => setQuickSearch(e.target.value)}
                placeholder="Nhảy nhanh tới mã (FPT, VOO...)"
                className="pl-8 pr-3 py-1.5 text-xs rounded-lg bg-terminal-bg border border-terminal-border w-56 focus:outline-none focus:border-blue-500 font-mono"
              />
            </form>

            <div className="inline-flex rounded-lg border border-terminal-border p-0.5 text-[11px] bg-terminal-bg">
              {(['All', 'VN', 'INTL'] as const).map((m) => (
                <button
                  key={m}
                  onClick={() => setMarket(m)}
                  className={`px-2 py-1 rounded font-medium ${
                    market === m ? 'bg-blue-600 text-white' : 'text-terminal-muted'
                  }`}
                >
                  {m === 'All' ? 'All' : m === 'VN' ? 'VN · VND' : 'INTL · USD'}
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs">
            {meta && (
              <div
                className="hidden md:flex items-center gap-2 px-2.5 py-1 rounded-lg bg-terminal-bg border border-terminal-border font-mono text-[11px]"
                title={`Nguồn tỷ giá: ${meta.usd_vnd_source} (${meta.usd_vnd_as_of}). Chỉ dùng quy đổi hiển thị.`}
              >
                <span className="text-terminal-muted">MODE:</span>
                <span className="text-emerald-400 uppercase">{meta.data_mode}</span>
                <span className="text-terminal-border">|</span>
                <span className="text-terminal-muted">FX:</span>
                <span>{meta.usd_vnd_display_rate.toLocaleString('en-US')}</span>
              </div>
            )}

            <button
              onClick={() => setRefreshTick((t) => t + 1)}
              className="p-1.5 rounded-lg border border-terminal-border hover:bg-terminal-elevated text-terminal-muted hover:text-terminal-text"
              title="Làm mới dữ liệu (bỏ qua cache)"
            >
              <RefreshCw className="w-4 h-4" />
            </button>

            <button
              onClick={() => setIsDark((d) => !d)}
              className="p-1.5 rounded-lg border border-terminal-border hover:bg-terminal-elevated text-terminal-muted hover:text-terminal-text"
              title="Chuyển Dark / Light Mode"
            >
              {isDark ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-blue-500" />}
            </button>
          </div>
        </header>

        {/* Main Workspace */}
        <main className="flex-1 p-4 md:p-6 max-w-[1600px] w-full mx-auto">
          {page === 'overview' && (
            <MarketOverviewPage
              market={market}
              refreshTick={refreshTick}
              glossary={glossary}
              onSelectSymbol={openDeepAnalysis}
            />
          )}
          {page === 'screener' && (
            <ScreenerPage
              market={market}
              refreshTick={refreshTick}
              glossary={glossary}
              onSelectSymbol={openDeepAnalysis}
            />
          )}
          {page === 'analysis' && (
            <DeepAnalysisPage
              symbol={selectedSymbol}
              availableSymbols={availableSymbols}
              onChangeSymbol={setSelectedSymbol}
              isDark={isDark}
              fxRate={meta?.usd_vnd_display_rate ?? 25400}
              glossary={glossary}
            />
          )}
          {page === 'macro' && <MacroPage refreshTick={refreshTick} />}
          {page === 'portfolio' && (
            <WatchlistPortfolioPage
              glossary={glossary}
              onSelectSymbol={openDeepAnalysis}
              onWatchlistChanged={loadBootstrap}
            />
          )}
          {page === 'radar' && (
            <DailyRadarPage
              market={market}
              refreshTick={refreshTick}
              onSelectSymbol={openDeepAnalysis}
            />
          )}
          {page === 'copilot' && <CopilotPage />}
        </main>
      </div>

      <GlossaryDrawer
        open={glossaryOpen}
        onClose={() => setGlossaryOpen(false)}
        glossary={glossary}
      />
    </div>
  );
}
