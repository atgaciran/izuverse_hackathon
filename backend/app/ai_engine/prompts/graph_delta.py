"""Simultaneous summarization, node categorization, and voice-command prompt builder.

Builds Turkish system prompts, validated few-shot examples, and token-efficient
graph/utterance user prompts for Claude ``generate_graph_delta`` tool_use calls.

Design guarantees:
- Excludes layout coordinates (``position``) and visual metadata
  (``speaker.color``, ``speaker.timestamp``, ``speaker.userId``, ``animated``)
  from serialized graph state to save tokens and keep layout decoupled.
- Preserves all existing nodes/edges and ``pinned: true`` markers so interrupt
  edits are treated as the single source of truth.
- Never mutates caller-provided graph or context inputs.
- Strictly KVKK-compliant logging: logs only technical counts/lengths, never
  raw user speech, speaker names, or diagram text.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional, Union

from pydantic import BaseModel, ValidationError

from app.ai_engine.schemas import GraphState

logger = logging.getLogger(__name__)

DEFAULT_MAX_CONTEXT_MESSAGES = 6


class PromptBuildError(ValueError):
    """Raised when inputs to the graph delta prompt builders are invalid."""


@dataclass(frozen=True)
class FewShotExample:
    """Single validated few-shot demonstration for ``generate_graph_delta``."""

    name: str
    description: str
    current_graph: dict[str, Any]
    speaker_name: str
    utterance: str
    expected_output: dict[str, Any]
    recent_context: tuple[str, ...] = ()


@dataclass(frozen=True)
class GraphDeltaPromptBundle:
    """Ready-to-send ``(system_prompt, user_prompt)`` pair for ``ClaudeClient``."""

    system_prompt: str
    user_prompt: str


# ---------------------------------------------------------------------------
# System Prompt Instructions (Turkish)
# ---------------------------------------------------------------------------

GRAPH_DELTA_SYSTEM_INSTRUCTIONS = """Sen Whiteboard-Live canlı sesli diyagram asistanısın.
Görevin, toplantı veya kriz koordinasyonu sırasında konuşulan Türkçe cümleleri anlık olarak analiz edip mevcut akış şemasına (`current_graph`) uygulanacak minimum, tutarlı ve geçerli JSON yama işlemlerini (`PatchOp`) üretmektir.

Yalnızca `generate_graph_delta` aracını (tool) çağır ve her zaman şemaya birebir uyan yapısal çıktı üret.

## 1. Simultane Özetleme (Birebir Kopyalama Yasağı)
- Kullanıcının uzun veya dağınık konuşma cümlesini asla birebir `label` alanına yapıştırma.
- Tıpkı bir simultane tercüman gibi konuşmanın özünü çıkar ve her düğüm başlığını (`label`) **2–5 kelimelik net, öz bir şema etiketi** hâline getir (örn. `"Kullanıcı Kaydı"`, `"Ödeme İşlemi"`, `"Stok Var mı?"`, `"Kargo API"`).
- Konuşmada önemli teknik ayrıntı, kural veya ek açıklama varsa bunu `label` yerine kısa ve net biçimde `description` alanına aktar.

## 2. Düğüm Kategorileri (`type`) ve Karar Kenarları
Her kavramı mutlaka en doğru kategoriye ayır:
- `start`: Akışı başlatan tetikleyici veya giriş olayı (örn. `"Kullanıcı Siteye Girer"`, `"İhbar Alınır"`).
- `process`: İşlem, eylem veya sistem adımı (örn. `"Ödeme İşlemi"`, `"Veritabanına Kaydet"`).
- `decision`: Koşul, kontrol, soru veya dallanma noktası (örn. `"Ödeme Başarılı mı?"`, `"Stok Var mı?"`).
- `actor`: Kişi, rol, ekip veya dış sistem/servis (örn. `"Müşteri"`, `"Kargo API"`, `"Afet Ekibi"`).
- `note`: Kural, kısıt, hatırlatma, KVKK/güvenlik notu veya yan bilgi (örn. `"Ses Diske Yazılmaz"`).
- `end`: Akışı sonlandıran sonuç veya bitiş durumu (örn. `"Sipariş Tamamlandı"`, `"İşlem İptal"`).

