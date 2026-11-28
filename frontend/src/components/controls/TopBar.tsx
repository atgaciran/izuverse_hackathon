import { useRef, useState } from 'react';
import {
  FiCopy,
  FiFileText,
  FiGrid,
  FiHeadphones,
  FiLogOut,
  FiMic,
  FiMicOff,
  FiPauseCircle,
  FiPlayCircle,
  FiRotateCcw,
  FiUsers,
} from 'react-icons/fi';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';
import { MicrophoneCapture } from '../../services/audioCapture';
import { SummaryExportModal } from '../panels/SummaryExportModal';

export function TopBar() {
  const roomCode = useWhiteboardStore((s) => s.roomCode);
  const version = useWhiteboardStore((s) => s.version);
  const mode = useWhiteboardStore((s) => s.mode);
  const lockOwner = useWhiteboardStore((s) => s.lockOwner);
  const currentUser = useWhiteboardStore((s) => s.currentUser);
  const participants = useWhiteboardStore((s) => s.participants);
  const wsStatus = useWhiteboardStore((s) => s.wsStatus);
  const livekitStatus = useWhiteboardStore((s) => s.livekitStatus);

  const startInterrupt = useWhiteboardStore((s) => s.startInterrupt);
  const commitAndResume = useWhiteboardStore((s) => s.commitAndResume);
  const cancelInterrupt = useWhiteboardStore((s) => s.cancelInterrupt);
  const reLayoutAll = useWhiteboardStore((s) => s.reLayoutAll);
  const undo = useWhiteboardStore((s) => s.undo);
  const leaveRoom = useWhiteboardStore((s) => s.leaveRoom);
  const sendAudioChunk = useWhiteboardStore((s) => s.sendAudioChunk);
  const sendTranscriptText = useWhiteboardStore((s) => s.sendTranscriptText);
  const setLiveKitMic = useWhiteboardStore((s) => s.setLiveKitMic);

  const [isRecording, setIsRecording] = useState(false);
  const [copied, setCopied] = useState(false);
  const [showParticipants, setShowParticipants] = useState(false);
  const [showSummary, setShowSummary] = useState(false);
  const micRef = useRef<MicrophoneCapture | null>(null);

  const isMyLock = mode === 'PAUSED_EDITING' && lockOwner?.userId === currentUser.userId;
  const isLockedByOther = mode === 'PAUSED_EDITING' && !isMyLock;

  const toggleMic = async () => {
    if (isRecording) {
      micRef.current?.stop();
      await setLiveKitMic(false);
      setIsRecording(false);
      return;
    }

    micRef.current = new MicrophoneCapture();
    await micRef.current.start({
      onTranscript: (text) => {
        sendTranscriptText(text);
      },
      onAudioChunk: (b64, mime, seq) => {
        sendAudioChunk(b64, mime, seq);
      },
      onError: (msg) => {
        alert(msg);
        setIsRecording(false);
      },
    });
    await setLiveKitMic(true);
    setIsRecording(true);
  };

  const handleCopyInvite = () => {
    const inviteUrl = `${window.location.origin}/?room=${encodeURIComponent(roomCode)}`;
    navigator.clipboard.writeText(inviteUrl);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <header className="flex h-14 items-center justify-between border-b border-slate-200 bg-white px-4 shadow-xs">
      <div className="flex items-center gap-2.5">
        <span className="text-base font-bold tracking-tight text-slate-900">Whiteboard-Live</span>

        {roomCode && (
          <button
            onClick={handleCopyInvite}
            title="Oda davet linkini kopyala"
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 text-xs font-mono font-medium text-sky-700 hover:bg-slate-200"
          >
            {roomCode}
            <FiCopy className="h-3 w-3" />
            {copied && <span className="font-sans text-[10px] text-emerald-700">Kopyalandı</span>}
          </button>
        )}

        <span
          title={`Graf sürümü #${version} (senkronizasyon ve geri alma için her değişiklikte artar)`}
          className="cursor-help text-xs font-medium text-slate-500"
        >
          v{version}
        </span>

        <span
          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
            wsStatus === 'connected'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
              : 'border-amber-200 bg-amber-50 text-amber-700'
          }`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              wsStatus === 'connected' ? 'bg-emerald-500' : 'bg-amber-500'
            }`}
          />
          {wsStatus === 'connected' ? 'Bağlı' : 'Bağlanıyor...'}
        </span>

        <span
          title={`LiveKit Ses Odası: ${livekitStatus}`}
          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
            livekitStatus === 'connected'
              ? 'border-sky-200 bg-sky-50 text-sky-700'
              : 'border-slate-200 bg-slate-50 text-slate-500'
          }`}
        >
          <FiHeadphones className="h-3 w-3" />
          {livekitStatus === 'connected' ? 'Ses Odası' : 'Ses Kapalı'}
        </span>

        <div className="relative">
          <button
            type="button"
            onClick={() => setShowParticipants((v) => !v)}
            className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
          >
            <FiUsers className="h-3 w-3 text-sky-600" />
            <span>{participants.length} Kişi</span>
          </button>

          {showParticipants && (
            <div className="absolute left-0 top-full z-40 mt-2 w-60 rounded-xl border border-slate-200 bg-white p-2.5 shadow-lg">
              <div className="mb-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Oturumdaki Katılımcılar ({participants.length})
              </div>
              <ul className="space-y-1">
                {participants.map((p) => {
                  const isMe = p.userId === currentUser.userId;
                  const isEditing =
                    mode === 'PAUSED_EDITING' && lockOwner?.userId === p.userId;
                  return (
                    <li
                      key={p.userId}
                      className="flex items-center justify-between rounded-lg px-2 py-1.5 text-xs hover:bg-slate-50"
                    >
                      <span className="inline-flex items-center gap-2 font-medium text-slate-800">
                        <span
                          className="h-2.5 w-2.5 rounded-full"
                          style={{ backgroundColor: p.color }}
                        />
                        {p.name}
                        {isMe && (
                          <span className="text-[10px] font-normal text-slate-400">(Sen)</span>
                        )}
                      </span>
                      {isEditing && (
                        <span className="rounded-full bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-700">
                          Düzenliyor
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>

        {mode === 'PAUSED_EDITING' && (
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
        ) : isMyLock ? (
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
        ) : (
          <button
            disabled={isLockedByOther}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-400"
          >
            <FiPauseCircle className="h-4 w-4" />
            {lockOwner?.name} Düzenliyor
          </button>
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

        <button
          onClick={() => setShowSummary(true)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-medium text-sky-700 hover:bg-sky-100"
          title="Toplantı Özeti ve Eylem Maddeleri"
        >
          <FiFileText className="h-4 w-4" />
          Özet
        </button>

        <button
          onClick={leaveRoom}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-500 hover:bg-rose-50 hover:text-rose-600"
          title="Odadan Çık"
        >
          <FiLogOut className="h-4 w-4" />
        </button>
      </div>

      <SummaryExportModal open={showSummary} onClose={() => setShowSummary(false)} />
    </header>
  );
}
