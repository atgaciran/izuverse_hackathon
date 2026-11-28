"""Shared pytest fixtures for the Whiteboard-Live AI engine test suite."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure ``backend/`` is importable when running pytest from workspace root.
_BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.ai_engine.schemas import (  # noqa: E402
    GraphEdge,
    GraphNode,
    GraphState,
    NodePosition,
    SpeakerInfo,
)


@pytest.fixture
def sample_nodes() -> list[GraphNode]:
    """Return sample e-commerce checkout flow nodes."""
    return [
        GraphNode(
            id="n_register",
            type="start",
            label="Kullanıcı Kaydı",
            description="Yeni kullanıcı hesap oluşturur",
            speaker=SpeakerInfo(
                userId="u_tolga",
                name="Tolga",
                color="#4F46E5",
                timestamp="14:20:01",
            ),
            position=NodePosition(x=0.0, y=0.0),
        ),
        GraphNode(
            id="n_cart",
            type="process",
            label="Sepet",
            description="Ürünler sepete eklenir",
            speaker=SpeakerInfo(
                userId="u_ozge",
                name="Özge",
                color="#10B981",
                timestamp="14:20:15",
            ),
            position=NodePosition(x=0.0, y=120.0),
        ),
        GraphNode(
            id="n_payment",
            type="process",
            label="Ödeme İşlemi",
            speaker=SpeakerInfo(
                userId="u_nihan",
                name="Nihan",
                color="#F59E0B",
                timestamp="14:20:32",
            ),
            position=NodePosition(x=0.0, y=240.0),
            pinned=True,
        ),
        GraphNode(
            id="n_payment_check",
            type="decision",
            label="Ödeme Başarılı mı?",
            speaker=SpeakerInfo(
                userId="u_naima",
                name="Naima",
                color="#EC4899",
                timestamp="14:20:45",
            ),
            position=NodePosition(x=0.0, y=360.0),
        ),
        GraphNode(
            id="n_confirm",
            type="end",
            label="Sipariş Onayı",
            position=NodePosition(x=0.0, y=480.0),
        ),
    ]


@pytest.fixture
def sample_edges() -> list[GraphEdge]:
    """Return sample directed edges for the e-commerce checkout flow."""
    return [
        GraphEdge(id="e_register_cart", source="n_register", target="n_cart"),
        GraphEdge(id="e_cart_payment", source="n_cart", target="n_payment"),
        GraphEdge(
            id="e_payment_check",
            source="n_payment",
            target="n_payment_check",
        ),
        GraphEdge(
            id="e_check_confirm",
            source="n_payment_check",
            target="n_confirm",
            label="Evet",
        ),
        GraphEdge(
            id="e_check_cart_retry",
            source="n_payment_check",
            target="n_cart",
            label="Başarısızsa",
            animated=True,
        ),
    ]


@pytest.fixture
def sample_graph_state(
    sample_nodes: list[GraphNode],
    sample_edges: list[GraphEdge],
) -> GraphState:
    """Return a valid e-commerce ``GraphState`` instance."""
    return GraphState(
        sessionId="WB-4821",
        version=5,
        mode="LIVE",
        lockOwner=None,
        nodes=sample_nodes,
        edges=sample_edges,
    )


@pytest.fixture
def sample_transcript() -> list[dict[str, str]]:
    """Return a sample multi-speaker e-commerce meeting transcript."""
    return [
        {
            "speaker_id": "u_tolga",
            "speaker_name": "Tolga",
            "content": "Kullanıcı önce kayıt ekranından sisteme girsin.",
            "timestamp": "14:20:01",
        },
        {
            "speaker_id": "u_ozge",
            "speaker_name": "Özge",
            "content": "Sonra ürünleri sepete ekleyip ödeme adımına geçsin.",
            "timestamp": "14:20:15",
        },
        {
            "speaker_id": "u_naima",
            "speaker_name": "Naima",
            "content": "Ödeme başarısız olursa kullanıcıyı tekrar sepete yönlendirelim.",
            "timestamp": "14:20:45",
        },
        {
            "speaker_id": "u_nihan",
            "speaker_name": "Nihan",
            "content": "Başarılıysa sipariş onayı verilsin, Özge ödeme API'sini test etsin.",
            "timestamp": "14:21:02",
        },
    ]
