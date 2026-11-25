"""Tests des identifiants du dossier de candidature."""

import re
import uuid
from datetime import datetime

from app.utils.ids import company_revision_id, new_application_id, new_revision_id

REVISION_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")


def test_application_id_is_uuid4():
    assert uuid.UUID(new_application_id()).version == 4


def test_revision_id_format_and_uniqueness():
    first, second = new_revision_id(), new_revision_id()
    assert REVISION_RE.match(first)
    assert first != second


def test_revision_id_uses_given_date():
    assert new_revision_id(datetime(2026, 11, 1, 9, 5, 3)).startswith(
        "20261101-090503-"
    )


def test_revision_ids_sort_by_date():
    earlier = new_revision_id(datetime(2026, 11, 1, 9, 0, 0))
    later = new_revision_id(datetime(2026, 11, 1, 9, 0, 1))
    assert sorted([later, earlier]) == [earlier, later]


def test_company_revision_id_is_deterministic_fingerprint():
    assert company_revision_id("fiche") == company_revision_id("fiche")
    assert company_revision_id("fiche") != company_revision_id("fiche2")
    assert re.fullmatch(r"[0-9a-f]{12}", company_revision_id("fiche"))
