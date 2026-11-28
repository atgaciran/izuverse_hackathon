import { useState } from 'react';
import { FiCheckCircle, FiCopy, FiDownload, FiFileText, FiX } from 'react-icons/fi';
import { requestMeetingSummary } from '../../services/api';
import { downloadTextFile } from '../../utils/exportHelpers';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';

interface SummaryExportModalProps {
  open: boolean;
  onClose: () => void;
}

interface SummaryData {
  summary_md: string;
  action_items: Array<{ owner: string; task: string; priority?: string }>;
  mermaid_code?: string;
}

const PRIORITY_STYLES: Record<string, string> = {
  high: 'bg-rose-50 text-rose-700 border-rose-200',
  medium: 'bg-amber-50 text-amber-700 border-amber-200',
  low: 'bg-emerald-50 text-emerald-700 border-emerald-200',
};

export function SummaryExportModal({ open, onClose }: SummaryExportModalProps) {
  const sessionId = useWhiteboardStore((s) => s.sessionId);
  const roomCode = useWhiteboardStore((s) => s.roomCode);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<SummaryData | null>(null);
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const handleGenerate = async () => {
    if (!sessionId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await requestMeetingSummary(sessionId);
      setSummary(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Toplantı özeti oluşturulamadı.');
    } finally {
      setLoading(false);
    }
  };

  const buildMarkdown = () => {
    if (!summary) return '';
    const items =
      summary.action_items.length > 0
        ? summary.action_items
            .map(
              (a) =>
                `- **[${(a.priority ?? 'medium').toUpperCase()}] ${a.owner}:** ${a.task}`
            )
            .join('\n')
        : '- Eylem maddesi bulunmadı.';

    return `${summary.summary_md}\n\n## Eylem Maddeleri\n${items}\n`;
  };

  const handleDownload = () => {
    downloadTextFile(buildMarkdown(), `whiteboard-live-${roomCode || 'ozet'}.md`, 'text/markdown');
  };

  const handleCopy = () => {
    navigator.clipboard.writeText(buildMarkdown());
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-xs">
      <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-2xl border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <FiFileText className="h-5 w-5 text-sky-600" />
            <div>
              <h2 className="text-sm font-bold text-slate-900">Toplantı Özeti ve Eylem Maddeleri</h2>
              <p className="text-[11px] text-slate-500">Oda: {roomCode}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <FiX className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {!summary && !loading && (
            <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center">
              <p className="text-sm text-slate-700">
                Claude Sonnet 5.5 ile mevcut diyagram ve tüm konuşma geçmişinden toplantı özeti ve
                eylem listesi oluşturun.
              </p>
              <button
                onClick={handleGenerate}
                className="mt-4 inline-flex items-center gap-2 rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-500"
              >
                <FiFileText className="h-4 w-4" />
                Özet ve Eylem Listesi Oluştur
              </button>
            </div>
          )}

          {loading && (
            <div className="flex flex-col items-center justify-center gap-2 py-10 text-xs text-slate-500">
              <div className="h-6 w-6 animate-spin rounded-full border-2 border-sky-600 border-t-transparent" />
              <span>Yapay zekâ toplantı özetini ve eylem maddelerini hazırlıyor...</span>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          )}

          {summary && !loading && (
            <>
              <div>
                <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Özet
                </h3>
                <div className="whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs leading-relaxed text-slate-800">
                  {summary.summary_md}
                </div>
              </div>

              <div>
                <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Eylem Maddeleri ({summary.action_items.length})
                </h3>
                {summary.action_items.length === 0 ? (
                  <p className="text-xs text-slate-500">Eylem maddesi tespit edilmedi.</p>
                ) : (
                  <ul className="space-y-2">
                    {summary.action_items.map((item, idx) => {
                      const pKey = (item.priority ?? 'medium').toLowerCase();
                      const badgeStyle = PRIORITY_STYLES[pKey] ?? PRIORITY_STYLES.medium;
                      return (
                        <li
                          key={idx}
                          className="flex items-start justify-between gap-3 rounded-lg border border-slate-200 bg-white p-2.5 text-xs"
                        >
                          <div className="flex items-start gap-2">
                            <FiCheckCircle className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                            <div>
                              <span className="font-semibold text-slate-900">{item.owner}: </span>
                              <span className="text-slate-700">{item.task}</span>
                            </div>
                          </div>
                          <span
                            className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${badgeStyle}`}
                          >
                            {pKey}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3">
          {summary ? (
            <button
              onClick={handleGenerate}
              disabled={loading}
              className="text-xs font-medium text-sky-600 hover:text-sky-700 disabled:opacity-50"
            >
              Yeniden Oluştur
            </button>
          ) : (
            <span />
          )}

          <div className="flex items-center gap-2">
            {summary && (
              <>
                <button
                  onClick={handleCopy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  <FiCopy className="h-3.5 w-3.5" />
                  {copied ? 'Kopyalandı' : 'Kopyala'}
                </button>
                <button
                  onClick={handleDownload}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
                >
                  <FiDownload className="h-3.5 w-3.5" />
                  Markdown İndir
                </button>
              </>
            )}
            <button
              onClick={onClose}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              Kapat
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
