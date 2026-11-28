import { useRef, useState } from 'react';
import { FiDownload, FiMessageSquare } from 'react-icons/fi';
import { WhiteboardCanvas } from './components/canvas/WhiteboardCanvas';
import { ShapePalette } from './components/canvas/ShapePalette';
import { TopBar } from './components/controls/TopBar';
import { TranscriptPanel } from './components/panels/TranscriptPanel';
import { ExportPanel } from './components/panels/ExportPanel';

type RightTab = 'transcript' | 'export';

export function App() {
  const [activeTab, setActiveTab] = useState<RightTab>('transcript');
  const canvasRef = useRef<HTMLDivElement | null>(null);

  return (
    <div className="flex h-screen w-screen flex-col bg-slate-50 text-slate-900">
      <TopBar />

      <div className="flex flex-1 overflow-hidden">
        <ShapePalette />

        <main className="relative flex-1">
          <WhiteboardCanvas canvasRef={canvasRef} />
        </main>

        <aside className="flex w-96 flex-col border-l border-slate-200 bg-white">
          <div className="grid grid-cols-2 border-b border-slate-200 text-xs font-medium">
            <button
              onClick={() => setActiveTab('transcript')}
              className={`flex items-center justify-center gap-1.5 py-2.5 ${
                activeTab === 'transcript'
                  ? 'border-b-2 border-sky-600 text-sky-700'
                  : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              <FiMessageSquare className="h-3.5 w-3.5" />
              Transkript
            </button>
            <button
              onClick={() => setActiveTab('export')}
              className={`flex items-center justify-center gap-1.5 py-2.5 ${
                activeTab === 'export'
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
