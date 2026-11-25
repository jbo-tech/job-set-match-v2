"""Identifiants du dossier de candidature : candidature, révisions, empreinte entreprise."""

import hashlib
import secrets
import uuid
from datetime import datetime


def new_application_id() -> str:
    """Identifiant stable d'une candidature (UUID v4)."""
    return str(uuid.uuid4())


def new_revision_id(now: datetime | None = None) -> str:
    """Identifiant triable par date `YYYYMMDD-HHMMSS-xxxx` (analyse ou génération).

    Les quatre derniers caractères (hexadécimal aléatoire) départagent deux
    révisions créées dans la même seconde.
    """
    moment = now or datetime.now()
    return f"{moment:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def company_revision_id(fiche_text: str) -> str:
    """Empreinte du contenu d'une fiche entreprise : 12 premiers hex du sha256."""
    return hashlib.sha256(fiche_text.encode("utf-8")).hexdigest()[:12]
