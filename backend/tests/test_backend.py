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
