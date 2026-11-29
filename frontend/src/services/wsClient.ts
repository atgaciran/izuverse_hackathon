import type { ClientWsEvent, ServerWsEvent } from '../types/ws';

export type WsConnectionStatus = 'disconnected' | 'connecting' | 'connected';

type EventHandler = (event: ServerWsEvent) => void;
type StatusHandler = (status: WsConnectionStatus) => void;

export class WhiteboardWsClient {
  private ws: WebSocket | null = null;
  private url = '';
  private onEvent: EventHandler;
  private onStatus?: StatusHandler;
  private reconnectTimer: number | null = null;
  private heartbeatTimer: number | null = null;
  private shouldReconnect = true;

  constructor(onEvent: EventHandler, onStatus?: StatusHandler) {
    this.onEvent = onEvent;
    this.onStatus = onStatus;
  }

  connect(sessionIdOrCode: string, userId: string, userName: string, password?: string) {
    this.disconnect();
    const baseWs = import.meta.env.VITE_WS_URL ?? 'ws://localhost:8000';
    const passQuery = password?.trim() ? `&password=${encodeURIComponent(password.trim())}` : '';
    this.url = `${baseWs}/ws/${encodeURIComponent(sessionIdOrCode)}?user_id=${encodeURIComponent(
      userId
    )}&user_name=${encodeURIComponent(userName)}${passQuery}`;
    this.shouldReconnect = true;
    this.openSocket();
  }

  private openSocket() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) return;

    this.onStatus?.('connecting');
    this.ws = new WebSocket(this.url);

    this.ws.onopen = () => {
      this.onStatus?.('connected');
      this.startHeartbeat();
    };

    this.ws.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as ServerWsEvent;
        if (parsed.type === 'pong') return;
        this.onEvent(parsed);
      } catch {
        // Geçersiz JSON mesajını yoksay
      }
    };

    this.ws.onclose = () => {
      this.stopHeartbeat();
      this.onStatus?.('disconnected');
      if (this.shouldReconnect) {
        this.reconnectTimer = window.setTimeout(() => this.openSocket(), 2500);
      }
    };
  }

  private startHeartbeat() {
    this.stopHeartbeat();
    this.heartbeatTimer = window.setInterval(() => {
      this.send({ type: 'ping', ts: Date.now() });
    }, 25000);
  }

  private stopHeartbeat() {
    if (this.heartbeatTimer) {
      window.clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  send(event: ClientWsEvent): boolean {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(event));
      return true;
    }
    return false;
  }

  disconnect() {
    this.shouldReconnect = false;
    this.stopHeartbeat();
    if (this.reconnectTimer) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.ws?.close();
    this.ws = null;
    this.onStatus?.('disconnected');
  }
}
