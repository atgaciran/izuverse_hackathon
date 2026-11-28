import { useRef, useState } from 'react';
import {
  FiGrid,
  FiMic,
  FiMicOff,
  FiPauseCircle,
  FiPlayCircle,
  FiRotateCcw,
} from 'react-icons/fi';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';
import { MicrophoneCapture } from '../../services/audioCapture';

export function TopBar() {
  const sessionId = useWhiteboardStore((s) => s.sessionId);
  const version = useWhiteboardStore((s) => s.version);
  const mode = useWhiteboardStore((s) => s.mode);
  const lockOwner = useWhiteboardStore((s) => s.lockOwner);
  const startInterrupt = useWhiteboardStore((s) => s.startInterrupt);
  const commitAndResume = useWhiteboardStore((s) => s.commitAndResume);
  const cancelInterrupt = useWhiteboardStore((s) => s.cancelInterrupt);
  const reLayoutAll = useWhiteboardStore((s) => s.reLayoutAll);
  const undo = useWhiteboardStore((s) => s.undo);

  const [isRecording, setIsRecording] = useState(false);
  const micRef = useRef<MicrophoneCapture | null>(null);

  const toggleMic = async () => {
    if (isRecording) {
      micRef.current?.stop();
      setIsRecording(false);
      return;
    }

    micRef.current = new MicrophoneCapture();
    await micRef.current.start({
      onAudioChunk: (_b64, _mime, seq) => {
        console.debug('Audio chunk captured:', seq);
      },
      onError: (msg) => {
        alert(msg);
        setIsRecording(false);
      },
    });
    setIsRecording(true);
  };

  return (
    <header className="flex h-14 items-center justify-between border-b border-slate-200 bg-white px-4 shadow-xs">
      <div className="flex items-center gap-3">
        <span className="text-base font-bold tracking-tight text-slate-900">Whiteboard-Live</span>
        <span className="rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 text-xs font-mono font-medium text-sky-700">
          Oda: {sessionId}
        </span>
        <span className="text-xs font-medium text-slate-500">v{version}</span>

        {mode === 'LIVE' ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            CANLI (AI Aktif)
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-700">
            <span className="h-2 w-2 rounded-full bg-amber-500" />
            INTERRUPT ({lockOwner?.name} düzenliyor)
          </span>
        )}
      </div>

      <div className="flex items-center gap-2">
        <button
          onClick={toggleMic}
          className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
            isRecording
              ? 'bg-rose-600 text-white hover:bg-rose-500'
              : 'border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
          }`}
        >
          {isRecording ? <FiMicOff className="h-4 w-4" /> : <FiMic className="h-4 w-4" />}
          {isRecording ? 'Mikrofonu Kapat' : 'Mikrofonu Aç'}
        </button>

        {mode === 'LIVE' ? (
          <button
            onClick={startInterrupt}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100"
          >
            <FiPauseCircle className="h-4 w-4" />
            Interrupt (Düzenle)
          </button>
        ) : (
          <div className="flex items-center gap-1.5">
            <button
              onClick={cancelInterrupt}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-200"
            >
              İptal
            </button>
            <button
              onClick={commitAndResume}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
            >
              <FiPlayCircle className="h-4 w-4" />
              Kaydet ve Devam Et
            </button>
          </div>
        )}

        <button
          onClick={() => reLayoutAll('TB')}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          title="Dagre ile Otomatik Hizala"
        >
          <FiGrid className="h-4 w-4" />
          Hizala
        </button>

        <button
          onClick={undo}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          title="Geri Al"
        >
          <FiRotateCcw className="h-4 w-4" />
          Geri Al
        </button>
      </div>
    </header>
  );
}
