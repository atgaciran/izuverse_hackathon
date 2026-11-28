import type { GraphState, Participant, PatchOp, SpeakerInfo, TranscriptEntry } from './graph';

// Client -> Server WebSocket Events (Backend app/api/ws.py ile birebir uyumlu)
export type ClientWsEvent =
  | { type: 'ping'; ts?: number }
  | { type: 'audio_chunk'; audio_b64: string; mime_type: string; seq: number }
  | { type: 'transcript_input'; text: string }
  | { type: 'interrupt_start' }
  | { type: 'interrupt_resume'; graph: GraphState; base_version: number }
  | { type: 'interrupt_cancel' }
  | { type: 'undo_request' };

// Server -> Client WebSocket Events (Backend app/core/room_manager.py ile birebir uyumlu)
export type ServerWsEvent =
  | { type: 'pong'; ts?: number }
  | {
      type: 'state_sync';
      graph: GraphState;
      version: number;
      mode: 'LIVE' | 'PAUSED_EDITING';
      lock_owner?: { userId: string; name: string } | null;
      participants: Participant[];
      transcripts: TranscriptEntry[];
    }
  | {
      type: 'transcript_added';
      id: string;
      user_id: string;
      user_name: string;
      text: string;
      timestamp: string;
    }
  | { type: 'graph_patch'; version: number; operations: PatchOp[]; speaker?: SpeakerInfo }
  | { type: 'session_paused'; lock_owner: { userId: string; name: string } }
  | { type: 'error'; code: string; message: string };
