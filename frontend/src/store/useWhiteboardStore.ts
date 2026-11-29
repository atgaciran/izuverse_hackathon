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
import type { ServerWsEvent } from '../types/ws';
import { applyDagreLayout } from '../utils/layoutDagre';
import { applyPatchOps } from '../utils/patchApplier';
import { WhiteboardWsClient, type WsConnectionStatus } from '../services/wsClient';
import { LiveKitAudioClient, type LiveKitStatus } from '../services/livekitClient';
import { requestLiveKitToken } from '../services/api';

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

let wsClientInstance: WhiteboardWsClient | null = null;
let livekitClientInstance: LiveKitAudioClient | null = null;
let aiIndicatorTimer: number | null = null;

interface WhiteboardStore {
  joined: boolean;
  sessionId: string;
  roomCode: string;
  version: number;
  mode: SessionMode;
  lockOwner: { userId: string; name: string } | null;
  currentUser: Participant;
  participants: Participant[];
  wsStatus: WsConnectionStatus;
  livekitStatus: LiveKitStatus;
  aiProcessing: boolean;
  lastError: string | null;
  notifications: Array<{ id: string; message: string }>;

  rfNodes: Node[];
  rfEdges: Edge[];
  selectedNodeId: string | null;
  selectedEdgeId: string | null;
  transcripts: TranscriptEntry[];
  history: Array<{ nodes: Node[]; edges: Edge[]; version: number }>;

  joinRoom: (params: {
    sessionId: string;
    roomCode: string;
    userId: string;
    userName: string;
    password?: string;
  }) => Promise<void>;
  leaveRoom: () => void;
  clearError: () => void;
  dismissNotification: (id: string) => void;
  setLiveKitMic: (enabled: boolean) => Promise<void>;

