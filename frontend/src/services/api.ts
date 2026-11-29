const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

export interface CreateSessionResult {
  session_id: string;
  room_code: string;
  title: string;
}

export interface LiveKitTokenResult {
  token: string;
  url: string;
  room_code: string;
}

export async function createSession(
  title = 'Canlı Oturum',
  roomCode?: string,
  password?: string
): Promise<CreateSessionResult> {
  const payload: { title: string; room_code?: string; password?: string } = { title };
  if (roomCode && roomCode.trim()) {
    payload.room_code = roomCode.trim().toUpperCase();
  }
  if (password && password.trim()) {
    payload.password = password.trim();
  }

  const res = await fetch(`${API_URL}/api/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let detail = 'Oturum oluşturulamadı';
    try {
      const errJson = await res.json();
      if (errJson?.detail) detail = String(errJson.detail);
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function getSession(sessionIdOrCode: string, password?: string) {
  const query = password?.trim() ? `?password=${encodeURIComponent(password.trim())}` : '';
  const res = await fetch(`${API_URL}/api/sessions/${encodeURIComponent(sessionIdOrCode)}${query}`);
  if (!res.ok) {
    let detail = 'Oda bulunamadı. Oda kodunu kontrol edin.';
    try {
      const errJson = await res.json();
      if (errJson?.detail) detail = String(errJson.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<{
    session_id: string;
    room_code: string;
    title: string;
    has_password?: boolean;
  }>;
}

export async function requestLiveKitToken(
  roomCode: string,
  userId: string,
  userName: string
): Promise<LiveKitTokenResult> {
  const res = await fetch(`${API_URL}/api/livekit/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      room_code: roomCode,
      user_id: userId,
      user_name: userName,
    }),
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || 'LiveKit ses tokenı alınamadı');
  }
  return res.json();
}

export async function requestMeetingSummary(sessionId: string) {
  const res = await fetch(`${API_URL}/api/sessions/${encodeURIComponent(sessionId)}/summary`, {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error('Toplantı özeti alınamadı');
  }
  return res.json() as Promise<{
    summary_md: string;
    action_items: Array<{ owner: string; task: string; priority?: string }>;
    mermaid_code?: string;
  }>;
}
