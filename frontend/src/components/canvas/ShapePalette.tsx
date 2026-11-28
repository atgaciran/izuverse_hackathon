import {
  FiCheckCircle,
  FiCpu,
  FiFileText,
  FiGitBranch,
  FiLock,
  FiPauseCircle,
  FiPlay,
  FiUser,
} from 'react-icons/fi';
import type { NodeType } from '../../types/graph';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';

const SHAPES: Array<{ type: NodeType; label: string; color: string; icon: React.ReactNode }> = [
  { type: 'start', label: 'Başlangıç', color: 'border-emerald-300 bg-emerald-50 text-emerald-800', icon: <FiPlay /> },
  { type: 'process', label: 'İşlem', color: 'border-sky-300 bg-sky-50 text-sky-800', icon: <FiCpu /> },
  { type: 'decision', label: 'Karar', color: 'border-amber-300 bg-amber-50 text-amber-800', icon: <FiGitBranch /> },
  { type: 'actor', label: 'Aktör', color: 'border-teal-300 bg-teal-50 text-teal-800', icon: <FiUser /> },
  { type: 'note', label: 'Not', color: 'border-slate-300 bg-slate-100 text-slate-800', icon: <FiFileText /> },
  { type: 'end', label: 'Bitiş', color: 'border-rose-300 bg-rose-50 text-rose-800', icon: <FiCheckCircle /> },
];

export function ShapePalette() {
  const mode = useWhiteboardStore((s) => s.mode);
  const lockOwner = useWhiteboardStore((s) => s.lockOwner);
  const currentUser = useWhiteboardStore((s) => s.currentUser);
  const addNodeAt = useWhiteboardStore((s) => s.addNodeAt);
  const startInterrupt = useWhiteboardStore((s) => s.startInterrupt);
  const isEditing = mode === 'PAUSED_EDITING' && lockOwner?.userId === currentUser.userId;
  const isLockedByOther = mode === 'PAUSED_EDITING' && !isEditing;

  const onDragStart = (event: React.DragEvent, nodeType: NodeType) => {
    if (!isEditing) {
      event.preventDefault();
      return;
    }
    event.dataTransfer.setData('application/whiteboard-node-type', nodeType);
    event.dataTransfer.effectAllowed = 'move';
  };

  return (
    <aside className="flex w-44 flex-col gap-2 border-r border-slate-200 bg-white p-3">
      <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-500">
        <span>Şekiller</span>
        {!isEditing && <FiLock className="h-3.5 w-3.5 text-slate-400" />}
      </div>

      {!isEditing && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-800">
          {isLockedByOther ? (
            <span>Şu an {lockOwner?.name} düzenliyor. Bitirmesini bekleyin.</span>
          ) : (
            <>
              Düğüm ve bağlantı eklemek için Interrupt moduna geç.
              <button
                onClick={startInterrupt}
                className="mt-2 flex w-full items-center justify-center gap-1 rounded-md bg-amber-500 px-2 py-1 text-[11px] font-semibold text-white hover:bg-amber-600"
              >
                <FiPauseCircle className="h-3.5 w-3.5" />
                Interrupt Başlat
              </button>
            </>
          )}
        </div>
      )}

      <div className={`flex flex-col gap-2 ${!isEditing ? 'pointer-events-none opacity-45' : ''}`}>
        {SHAPES.map((shape) => (
          <button
            key={shape.type}
            disabled={!isEditing}
            draggable={isEditing}
            onDragStart={(e) => onDragStart(e, shape.type)}
            onClick={() => addNodeAt(shape.type)}
            className={`flex cursor-grab items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium shadow-2xs transition hover:shadow-sm active:cursor-grabbing ${shape.color}`}
          >
            <span className="text-sm">{shape.icon}</span>
            <span>{shape.label}</span>
          </button>
        ))}
      </div>

      {isEditing && (
        <div className="mt-auto rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] leading-relaxed text-slate-600">
          <p className="font-semibold text-slate-800">Düzenleme Aktif</p>
          <ul className="mt-1 list-disc space-y-1 pl-3.5">
            <li>Şekli sürükle veya tıkla</li>
            <li>Mavi noktalardan ok çek</li>
            <li>Metin için çift tıkla</li>
            <li>Silmek için seç + Delete</li>
          </ul>
        </div>
      )}
    </aside>
  );
}
