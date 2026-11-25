"""Tests des bornes de validation sur les schémas Pydantic."""

import pytest
from pydantic import ValidationError

from app.models import AnalyzeRequest

# Doit rester aligné sur AnalyzeRequest.content (max_length) et MAX_CLI_CONTENT.
MAX_CONTENT = 50_000


def test_content_rejected_above_max_length():
    """Un payload `content` au-delà de la borne est refusé (anti-coût LLM)."""
    with pytest.raises(ValidationError):
        AnalyzeRequest(
            url="https://example.com/job",
            title="Titre",
            content="x" * (MAX_CONTENT + 1),
        )


def test_content_accepted_at_max_length():
    req = AnalyzeRequest(
        url="https://example.com/job",
        title="Titre",
        content="x" * MAX_CONTENT,
    )
    assert len(req.content) == MAX_CONTENT
MAX_PAGE_HTML = 3_000_000


def test_page_html_optional_and_accepted_at_max_length():
    base = {"url": "https://example.com/job", "title": "Titre", "content": "x"}
    assert AnalyzeRequest(**base).page_html is None
    req = AnalyzeRequest(**base, page_html="h" * MAX_PAGE_HTML)
    assert len(req.page_html) == MAX_PAGE_HTML


def test_page_html_rejected_above_max_length():
    with pytest.raises(ValidationError):
        AnalyzeRequest(
            url="https://example.com/job",
            title="Titre",
            content="x",
            page_html="h" * (MAX_PAGE_HTML + 1),
        )
