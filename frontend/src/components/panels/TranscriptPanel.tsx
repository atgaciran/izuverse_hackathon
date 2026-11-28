import { useState } from 'react';
import { FiSend } from 'react-icons/fi';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';

export function TranscriptPanel() {
  const transcripts = useWhiteboardStore((s) => s.transcripts);
  const currentUser = useWhiteboardStore((s) => s.currentUser);
  const addTranscript = useWhiteboardStore((s) => s.addTranscript);
  const [text, setText] = useState('');

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    addTranscript({
      id: `t_${Date.now()}`,
      userId: currentUser.userId,
      userName: currentUser.name,
      text: text.trim(),
      timestamp: new Date().toLocaleTimeString('tr-TR', { hour12: false }),
    });
    setText('');
  };

  return (
    <div className="flex h-full flex-col p-3">
      <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
        Canlı Transkript (Kim Ne Dedi)
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto pr-1">
        {transcripts.map((t) => (
          <div key={t.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-sky-700">{t.userName}</span>
              <span className="text-slate-400">{t.timestamp}</span>
            </div>
            <p className="mt-1 text-sm text-slate-800">{t.text}</p>
          </div>
        ))}
      </div>

      <form onSubmit={handleSend} className="mt-3 flex gap-2">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Test cümlesi yaz (fallback)..."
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
