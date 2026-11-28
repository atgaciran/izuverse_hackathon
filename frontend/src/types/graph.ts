export type NodeType = 'start' | 'process' | 'decision' | 'actor' | 'note' | 'end';

export interface SpeakerInfo {
  userId: string;
  name: string;
  color: string;
  timestamp: string;
}

export interface GraphNode {
  id: string;
  type: NodeType;
  label: string;
  description?: string;
  speaker?: SpeakerInfo;
  position?: { x: number; y: number };
  pinned?: boolean;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
  animated?: boolean;
}

export type SessionMode = 'LIVE' | 'PAUSED_EDITING';

export interface Participant {
  userId: string;
  name: string;
  color: string;
}

export interface GraphState {
  sessionId: string;
  version: number;
  mode: SessionMode;
  lockOwner?: { userId: string; name: string } | null;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export type PatchOpType =
  | 'add_node'
  | 'update_node'
  | 'delete_node'
  | 'add_edge'
  | 'delete_edge';

export interface PatchOp {
  op: PatchOpType;
  node?: GraphNode;
  edge?: GraphEdge;
  targetId?: string;
  target_id?: string; // Backend & AI Engine snake_case uyumluluğu
}

export interface TranscriptEntry {
  id: string;
  userId: string;
  userName: string;
  text: string;
  timestamp: string;
}
