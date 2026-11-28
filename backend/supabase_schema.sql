-- Whiteboard-Live Supabase (PostgreSQL) Şeması
-- Supabase SQL Editor'e doğrudan yapıştırıp çalıştırabilirsiniz.

-- 1. Oturumlar (Odalar)
CREATE TABLE IF NOT EXISTS public.sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    room_code TEXT UNIQUE NOT NULL,
    title TEXT DEFAULT 'Canlı Oturum',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2. Graf Durumu Snapshot'ları (JSONB + Versiyonlama)
CREATE TABLE IF NOT EXISTS public.graph_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES public.sessions(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    graph_json JSONB NOT NULL,
    trigger_type TEXT NOT NULL DEFAULT 'ai_auto'
        CHECK (trigger_type IN ('init', 'ai_auto', 'manual_interrupt', 'undo', 'final')),
    created_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (session_id, version)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_session_version
    ON public.graph_snapshots (session_id, version DESC);

-- 3. Konuşma Transkriptleri ("Kim Ne Dedi" Geçmişi)
CREATE TABLE IF NOT EXISTS public.transcripts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES public.sessions(id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    speaker_name TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_transcripts_session_time
    ON public.transcripts (session_id, created_at ASC);

-- 4. Toplantı Çıktıları (Özet, Eylem Maddeleri, Mermaid Kodu)
CREATE TABLE IF NOT EXISTS public.meeting_artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID UNIQUE NOT NULL REFERENCES public.sessions(id) ON DELETE CASCADE,
    summary_md TEXT NOT NULL,
    action_items JSONB NOT NULL DEFAULT '[]'::jsonb,
    mermaid_code TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
