import { FiTrash2 } from 'react-icons/fi';
import type { NodeType } from '../../types/graph';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';

const NODE_TYPES: NodeType[] = ['start', 'process', 'decision', 'actor', 'note', 'end'];

export function SelectionInspector() {
  const mode = useWhiteboardStore((s) => s.mode);
  const lockOwner = useWhiteboardStore((s) => s.lockOwner);
  const currentUser = useWhiteboardStore((s) => s.currentUser);
  const rfNodes = useWhiteboardStore((s) => s.rfNodes);
  const rfEdges = useWhiteboardStore((s) => s.rfEdges);
  const selectedNodeId = useWhiteboardStore((s) => s.selectedNodeId);
  const selectedEdgeId = useWhiteboardStore((s) => s.selectedEdgeId);
  const updateNodeData = useWhiteboardStore((s) => s.updateNodeData);
  const deleteNode = useWhiteboardStore((s) => s.deleteNode);
  const updateEdgeData = useWhiteboardStore((s) => s.updateEdgeData);
  const deleteEdge = useWhiteboardStore((s) => s.deleteEdge);

  if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return null;

  const selectedNode = rfNodes.find((n) => n.id === selectedNodeId);
  const selectedEdge = rfEdges.find((e) => e.id === selectedEdgeId);

  if (!selectedNode && !selectedEdge) return null;

  return (
    <div className="absolute bottom-4 left-1/2 z-20 flex -translate-x-1/2 items-center gap-3 rounded-xl border border-slate-200 bg-white/95 px-4 py-2.5 shadow-lg backdrop-blur">
      {selectedNode && (
        <>
          <span className="text-xs font-semibold text-slate-500">Kutu:</span>
          <input
            value={String(selectedNode.data?.label ?? '')}
            onChange={(e) => updateNodeData(selectedNode.id, { label: e.target.value })}
            placeholder="Başlık"
            className="w-40 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
          />
          <input
            value={String(selectedNode.data?.description ?? '')}
            onChange={(e) => updateNodeData(selectedNode.id, { description: e.target.value })}
            placeholder="Açıklama (opsiyonel)"
            className="w-44 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
          />
          <select
            value={String(selectedNode.data?.nodeType ?? 'process')}
            onChange={(e) =>
              updateNodeData(selectedNode.id, { nodeType: e.target.value as NodeType })
            }
            className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800 focus:border-sky-500 focus:outline-none"
          >
            {NODE_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
          <button
            onClick={() => deleteNode(selectedNode.id)}
            className="inline-flex items-center gap-1 rounded-md bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100"
          >
            <FiTrash2 className="h-3.5 w-3.5" />
            Sil
          </button>
        </>
      )}

      {selectedEdge && (
        <>
          <span className="text-xs font-semibold text-slate-500">Bağlantı Etiketi:</span>
          <input
            value={String(selectedEdge.label ?? '')}
            onChange={(e) => updateEdgeData(selectedEdge.id, { label: e.target.value })}
            placeholder="Örn: Evet / Başarısızsa"
            className="w-48 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
          />
          <label className="flex items-center gap-1.5 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={Boolean(selectedEdge.animated)}
              onChange={(e) => updateEdgeData(selectedEdge.id, { animated: e.target.checked })}
            />
            Animasyonlu
          </label>
          <button
            onClick={() => deleteEdge(selectedEdge.id)}
            className="inline-flex items-center gap-1 rounded-md bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100"
          >
            <FiTrash2 className="h-3.5 w-3.5" />
            Sil
          </button>
        </>
      )}
    </div>
  );
}
