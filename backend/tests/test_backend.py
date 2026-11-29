"""Whiteboard-Live Backend kapsamlı entegrasyon ve birim testleri."""

import asyncio
import base64

import pytest
from fastapi.testclient import TestClient

from app.ai_engine.stt.factory import create_stt_provider
from app.config import Settings
from app.main import create_app
from app.models.graph import PatchOp, SpeakerInfo


@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as tc:
        # Mevcut testlerin hızlı çalışması için varsayılan test debounce süresini kısa tut
        tc.app.state.orchestrator._llm_debounce_seconds = 0.05
        yield tc


def test_health_and_session_lifecycle(client: TestClient):
    # 1. Sağlık kontrolü
    health = client.get("/api/health")
    assert health.status_code == 200
    hdata = health.json()
    assert hdata["status"] == "ok"
    assert hdata["use_mock_ai"] is True
    assert hdata["stt_provider"] == "mock"

    # 2. Yeni oda oluşturma
    created = client.post("/api/sessions", json={"title": "Ödeme Akışı Testi"})
    assert created.status_code == 200
    cdata = created.json()
    session_id = cdata["session_id"]
    assert cdata["room_code"].startswith("WB-")

    # 3. Oturumu okuma
    fetched = client.get(f"/api/sessions/{session_id}")
    assert fetched.status_code == 200
    assert fetched.json()["session_id"] == session_id

    # 4. Toplantı özeti üretme
    summary = client.post(f"/api/sessions/{session_id}/summary")
    assert summary.status_code == 200
    assert "summary_md" in summary.json()
    assert "mermaid_code" in summary.json()

    # 5. KVKK silme (DELETE)
    deleted = client.delete(f"/api/sessions/{session_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    # Silinen oturum artık 404 dönmeli
    after_delete = client.get(f"/api/sessions/{session_id}")
    assert after_delete.status_code == 404


def test_multi_device_websocket_transcript_and_audio_chunk(client: TestClient):
    session_id = client.post("/api/sessions", json={"title": "Çoklu Cihaz"}).json()["session_id"]

    with client.websocket_connect(
        f"/ws/{session_id}?user_id=u_tolga&user_name=Tolga"
    ) as ws1, client.websocket_connect(
        f"/ws/{session_id}?user_id=u_ozge&user_name=Ozge"
    ) as ws2:
        # İlk bağlantılar state_sync almalı
        sync1 = ws1.receive_json()
        assert sync1["type"] == "state_sync"
        # ws2 bağlanınca her ikisine de güncel katılımcı listesiyle state_sync gider
        sync1_after = ws1.receive_json()
        sync2 = ws2.receive_json()
        assert sync1_after["type"] == "state_sync"
        assert len(sync2["participants"]) == 2

        # Cihaz 1 metin gönderir -> ikisine de transcript_added + graph_patch gider
        ws1.send_json({"type": "transcript_input", "text": "Kullanıcı sepete ürün ekler"})
        tr1 = ws1.receive_json()
        tr2 = ws2.receive_json()
        assert tr1["type"] == "transcript_added"
        assert tr1["user_name"] == "Tolga"
        assert tr2["text"] == "Kullanıcı sepete ürün ekler"

        patch1 = ws1.receive_json()
        patch2 = ws2.receive_json()
        assert patch1["type"] == "graph_patch"
        assert patch2["type"] == "graph_patch"
        assert patch1["version"] == 1
        assert patch1["speaker"]["name"] == "Tolga"

        # Cihaz 2 ses paketi (audio_chunk) gönderir -> 1 cihaz = 1 konuşmacı (Ozge)
        fake_audio = base64.b64encode(b"RIFF....WAVEfmt ").decode("ascii")
        ws2.send_json(
            {"type": "audio_chunk", "audio_b64": fake_audio, "mime_type": "audio/wav", "seq": 1}
        )
        tr_audio_1 = ws1.receive_json()
        tr_audio_2 = ws2.receive_json()
        assert tr_audio_1["type"] == "transcript_added"
        assert tr_audio_1["user_name"] == "Ozge"
        assert tr_audio_2["user_id"] == "u_ozge"

        patch_audio_1 = ws1.receive_json()
        patch_audio_2 = ws2.receive_json()
        assert patch_audio_1["type"] == "graph_patch"
        assert patch_audio_2["version"] == 2
        assert patch_audio_2["speaker"]["name"] == "Ozge"


def test_interrupt_lock_conflict_resume_and_undo(client: TestClient):
    session_id = client.post("/api/sessions", json={"title": "Interrupt Test"}).json()["session_id"]

    with client.websocket_connect(
        f"/ws/{session_id}?user_id=u_1&user_name=Tolga"
    ) as ws1, client.websocket_connect(
        f"/ws/{session_id}?user_id=u_2&user_name=Ozge"
    ) as ws2:
        ws1.receive_json()  # initial sync
        ws1.receive_json()  # after ws2 joins
        ws2.receive_json()  # ws2 sync

        # Tolga interrupt başlatır
        ws1.send_json({"type": "interrupt_start"})
        p1 = ws1.receive_json()
        p2 = ws2.receive_json()
        assert p1["type"] == "session_paused"
        assert p1["lock_owner"]["name"] == "Tolga"
        assert p2["type"] == "session_paused"

        # Özge aynı anda kilit almaya çalışırsa LOCK_CONFLICT almalı
        ws2.send_json({"type": "interrupt_start"})
        err = ws2.receive_json()
        assert err["type"] == "error"
        assert err["code"] == "LOCK_CONFLICT"

        # Tolga yeni graf ile Devam Et (interrupt_resume) der; kırık kenar otomatik temizlenmeli
        ws1.send_json(
            {
                "type": "interrupt_resume",
                "base_version": 0,
                "graph": {
                    "sessionId": session_id,
                    "version": 0,
                    "mode": "PAUSED_EDITING",
                    "nodes": [
                        {"id": "n1", "type": "start", "label": "Kayıt"},
                        {"id": "n2", "type": "process", "label": "Ödeme"},
                    ],
                    "edges": [
                        {"id": "e1", "source": "n1", "target": "n2"},
                        {"id": "e_broken", "source": "n1", "target": "n_nonexistent"},
                    ],
                },
            }
        )
        resumed1 = ws1.receive_json()
        resumed2 = ws2.receive_json()
        assert resumed1["type"] == "state_sync"
        assert resumed1["mode"] == "LIVE"
        assert resumed1["version"] == 1
        assert len(resumed1["graph"]["nodes"]) == 2
        assert len(resumed1["graph"]["edges"]) == 1  # kırık kenar temizlendi!
        assert resumed2["version"] == 1

        # Undo isteği sürümü geri almalı
        ws1.send_json({"type": "undo_request"})
        undo1 = ws1.receive_json()
        undo2 = ws2.receive_json()
        assert undo1["type"] == "state_sync"
        assert undo1["version"] == 2
        assert len(undo1["graph"]["nodes"]) == 0
        assert undo2["version"] == 2


def test_stale_ai_patch_is_rejected(client: TestClient):
    session_id = client.post("/api/sessions", json={"title": "Stale Check"}).json()["session_id"]
    rm = client.app.state.room_manager

    async def _run():
        room = await rm.get_or_restore_room(session_id)
        speaker = SpeakerInfo(userId="u1", name="Tolga", color="#6366f1", timestamp="12:00:00")
        op = [PatchOp(op="add_node", node={"id": "n_old", "type": "process", "label": "Bayat"})]
        # Mevcut sürüm 0 iken base_version=99 ile gelen patch reddedilmeli
        applied = await rm.apply_ai_patch(room, base_version=99, operations=op, speaker=speaker)
        assert applied is False
        assert len(room.graph.nodes) == 0

    asyncio.run(_run())


def test_stt_factory_swappability():
    # Mock modu
    mock_settings = Settings(use_mock_ai=True, stt_provider="groq_whisper")
    assert create_stt_provider(mock_settings).provider_name == "mock"

    # Deepgram sağlayıcısı (API key ile kod değiştirmeden geçiş)
    dg_settings = Settings(use_mock_ai=False, stt_provider="deepgram", deepgram_api_key="test-key")
    dg = create_stt_provider(dg_settings)
    assert dg.provider_name == "deepgram"
    asyncio.run(dg.close())

    # Groq Whisper sağlayıcısı (API key eksikse net ValueError vermeli)
    groq_missing = Settings(use_mock_ai=False, stt_provider="groq_whisper", groq_api_key="")
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        create_stt_provider(groq_missing)


def test_livekit_token_endpoint(client: TestClient):
    # Anahtarlar tanımlı değilken 503 dönmeli
    client.app.state.settings.livekit_api_key = ""
    client.app.state.settings.livekit_api_secret = ""
    res_unconfigured = client.post(
        "/api/livekit/token",
        json={"room_code": "WB-1234", "user_id": "u_ozge", "user_name": "Ozge"},
    )
    assert res_unconfigured.status_code == 503

    # Anahtarlar tanımlıyken geçerli JWT token dönmeli (hem camelCase hem snake_case destekli)
    client.app.state.settings.livekit_api_key = "devkey_grup6"
    client.app.state.settings.livekit_api_secret = "super_secret_key_for_livekit_testing_123456"
    res = client.post(
        "/api/livekit/token",
        json={"roomCode": "WB-1234", "userId": "u_ozge", "userName": "Ozge"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["room_code"] == "WB-1234"
    assert body["url"] == client.app.state.settings.livekit_url
    assert len(body["token"].split(".")) == 3  # geçerli JWT (header.payload.signature)


def test_websocket_heartbeat_and_audio_size_limit(client: TestClient):
    session_id = client.post("/api/sessions", json={"title": "Heartbeat & Limit"}).json()["session_id"]
    client.app.state.settings.max_audio_chunk_bytes = 64

    with client.websocket_connect(f"/ws/{session_id}?user_id=u_1&user_name=Ozge") as ws:
        ws.receive_json()  # initial state_sync

        # ping -> pong
        ws.send_json({"type": "ping", "ts": 123456})
        pong = ws.receive_json()
        assert pong == {"type": "pong", "ts": 123456}

        # Limiti aşan audio_chunk -> AUDIO_CHUNK_TOO_LARGE hatası
        oversized = base64.b64encode(b"x" * 200).decode("ascii")
        ws.send_json({"type": "audio_chunk", "audio_b64": oversized, "mime_type": "audio/wav"})
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["code"] == "AUDIO_CHUNK_TOO_LARGE"


def test_rapid_back_to_back_utterances_are_queued_without_dropping(client: TestClient):
    session_id = client.post("/api/sessions", json={"title": "Queue Test"}).json()["session_id"]

    with client.websocket_connect(
        f"/ws/{session_id}?user_id=u_1&user_name=Tolga"
    ) as ws1, client.websocket_connect(
        f"/ws/{session_id}?user_id=u_2&user_name=Ozge"
    ) as ws2:
        ws1.receive_json()
        ws1.receive_json()
        ws2.receive_json()

        # İki farklı cihaz hiç beklemeden art arda konuşur
        ws1.send_json({"type": "transcript_input", "text": "Kullanıcı giriş yapar"})
        ws2.send_json({"type": "transcript_input", "text": "Sistem veritabanını kontrol eder"})

        # Her iki konuşmanın hem transcript_added hem graph_patch olayı sırayla düşmeli
        events = [ws1.receive_json() for _ in range(4)]
        types = [e["type"] for e in events]
        assert types.count("transcript_added") == 2
        assert types.count("graph_patch") == 2
        patch_versions = sorted(e["version"] for e in events if e["type"] == "graph_patch")
        assert patch_versions == [1, 2]


def test_custom_room_code_creation_conflict_and_validation(client: TestClient):
    # Özel oda kodu normalize edilmeli (boşluk temizlenir, büyük harfe çevrilir)
    res = client.post("/api/sessions", json={"title": "Özel Oda", "roomCode": "  grup-6  "})
    assert res.status_code == 200
    assert res.json()["room_code"] == "GRUP-6"

    # Küçük harfle sorgulandığında da bulunabilmeli
    fetched = client.get("/api/sessions/grup-6")
    assert fetched.status_code == 200
    assert fetched.json()["room_code"] == "GRUP-6"

    # Aynı özel kod tekrar istenirse 409 Conflict dönmeli
    dup = client.post("/api/sessions", json={"title": "Çakışan Oda", "room_code": "GRUP-6"})
    assert dup.status_code == 409

    # Geçersiz karakter veya çok kısa kod 422 dönmeli
    bad_chars = client.post("/api/sessions", json={"title": "Hatalı", "room_code": "oda kodu!"})
    assert bad_chars.status_code == 422
    too_short = client.post("/api/sessions", json={"title": "Kısa", "room_code": "AB"})
    assert too_short.status_code == 422

    # Boşluk gönderilirse rastgele WB-XXXX üretimine düşmeli
    blank = client.post("/api/sessions", json={"title": "Boş Kod", "room_code": "   "})
    assert blank.status_code == 200
    assert blank.json()["room_code"].startswith("WB-")


def test_delete_session_by_room_code_ram_and_supabase_query(client: TestClient):
    # 1. Özel oda koduyla oturum aç
    created = client.post("/api/sessions", json={"title": "Silinecek Oda", "room_code": "SIL-TEST"})
    assert created.status_code == 200
    session_id = created.json()["session_id"]

    # 2. Küçük harfli oda koduyla DELETE çağrısı (RAM + MemoryRepo temizlenmeli)
    deleted = client.delete("/api/sessions/sil-test")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert deleted.json()["existed_in_memory"] is True

    # 3. Hem oda koduyla hem UUID ile artık 404 dönmeli
    assert client.get("/api/sessions/SIL-TEST").status_code == 404
    assert client.get(f"/api/sessions/{session_id}").status_code == 404

    # 4. Aynı oda kodu artık tekrar açılabilmeli (409 vermemeli)
    recreated = client.post("/api/sessions", json={"title": "Yeniden", "room_code": "SIL-TEST"})
    assert recreated.status_code == 200

    # 5. SupabaseRepository'nin UUID vs oda kodu filtresini doğru seçtiğini doğrula
    from unittest.mock import AsyncMock, MagicMock
    from app.db.supabase_client import SupabaseRepository

    async def _check_supabase_delete():
        repo = SupabaseRepository(url="https://example.supabase.co", service_role_key="sb_secret_test")
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        repo._client.delete = AsyncMock(return_value=mock_resp)

        await repo.delete_session("wb-4821")
        repo._client.delete.assert_called_with("/sessions", params={"room_code": "eq.WB-4821"})

        await repo.delete_session(session_id)
        repo._client.delete.assert_called_with("/sessions", params={"id": f"eq.{session_id}"})
        await repo.close()

    asyncio.run(_check_supabase_delete())


def test_simultaneous_interpreter_buffer_merges_same_speaker_chunks(client: TestClient):
    session_id = client.post("/api/sessions", json={"title": "Tampon Testi"}).json()["session_id"]
    client.app.state.orchestrator._llm_debounce_seconds = 0.15

    with client.websocket_connect(f"/ws/{session_id}?user_id=u_1&user_name=Ozge") as ws:
        ws.receive_json()  # initial state_sync

        # Aynı konuşmacı 2 kısa parça gönderir
        ws.send_json({"type": "transcript_input", "text": "Kullanıcı ödeme adımına"})
        ws.send_json({"type": "transcript_input", "text": "geçer ve kart bilgisi girer"})

        # İki transkript anında ekrana düşmeli
        tr1 = ws.receive_json()
        tr2 = ws.receive_json()
        assert tr1["type"] == "transcript_added"
        assert tr2["type"] == "transcript_added"

        # Debounce sonrası 2 parça birleştirilmiş TEK graph_patch gelmeli
        patch = ws.receive_json()
        assert patch["type"] == "graph_patch"
        assert patch["version"] == 1
        node_desc = patch["operations"][0]["node"]["description"]
        assert "Kullanıcı ödeme adımına geçer ve kart bilgisi girer" in node_desc


def test_interrupt_clears_pending_utterance_buffer(client: TestClient):
    session_id = client.post("/api/sessions", json={"title": "Buffer Interrupt"}).json()["session_id"]
    client.app.state.orchestrator._llm_debounce_seconds = 0.5

    with client.websocket_connect(f"/ws/{session_id}?user_id=u_1&user_name=Ozge") as ws:
        ws.receive_json()  # initial state_sync

        ws.send_json({"type": "transcript_input", "text": "Yarım kalmış cümle"})
        tr = ws.receive_json()
        assert tr["type"] == "transcript_added"

        # Tampon dolmadan Interrupt gelirse tampon temizlenmeli
        ws.send_json({"type": "interrupt_start"})
        paused = ws.receive_json()
        assert paused["type"] == "session_paused"

        # Oda durumu hâlâ version=0 ve 0 düğüm olmalı
        state = client.get(f"/api/sessions/{session_id}").json()["state"]
        assert state["version"] == 0
        assert len(state["graph"]["nodes"]) == 0


def test_cross_step_end_to_end_compatibility(client: TestClient):
    """Adım 1 (özel kod) + Adım 3 (tampon) + Adım 4 (metrik) + Adım 2 (kodla silme) uyumu."""
    # Adım 1: Özel oda kodu ile oluştur
    res = client.post("/api/sessions", json={"title": "Uçtan Uca Uyum", "roomCode": "UYUM-6"})
    assert res.status_code == 200
    assert res.json()["room_code"] == "UYUM-6"

    # Adım 3: Aynı konuşmacı 2 kısa parça + 1 audio_chunk gönderir
    client.app.state.orchestrator._llm_debounce_seconds = 0.1
    with client.websocket_connect("/ws/UYUM-6?user_id=u_1&user_name=Ozge") as ws:
        ws.receive_json()  # initial state_sync

        ws.send_json({"type": "transcript_input", "text": "Kullanıcı giriş yapar"})
        ws.send_json({"type": "transcript_input", "text": "ve ana sayfaya yönlenir"})
        assert ws.receive_json()["type"] == "transcript_added"
        assert ws.receive_json()["type"] == "transcript_added"
        p1 = ws.receive_json()
        assert p1["type"] == "graph_patch"
        assert p1["version"] == 1

        fake_audio = base64.b64encode(b"RIFF....WAVEfmt ").decode("ascii")
        ws.send_json({"type": "audio_chunk", "audio_b64": fake_audio, "mime_type": "audio/wav"})
        assert ws.receive_json()["type"] == "transcript_added"
        p2 = ws.receive_json()
        assert p2["type"] == "graph_patch"
        assert p2["version"] == 2

    # Adım 4: Metrik endpoint'i STT, LLM ve patch byte ölçümlerini döndürmeli
    metrics = client.get("/api/sessions/uyum-6/metrics")
    assert metrics.status_code == 200
    mdata = metrics.json()
    assert mdata["room_code"] == "UYUM-6"
    assert mdata["stt_calls"] == 1
    assert mdata["llm_calls"] == 2
    assert mdata["patch_count"] == 2
    assert mdata["avg_patch_bytes"] > 0
    assert mdata["node_count"] == 2

    # Adım 2: Oda koduyla silme sonrası hem oturum hem metrikler 404 dönmeli
    assert client.delete("/api/sessions/uyum-6").status_code == 200
    assert client.get("/api/sessions/UYUM-6").status_code == 404
    assert client.get("/api/sessions/UYUM-6/metrics").status_code == 404


def test_ai_fallback_and_exception_broadcast_error_event(client: TestClient):
    """Hata 1 testi: DeltaService fallback veya LLM istisnası artık sessizce yutulmamalı."""
    from unittest.mock import AsyncMock
    from app.ai_engine.interface import GraphDeltaResult

    session_id = client.post("/api/sessions", json={"title": "AI Hata Bildirimi"}).json()["session_id"]
    orch = client.app.state.orchestrator

    with client.websocket_connect(f"/ws/{session_id}?user_id=u_1&user_name=Ozge") as ws:
        ws.receive_json()  # initial state_sync

        # 1. DeltaService fallback:<reason> döndürürse Frontend'e AI_FALLBACK error eventi gitmeli
        orch._llm.generate_graph_delta = AsyncMock(
            return_value=GraphDeltaResult(
                intent="chitchat",
                operations=[],
                reasoning="fallback:api_error",
            )
        )
        ws.send_json({"type": "transcript_input", "text": "Kullanıcı ödeme adımına geçer"})
        assert ws.receive_json()["type"] == "transcript_added"
        err1 = ws.receive_json()
        assert err1["type"] == "error"
        assert err1["code"] == "AI_FALLBACK"
        assert "api_error" in err1["message"]

        # 2. Beklenmedik LLM hatasında Frontend'e AI_ERROR eventi gitmeli
        orch._llm.generate_graph_delta = AsyncMock(side_effect=RuntimeError("boom"))
        ws.send_json({"type": "transcript_input", "text": "Sepet onaylanır"})
        assert ws.receive_json()["type"] == "transcript_added"
        err2 = ws.receive_json()
        assert err2["type"] == "error"
        assert err2["code"] == "AI_ERROR"
