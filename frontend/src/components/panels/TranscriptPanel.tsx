import { useState } from 'react';
import { FiSend } from 'react-icons/fi';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';

export function TranscriptPanel() {
  const transcripts = useWhiteboardStore((s) => s.transcripts);
  const sendTranscriptText = useWhiteboardStore((s) => s.sendTranscriptText);
  const [text, setText] = useState('');

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    sendTranscriptText(text.trim());
    setText('');
  };

  return (
    <div className="flex h-full flex-col p-3">
      <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
        Canlı Transkript (Kim Ne Dedi)
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto pr-1">
        {transcripts.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-400">
            Konuşmaya başlayın veya aşağıdan bir cümle gönderin; diyagram otomatik çizilecek.
          </div>
        ) : (
          transcripts.map((t) => (
            <div key={t.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-sky-700">{t.userName}</span>
                <span className="text-slate-400">{t.timestamp}</span>
              </div>
              <p className="mt-1 text-sm text-slate-800">{t.text}</p>
            </div>
          ))
        )}
      </div>

      <form onSubmit={handleSend} className="mt-3 flex gap-2">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Cümle yaz ve Enter'a bas (canlı gönderir)..."
          className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none"
        />
        <button
          type="submit"
          className="inline-flex items-center justify-center rounded-lg bg-sky-600 px-3 py-2 text-white hover:bg-sky-500"
        >
          <FiSend className="h-4 w-4" />
        </button>
      </form>
    </div>
  );
}
