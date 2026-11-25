"""Tests pour le mode CLI de app.main : dispatch --serve et erreurs de lecture fichier."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from starlette.testclient import TestClient

from app import main as app_main
from app.models import GenerateResponse


def test_serve_calls_uvicorn_run_with_config_host_port(monkeypatch, app_config):
    """--serve lit server.host/port depuis la config et les passe à uvicorn.run."""
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    run_mock = MagicMock()
    monkeypatch.setattr(app_main.uvicorn, "run", run_mock)

    app_main._parse_and_dispatch(["--serve"])

    run_mock.assert_called_once_with(
        "app.main:app",
        host=app_config.server.host,
        port=app_config.server.port,
        reload=False,
    )


def test_serve_with_reload_passes_reload_true(monkeypatch, app_config):
    """--serve --reload transmet reload=True à uvicorn.run."""
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    run_mock = MagicMock()
    monkeypatch.setattr(app_main.uvicorn, "run", run_mock)

    app_main._parse_and_dispatch(["--serve", "--reload"])

    assert run_mock.call_args.kwargs["reload"] is True


def test_reload_alone_is_ignored_in_analysis_mode(monkeypatch):
    """Sans --serve, --reload est ignoré : le mode analyse démarre normalement."""
    called_with = {}

    async def fake_cli_main(
        url, content_path, *, refresh=False, generate=False, temperature=None
    ):
        called_with["url"] = url
        called_with["refresh"] = refresh
        called_with["generate"] = generate

    monkeypatch.setattr(app_main, "_cli_main", fake_cli_main)

    app_main._parse_and_dispatch(["--reload", "https://example.com/job"])

    assert called_with == {
        "url": "https://example.com/job",
        "refresh": False,
        "generate": False,
    }


def test_generate_flag_is_passed_to_cli_main(monkeypatch):
    """--generate dans le mode analyse force la génération des documents."""
    called_with = {}

    async def fake_cli_main(url, content_path, **kwargs):
        called_with.update(kwargs)

    monkeypatch.setattr(app_main, "_cli_main", fake_cli_main)

    app_main._parse_and_dispatch(["https://example.com/job", "--generate"])

    assert called_with["generate"] is True


def test_serve_with_positional_argument_exits_with_error(capsys):
    """--serve avec un argument positionnel est rejeté (exclusif du mode analyse)."""
    with pytest.raises(SystemExit) as exc_info:
        app_main._parse_and_dispatch(["--serve", "https://example.com/job"])

    assert exc_info.value.code == 1
    assert "--serve" in capsys.readouterr().err


def test_cli_main_missing_file_exits_cleanly(monkeypatch, capsys, app_config):
    """Un fichier d'offre introuvable produit un message clair, pas de traceback."""
    monkeypatch.setattr(app_main, "get_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    monkeypatch.setattr(app_main, "Pipeline", MagicMock())

    missing_path = "/tmp/does-not-exist-jobset-match-test.txt"
    with pytest.raises(SystemExit) as exc_info:
        asyncio.run(app_main._cli_main("https://example.com/job", missing_path))

    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert "introuvable" in err
    assert missing_path in err
    assert "Traceback" not in err


def test_cli_main_missing_file_error_shows_resolved_path(
    monkeypatch, capsys, app_config, tmp_path
):
    """Le message d'erreur mentionne le chemin résolu, tilde développé."""
    monkeypatch.setattr(app_main, "get_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    monkeypatch.setattr(app_main, "Pipeline", MagicMock())
    monkeypatch.setenv("HOME", str(tmp_path))

    with pytest.raises(SystemExit):
        asyncio.run(app_main._cli_main("https://example.com/job", "~/absent.txt"))

    err = capsys.readouterr().err
    assert "introuvable : ~/absent.txt" in err
    assert f"résolu en {tmp_path / 'absent.txt'}" in err


def test_cli_main_expands_tilde_in_content_path(monkeypatch, tmp_path, app_config):
    """Un chemin `~/offre.txt` est développé vers HOME avant lecture."""
    (tmp_path / "offre.txt").write_text("contenu de l'offre", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    fake_pipeline = MagicMock()
    fake_pipeline.run = AsyncMock(
        return_value=MagicMock(model_dump_json=lambda indent: "{}")
    )
    fake_pipeline.content_fetcher.close = AsyncMock()
    monkeypatch.setattr(app_main, "get_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    monkeypatch.setattr(app_main, "Pipeline", lambda *a, **k: fake_pipeline)

    asyncio.run(app_main._cli_main("https://example.com/job", "~/offre.txt"))

    request = fake_pipeline.run.await_args.args[0]
    assert request.content == "contenu de l'offre"


def test_cli_main_directory_instead_of_file_exits_cleanly(
    monkeypatch, capsys, app_config, tmp_path
):
    """Un répertoire passé à la place d'un fichier produit un message clair."""
    monkeypatch.setattr(app_main, "get_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    monkeypatch.setattr(app_main, "Pipeline", MagicMock())

    with pytest.raises(SystemExit) as exc_info:
        asyncio.run(app_main._cli_main("https://example.com/job", str(tmp_path)))

    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert "répertoire" in err
    assert "Traceback" not in err


class TestSecretsNeverLeak:
    """Une config incomplète ne doit jamais imprimer la valeur d'une clé."""

    def test_missing_field_error_names_the_field_not_the_secrets(self, monkeypatch):
        import app.config as config_module

        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ne-doit-jamais-apparaitre")
        monkeypatch.delenv("AUTH_TOKEN", raising=False)
        config_module.get_settings.cache_clear()

        with pytest.raises(RuntimeError) as exc_info:
            config_module.get_settings()

        message = str(exc_info.value)
        assert "auth_token" in message
        assert "sk-ne-doit-jamais-apparaitre" not in message
        config_module.get_settings.cache_clear()

    def test_settings_validation_error_hides_the_input(self, monkeypatch):
        """Garde-fou sur l'option pydantic elle-même, pas seulement sur notre message."""
        from pydantic import ValidationError

        from app.config import Settings

        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ne-doit-jamais-apparaitre")
        monkeypatch.delenv("AUTH_TOKEN", raising=False)

        with pytest.raises(ValidationError) as exc_info:
            Settings()

        assert "sk-ne-doit-jamais-apparaitre" not in str(exc_info.value)


@pytest.mark.parametrize("run_raises", [False, True], ids=["succes", "echec"])
def test_cli_main_ferme_le_fetcher(monkeypatch, tmp_path, app_config, run_raises):
    """Le chemin CLI attend content_fetcher.close(), même si pipeline.run lève."""
    offer = tmp_path / "offre.txt"
    offer.write_text("contenu de l'offre", encoding="utf-8")
    fake_pipeline = MagicMock()
    if run_raises:
        fake_pipeline.run = AsyncMock(side_effect=RuntimeError("boom"))
    else:
        fake_pipeline.run = AsyncMock(
            return_value=MagicMock(model_dump_json=lambda indent: "{}")
        )
    fake_pipeline.content_fetcher.close = AsyncMock()
    monkeypatch.setattr(app_main, "get_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    monkeypatch.setattr(app_main, "Pipeline", lambda *a, **k: fake_pipeline)

    if run_raises:
        with pytest.raises(RuntimeError, match="boom"):
            asyncio.run(app_main._cli_main("https://example.com/job", str(offer)))
    else:
        asyncio.run(app_main._cli_main("https://example.com/job", str(offer)))

    fake_pipeline.content_fetcher.close.assert_awaited_once()
    assert fake_pipeline.run.await_args.args[0].origin == "cli"


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["https://x", "--refres"], "--refres"),
        (["https://x", "--temperature"], "--temperature"),
        (["https://x", "--temperature", "abc"], "abc"),
        (["--serve", "--refresh"], "--serve"),
        (["--serve", "--generate"], "--serve"),
        (["https://x", "--generat"], "--generat"),
        (["--serve", "--temperature", "0.5"], "--serve"),
    ],
)
def test_invalid_cli_arguments_exit_with_usage(monkeypatch, capsys, args, expected):
    """Drapeau inconnu, --temperature invalide ou --serve mélangé au mode analyse : refus."""
    cli_main = MagicMock()
    monkeypatch.setattr(app_main, "_cli_main", cli_main)
    run_mock = MagicMock()
    monkeypatch.setattr(app_main.uvicorn, "run", run_mock)

    with pytest.raises(SystemExit) as exc_info:
        app_main._parse_and_dispatch(args)

    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert expected in err
    assert "Usage" in err
    cli_main.assert_not_called()
    run_mock.assert_not_called()


# --- generate : CLI et endpoint ----------------------------------------------


def test_generate_dispatches_to_cli_generate(monkeypatch):
    received = []

    async def fake_cli_generate(slug, documents, regenerate):
        received.append((slug, documents, regenerate))

    monkeypatch.setattr(app_main, "_cli_generate", fake_cli_generate)

    app_main._parse_and_dispatch(["generate", "Acme - Data - 2026-01-01"])
    app_main._parse_and_dispatch(
        ["generate", "Acme", "--regenerate", "--only", "letter"]
    )

    assert received == [
        ("Acme - Data - 2026-01-01", None, False),
        ("Acme", ["letter"], True),
    ]


@pytest.mark.parametrize(
    "args",
    [
        ["generate"],
        ["generate", "a", "b"],
        ["generate", "slug", "--refresh"],
        ["generate", "--refresh"],
        ["generate", "slug", "--only"],
        ["generate", "slug", "--only", "cv"],
    ],
)
def test_generate_with_missing_slug_or_extra_args_is_usage_error(args, capsys):
    with pytest.raises(SystemExit) as exc_info:
        app_main._parse_and_dispatch(args)

    assert exc_info.value.code == 1
    assert "generate" in capsys.readouterr().err


@pytest.mark.parametrize("status,code", [("success", None), ("error", 1)])
def test_cli_generate_exit_code_follows_status(
    monkeypatch, capsys, app_config, status, code
):
    fake_pipeline = MagicMock()
    fake_pipeline.generate = AsyncMock(return_value=GenerateResponse(status=status))
    fake_pipeline.content_fetcher.close = AsyncMock()
    monkeypatch.setattr(app_main, "get_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(app_main, "get_app_config", lambda: app_config)
    monkeypatch.setattr(app_main, "Pipeline", lambda *a, **k: fake_pipeline)

    if code is None:
        asyncio.run(app_main._cli_generate("slug"))
    else:
        with pytest.raises(SystemExit) as exc_info:
            asyncio.run(app_main._cli_generate("slug"))
        assert exc_info.value.code == code

    fake_pipeline.generate.assert_awaited_once_with(
        "slug", documents=["letter", "outreach"], regenerate=False
    )
    assert f'"status": "{status}"' in capsys.readouterr().out


@pytest.fixture
def api_client(monkeypatch):
    """Client HTTP sur l'app réelle (sans lifespan), pipeline et token factices."""
    fake_pipeline = MagicMock()
    fake_pipeline.generate = AsyncMock(
        return_value=GenerateResponse(status="success", letter_generated=True)
    )
    monkeypatch.setattr(app_main, "_pipeline", fake_pipeline)
    monkeypatch.setattr(app_main, "_semaphore", asyncio.Semaphore(1))
    monkeypatch.setattr(
        "app.middleware.auth.get_settings", lambda: SimpleNamespace(auth_token="secret")
    )
    return TestClient(app_main.app), fake_pipeline


def test_generate_endpoint_requires_token(api_client):
    client, pipeline = api_client

    response = client.post("/generate", json={"slug": "x"})

    assert response.status_code == 401
    pipeline.generate.assert_not_called()


def test_generate_endpoint_rejects_unknown_body_key(api_client):
    client, _ = api_client

    response = client.post(
        "/generate",
        json={"slug": "x", "force": True},
        headers={"X-Auth-Token": "secret"},
    )

    assert response.status_code == 422


def test_generate_endpoint_success(api_client):
    client, pipeline = api_client

    response = client.post(
        "/generate",
        json={"slug": "Acme - Data - 2026-01-01"},
        headers={"X-Auth-Token": "secret"},
    )

    assert response.status_code == 200
    assert response.json()["letter_generated"] is True
    pipeline.generate.assert_awaited_once_with(
        "Acme - Data - 2026-01-01", documents=["letter", "outreach"], regenerate=False
    )


def test_generate_endpoint_passes_documents_and_regenerate(api_client):
    client, pipeline = api_client

    response = client.post(
        "/generate",
        json={"slug": "s", "documents": ["letter"], "regenerate": True},
        headers={"X-Auth-Token": "secret"},
    )

    assert response.status_code == 200
    pipeline.generate.assert_awaited_once_with("s", documents=["letter"], regenerate=True)
    assert response.json()["kept"] == [] and response.json()["warnings"] == []


def test_generate_endpoint_rejects_unknown_document(api_client):
    client, _ = api_client

    response = client.post(
        "/generate",
        json={"slug": "s", "documents": ["cv"]},
        headers={"X-Auth-Token": "secret"},
    )

    assert response.status_code == 422


def test_generate_endpoint_returns_200_on_error_status(api_client):
    client, pipeline = api_client
    pipeline.generate.return_value = GenerateResponse(status="error", error="x")

    response = client.post(
        "/generate", json={"slug": "s"}, headers={"X-Auth-Token": "secret"}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "error"
