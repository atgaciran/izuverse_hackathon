import type { ClientWsEvent, ServerWsEvent } from '../types/ws';

type EventHandler = (event: ServerWsEvent) => void;

export class WhiteboardWsClient {
  private ws: WebSocket | null = null;
  private url = '';
  private onEvent: EventHandler;
  private reconnectTimer: number | null = null;
  private shouldReconnect = true;

  constructor(onEvent: EventHandler) {
    this.onEvent = onEvent;
  }

  connect(sessionId: string, userId: string, userName: string) {
    const baseWs = import.meta.env.VITE_WS_URL ?? 'ws://localhost:8000';
    this.url = `${baseWs}/ws/${encodeURIComponent(sessionId)}?user_id=${encodeURIComponent(userId)}&user_name=${encodeURIComponent(userName)}`;
    this.shouldReconnect = true;
    this.openSocket();
  }

  private openSocket() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) return;

    this.ws = new WebSocket(this.url);
    this.ws.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as ServerWsEvent;
        this.onEvent(parsed);
      } catch {
        // Ignore malformed server payload
      }
    };

    this.ws.onclose = () => {
      if (this.shouldReconnect) {
        this.reconnectTimer = window.setTimeout(() => this.openSocket(), 2000);
      }
    };
  }

  send(event: ClientWsEvent) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(event));
    }
  }

  disconnect() {
    this.shouldReconnect = false;
    if (this.reconnectTimer) {
      window.clearTimeout(this.reconnectTimer);
    }
    this.ws?.close();
    this.ws = null;
  }
}
