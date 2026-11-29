import { useMemo, useRef, useState } from 'react';
import { FiAlertTriangle, FiDownload, FiMessageSquare, FiUserPlus, FiX } from 'react-icons/fi';
import { WhiteboardCanvas } from './components/canvas/WhiteboardCanvas';
import { ShapePalette } from './components/canvas/ShapePalette';
import { TopBar } from './components/controls/TopBar';
import { JoinSessionModal } from './components/controls/JoinSessionModal';
import { TranscriptPanel } from './components/panels/TranscriptPanel';
import { ExportPanel } from './components/panels/ExportPanel';
import { useWhiteboardStore } from './store/useWhiteboardStore';

type RightTab = 'transcript' | 'export';

export function App() {
  const [activeTab, setActiveTab] = useState<RightTab>('transcript');
  const canvasRef = useRef<HTMLDivElement | null>(null);

  const joined = useWhiteboardStore((s) => s.joined);
  const joinRoom = useWhiteboardStore((s) => s.joinRoom);
  const lastError = useWhiteboardStore((s) => s.lastError);
  const clearError = useWhiteboardStore((s) => s.clearError);
  const notifications = useWhiteboardStore((s) => s.notifications);
  const dismissNotification = useWhiteboardStore((s) => s.dismissNotification);

  const initialRoomCode = useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    return (params.get('room') ?? '').trim().toUpperCase();
  }, []);

  return (
    <div className="flex h-screen w-screen flex-col bg-slate-50 text-slate-900">
      {!joined && (
        <JoinSessionModal initialRoomCode={initialRoomCode} onJoined={joinRoom} />
      )}

      <TopBar />

      {lastError && (
        <div className="flex items-center justify-between border-b border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700">
          <span className="inline-flex items-center gap-2 font-medium">
            <FiAlertTriangle className="h-4 w-4" />
            {lastError}
          </span>
          <button onClick={clearError} className="rounded p-0.5 hover:bg-rose-100">
            <FiX className="h-4 w-4" />
          </button>
        </div>
      )}

      {notifications.length > 0 && (
        <div className="pointer-events-none fixed right-4 top-16 z-40 flex flex-col gap-2">
          {notifications.map((n) => (
            <div
              key={n.id}
              className="pointer-events-auto flex items-center gap-2 rounded-xl border border-emerald-200 bg-white/95 px-3.5 py-2 text-xs font-medium text-slate-800 shadow-lg backdrop-blur"
            >
              <FiUserPlus className="h-4 w-4 text-emerald-600" />
              <span>{n.message}</span>
              <button
                onClick={() => dismissNotification(n.id)}
                className="ml-1 rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              >
                <FiX className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="flex flex-1 overflow-hidden">
        <ShapePalette />

        <main className="relative flex-1">
          <WhiteboardCanvas canvasRef={canvasRef} />
        </main>

        <aside className="flex w-96 flex-col border-l border-slate-200 bg-white">
          <div className="grid grid-cols-2 border-b border-slate-200 text-xs font-medium">
            <button
              onClick={() => setActiveTab('transcript')}
              className={`flex items-center justify-center gap-1.5 py-2.5 ${activeTab === 'transcript'
                  ? 'border-b-2 border-sky-600 text-sky-700'
                  : 'text-slate-500 hover:text-slate-800'
                }`}
            >
              <FiMessageSquare className="h-3.5 w-3.5" />
              Transkript
            </button>
            <button
              onClick={() => setActiveTab('export')}
              className={`flex items-center justify-center gap-1.5 py-2.5 ${activeTab === 'export'
                  ? 'border-b-2 border-sky-600 text-sky-700'
                  : 'text-slate-500 hover:text-slate-800'
                }`}
            >
              <FiDownload className="h-3.5 w-3.5" />
              Dışa Aktar
            </button>
          </div>

          <div className="flex-1 overflow-hidden">
            {activeTab === 'transcript' && <TranscriptPanel />}
            {activeTab === 'export' && <ExportPanel canvasRef={canvasRef} />}
          </div>
        </aside>
      </div>
    </div>
  );
}

export default App;