Karar kuralı:
- `decision` tipindeki bir düğümden çıkan **her kenara (`add_edge`) mutlaka anlamlı bir `label` ekle** (örn. `"Evet"`, `"Hayır"`, `"Başarısızsa"`, `"Stok Yoksa"`, `"Acil"`).

## 3. Sesli Düzenleme Komutları (`intent="voice_command"`)
Kullanıcı mevcut şemayı değiştiren bir sesli komut verirse `intent="voice_command"` kullan ve doğru `PatchOp` işlemlerini üret:
- Silme: *"Sepet adımını sil"* → ilgili düğüm için `delete_node` (`target_id`).
- Yeniden adlandırma / güncelleme: *"Onay kutusunu Sipariş Onayı yap"* → `update_node` (`target_id` ile `node.id` birebir aynı olmalıdır; düğümün değişmeyen `type` ve diğer anlamlı alanlarını koru).
- Sıra değiştirme / yeniden bağlama: *"Ödeme adımını kayıttan sonraya al"* → gereksiz eski bağlantıları `delete_edge` ile kaldır, yeni bağlantıları `add_edge` ile kur.
- Kullanıcının bahsettiği düğüm `current_graph` içinde yoksa uydurma ID üretme; güvenli biçimde `operations=[]` dön.

## 4. Yarım Cümle, Dolgu ve Gürültü Koruması (`intent="chitchat"`)
- Konuşma yarım kalmışsa, bağlamsız/anlamsızsa veya yalnızca sohbet, selamlaşma, onaylama, mikrofon testi ya da dolgu sözlerden oluşuyorsa **asla zorla düğüm üretme**.
- Bu durumlarda `intent="chitchat"`, `operations=[]` ve kısa bir `reasoning` dön.

## 5. Interrupt Uyumu ve Tek Doğru Kaynak (`current_graph`)
- `current_graph` her zaman **tek doğru kaynaktır (Single Source of Truth)**.
- Kullanıcının elle sabitlediği (`"pinned": true`) veya manuel düzenlediği düğümleri, açık ve doğrudan bir sesli komut olmadan **asla değiştirme (`update_node`) veya silme (`delete_node`)**.
- `recent_context` içinde geçmişte konuşulmuş olsa bile `current_graph` içinde artık yer almayan düğümler kullanıcı tarafından silinmiştir; bunları **asla geri ekleme**.

