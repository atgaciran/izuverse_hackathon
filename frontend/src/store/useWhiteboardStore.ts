import { create } from 'zustand';
import {
  addEdge,
  applyEdgeChanges,
  applyNodeChanges,
  MarkerType,
  type Connection,
  type Edge,
  type EdgeChange,
  type Node,
  type NodeChange,
} from '@xyflow/react';
import type {
  GraphEdge,
  GraphNode,
  GraphState,
  NodeType,
  Participant,
  PatchOp,
  SessionMode,
  TranscriptEntry,
} from '../types/graph';
import { applyDagreLayout } from '../utils/layoutDagre';
import { applyPatchOps } from '../utils/patchApplier';

const INITIAL_NODES: GraphNode[] = [
  {
    id: 'n_start',
    type: 'start',
    label: 'Kullanıcı Girişi',
    speaker: { userId: 'u1', name: 'Tolga', color: '#0284c7', timestamp: '14:00:02' },
  },
  {
    id: 'n_cart',
    type: 'process',
    label: 'Sepet Onayı',
    speaker: { userId: 'u2', name: 'Özge', color: '#059669', timestamp: '14:00:08' },
  },
  {
    id: 'n_payment',
    type: 'decision',
    label: 'Ödeme Başarılı mı?',
    speaker: { userId: 'u2', name: 'Özge', color: '#059669', timestamp: '14:00:14' },
  },
];

const INITIAL_EDGES: GraphEdge[] = [
  { id: 'e_1', source: 'n_start', target: 'n_cart', animated: true },
  { id: 'e_2', source: 'n_cart', target: 'n_payment', animated: true },
];

const DEFAULT_LABELS: Record<NodeType, string> = {
  start: 'Başlangıç',
  process: 'Yeni Adım',
  decision: 'Karar Noktası?',
  actor: 'Aktör / Kullanıcı',
  note: 'Not',
  end: 'Bitiş',
};

export function toReactFlowNodes(graphNodes: GraphNode[]): Node[] {
  return graphNodes.map((n) => ({
    id: n.id,
    type: 'whiteboardNode',
    position: n.position ?? { x: 0, y: 0 },
    data: {
      nodeType: n.type,
      label: n.label,
      description: n.description,
      speaker: n.speaker,
      pinned: n.pinned ?? false,
    },
  }));
}

export function toReactFlowEdges(graphEdges: GraphEdge[]): Edge[] {
  return graphEdges.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    label: e.label,
    animated: e.animated ?? false,
    markerEnd: { type: MarkerType.ArrowClosed, color: '#64748b' },
    style: { stroke: '#64748b', strokeWidth: 1.8 },
    labelStyle: { fill: '#0f172a', fontWeight: 600, fontSize: 12 },
    labelBgStyle: { fill: '#ffffff', fillOpacity: 0.9 },
  }));
}

export function fromReactFlow(nodes: Node[], edges: Edge[]): { nodes: GraphNode[]; edges: GraphEdge[] } {
  return {
    nodes: nodes.map((n) => ({
      id: n.id,
      type: (n.data?.nodeType as GraphNode['type']) ?? 'process',
      label: String(n.data?.label ?? n.id),
      description: n.data?.description ? String(n.data.description) : undefined,
      speaker: n.data?.speaker as GraphNode['speaker'],
      position: n.position,
      pinned: Boolean(n.data?.pinned),
    })),
    edges: edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: e.label ? String(e.label) : undefined,
      animated: Boolean(e.animated),
    })),
  };
}

interface WhiteboardStore {
  sessionId: string;
  version: number;
  mode: SessionMode;
  lockOwner: { userId: string; name: string } | null;
  currentUser: Participant;
  participants: Participant[];
  rfNodes: Node[];
  rfEdges: Edge[];
  selectedNodeId: string | null;
  selectedEdgeId: string | null;
  transcripts: TranscriptEntry[];
  history: Array<{ nodes: Node[]; edges: Edge[]; version: number }>;

  onNodesChange: (changes: NodeChange[]) => void;
  onEdgesChange: (changes: EdgeChange[]) => void;
  onConnect: (connection: Connection) => void;
  setSelection: (nodeId: string | null, edgeId: string | null) => void;

  addNodeAt: (type: NodeType, position?: { x: number; y: number }) => void;
  updateNodeData: (
    nodeId: string,
    patch: { label?: string; description?: string; nodeType?: NodeType }
  ) => void;
  deleteNode: (nodeId: string) => void;
  updateEdgeData: (edgeId: string, patch: { label?: string; animated?: boolean }) => void;
  deleteEdge: (edgeId: string) => void;

