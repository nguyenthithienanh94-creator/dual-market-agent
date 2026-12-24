import React, { useState } from 'react';
import { HelpCircle, X, BookOpen } from 'lucide-react';
import type { GlossaryTerm } from '../lib/api';

interface TooltipProps {
  termKey: string;
  glossary: Record<string, GlossaryTerm>;
  label?: string;
}

export const GlossaryTooltip: React.FC<TooltipProps> = ({ termKey, glossary, label }) => {
  const [open, setOpen] = useState(false);
  const entry = glossary[termKey];
  if (!entry) return label ? <span>{label}</span> : null;

  return (
    <span className="relative inline-flex items-center gap-1">
      {label && <span>{label}</span>}
      <button
        type="button"
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        aria-label={`Giải thích ${entry.title}`}
        className="text-terminal-muted hover:text-blue-400 transition-colors focus:outline-none"
      >
        <HelpCircle className="w-3.5 h-3.5" />
      </button>
      {open && (
        <div className="absolute left-0 top-6 z-50 w-72 p-3 rounded-lg bg-slate-900 text-slate-100 border border-slate-700 shadow-xl text-left text-xs leading-relaxed pointer-events-none">
          <div className="font-semibold text-blue-300 mb-1">{entry.title}</div>
          <p className="text-slate-200 mb-1.5">{entry.short}</p>
          <p className="text-slate-400 mb-1.5">{entry.detail}</p>
          <div className="text-[11px] text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded px-2 py-1">
            Ví dụ: {entry.example}
          </div>
        </div>
      )}
    </span>
  );
};

interface DrawerProps {
  open: boolean;
  onClose: () => void;
  glossary: Record<string, GlossaryTerm>;
}

export const GlossaryDrawer: React.FC<DrawerProps> = ({ open, onClose, glossary }) => {
  const [q, setQ] = useState('');
  if (!open) return null;

  const entries = Object.entries(glossary).filter(([, v]) => {
    const query = q.trim().toLowerCase();
    if (!query) return true;
    return (
      v.title.toLowerCase().includes(query) ||
      v.short.toLowerCase().includes(query) ||
      v.detail.toLowerCase().includes(query)
    );
  });

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-lg bg-terminal-surface border-l border-terminal-border h-full flex flex-col shadow-2xl">
        <div className="flex items-center justify-between px-5 py-4 border-b border-terminal-border">
          <div className="flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-blue-400" />
            <div>
              <h2 className="font-semibold text-sm">Learning Center & Từ điển tài chính</h2>
              <p className="text-xs text-terminal-muted">Giải thích thuật ngữ dễ hiểu kèm ví dụ thực tế</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-terminal-elevated text-terminal-muted"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 border-b border-terminal-border">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Tìm thuật ngữ (P/E, ROE, RSI, Bollinger, HHI...)"
            className="w-full px-3 py-2 text-xs rounded-lg bg-terminal-bg border border-terminal-border focus:outline-none focus:border-blue-500"
          />
        </div>
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {entries.map(([key, term]) => (
            <div key={key} className="p-3.5 rounded-lg bg-terminal-bg border border-terminal-border">
              <div className="font-semibold text-xs text-blue-400 mb-1">{term.title}</div>
              <p className="text-xs font-medium mb-1">{term.short}</p>
              <p className="text-xs text-terminal-muted mb-2 leading-relaxed">{term.detail}</p>
              <div className="text-[11px] text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 rounded px-2.5 py-1.5">
                Ví dụ: {term.example}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