  handleServerEvent: (event: ServerWsEvent) => void;
  sendTranscriptText: (text: string) => void;
  sendAudioChunk: (audioBase64: string, mimeType: string, seq: number) => void;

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

export const useWhiteboardStore = create<WhiteboardStore>((set, get) => ({
  joined: false,
  sessionId: '',
  roomCode: '',
  version: 0,
  mode: 'LIVE',
  lockOwner: null,
  currentUser: { userId: '', name: '', color: '#0284c7' },
  participants: [],
  wsStatus: 'disconnected',
  livekitStatus: 'disconnected',
  aiProcessing: false,
  lastError: null,
  notifications: [],

  rfNodes: [],
  rfEdges: [],
  selectedNodeId: null,
  selectedEdgeId: null,
  transcripts: [],
  history: [],

  joinRoom: async ({ sessionId, roomCode, userId, userName, password }) => {
    // URL'ye ?room=WB-XXXX ekle (paylaşım kolaylığı)
    const nextUrl = new URL(window.location.href);
    nextUrl.searchParams.set('room', roomCode);
    window.history.replaceState({}, '', nextUrl.toString());

    set({
      joined: true,
      sessionId,
      roomCode,
      currentUser: { userId, name: userName, color: '#0284c7' },
      lastError: null,
      notifications: [],
    });

    // 1. WebSocket oda bağlantısı
    wsClientInstance?.disconnect();
    wsClientInstance = new WhiteboardWsClient(
      (event) => get().handleServerEvent(event),
      (status) => set({ wsStatus: status })
    );
    wsClientInstance.connect(roomCode, userId, userName, password);

    // 2. LiveKit ses odası bağlantısı (aynı roomCode ile otomatik oda)
    try {
      const lk = await requestLiveKitToken(roomCode, userId, userName);
      livekitClientInstance?.disconnect();
      livekitClientInstance = new LiveKitAudioClient((status) =>
        set({ livekitStatus: status })
      );
      await livekitClientInstance.connect(lk.url, lk.token, false);
    } catch {
      // LiveKit opsiyonel; bağlanamazsa WebSocket + tuval çalışmaya devam eder
      set({ livekitStatus: 'error' });
    }
  },

  leaveRoom: () => {
    wsClientInstance?.disconnect();
    wsClientInstance = null;
    livekitClientInstance?.disconnect();
    livekitClientInstance = null;
    set({
      joined: false,
      sessionId: '',
      roomCode: '',
      rfNodes: [],
      rfEdges: [],
      participants: [],
      transcripts: [],
      mode: 'LIVE',
      lockOwner: null,
      wsStatus: 'disconnected',
      livekitStatus: 'disconnected',
      lastError: null,
    });
  },

  clearError: () => set({ lastError: null }),

  dismissNotification: (id: string) =>
    set((s) => ({ notifications: s.notifications.filter((n) => n.id !== id) })),

  setLiveKitMic: async (enabled: boolean) => {
    await livekitClientInstance?.setMicrophoneEnabled(enabled);
  },

  handleServerEvent: (event) => {
    switch (event.type) {
      case 'state_sync':
        set({ aiProcessing: false });
        get().syncFromServer(event.graph, event.participants, event.transcripts);
        break;
      case 'transcript_added':
        get().addTranscript({
          id: event.id,
          userId: event.user_id,
          userName: event.user_name,
          text: event.text,
          timestamp: event.timestamp,
        });
        if (get().mode === 'LIVE') {
          set({ aiProcessing: true });
          if (aiIndicatorTimer) window.clearTimeout(aiIndicatorTimer);
          aiIndicatorTimer = window.setTimeout(() => set({ aiProcessing: false }), 7000);
        }
        break;
      case 'graph_patch':
        if (aiIndicatorTimer) window.clearTimeout(aiIndicatorTimer);
        set({ aiProcessing: false });
        get().applyIncomingPatch(event.operations, event.version);
        break;
      case 'session_paused':
        if (aiIndicatorTimer) window.clearTimeout(aiIndicatorTimer);
        set({
          aiProcessing: false,
          mode: 'PAUSED_EDITING',
          lockOwner: event.lock_owner,
        });
        break;
      case 'error':
        set({ aiProcessing: false, lastError: `${event.code}: ${event.message}` });
        break;
    }
  },

  sendTranscriptText: (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    wsClientInstance?.send({ type: 'transcript_input', text: trimmed });
  },

  sendAudioChunk: (audioBase64: string, mimeType: string, seq: number) => {
    wsClientInstance?.send({
      type: 'audio_chunk',
      audio_b64: audioBase64,
      mime_type: mimeType,
      seq,
    });
  },

  onNodesChange: (changes) => {
    const { mode, lockOwner, currentUser } = get();
    const isMyLock = mode === 'PAUSED_EDITING' && lockOwner?.userId === currentUser.userId;

    if (!isMyLock) {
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
    const { mode, lockOwner, currentUser } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return;
    set({ rfEdges: applyEdgeChanges(changes, get().rfEdges) });
  },

  onConnect: (connection) => {
    const { mode, lockOwner, currentUser } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return;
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
    const { mode, lockOwner, currentUser } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) {
      set({ selectedNodeId: null, selectedEdgeId: null });
      return;
    }
    set({ selectedNodeId: nodeId, selectedEdgeId: edgeId });
  },

  addNodeAt: (type, position) => {
    const { mode, lockOwner, currentUser, rfNodes } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return;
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
    const { mode, lockOwner, currentUser } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return;
    set((state) => ({
      rfNodes: state.rfNodes.map((n) =>
        n.id === nodeId ? { ...n, data: { ...n.data, ...patch } } : n
      ),
    }));
  },

  deleteNode: (nodeId) => {
    const { mode, lockOwner, currentUser } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return;
    set((state) => ({
      rfNodes: state.rfNodes.filter((n) => n.id !== nodeId),
      rfEdges: state.rfEdges.filter((e) => e.source !== nodeId && e.target !== nodeId),
      selectedNodeId: state.selectedNodeId === nodeId ? null : state.selectedNodeId,
    }));
  },

  updateEdgeData: (edgeId, patch) => {
    const { mode, lockOwner, currentUser } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return;
    set((state) => ({
      rfEdges: state.rfEdges.map((e) => (e.id === edgeId ? { ...e, ...patch } : e)),
    }));
  },

  deleteEdge: (edgeId) => {
    const { mode, lockOwner, currentUser } = get();
    if (mode !== 'PAUSED_EDITING' || lockOwner?.userId !== currentUser.userId) return;
    set((state) => ({
      rfEdges: state.rfEdges.filter((e) => e.id !== edgeId),
      selectedEdgeId: state.selectedEdgeId === edgeId ? null : state.selectedEdgeId,
    }));
  },

  startInterrupt: () => {
    const { mode } = get();
    if (mode === 'PAUSED_EDITING') return;
    // Backend'den atomik kilit iste; onaylanınca session_paused event'iyle herkes güncellenir
    wsClientInstance?.send({ type: 'interrupt_start' });
  },

  commitAndResume: () => {
    const graphState = get().exportGraphState();
    wsClientInstance?.send({
      type: 'interrupt_resume',
      graph: graphState,
      base_version: graphState.version,
    });
    set({ selectedNodeId: null, selectedEdgeId: null });
  },

  resumeWithGraph: (nodes, edges) => {
    const { sessionId, version, mode, lockOwner } = get();
    const graphState: GraphState = { sessionId, version, mode, lockOwner, nodes, edges };
    wsClientInstance?.send({
      type: 'interrupt_resume',
      graph: graphState,
      base_version: version,
    });
  },

  cancelInterrupt: () => {
    wsClientInstance?.send({ type: 'interrupt_cancel' });
    set({ selectedNodeId: null, selectedEdgeId: null });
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
    const prevParticipants = get().participants;
    const currentUserId = get().currentUser.userId;

    // İlk bağlantıdan sonra yeni katılan veya ayrılan kişiler için bildirim oluştur
    if (prevParticipants.length > 0) {
      const prevIds = new Set(prevParticipants.map((p) => p.userId));
      const nextIds = new Set(participants.map((p) => p.userId));

      const joinedUsers = participants.filter(
        (p) => !prevIds.has(p.userId) && p.userId !== currentUserId
      );
      const leftUsers = prevParticipants.filter(
        (p) => !nextIds.has(p.userId) && p.userId !== currentUserId
      );

      for (const u of joinedUsers) {
        const nid = `join_${u.userId}_${Date.now()}`;
        set((s) => ({
          notifications: [...s.notifications, { id: nid, message: `${u.name} oturuma katıldı` }],
        }));
        window.setTimeout(() => get().dismissNotification(nid), 4500);
      }

      for (const u of leftUsers) {
        const nid = `left_${u.userId}_${Date.now()}`;
        set((s) => ({
          notifications: [...s.notifications, { id: nid, message: `${u.name} oturumdan ayrıldı` }],
        }));
        window.setTimeout(() => get().dismissNotification(nid), 4500);
      }
    }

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
    set((state) => {
      if (state.transcripts.some((t) => t.id === entry.id)) return state;
      return { transcripts: [...state.transcripts, entry] };
    });
  },

  reLayoutAll: (direction = 'TB') => {
    const { rfNodes, rfEdges } = get();
    const unpinned = rfNodes.map((n) => ({ ...n, data: { ...n.data, pinned: false } }));
    set({ rfNodes: applyDagreLayout(unpinned, rfEdges, direction, false) });
  },

  undo: () => {
    wsClientInstance?.send({ type: 'undo_request' });
  },

  exportGraphState: () => {
    const { sessionId, version, mode, lockOwner, rfNodes, rfEdges } = get();
    const { nodes, edges } = fromReactFlow(rfNodes, rfEdges);
    return { sessionId, version, mode, lockOwner, nodes, edges };
  },
}));
