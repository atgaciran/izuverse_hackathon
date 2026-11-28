"""Isolated, deterministic pytest suite for ``app.ai_engine.services.command_parser``."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from app.ai_engine.schemas import GraphDeltaResult
from app.ai_engine.services import (
    REASON_CHITCHAT_PHRASE,
    REASON_EMPTY_INPUT,
    REASON_FILLER_NOISE,
    REASON_NUMERIC_ONLY,
    REASON_PASS_THROUGH,
    REASON_PUNCTUATION_ONLY,
    REASON_TOO_SHORT,
    CommandParseError,
    CommandParser,
    CommandParseResult,
    parse_utterance,
)


# ---------------------------------------------------------------------------
# Happy Path — Real Diagram Sentences & Voice Editing Commands Pass Through
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "utterance, expected_cleaned",
    [
        ("Sepet adımını sil", "Sepet adımını sil"),
        ("Ödeme adımını ekle", "Ödeme adımını ekle"),
        ("Ödeme başarılı mı?", "Ödeme başarılı mı?"),
        ("  Kullanıcı   siteye girer  ", "Kullanıcı siteye girer"),
        ("Tamam, sepet adımını silelim.", "Tamam, sepet adımını silelim."),
        ("Evet, ödeme başarısız olursa kullanıcıyı sepete döndürelim", "Evet, ödeme başarısız olursa kullanıcıyı sepete döndürelim"),
    ],
)
def test_real_diagram_and_voice_commands_pass_through(
    utterance: str,
    expected_cleaned: str,
) -> None:
    result = parse_utterance(utterance)

    assert isinstance(result, CommandParseResult)
    assert result.should_skip_llm is False
    assert result.reason == REASON_PASS_THROUGH
    assert result.cleaned_text == expected_cleaned
    assert result.char_len == len(expected_cleaned)
    assert result.word_count >= 2
    assert result.short_circuit_result is None


# ---------------------------------------------------------------------------
# Edge Cases — Empty, Punctuation, Numeric, and Ultra-Short Noise
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "utterance, expected_reason",
    [
        ("", REASON_EMPTY_INPUT),
        ("   \t\n  ", REASON_EMPTY_INPUT),
        ("\u200b\ufeff", REASON_EMPTY_INPUT),
        ("...", REASON_PUNCTUATION_ONLY),
        ("?!? — ()", REASON_PUNCTUATION_ONLY),
        ("12345", REASON_NUMERIC_ONLY),
        ("1, 2, 3.", REASON_NUMERIC_ONLY),
        ("a", REASON_TOO_SHORT),
        ("e.", REASON_TOO_SHORT),
        ("ı...", REASON_TOO_SHORT),
    ],
)
def test_empty_short_punctuation_and_numeric_noise_are_filtered(
    utterance: str,
    expected_reason: str,
) -> None:
    result = parse_utterance(utterance)

    assert result.should_skip_llm is True
    assert result.reason == expected_reason
    assert isinstance(result.short_circuit_result, GraphDeltaResult)
    assert result.short_circuit_result.intent == "chitchat"
    assert result.short_circuit_result.operations == []
    assert result.short_circuit_result.reasoning == f"pre_filter:{expected_reason}"


# ---------------------------------------------------------------------------
# Edge Cases — Turkish Vocal Fillers & Chitchat Phrases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "utterance",
    [
        "ııı",
        "Iııı...",
        "eee",
        "şey",
        "alo?",
        "TAMAM",
        "evet",
        "hayır",
        "merhaba!",
        "eee, şey... tamam",
        "hmmm aynen",
    ],
)
def test_turkish_fillers_and_backchannels_are_filtered(utterance: str) -> None:
    result = parse_utterance(utterance)

    assert result.should_skip_llm is True
    assert result.reason == REASON_FILLER_NOISE
    assert result.short_circuit_result is not None
    assert result.short_circuit_result.intent == "chitchat"
    assert result.short_circuit_result.operations == []


@pytest.mark.parametrize(
    "utterance",
    [
        "Sesim geliyor mu?",
        "Bir saniye",
        "bi dakika bekleyin",
        "Merhaba, sesim geliyor mu?",
        "İyi günler",
        "Alo, beni duyuyor musunuz?",
        "Tamam o zaman",
    ],
)
def test_turkish_chitchat_phrases_are_filtered(utterance: str) -> None:
    result = parse_utterance(utterance)

    assert result.should_skip_llm is True
    assert result.reason == REASON_CHITCHAT_PHRASE
    assert result.short_circuit_result is not None
    assert result.short_circuit_result.intent == "chitchat"
    assert result.short_circuit_result.operations == []


def test_turkish_case_folding_on_chitchat_phrases() -> None:
    for phrase in ("İYİ GÜNLER!", "MERHABA ARKADAŞLAR", "SESİM GELİYOR MU?"):
        result = parse_utterance(phrase)
        assert result.should_skip_llm is True
        assert result.reason == REASON_CHITCHAT_PHRASE
        assert result.short_circuit_result is not None
        assert result.short_circuit_result.intent == "chitchat"
        assert result.short_circuit_result.operations == []


# ---------------------------------------------------------------------------
# Custom CommandParser Configuration (Happy Path + Invalid Config Errors)
# ---------------------------------------------------------------------------


def test_custom_command_parser_options() -> None:
    parser = CommandParser(
        min_length=4,
        extra_filler_tokens=["hıhı"],
        extra_chitchat_phrases=["kamera dondu mu"],
    )

    assert parser.min_length == 4
    assert parser.parse("xyz").reason == REASON_TOO_SHORT
    assert parser.parse("hıhı").reason == REASON_FILLER_NOISE
    assert parser.parse("Kamera dondu mu?").reason == REASON_CHITCHAT_PHRASE
    assert parser.parse("Kargo adımını ekle").should_skip_llm is False


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_length": 0},
        {"min_length": -2},
        {"min_length": True},
        {"min_length": "2"},
        {"extra_filler_tokens": [123]},
        {"extra_filler_tokens": ["iki kelime"]},
        {"extra_chitchat_phrases": [None]},
        {"extra_chitchat_phrases": ["..."]},
    ],
)
def test_invalid_command_parser_config_raises(kwargs: dict[str, Any]) -> None:
    with pytest.raises(CommandParseError):
        CommandParser(**kwargs)


# ---------------------------------------------------------------------------
# Input Validation & Error Handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "invalid_input",
    [None, 42, 3.14, ["Sepet adımını sil"], {"text": "Ödeme"}, b"merhaba"],
)
def test_invalid_input_types_raise_command_parse_error(invalid_input: Any) -> None:
    with pytest.raises(CommandParseError, match="text must be a str"):
        parse_utterance(invalid_input)


# ---------------------------------------------------------------------------
# KVKK Privacy — Logs Must Never Leak Raw User Speech or PII
# ---------------------------------------------------------------------------


def test_kvkk_logs_emit_only_technical_metrics_no_raw_speech(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sensitive_utterance = "Ahmet Yılmaz 12345678901 ödeme adımını eklesin"
    chitchat_utterance = "Sesim geliyor mu?"

    with caplog.at_level(logging.DEBUG, logger="app.ai_engine.services.command_parser"):
        parse_utterance(sensitive_utterance)
        parse_utterance(chitchat_utterance)

    log_output = "\n".join(record.getMessage() for record in caplog.records)

    assert "Ahmet" not in log_output
    assert "Yılmaz" not in log_output
    assert "12345678901" not in log_output
    assert "Sesim geliyor mu" not in log_output
    assert f"reason={REASON_PASS_THROUGH}" in log_output
    assert f"reason={REASON_CHITCHAT_PHRASE}" in log_output
    assert "skipped=False" in log_output
    assert "skipped=True" in log_output
    assert "char_len=" in log_output
    assert "word_count=" in log_output