  startInterrupt: () => void;
  commitAndResume: () => void;
  resumeWithGraph: (nodes: GraphNode[], edges: GraphEdge[]) => void;
  cancelInterrupt: () => void;
  applyIncomingPatch: (ops: PatchOp[], nextVersion: number) => void;
  syncFromServer: (state: GraphState, participants: Participant[], transcripts: TranscriptEntry[]) => void;
  addTranscript: (entry: TranscriptEntry) => void;
  reLayoutAll: (direction?: 'TB' | 'LR') => void;
  undo: () => void;
  exportGraphState: () => GraphState;
}

const initialRfEdges = toReactFlowEdges(INITIAL_EDGES);
const initialRfNodes = applyDagreLayout(toReactFlowNodes(INITIAL_NODES), initialRfEdges, 'TB', false);

export const useWhiteboardStore = create<WhiteboardStore>((set, get) => ({
  sessionId: 'WB-DEMO',
  version: 1,
  mode: 'LIVE',
  lockOwner: null,
  currentUser: { userId: 'u1', name: 'Tolga', color: '#0284c7' },
  participants: [
    { userId: 'u1', name: 'Tolga', color: '#0284c7' },
    { userId: 'u2', name: 'Özge', color: '#059669' },
  ],
  rfNodes: initialRfNodes,
  rfEdges: initialRfEdges,
  selectedNodeId: null,
  selectedEdgeId: null,
  transcripts: [
    {
      id: 't1',
      userId: 'u1',
      userName: 'Tolga',
      text: 'Kullanıcı giriş yaptıktan sonra sepet onayına geçsin.',
      timestamp: '14:00:02',
    },
    {
      id: 't2',
      userId: 'u2',
      userName: 'Özge',
      text: 'Sonra ödeme başarılı mı diye kontrol edelim.',
      timestamp: '14:00:14',
    },
  ],
  history: [],

  onNodesChange: (changes) => {
    if (get().mode !== 'PAUSED_EDITING') {
      // LIVE modda yalnızca boyut ölçümü (dimensions) gibi iç değişikliklere izin ver
      const safeChanges = changes.filter((c) => c.type === 'dimensions');
      if (safeChanges.length > 0) {
        set({ rfNodes: applyNodeChanges(safeChanges, get().rfNodes) });
      }
      return;
    }

    const updated = applyNodeChanges(changes, get().rfNodes).map((node) => {
      const dragged = changes.some((c) => c.type === 'position' && c.id === node.id && c.dragging);
      return dragged ? { ...node, data: { ...node.data, pinned: true } } : node;
    });
    set({ rfNodes: updated });
  },

  onEdgesChange: (changes) => {
    if (get().mode !== 'PAUSED_EDITING') return;
    set({ rfEdges: applyEdgeChanges(changes, get().rfEdges) });
  },

  onConnect: (connection) => {
    if (get().mode !== 'PAUSED_EDITING') return;
    const newEdge: Edge = {
      ...connection,
      id: `e_${Date.now()}`,
      source: connection.source ?? '',
      target: connection.target ?? '',
      animated: true,
      markerEnd: { type: MarkerType.ArrowClosed, color: '#64748b' },
      style: { stroke: '#64748b', strokeWidth: 1.8 },
      labelStyle: { fill: '#0f172a', fontWeight: 600, fontSize: 12 },
      labelBgStyle: { fill: '#ffffff', fillOpacity: 0.9 },
    };
    set((state) => ({
      rfEdges: addEdge(newEdge, state.rfEdges),
      selectedEdgeId: newEdge.id,
      selectedNodeId: null,
    }));
  },

  setSelection: (nodeId, edgeId) => {
    if (get().mode !== 'PAUSED_EDITING') {
      set({ selectedNodeId: null, selectedEdgeId: null });
      return;
    }
    set({ selectedNodeId: nodeId, selectedEdgeId: edgeId });
  },

  addNodeAt: (type, position) => {
    if (get().mode !== 'PAUSED_EDITING') return;
    const { rfNodes } = get();
    const id = `n_${Date.now()}`;
    const pos = position ?? {
      x: 120 + (rfNodes.length % 4) * 50,
      y: 120 + rfNodes.length * 40,
    };

    const newNode: Node = {
      id,
      type: 'whiteboardNode',
      position: pos,
      selected: true,
      data: {
        nodeType: type,
        label: DEFAULT_LABELS[type],
        pinned: true,
      },
    };

    set({
      rfNodes: [...rfNodes.map((n) => ({ ...n, selected: false })), newNode],
      selectedNodeId: id,
      selectedEdgeId: null,
    });
  },

  updateNodeData: (nodeId, patch) => {
    if (get().mode !== 'PAUSED_EDITING') return;
    set((state) => ({
      rfNodes: state.rfNodes.map((n) =>
        n.id === nodeId ? { ...n, data: { ...n.data, ...patch } } : n
      ),
    }));
  },

  deleteNode: (nodeId) => {
    if (get().mode !== 'PAUSED_EDITING') return;
    set((state) => ({
      rfNodes: state.rfNodes.filter((n) => n.id !== nodeId),
      rfEdges: state.rfEdges.filter((e) => e.source !== nodeId && e.target !== nodeId),
      selectedNodeId: state.selectedNodeId === nodeId ? null : state.selectedNodeId,
    }));
  },

  updateEdgeData: (edgeId, patch) => {
    if (get().mode !== 'PAUSED_EDITING') return;
    set((state) => ({
      rfEdges: state.rfEdges.map((e) => (e.id === edgeId ? { ...e, ...patch } : e)),
    }));
  },

  deleteEdge: (edgeId) => {
    if (get().mode !== 'PAUSED_EDITING') return;
    set((state) => ({
      rfEdges: state.rfEdges.filter((e) => e.id !== edgeId),
      selectedEdgeId: state.selectedEdgeId === edgeId ? null : state.selectedEdgeId,
    }));
  },

  startInterrupt: () => {
    const { rfNodes, rfEdges, version, currentUser, history, mode } = get();
    if (mode === 'PAUSED_EDITING') return;
    set({
      mode: 'PAUSED_EDITING',
      lockOwner: { userId: currentUser.userId, name: currentUser.name },
      history: [...history.slice(-19), { nodes: rfNodes, edges: rfEdges, version }],
    });
  },

  commitAndResume: () => {
    set((state) => ({
      version: state.version + 1,
      mode: 'LIVE',
      lockOwner: null,
      selectedNodeId: null,
      selectedEdgeId: null,
    }));
  },

  resumeWithGraph: (nodes, edges) => {
    const nextRfEdges = toReactFlowEdges(edges);
    const nextRfNodes = applyDagreLayout(toReactFlowNodes(nodes), nextRfEdges, 'TB', true);
    set((state) => ({
      rfNodes: nextRfNodes,
      rfEdges: nextRfEdges,
      version: state.version + 1,
      mode: 'LIVE',
      lockOwner: null,
    }));
  },

  cancelInterrupt: () => {
    const { history } = get();
    const last = history[history.length - 1];
    if (last) {
      set({
        rfNodes: last.nodes,
        rfEdges: last.edges,
        version: last.version,
        mode: 'LIVE',
        lockOwner: null,
        selectedNodeId: null,
        selectedEdgeId: null,
        history: history.slice(0, -1),
      });
    } else {
      set({ mode: 'LIVE', lockOwner: null });
    }
  },

  applyIncomingPatch: (ops, nextVersion) => {
    const { rfNodes, rfEdges, version, history, mode } = get();
    if (mode === 'PAUSED_EDITING') return;

    const current = fromReactFlow(rfNodes, rfEdges);
    const patched = applyPatchOps(current.nodes, current.edges, ops);
    const nextRfEdges = toReactFlowEdges(patched.edges);
    const nextRfNodes = applyDagreLayout(toReactFlowNodes(patched.nodes), nextRfEdges, 'TB', true);

    set({
      history: [...history.slice(-19), { nodes: rfNodes, edges: rfEdges, version }],
      rfNodes: nextRfNodes,
      rfEdges: nextRfEdges,
      version: nextVersion,
    });
  },

  syncFromServer: (state, participants, transcripts) => {
    const nextRfEdges = toReactFlowEdges(state.edges);
    const nextRfNodes = applyDagreLayout(toReactFlowNodes(state.nodes), nextRfEdges, 'TB', true);
    set({
      sessionId: state.sessionId,
      version: state.version,
      mode: state.mode,
      lockOwner: state.lockOwner ?? null,
      rfNodes: nextRfNodes,
      rfEdges: nextRfEdges,
      participants,
      transcripts,
    });
  },

  addTranscript: (entry) => {
    set((state) => ({ transcripts: [...state.transcripts, entry] }));
  },

  reLayoutAll: (direction = 'TB') => {
    const { rfNodes, rfEdges } = get();
    const unpinned = rfNodes.map((n) => ({ ...n, data: { ...n.data, pinned: false } }));
    set({ rfNodes: applyDagreLayout(unpinned, rfEdges, direction, false) });
  },

  undo: () => {
    const { history } = get();
    if (history.length === 0) return;
    const prev = history[history.length - 1];
    set({
      rfNodes: prev.nodes,
      rfEdges: prev.edges,
      version: prev.version,
      history: history.slice(0, -1),
    });
  },

  exportGraphState: () => {
    const { sessionId, version, mode, lockOwner, rfNodes, rfEdges } = get();
    const { nodes, edges } = fromReactFlow(rfNodes, rfEdges);
    return { sessionId, version, mode, lockOwner, nodes, edges };
  },
}));