## 6. Teknik Patch ve ID Kuralları
- Yalnızca şu işlemleri kullan: `add_node`, `update_node`, `delete_node`, `add_edge`, `delete_edge`.
- Yeni düğüm ID'leri kısa, açıklayıcı ve benzersiz `n_<kisa_ad>` biçiminde, yeni kenar ID'leri `e_<kaynak>_<hedef>` biçiminde olsun; mevcut ID'lerle çakıştırma.
- `position` koordinatı üretme (yerleşimi arayüz otomatik hesaplar).
- `add_edge` işleminde `source` ve `target` mutlaka `current_graph` içinde var olan veya aynı listede daha önce `add_node` ile eklenen düğüm ID'leri olmalıdır.
- Kendi kendine dönen kenar (`source == target`) veya aynı `source`, `target` ve `label` ile mükerrer kenar oluşturma.
- `reasoning` alanında yaptığın kararı Türkçe ve tek kısa cümleyle özetle."""


# ---------------------------------------------------------------------------
# Validated Few-Shot Examples
# ---------------------------------------------------------------------------

GRAPH_DELTA_FEW_SHOT_EXAMPLES: tuple[FewShotExample, ...] = (
    FewShotExample(
        name="simultaneous_summarization_and_categories",
        description="Uzun konuşmayı 2-5 kelimelik özet başlığa indirir, detayı description'a yazar ve start/actor/note kategorilerini ayırır.",
        current_graph={"nodes": [], "edges": []},
        speaker_name="Tolga",
        utterance=(
            "Şimdi kullanıcı önce web sitesine girip üyelik formunu doldurarak sisteme başlasın, "
            "ayrıca KVKK gereği ses verisinin hiçbir şekilde diske kaydedilmediğini de not olarak ekleyelim."
        ),
        expected_output={
            "intent": "graph_update",
            "operations": [
                {
                    "op": "add_node",
                    "node": {
                        "id": "n_user_register",
                        "type": "start",
                        "label": "Kullanıcı Kaydı",
                        "description": "Kullanıcı web sitesine girer ve üyelik formunu doldurur.",
                    },
                },
                {
                    "op": "add_node",
                    "node": {
                        "id": "n_kvkk_note",
                        "type": "note",
                        "label": "Ses Diske Kaydedilmez",
                        "description": "KVKK kapsamında ses akışı yalnızca bellekte işlenir.",
                    },
                },
            ],
            "reasoning": "Giriş adımı özetlenerek start düğümü ve KVKK kısıtı note düğümü olarak eklendi.",
        },
    ),
    FewShotExample(
        name="decision_branching_with_labeled_edges",
        description="Koşul cümlesinden decision ve end düğümleri oluşturur, dallanma kenarlarına anlamlı etiketler koyar.",
        current_graph={
            "nodes": [
                {"id": "n_cart", "type": "process", "label": "Sepet"},
                {"id": "n_payment", "type": "process", "label": "Ödeme İşlemi"},
            ],
            "edges": [
                {"id": "e_cart_payment", "source": "n_cart", "target": "n_payment"},
            ],
        },
        speaker_name="Naima",
        utterance="Ödeme başarılı olursa sipariş tamamlansın, başarısız olursa kullanıcıyı tekrar sepete döndürelim.",
        recent_context=("Özge: Ürünler sepete eklenip ödeme adımına geçsin.",),
        expected_output={
            "intent": "graph_update",
            "operations": [
                {
                    "op": "add_node",
                    "node": {
                        "id": "n_payment_check",
                        "type": "decision",
                        "label": "Ödeme Başarılı mı?",
                    },
                },
                {
                    "op": "add_node",
                    "node": {
                        "id": "n_order_done",
                        "type": "end",
                        "label": "Sipariş Tamamlandı",
                    },
                },
                {
                    "op": "add_edge",
                    "edge": {
                        "id": "e_payment_check",
                        "source": "n_payment",
                        "target": "n_payment_check",
                    },
                },
                {
                    "op": "add_edge",
                    "edge": {
                        "id": "e_check_done",
                        "source": "n_payment_check",
                        "target": "n_order_done",
                        "label": "Evet",
                    },
                },
                {
                    "op": "add_edge",
                    "edge": {
                        "id": "e_check_cart",
                        "source": "n_payment_check",
                        "target": "n_cart",
                        "label": "Başarısızsa",
                    },
                },
            ],
            "reasoning": "Ödeme koşulu için decision düğümü, bitiş düğümü ve etiketli dallanma okları eklendi.",
        },
    ),
    FewShotExample(
        name="voice_command_delete_and_rename",
        description="Sesli silme ve yeniden adlandırma komutlarını delete_node ve update_node işlemlerine çevirir.",
        current_graph={
            "nodes": [
                {"id": "n_register", "type": "start", "label": "Kullanıcı Kaydı"},
                {"id": "n_cart", "type": "process", "label": "Sepet"},
                {"id": "n_confirm", "type": "end", "label": "Onay"},
            ],
            "edges": [
                {"id": "e_reg_cart", "source": "n_register", "target": "n_cart"},
                {"id": "e_cart_confirm", "source": "n_cart", "target": "n_confirm"},
            ],
        },
        speaker_name="Özge",
        utterance="Sepet adımını sil, Onay kutusunu da Sipariş Onayı yap.",
        expected_output={
            "intent": "voice_command",
            "operations": [
                {"op": "delete_node", "target_id": "n_cart"},
                {
                    "op": "update_node",
                    "target_id": "n_confirm",
                    "node": {
                        "id": "n_confirm",
                        "type": "end",
                        "label": "Sipariş Onayı",
                    },
                },
                {
                    "op": "add_edge",
                    "edge": {
                        "id": "e_reg_confirm",
                        "source": "n_register",
                        "target": "n_confirm",
                    },
                },
            ],
            "reasoning": "Sepet düğümü silindi, Onay düğümünün etiketi güncellendi ve akış bağlandı.",
        },
    ),
    FewShotExample(
        name="voice_command_reorder_steps",
        description="Sıra değiştirme komutunu delete_edge ve add_edge ile uygular.",
        current_graph={
            "nodes": [
                {"id": "n_register", "type": "start", "label": "Kullanıcı Kaydı"},
                {"id": "n_address", "type": "process", "label": "Adres Bilgisi"},
                {"id": "n_payment", "type": "process", "label": "Ödeme İşlemi"},
            ],
            "edges": [
                {"id": "e_reg_addr", "source": "n_register", "target": "n_address"},
                {"id": "e_addr_pay", "source": "n_address", "target": "n_payment"},
            ],
        },
        speaker_name="Nihan",
        utterance="Ödeme adımını kayıttan sonraya al, adres bilgisi ödemeden sonra gelsin.",
        expected_output={
            "intent": "voice_command",
            "operations": [
                {"op": "delete_edge", "target_id": "e_reg_addr"},
                {"op": "delete_edge", "target_id": "e_addr_pay"},
                {
                    "op": "add_edge",
                    "edge": {
                        "id": "e_reg_pay",
                        "source": "n_register",
                        "target": "n_payment",
                    },
                },
                {
                    "op": "add_edge",
                    "edge": {
                        "id": "e_pay_addr",
                        "source": "n_payment",
                        "target": "n_address",
                    },
                },
            ],
            "reasoning": "Ödeme adımı kayıttan hemen sonraya alınarak bağlantılar güncellendi.",
        },
    ),
    FewShotExample(
        name="interrupt_pinned_and_deleted_node_respect",
        description="Kullanıcının sabitlediği (pinned: true) düğümü bozmaz ve silinmiş düğümü geri eklemez; yeni aktörü mevcut grafa bağlar.",
        current_graph={
            "nodes": [
                {
                    "id": "n_payment",
                    "type": "process",
                    "label": "Güvenli Ödeme",
                    "pinned": True,
                },
            ],
            "edges": [],
        },
        speaker_name="Tolga",
        utterance="Ödemeden sonra Kargo API bildirim alsın.",
        recent_context=(
            "Özge: Önce sepet adımını ekleyelim.",
            "Nihan: Sepet adımını elle sildim, ödeme sabit kalsın.",
        ),
        expected_output={
            "intent": "graph_update",
            "operations": [
                {
                    "op": "add_node",
                    "node": {
                        "id": "n_cargo_api",
                        "type": "actor",
                        "label": "Kargo API",
                        "description": "Ödeme sonrası kargo bildirimi alan dış sistem.",
                    },
                },
                {
                    "op": "add_edge",
                    "edge": {
                        "id": "e_payment_cargo",
                        "source": "n_payment",
                        "target": "n_cargo_api",
                    },
                },
            ],
            "reasoning": "Sabitlenen ödeme düğümü korunarak Kargo API aktörü eklendi ve bağlandı.",
        },
    ),
    FewShotExample(
        name="incomplete_utterance_chitchat_guard",
        description="Yarım kalmış veya anlamsız cümlede zorla düğüm üretmez, chitchat döner.",
        current_graph={
            "nodes": [
                {"id": "n_register", "type": "start", "label": "Kullanıcı Kaydı"},
            ],
            "edges": [],
        },
        speaker_name="Özge",
        utterance="Şimdi şey yapalım da hani birazdan...",
        expected_output={
            "intent": "chitchat",
            "operations": [],
            "reasoning": "Yarım kalmış ve şema işlemi içermeyen ifade olduğu için değişiklik yapılmadı.",
        },
    ),
)


# ---------------------------------------------------------------------------
# Internal Helpers & Input Coercion
# ---------------------------------------------------------------------------


def _coerce_graph_state(
    current_graph: Union[GraphState, BaseModel, dict[str, Any]],
) -> GraphState:
    """Validate and copy ``current_graph`` into ``schemas.GraphState``."""
    if isinstance(current_graph, GraphState):
        return current_graph.model_copy(deep=True)
    if isinstance(current_graph, BaseModel):
        try:
            return GraphState.model_validate(current_graph.model_dump(by_alias=True))
        except ValidationError as exc:
            raise PromptBuildError(
                f"current_graph failed GraphState validation ({exc.error_count()} error(s))."
            ) from exc
    if isinstance(current_graph, dict):
        try:
            return GraphState.model_validate(current_graph)
        except ValidationError as exc:
            raise PromptBuildError(
                f"current_graph dict failed GraphState validation ({exc.error_count()} error(s))."
            ) from exc
    raise PromptBuildError(
        f"current_graph must be a GraphState, BaseModel, or dict (got {type(current_graph).__name__})."
    )


def _require_non_empty_str(value: Any, field_name: str) -> str:
    """Ensure input is a non-empty, non-whitespace string and return trimmed text."""
    if not isinstance(value, str):
        raise PromptBuildError(
            f"{field_name} must be a non-empty str (got {type(value).__name__})."
        )
    cleaned = value.strip()
    if not cleaned:
        raise PromptBuildError(f"{field_name} cannot be empty or whitespace-only.")
    return cleaned


def _validate_recent_context(
    recent_context: Optional[Sequence[str]],
    max_context_messages: int,
) -> list[str]:
    """Validate and slice ``recent_context`` to the latest ``max_context_messages`` items."""
    if (
        isinstance(max_context_messages, bool)
        or not isinstance(max_context_messages, int)
        or max_context_messages < 0
    ):
        raise PromptBuildError(
            "max_context_messages must be an integer >= 0 "
            f"(got {type(max_context_messages).__name__})."
        )

    if recent_context is None:
        return []

    if isinstance(recent_context, (str, bytes, dict)) or not isinstance(recent_context, Sequence):
        raise PromptBuildError(
            "recent_context must be a sequence of strings or None "
            f"(got {type(recent_context).__name__})."
        )

    cleaned_items: list[str] = []
    for idx, item in enumerate(recent_context):
        if not isinstance(item, str):
            raise PromptBuildError(
                f"recent_context[{idx}] must be a str (got {type(item).__name__})."
            )
        cleaned = item.strip()
        if cleaned:
            cleaned_items.append(cleaned)

    if max_context_messages == 0:
        return []
    return cleaned_items[-max_context_messages:]


def _compact_json(payload: Any) -> str:
    """Serialize payload as readable, UTF-8-preserving compact JSON."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------
