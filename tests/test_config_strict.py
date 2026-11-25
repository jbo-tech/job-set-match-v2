"""Le schéma de config.yaml refuse toute clé inconnue, à tous les niveaux."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from app.config import AppConfig, load_app_config

EXAMPLE = Path(__file__).resolve().parent.parent / "config.example.yaml"


def _raw_example(vault_root: Path) -> dict:
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    raw["vault"]["vault_root"] = str(vault_root)
    return raw


def test_example_config_loads(tmp_path):
    """config.example.yaml reste chargeable (vault_root remplacé par un tmp)."""
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(_raw_example(tmp_path)), encoding="utf-8")

    assert load_app_config(path).vault.vault_root == tmp_path


def test_unknown_key_in_vault_paths_rejected(tmp_path):
    raw = _raw_example(tmp_path)
    raw["vault"]["paths"]["companie"] = "02_Companies"
    with pytest.raises(ValidationError, match="companie"):
        AppConfig(**raw)


def test_unknown_key_in_personal_doc_rejected(tmp_path):
    raw = _raw_example(tmp_path)
    # Clé prise dans le fichier : le test ne dépend pas d'un doc perso précis.
    first = next(iter(raw["vault"]["personal_docs"]))
    raw["vault"]["personal_docs"][first]["cach"] = False
    with pytest.raises(ValidationError, match="cach"):
        AppConfig(**raw)


def test_unknown_key_in_vault_rejected(tmp_path):
    raw = _raw_example(tmp_path)
    raw["vault"]["vault_rot"] = "x"
    with pytest.raises(ValidationError, match="vault_rot"):
        AppConfig(**raw)


def test_unknown_key_in_temperatures_rejected(tmp_path):
    raw = _raw_example(tmp_path)
    raw["llm"]["temperatures"]["generatoin"] = 0.9
    with pytest.raises(ValidationError) as exc_info:
        AppConfig(**raw)
    message = str(exc_info.value)
    assert "generatoin" in message
    assert "analysis" in message and "generation" in message and "outreach" in message


def test_extraction_accepted_in_models_and_temperatures(tmp_path):
    raw = _raw_example(tmp_path)
    raw["llm"]["models"]["extraction"] = "claude-haiku-test"
    raw["llm"]["temperatures"]["extraction"] = 0.0
    config = AppConfig(**raw)

    assert config.llm.models.resolve("extraction") == "claude-haiku-test"
    assert config.llm.temperatures["extraction"] == 0.0


def test_extraction_model_falls_back_to_default(tmp_path):
    config = AppConfig(**_raw_example(tmp_path))

    assert config.llm.models.extraction == ""
    assert config.llm.models.resolve("extraction") == config.llm.models.default


def test_unknown_key_in_models_still_rejected(tmp_path):
    raw = _raw_example(tmp_path)
    raw["llm"]["models"]["extractoin"] = "x"
    with pytest.raises(ValidationError, match="extractoin"):
        AppConfig(**raw)
