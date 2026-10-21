"""Tests pour token_logger — le calcul de coût, tokens de cache compris.

Ce module n'avait aucun test : le renommage des champs de cache lors de
l'abstraction multi-provider a fait retomber les compteurs à zéro sans que rien
ne le signale. Ces tests verrouillent le contrat avec `app.llm.protocol.Usage`.
"""

import pytest

from app.llm.protocol import Usage
from app.utils import token_logger
from app.utils.token_logger import get_stats, log_usage, reset_stats

MODEL = "claude-sonnet-4-5"


@pytest.fixture(autouse=True)
def clean_stats(monkeypatch):
    """Compteurs vierges + tarifs fixes : le test ne dépend pas de pricing.json."""
    reset_stats()
    monkeypatch.setattr(
        token_logger,
        "resolve_model_pricing",
        lambda model_id, provider=None: {
            "input": 1e-06,
            "output": 1e-05,
            "cache_write": 1.25e-06,
            "cache_read": 1e-07,
        },
    )
    yield
    reset_stats()


def test_cache_tokens_are_counted():
    """Le bug d'origine : les champs de cache lus sous un autre nom → coût faussé."""
    usage = Usage(
        input_tokens=1_000,
        output_tokens=500,
        cache_creation_tokens=20_000,
        cache_read_tokens=100_000,
    )

    cost = log_usage(usage, "analysis", MODEL)

    # 1_000e-6 + 500e-5 + 20_000e-6*1.25 + 100_000e-7
    assert cost == pytest.approx(0.001 + 0.005 + 0.025 + 0.01)
    stats = get_stats()
    assert stats.cache_creation_tokens == 20_000
    assert stats.cache_read_tokens == 100_000


def test_cache_dominates_the_cost_of_a_cached_call():
    """Sur un appel servi par le cache, ignorer le cache fausse le coût d'un facteur 10+."""
    usage = Usage(input_tokens=200, output_tokens=100, cache_read_tokens=80_000)

    cost = log_usage(usage, "analysis", MODEL)

    cost_without_cache = 200 * 1e-06 + 100 * 1e-05
    assert cost > 5 * cost_without_cache


def test_fully_cached_call_is_not_billed_at_full_input_rate():
    """Appel OpenAI entièrement en cache : 30 000 prompt_tokens dont 30 000 cachés."""
    from types import SimpleNamespace

    from app.llm.openai_client import _to_llm_response

    raw = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))],
        usage=SimpleNamespace(
            prompt_tokens=30_000, completion_tokens=0,
            prompt_tokens_details=SimpleNamespace(cached_tokens=30_000),
        ),
        model="gpt-4o-mini",
    )

    cost = log_usage(_to_llm_response(raw).usage, "analysis", MODEL)

    assert cost == pytest.approx(30_000 * 1e-07)
    assert cost < 30_000 * 1e-06


def test_stats_accumulate_across_calls():
    log_usage(Usage(input_tokens=10, cache_read_tokens=1_000), "analysis", MODEL)
    log_usage(Usage(input_tokens=20, cache_creation_tokens=2_000), "company.iter1", MODEL)

    stats = get_stats()
    assert stats.calls == 2
    assert stats.input_tokens == 30
    assert stats.cache_read_tokens == 1_000
    assert stats.cache_creation_tokens == 2_000
    assert stats.by_operation["analysis"]["cache_read"] == 1_000
    assert stats.by_operation["company.iter1"]["cache_create"] == 2_000


def test_none_cache_fields_count_as_zero():
    """Un client peut laisser un champ à None — ça vaut zéro, pas une erreur."""
    usage = Usage(input_tokens=10, output_tokens=5, cache_read_tokens=None)  # type: ignore[arg-type]

    assert log_usage(usage, "analysis", MODEL) == pytest.approx(10e-06 + 5e-05)


def test_unknown_usage_shape_is_rejected():
    """Compter zéro sur un objet inconnu est exactement ce qui a causé le bug."""

    class AnthropicLikeUsage:
        input_tokens = 100
        output_tokens = 50
        cache_creation_input_tokens = 9_000
        cache_read_input_tokens = 9_000

    with pytest.raises(TypeError, match="app.llm.protocol.Usage"):
        log_usage(AnthropicLikeUsage(), "analysis", MODEL)