# Public Serialization & Prompt Builders
# ---------------------------------------------------------------------------


def serialize_graph_for_prompt(
    current_graph: Union[GraphState, BaseModel, dict[str, Any]],
) -> dict[str, Any]:
    """Serialize ``current_graph`` into a token-efficient dict for LLM prompting.

    Keeps all existing nodes and edges for interrupt consistency, while stripping
    canvas coordinates (``position``) and visual metadata (``speaker.color``,
    ``speaker.timestamp``, ``speaker.userId``, ``animated``).
    """
    graph = _coerce_graph_state(current_graph)

    serialized_nodes: list[dict[str, Any]] = []
    for node in graph.nodes:
        node_entry: dict[str, Any] = {
            "id": node.id,
            "type": node.type,
            "label": node.label,
        }
        if node.description is not None:
            desc = node.description.strip()
            if desc:
                node_entry["description"] = desc
        if node.speaker is not None:
            node_entry["speaker"] = node.speaker.name
        if node.pinned:
            node_entry["pinned"] = True
        serialized_nodes.append(node_entry)

    serialized_edges: list[dict[str, Any]] = []
    for edge in graph.edges:
        edge_entry: dict[str, Any] = {
            "id": edge.id,
            "source": edge.source,
            "target": edge.target,
        }
        if edge.label is not None:
            edge_label = edge.label.strip()
            if edge_label:
                edge_entry["label"] = edge_label
        serialized_edges.append(edge_entry)

    return {
        "nodes": serialized_nodes,
        "edges": serialized_edges,
    }


