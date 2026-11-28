"""Deterministic noise and Turkish chitchat pre-filter for the AI engine.

Filters out empty utterances, ultra-short noise, punctuation/numeric-only
artifacts, vocal fillers, and Turkish chitchat/mic-check phrases before any
Claude API call is made, returning a ready-to-use ``GraphDeltaResult`` with
``intent="chitchat"`` and ``operations=[]``.

Design guarantees:
- Purely deterministic and side-effect free (no external I/O or network calls).
- Preserves real diagramming utterances and voice editing commands without
  false positives.
- Strictly KVKK-compliant logging: never logs raw user speech or personal data;
  emits only technical metrics (``skipped``, ``reason``, ``char_len``,
  ``word_count``).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Optional

from app.ai_engine.schemas import GraphDeltaResult

logger = logging.getLogger(__name__)

# Machine-readable reason codes (KVKK-safe for logging and telemetry)
REASON_PASS_THROUGH = "pass_through"
REASON_EMPTY_INPUT = "empty_input"
REASON_PUNCTUATION_ONLY = "punctuation_only"
REASON_NUMERIC_ONLY = "numeric_only"
REASON_TOO_SHORT = "too_short"
REASON_FILLER_NOISE = "filler_noise"
REASON_CHITCHAT_PHRASE = "chitchat_phrase"

DEFAULT_MIN_LENGTH = 2

# Invisible/zero-width Unicode characters occasionally emitted by STT engines
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad]")
_WHITESPACE_RE = re.compile(r"\s+")
# Token extraction: keeps Unicode letters and digits (including Turkish chars)
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

# Elongated Turkish vocal hesitation fillers & laughter (matched on normalized tokens)
_VOCAL_FILLER_RE = re.compile(
    r"^(?:"
    r"ı+|e+|a+|o+|ö+|u+|ü+|m+|n+|ş+|"
    r"h+m+|h+ı+m+|h+a+h+(?:a+h*)*|h+e+h+(?:e+h*)*|a+h+a+(?:h+a*)*|"
    r"e+h+|o+h+|a+h+|u+f+|ö+f+|p+f+"
    r")$"
)

# Standalone Turkish filler, hesitation, greeting, and backchannel tokens.
# An utterance is skipped ONLY when every token in it belongs to this set
# (or matches _VOCAL_FILLER_RE), so real sentences like "Tamam, sepet adımını sil"
# pass through untouched.
_DEFAULT_FILLER_TOKENS: frozenset[str] = frozenset(
    {
        # Hesitation / discourse fillers
        "şey",
        "yani",
        "işte",
        "falan",
        "filan",
        "hani",
        "ya",
        "yaa",
        "ee",
        "eee",
        "ıı",
        "ııı",
        "aa",
        "aaa",
        "mm",
        "mmm",
        "hm",
        "hmm",
        "hım",
        "hımm",
        # Standalone confirmations / backchannels
        "evet",
        "hayır",
        "yok",
        "tamam",
        "tamamdır",
        "peki",
        "olur",
        "oldu",
        "okey",
        "ok",
        "okay",
        "aynen",
        "anladım",
        "anlıyorum",
        "doğru",
        "tabii",
        "tabi",
        "elbette",
        "harika",
        "süper",
        "güzel",
        "mükemmel",
        # Greetings / farewells / politeness
        "alo",
        "merhaba",
        "selam",
        "selamlar",
        "günaydın",
        "tünaydın",
        "görüşürüz",
        "hoşçakal",
        "hoşçakalın",
        "bay",
        "bye",
        "pardon",
        "özür",
        "teşekkür",
        "teşekkürler",
        "sağol",
        "sağolun",
        "eyvallah",
        "efendim",
        "buyurun",
        "buyrun",
        "lütfen",
        "dinliyorum",
        "hazırım",
        "bekle",
        "bekleyin",
    }
)

# Multi-word Turkish chitchat, mic-check, greeting, and pause phrases.
# Stored in Turkish-lowercased, punctuation-stripped, single-space form.
_DEFAULT_CHITCHAT_PHRASES: frozenset[str] = frozenset(
    {
        # Mic / audio / screen checks
        "sesim geliyor mu",
        "sesim geliyor mu acaba",
        "sesim net geliyor mu",
        "ses geliyor mu",
        "ses kontrol",
        "ses deneme",
        "ses bir iki",
        "test bir iki",
        "mikrofon açık mı",
        "mikrofon çalışıyor mu",
        "beni duyuyor musunuz",
        "beni duyabiliyor musunuz",
        "duyuyor musunuz",
        "duyabiliyor musunuz",
        "ekranım görünüyor mu",
        "ekranı görüyor musunuz",
        "ekran paylaşımı görünüyor mu",
        "kamera açık mı",
        # Short pauses / waiting
        "bir saniye",
        "bi saniye",
        "bir dakika",
        "bi dakika",
        "bir saniye bekleyin",
        "bi saniye bekleyin",
        "bir dakika bekleyin",
        "bi dakika bekleyin",
        "hemen geliyorum",
        "bir dakika hemen geliyorum",
        "bekleyin lütfen",
        "şimdi bir saniye",
        # Greetings / small talk / politeness
        "merhaba arkadaşlar",
        "merhaba herkese",
        "herkese merhaba",
        "selam arkadaşlar",
        "selam herkese",
        "herkese selam",
        "iyi günler",
        "iyi akşamlar",
        "iyi geceler",
        "hoş geldiniz",
        "hoş bulduk",
        "nasılsınız",
        "nasılsın",
        "ne haber",
        "naber",
        "iyiyim teşekkürler",
        "iyiyim sağol",
        "iyiyim sağ olun",
        "herkes burada mı",
        "herkes hazır mı",
        "kusura bakmayın",
        "kusura bakma",
        "özür dilerim",
        "teşekkür ederim",
        "çok teşekkür ederim",
        "çok teşekkürler",
        "sağ olun",
        "rica ederim",
        "eline sağlık",
        "elinize sağlık",
        "kolay gelsin",
        "tamam o zaman",
        "olur o zaman",
        "peki o zaman",
    }
)


class CommandParseError(ValueError):
    """Raised when command parser inputs or configuration are invalid."""


@dataclass(frozen=True)
class CommandParseResult:
    """Structured pre-filter outcome ready for ``delta_service.py``.

    Attributes:
        should_skip_llm: ``True`` when the utterance was classified as noise or
            chitchat and should not be sent to Claude.
        reason: Machine-readable, KVKK-safe reason code.
        cleaned_text: Whitespace-normalized text (original casing preserved) for
            downstream LLM prompting when ``should_skip_llm`` is ``False``.
        char_len: Character length of ``cleaned_text``.
        word_count: Alphanumeric word token count of ``cleaned_text``.
        short_circuit_result: Pre-built ``GraphDeltaResult(intent="chitchat",
            operations=[])`` when ``should_skip_llm`` is ``True``; ``None``
            otherwise.
    """

    should_skip_llm: bool
    reason: str
    cleaned_text: str
    char_len: int
    word_count: int
    short_circuit_result: Optional[GraphDeltaResult] = None


def _turkish_lower(value: str) -> str:
    """Lowercase text with Turkish ``İ -> i`` and ``I -> ı`` handling."""
    normalized = unicodedata.normalize("NFC", value)
    return normalized.replace("İ", "i").replace("I", "ı").lower()


def _clean_whitespace(value: str) -> str:
    """Strip zero-width characters and collapse whitespace runs."""
    without_zw = _ZERO_WIDTH_RE.sub("", value)
    return _WHITESPACE_RE.sub(" ", without_zw).strip()


def _tokenize_normalized(cleaned_text: str) -> list[str]:
    """Return Turkish-lowercased alphanumeric word tokens."""
    return _TOKEN_RE.findall(_turkish_lower(cleaned_text))


def _is_filler_token(token: str, filler_tokens: frozenset[str]) -> bool:
    """Return True if a single normalized token is a filler or vocal noise."""
    return token in filler_tokens or bool(_VOCAL_FILLER_RE.fullmatch(token))


def _strip_edge_fillers(
    tokens: list[str],
    filler_tokens: frozenset[str],
) -> list[str]:
    """Trim leading/trailing filler tokens to match wrapped chitchat phrases."""
    start = 0
    end = len(tokens)
    while start < end and _is_filler_token(tokens[start], filler_tokens):
        start += 1
    while end > start and _is_filler_token(tokens[end - 1], filler_tokens):
        end -= 1
    return tokens[start:end]


def _build_short_circuit_delta(reason: str) -> GraphDeltaResult:
    """Build a schema-compliant chitchat ``GraphDeltaResult``."""
    return GraphDeltaResult(
        intent="chitchat",
        operations=[],
        reasoning=f"pre_filter:{reason}",
    )


class CommandParser:
    """Deterministic pre-filter that intercepts noise and Turkish chitchat."""

    def __init__(
        self,
        *,
        min_length: int = DEFAULT_MIN_LENGTH,
        extra_filler_tokens: Optional[Iterable[str]] = None,
        extra_chitchat_phrases: Optional[Iterable[str]] = None,
    ) -> None:
        if isinstance(min_length, bool) or not isinstance(min_length, int) or min_length < 1:
            raise CommandParseError(
                f"min_length must be a positive integer (got {type(min_length).__name__})."
            )
        self._min_length = min_length

        filler_tokens = set(_DEFAULT_FILLER_TOKENS)
        if extra_filler_tokens is not None:
            for item in extra_filler_tokens:
                if not isinstance(item, str):
                    raise CommandParseError(
                        "extra_filler_tokens items must be strings "
                        f"(got {type(item).__name__})."
                    )
                tokens = _tokenize_normalized(_clean_whitespace(item))
                if len(tokens) != 1:
                    raise CommandParseError(
                        "Each extra_filler_tokens item must contain exactly one word token."
                    )
                filler_tokens.add(tokens[0])
        self._filler_tokens = frozenset(filler_tokens)

        chitchat_phrases = set(_DEFAULT_CHITCHAT_PHRASES)
        if extra_chitchat_phrases is not None:
            for item in extra_chitchat_phrases:
                if not isinstance(item, str):
                    raise CommandParseError(
                        "extra_chitchat_phrases items must be strings "
                        f"(got {type(item).__name__})."
                    )
                tokens = _tokenize_normalized(_clean_whitespace(item))
                if not tokens:
                    raise CommandParseError(
                        "Each extra_chitchat_phrases item must contain at least one word token."
                    )
                chitchat_phrases.add(" ".join(tokens))
        self._chitchat_phrases = frozenset(chitchat_phrases)

    @property
    def min_length(self) -> int:
        """Minimum meaningful character length required to reach the LLM."""
        return self._min_length

    def parse(self, text: str) -> CommandParseResult:
        """Evaluate an utterance and decide whether to short-circuit before Claude.

        Raises:
            CommandParseError: If ``text`` is ``None`` or not a ``str``.
        """
        if not isinstance(text, str):
            raise CommandParseError(
                f"text must be a str (got {type(text).__name__})."
            )

        cleaned = _clean_whitespace(text)
        char_len = len(cleaned)

        if not cleaned:
            return self._skip(REASON_EMPTY_INPUT, cleaned="", char_len=0, word_count=0)

        tokens = _tokenize_normalized(cleaned)
        word_count = len(tokens)

        if not tokens:
            return self._skip(
                REASON_PUNCTUATION_ONLY,
                cleaned=cleaned,
                char_len=char_len,
                word_count=0,
            )

        if all(token.isdigit() for token in tokens):
            return self._skip(
                REASON_NUMERIC_ONLY,
                cleaned=cleaned,
                char_len=char_len,
                word_count=word_count,
            )

        alnum_len = sum(len(token) for token in tokens)
        if char_len < self._min_length or alnum_len < self._min_length:
            return self._skip(
                REASON_TOO_SHORT,
                cleaned=cleaned,
                char_len=char_len,
                word_count=word_count,
            )

        normalized_phrase = " ".join(tokens)
        if normalized_phrase in self._chitchat_phrases:
            return self._skip(
                REASON_CHITCHAT_PHRASE,
                cleaned=cleaned,
                char_len=char_len,
                word_count=word_count,
            )

        if all(_is_filler_token(token, self._filler_tokens) for token in tokens):
            return self._skip(
                REASON_FILLER_NOISE,
                cleaned=cleaned,
                char_len=char_len,
                word_count=word_count,
            )

        core_tokens = _strip_edge_fillers(tokens, self._filler_tokens)
        if core_tokens and " ".join(core_tokens) in self._chitchat_phrases:
            return self._skip(
                REASON_CHITCHAT_PHRASE,
                cleaned=cleaned,
                char_len=char_len,
                word_count=word_count,
            )

        logger.debug(
            "command_parser_evaluated skipped=%s reason=%s char_len=%d word_count=%d",
            False,
            REASON_PASS_THROUGH,
            char_len,
            word_count,
        )
        return CommandParseResult(
            should_skip_llm=False,
            reason=REASON_PASS_THROUGH,
            cleaned_text=cleaned,
            char_len=char_len,
            word_count=word_count,
            short_circuit_result=None,
        )

    def _skip(
        self,
        reason: str,
        *,
        cleaned: str,
        char_len: int,
        word_count: int,
    ) -> CommandParseResult:
        logger.debug(
            "command_parser_evaluated skipped=%s reason=%s char_len=%d word_count=%d",
            True,
            reason,
            char_len,
            word_count,
        )
        return CommandParseResult(
            should_skip_llm=True,
            reason=reason,
            cleaned_text=cleaned,
            char_len=char_len,
            word_count=word_count,
            short_circuit_result=_build_short_circuit_delta(reason),
        )


_DEFAULT_PARSER = CommandParser()


def parse_utterance(text: str) -> CommandParseResult:
    """Pre-filter a spoken utterance using the default ``CommandParser``."""
    return _DEFAULT_PARSER.parse(text)
