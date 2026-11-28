import { useState } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import {
  FiCheckCircle,
  FiCpu,
  FiFileText,
  FiGitBranch,
  FiPlay,
  FiUser,
} from 'react-icons/fi';
import type { NodeType } from '../../types/graph';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';

interface CustomNodeData {
  nodeType: NodeType;
  label: string;
  description?: string;
  pinned?: boolean;
}

const NODE_STYLES: Record<NodeType, { border: string; badge: string; icon: React.ReactNode }> = {
  start: {
    border: 'border-emerald-300 bg-emerald-50/90',
    badge: 'text-emerald-700',
    icon: <FiPlay className="h-3.5 w-3.5" />,
  },
  process: {
    border: 'border-sky-300 bg-white',
    badge: 'text-sky-700',
    icon: <FiCpu className="h-3.5 w-3.5" />,
  },
  decision: {
    border: 'border-amber-300 bg-amber-50/90',
    badge: 'text-amber-700',
    icon: <FiGitBranch className="h-3.5 w-3.5" />,
  },
  actor: {
    border: 'border-teal-300 bg-teal-50/90',
    badge: 'text-teal-700',
    icon: <FiUser className="h-3.5 w-3.5" />,
  },
  note: {
    border: 'border-slate-300 bg-slate-100/90',
    badge: 'text-slate-700',
    icon: <FiFileText className="h-3.5 w-3.5" />,
  },
  end: {
    border: 'border-rose-300 bg-rose-50/90',
    badge: 'text-rose-700',
    icon: <FiCheckCircle className="h-3.5 w-3.5" />,
  },
};

export function WhiteboardNode({ id, data, selected }: NodeProps) {
  const nodeData = data as unknown as CustomNodeData;
  const style = NODE_STYLES[nodeData.nodeType] ?? NODE_STYLES.process;
  const mode = useWhiteboardStore((s) => s.mode);
  const lockOwner = useWhiteboardStore((s) => s.lockOwner);
  const currentUser = useWhiteboardStore((s) => s.currentUser);
  const updateNodeData = useWhiteboardStore((s) => s.updateNodeData);
  const isEditing = mode === 'PAUSED_EDITING' && lockOwner?.userId === currentUser.userId;

  const [editing, setEditing] = useState(false);
  const [draftLabel, setDraftLabel] = useState(nodeData.label);

  const commitLabel = () => {
    setEditing(false);
    const trimmed = draftLabel.trim();
    if (trimmed && trimmed !== nodeData.label) {
      updateNodeData(id, { label: trimmed });
    } else {
      setDraftLabel(nodeData.label);
    }
  };

  return (
    <div
      onDoubleClick={(e) => {
        if (!isEditing) return;
        e.stopPropagation();
        setDraftLabel(nodeData.label);
        setEditing(true);
      }}
      className={`min-w-[200px] max-w-[250px] rounded-xl border px-3.5 py-2.5 shadow-sm transition-all ${style.border} ${
        isEditing ? 'hover:shadow-md' : ''
      } ${selected && isEditing ? 'ring-2 ring-sky-500 ring-offset-1' : ''}`}
    >
      <Handle
        type="target"
        position={Position.Top}
        isConnectable={isEditing}
        className={`!h-3 !w-3 !border-2 !border-white ${isEditing ? '!bg-sky-500' : '!bg-slate-300'}`}
      />
      <Handle
        type="target"
        id="left"
        position={Position.Left}
        isConnectable={isEditing}
        className={`!h-2.5 !w-2.5 !border-2 !border-white ${isEditing ? '!bg-slate-400' : '!opacity-0'}`}
      />

      <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider">
        <span className={`inline-flex items-center gap-1 font-semibold ${style.badge}`}>
          {style.icon}
          {nodeData.nodeType}
        </span>
      </div>

      {editing && isEditing ? (
        <input
          autoFocus
          value={draftLabel}
          onChange={(e) => setDraftLabel(e.target.value)}
          onBlur={commitLabel}
          onKeyDown={(e) => {
            if (e.key === 'Enter') commitLabel();
            if (e.key === 'Escape') {
              setDraftLabel(nodeData.label);
              setEditing(false);
            }
          }}
          className="nodrag mt-1.5 w-full rounded border border-sky-400 bg-white px-1.5 py-0.5 text-sm font-semibold text-slate-900 focus:outline-none"
        />
      ) : (
        <div
          className={`mt-1.5 text-sm font-semibold text-slate-900 ${isEditing ? 'cursor-text' : ''}`}
          title={isEditing ? 'Düzenlemek için çift tıkla' : undefined}
        >
          {nodeData.label}
        </div>
      )}

      {nodeData.description && (
        <p className="mt-1 text-xs text-slate-600">{nodeData.description}</p>
      )}

      <Handle
        type="source"
        position={Position.Bottom}
        isConnectable={isEditing}
        className={`!h-3 !w-3 !border-2 !border-white ${isEditing ? '!bg-sky-500' : '!bg-slate-300'}`}
      />
      <Handle
        type="source"
        id="right"
        position={Position.Right}
        isConnectable={isEditing}
        className={`!h-2.5 !w-2.5 !border-2 !border-white ${isEditing ? '!bg-slate-400' : '!opacity-0'}`}
      />
    </div>
  );
}

export const nodeTypes = {
  whiteboardNode: WhiteboardNode,
};
