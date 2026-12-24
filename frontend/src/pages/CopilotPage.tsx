import React, { useState } from 'react';
import { Bot, Send, ShieldAlert, GraduationCap, Microscope } from 'lucide-react';
import { api } from '../lib/api';

type Mode = 'research' | 'beginner' | 'challenge';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  mode?: Mode;
  producer?: string;
}

const QUICK_PROMPTS: { label: string; q: string; mode: Mode }[] = [
  { label: 'Phân tích FPT', q: 'Phân tích toàn diện cổ phiếu FPT theo dữ liệu hiện có.', mode: 'research' },
  { label: 'So sánh FPT và MWG', q: 'So sánh FPT và MWG về cơ bản, kỹ thuật và rủi ro.', mode: 'research' },
  { label: 'Giải thích P/E & P/B', q: 'Giải thích P/E và P/B cho người mới kèm ví dụ.', mode: 'beginner' },
  { label: 'Phản biện HPG', q: 'Những rủi ro nào tôi chưa chú ý ở HPG và điều kiện nào khiến luận điểm sai?', mode: 'challenge' },
  { label: 'So sánh VOO và QQQ', q: 'So sánh ETF VOO và QQQ về chi phí, định giá và rủi ro.', mode: 'research' },
];

const renderInline = (text: string): React.ReactNode => {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`|_[^_]+_)/g);
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={i} className="font-semibold text-terminal-text">{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code key={i} className="px-1 py-0.5 rounded bg-terminal-elevated font-mono text-[11px] text-blue-400">
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith('_') && part.endsWith('_') && part.length > 2) {
      return <em key={i} className="italic text-terminal-muted">{part.slice(1, -1)}</em>;
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
};

const renderFormattedMarkdown = (content: string) => {
  return content.split('\n').map((line, i) => {
    const trimmed = line.trim();
    if (!trimmed) return <div key={i} className="h-1.5" />;
    if (trimmed.startsWith('### ')) {
      return (
        <div key={i} className="font-semibold text-blue-400 text-xs mt-2 mb-1">
          {renderInline(trimmed.slice(4))}
        </div>
      );
    }
    if (trimmed.startsWith('- ')) {
      return (
        <div key={i} className="flex items-start gap-1.5 pl-1 my-0.5">
          <span className="w-1.5 h-1.5 rounded-full bg-blue-400 mt-1.5 shrink-0" />
          <span>{renderInline(trimmed.slice(2))}</span>
        </div>
      );
    }
    return (
      <p key={i} className="my-0.5">
        {renderInline(trimmed)}
      </p>
    );
  });
};

export const CopilotPage: React.FC = () => {
  const [mode, setMode] = useState<Mode>('research');
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [messages, setMessages] = useState<Message[]>([
    {
      role: 'assistant',
      mode: 'research',
      producer: 'system',
      content:
        'Xin chào! Chọn 1 trong 3 chế độ ở trên (**Research Mode**, **Beginner Mode**, **Challenge Mode**) và đặt câu hỏi về bất kỳ mã nào trong watchlist hoặc bối cảnh vĩ mô. Mọi số liệu đều lấy trực tiếp từ Python Engine — tuyệt đối không bịa số.',
    },
  ]);

  const sendQuestion = async (q: string, chosenMode: Mode = mode) => {
    const trimmed = q.trim();
    if (!trimmed || sending) return;
    setMessages((prev) => [...prev, { role: 'user', content: trimmed, mode: chosenMode }]);
    setInput('');
    setSending(true);
    try {
      const res = await api.copilotChat(trimmed, chosenMode);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: res.answer,
          mode: chosenMode,
          producer: res.producer,
        },
      ]);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Không thể xử lý câu hỏi: ${err.message}`,
          producer: 'error',
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="flex flex-col h-[calc(100vh-145px)] min-h-[540px] terminal-card overflow-hidden">
      {/* Mode selector header */}
      <div className="p-4 border-b border-terminal-border flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Bot className="w-5 h-5 text-blue-400" />
          <div>
            <h2 className="text-sm font-semibold">AI Research Copilot</h2>
            <p className="text-[11px] text-terminal-muted">
              Phân tách rõ Facts · Analysis · Assumptions — chỉ đọc JSON tính sẵn từ Python Engine
            </p>
          </div>
        </div>
        <div className="inline-flex rounded-lg border border-terminal-border p-1 bg-terminal-bg text-xs">
          <button
            onClick={() => setMode('research')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md font-medium ${
              mode === 'research' ? 'bg-blue-600 text-white' : 'text-terminal-muted'
            }`}
          >
            <Microscope className="w-3.5 h-3.5" /> Research
          </button>
          <button
            onClick={() => setMode('beginner')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md font-medium ${
              mode === 'beginner' ? 'bg-emerald-600 text-white' : 'text-terminal-muted'
            }`}
          >
            <GraduationCap className="w-3.5 h-3.5" /> Beginner
          </button>
          <button
            onClick={() => setMode('challenge')}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md font-medium ${
              mode === 'challenge' ? 'bg-rose-600 text-white' : 'text-terminal-muted'
            }`}
          >
            <ShieldAlert className="w-3.5 h-3.5" /> Challenge
          </button>
        </div>
      </div>

      {/* Quick prompts */}
      <div className="px-4 py-2.5 border-b border-terminal-border flex flex-wrap gap-1.5 bg-terminal-bg/40">
        {QUICK_PROMPTS.map((qp) => (
          <button
            key={qp.label}
            onClick={() => {
              setMode(qp.mode);
              sendQuestion(qp.q, qp.mode);
            }}
            className="px-2.5 py-1 text-[11px] rounded-full border border-terminal-border hover:border-blue-500 hover:text-blue-400 transition-colors"
          >
            {qp.label}
          </button>
        ))}
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            <div
              className={`max-w-3xl rounded-xl px-4 py-3 text-xs leading-relaxed ${
                m.role === 'user'
                  ? 'bg-blue-600 text-white whitespace-pre-wrap'
                  : 'bg-terminal-bg border border-terminal-border'
              }`}
            >
              {m.role === 'user' ? m.content : renderFormattedMarkdown(m.content)}
              {m.producer && m.producer !== 'system' && (
                <div className="mt-2 pt-1.5 border-t border-terminal-border/60 text-[10px] font-mono text-terminal-muted">
                  Mode: {m.mode} · Producer: {m.producer}
                </div>
              )}
            </div>
          </div>
        ))}
        {sending && (
          <div className="text-xs text-terminal-muted animate-pulse">
            AI Copilot đang tổng hợp dữ liệu thực từ Python Engine...
          </div>
        )}
      </div>

      {/* Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendQuestion(input, mode);
        }}
        className="p-3 border-t border-terminal-border flex items-center gap-2"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Hỏi về mã trong watchlist (vd: Vì sao VCB hạ độ tin cậy? Rủi ro ở NVDA là gì?)..."
          className="flex-1 px-3 py-2 text-xs rounded-lg bg-terminal-bg border border-terminal-border focus:outline-none focus:border-blue-500"
        />
        <button
          type="submit"
          disabled={sending}
          className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white"
        >
          <Send className="w-3.5 h-3.5" /> Gửi
        </button>
      </form>
    </div>
  );
};
