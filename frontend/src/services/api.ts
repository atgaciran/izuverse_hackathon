const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

export async function createSession(title = 'Canlı Oturum') {
  const res = await fetch(`${API_URL}/api/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) throw new Error('Oturum oluşturulamadı');
  return res.json() as Promise<{ session_id: string; room_code: string }>;
}

export async function requestMeetingSummary(sessionId: string) {
  const res = await fetch(`${API_URL}/api/sessions/${encodeURIComponent(sessionId)}/summary`, {
    method: 'POST',
  });
  if (!res.ok) throw new Error('Toplantı özeti alınamadı');
  return res.json() as Promise<{
    summary_md: string;
    action_items: Array<{ owner: string; task: string; priority?: string }>;
  }>;
}