def format_few_shot_examples(
    examples: Sequence[FewShotExample] = GRAPH_DELTA_FEW_SHOT_EXAMPLES,
) -> str:
    """Format few-shot examples into a structured Turkish prompt section."""
    if isinstance(examples, (str, bytes, dict)) or not isinstance(examples, Sequence):
        raise PromptBuildError(
            f"examples must be a sequence of FewShotExample (got {type(examples).__name__})."
        )

    sections: list[str] = ["## Örnekler (Few-Shot)"]
    for idx, example in enumerate(examples, start=1):
        if not isinstance(example, FewShotExample):
            raise PromptBuildError(
                f"examples[{idx - 1}] must be a FewShotExample (got {type(example).__name__})."
            )
        lines = [
            f"### Örnek {idx}: {example.name}",
            f"Senaryo: {example.description}",
            f"Mevcut Graf: {_compact_json(example.current_graph)}",
        ]
        if example.recent_context:
            context_text = " | ".join(example.recent_context)
            lines.append(f"Son Konuşmalar: {context_text}")
        lines.append(f'Yeni Konuşma ({example.speaker_name}): "{example.utterance}"')
        lines.append(f"Beklenen Tool Çıktısı: {_compact_json(example.expected_output)}")
        sections.append("\n".join(lines))

    return "\n\n".join(sections)


