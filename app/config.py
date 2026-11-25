"""Configuration centralisée — secrets via .env, métier via config.yaml."""

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.vault_layout import VaultLayout

_CENTRAL_KEYS = Path.home() / ".config" / "llm-provider-keys" / "providers.env"
_LOCAL_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_CENTRAL_KEYS)
load_dotenv(_LOCAL_ENV, override=True)


class ProviderConfig(BaseModel):
    """Provider compatible OpenAI déclaré dans config.yaml.

    Sert les passerelles (OpenRouter, opencode) et les serveurs locaux : ce sont
    les seuls cas où l'adresse de l'API ne peut pas être déduite du nom du
    modèle. La clé n'est jamais écrite ici — seul le **nom** de la variable
    d'environnement qui la porte l'est (`.env` ou le magasin central).
    """

    model_config = ConfigDict(extra="forbid")

    base_url: str
    api_key_env: str

    @field_validator("base_url")
    @classmethod
    def _http_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError(f"base_url doit commencer par http:// ou https:// : {v!r}")
        return v

    @field_validator("api_key_env")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError(
                "api_key_env est obligatoire : nommer la variable qui porte la clé"
            )
        return v


class LLMModelsConfig(BaseModel):
    """Mapping modèles par service."""

    model_config = ConfigDict(extra="forbid")

    default: str = "claude-sonnet-4-20250514"
    analysis: str = ""
    company: str = ""
    extraction: str = ""
    generation: str = ""
    outreach: str = ""

    def resolve(self, service: str) -> str:
        """Retourne le modèle pour un service, fallback sur default."""
        override = getattr(self, service, "")
        return override or self.default


# Clés de température admises : celles lues par le pipeline (`company`
# réutilise la température d'analyse).
_TEMPERATURE_KEYS = frozenset({"analysis", "company", "extraction", "generation", "outreach"})


class LLMConfig(BaseModel):
    """Paramètres LLM (modèles, températures, limites)."""

    model_config = ConfigDict(extra="forbid")

    models: LLMModelsConfig = Field(default_factory=LLMModelsConfig)
    # Providers déclarés par l'utilisateur, en plus des préfixes connus du
    # factory. Un modèle s'y rattache par son préfixe : `openrouter/gpt-4o`.
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    temperatures: dict[str, float] = Field(
        default_factory=lambda: {
            "analysis": 0.2,
            "generation": 0.7,
            "outreach": 0.5,
        }
    )
    max_tokens: int = 16384
    # Outreach = sorties courtes (accroche + email) → budget tokens réduit.
    max_tokens_outreach: int = 4096

    @field_validator("temperatures")
    @classmethod
    def _known_temperature_keys(cls, v: dict[str, float]) -> dict[str, float]:
        unknown = sorted(set(v) - _TEMPERATURE_KEYS)
        if unknown:
            raise ValueError(
                f"clé(s) de température inconnue(s) : {', '.join(unknown)} "
                f"(clés admises : {', '.join(sorted(_TEMPERATURE_KEYS))})"
            )
        return v


class ServerConfig(BaseModel):
    """Paramètres serveur et métier."""

    model_config = ConfigDict(extra="forbid")

    score_threshold: float = 0.0
    host: str = "127.0.0.1"
    port: int = 8000


_CONFIG_DIR = Path.home() / ".config" / "jobset-match"


class AppConfig(BaseModel):
    """Configuration métier unique lue depuis ~/.config/jobset-match/config.yaml.

    `extra="forbid"` de bout en bout : une clé inconnue (faute de frappe, champ
    ajouté à la main mais jamais câblé) fait échouer le démarrage au lieu d'être
    acceptée puis ignorée. Une config silencieusement jetée est une édition
    humaine transformée en non-événement.
    """

    model_config = ConfigDict(extra="forbid")

    vault: VaultLayout
    llm: LLMConfig = Field(default_factory=LLMConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)


class Settings(BaseSettings):
    """Paramètres secrets lus depuis .env."""

    # API keys (Anthropic obligatoire, les autres optionnels)
    anthropic_api_key: str
    brave_api_key: str = ""

    # Sécurité
    auth_token: str

    # Providers optionnels
    openai_api_key: str = ""
    mistral_api_key: str = ""
    deepseek_api_key: str = ""
    groq_api_key: str = ""
    google_api_key: str = ""

    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        # Sans cette option, une erreur de validation au démarrage imprime le
        # dictionnaire d'entrée — clés API en clair — dans stderr puis dans
        # jobsetmatch.log. Une config incomplète ne doit pas devenir une fuite.
        hide_input_in_errors=True,
    )

    @property
    def api_keys(self) -> dict[str, str]:
        """Provider name → API key mapping for LLM client factory."""
        keys: dict[str, str] = {"anthropic": self.anthropic_api_key}
        for provider in ("openai", "mistral", "deepseek", "groq", "google"):
            key = getattr(self, f"{provider}_api_key", "")
            if key:
                keys[provider] = key
        return keys


@lru_cache
def get_settings() -> Settings:
    """Retourne l'instance Settings unique (cached).

    Une clé manquante est signalée par son **nom** seul : ni valeur, ni
    dictionnaire d'entrée (cf. `hide_input_in_errors`).
    """
    try:
        return Settings()
    except ValidationError as e:
        details = "\n".join(
            f"  - {'.'.join(str(part) for part in err['loc'])} : {err['msg']}"
            for err in e.errors()
        )
        raise RuntimeError(
            f"Configuration des secrets invalide (.env ou {_CENTRAL_KEYS}) :\n{details}"
        ) from None


def load_app_config(yaml_path: Path | str | None = None) -> AppConfig:
    """Charge et valide config.yaml depuis ~/.config/jobset-match/."""
    if yaml_path is None:
        path = _CONFIG_DIR / "config.yaml"
    else:
        path = Path(yaml_path)
    if not path.exists():
        raise FileNotFoundError(
            f"config.yaml introuvable : {path.resolve()}\n"
            f"Run install.sh or copy config.example.yaml to {_CONFIG_DIR}/config.yaml"
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw is None:
        raise ValueError(f"config.yaml vide : {path.resolve()}")
    return AppConfig(**raw)


def resolve_api_keys(settings: Settings, llm: LLMConfig) -> dict[str, str]:
    """Clés par provider : les providers intégrés + ceux déclarés dans config.yaml.

    Les deux fichiers d'environnement (magasin central puis `.env`) sont déjà
    chargés à l'import, donc `api_key_env` se lit dans `os.environ`.
    """
    keys = dict(settings.api_keys)
    for name, provider in llm.providers.items():
        value = os.environ.get(provider.api_key_env, "")
        if value:
            keys[name] = value
    return keys


@lru_cache
def get_app_config(yaml_path: Path | str | None = None) -> AppConfig:
    """Retourne l'instance AppConfig unique (cached)."""
    return load_app_config(yaml_path)