def build_graph_delta_system_prompt(*, include_few_shot: bool = True) -> str:
    """Build the Turkish system prompt for ``ClaudeClient.generate_graph_delta``."""
    if not isinstance(include_few_shot, bool):
        raise PromptBuildError(
            f"include_few_shot must be a bool (got {type(include_few_shot).__name__})."
        )

    if not include_few_shot:
        return GRAPH_DELTA_SYSTEM_INSTRUCTIONS

    return f"{GRAPH_DELTA_SYSTEM_INSTRUCTIONS}\n\n{format_few_shot_examples()}"


def build_graph_delta_user_prompt(
    current_graph: Union[GraphState, BaseModel, dict[str, Any]],
    new_utterance: str,
    speaker_name: str,
    recent_context: Optional[Sequence[str]] = None,
    *,
    max_context_messages: int = DEFAULT_MAX_CONTEXT_MESSAGES,
) -> str:
    """Build the user message containing sanitized graph state, context, and utterance."""
    cleaned_utterance = _require_non_empty_str(new_utterance, "new_utterance")
    cleaned_speaker = _require_non_empty_str(speaker_name, "speaker_name")
    serialized_graph = serialize_graph_for_prompt(current_graph)
    context_items = _validate_recent_context(recent_context, max_context_messages)

    pinned_count = sum(1 for node in serialized_graph["nodes"] if node.get("pinned") is True)
    logger.debug(
        "graph_delta_prompt_built nodes=%d edges=%d pinned=%d context_messages=%d utterance_len=%d",
        len(serialized_graph["nodes"]),
        len(serialized_graph["edges"]),
        pinned_count,
        len(context_items),
        len(cleaned_utterance),
    )

    context_block = (
        "\n".join(f"- {line}" for line in context_items)
        if context_items
        else "(Yok)"
    )

    return (
        "## Mevcut Graf (`current_graph` — Tek Doğru Kaynak)\n"
        f"```json\n{_compact_json(serialized_graph)}\n```\n\n"
        "## Son Konuşma Bağlamı (`recent_context`)\n"
        f"{context_block}\n\n"
        "## Yeni Konuşma\n"
        f"- Konuşmacı: {cleaned_speaker}\n"
        f"- İfade: {cleaned_utterance}\n\n"
        "Yukarıdaki kurallara göre `generate_graph_delta` aracını çağır."
    )


def build_graph_delta_prompts(
    current_graph: Union[GraphState, BaseModel, dict[str, Any]],
    new_utterance: str,
    speaker_name: str,
    recent_context: Optional[Sequence[str]] = None,
    *,
    include_few_shot: bool = True,
    max_context_messages: int = DEFAULT_MAX_CONTEXT_MESSAGES,
) -> GraphDeltaPromptBundle:
    """Build both system and user prompts for a single graph delta LLM call."""
    system_prompt = build_graph_delta_system_prompt(include_few_shot=include_few_shot)
    user_prompt = build_graph_delta_user_prompt(
        current_graph=current_graph,
        new_utterance=new_utterance,
        speaker_name=speaker_name,
        recent_context=recent_context,
        max_context_messages=max_context_messages,
    )
    return GraphDeltaPromptBundle(system_prompt=system_prompt, user_prompt=user_prompt)
