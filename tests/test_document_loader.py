"""Tests pour DocumentLoader — l'ordre des blocs système porte le cache.

L'ordre vérifié ici n'est pas cosmétique : le cache Anthropic est indexé sur le
préfixe de la requête. Une instruction propre au service placée avant les
documents donne à chaque service sa propre entrée de cache — mesuré à 0,30 $ sur
un run de 0,39 $. Ces tests verrouillent la propriété qui évite ça.
"""

from app.services.document_loader import DocumentLoader
from app.vault_layout import PersonalDoc, VaultLayout, VaultPaths


def _loader(tmp_path, *, cacheable=True) -> DocumentLoader:
    vault = tmp_path / "vault"
    (vault / "01_Profilage").mkdir(parents=True)
    (vault / "01_Profilage" / "CV.md").write_text("contenu du CV", encoding="utf-8")
    (vault / "01_Profilage" / "Questions.md").write_text("questions clés", encoding="utf-8")
    layout = VaultLayout(
        vault_root=vault,
        paths=VaultPaths(),
        personal_docs={
            "cv": PersonalDoc(path="01_Profilage/CV.md", cache=cacheable),
            "questions": PersonalDoc(path="01_Profilage/Questions.md", cache=False),
        },
    )
    return DocumentLoader(layout)


def test_instruction_comes_last_and_docs_carry_the_breakpoint(tmp_path):
    blocks = _loader(tmp_path).build_system_blocks("INSTRUCTION DU SERVICE")

    assert blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert "contenu du CV" in blocks[0]["text"]
    assert blocks[-1]["text"] == "INSTRUCTION DU SERVICE"
    assert "cache_control" not in blocks[-1]


def test_two_services_share_the_cached_prefix(tmp_path):
    """La propriété qui compte : le préfixe jusqu'au breakpoint est identique."""
    loader = _loader(tmp_path)

    analysis = loader.build_system_blocks("Tu analyses une offre.")
    letter = loader.build_system_blocks("Tu rédiges une lettre.")

    breakpoint_index = next(
        i for i, b in enumerate(analysis) if "cache_control" in b
    )
    assert analysis[: breakpoint_index + 1] == letter[: breakpoint_index + 1]
    # …et seule l'instruction diffère.
    assert analysis[-1] != letter[-1]


def test_non_cacheable_docs_sit_between_cache_and_instruction(tmp_path):
    blocks = _loader(tmp_path).build_system_blocks("INSTRUCTION")

    assert len(blocks) == 3
    assert "questions clés" in blocks[1]["text"]
    assert "cache_control" not in blocks[1]


def test_plain_text_prompt_keeps_the_same_order(tmp_path):
    """Un ordre différent selon le provider rendrait deux runs incomparables."""
    text = _loader(tmp_path).build_system_text("INSTRUCTION DU SERVICE")

    assert text.index("contenu du CV") < text.index("INSTRUCTION DU SERVICE")


def test_without_documents_only_the_instruction_remains(tmp_path):
    vault = tmp_path / "empty"
    vault.mkdir()
    loader = DocumentLoader(VaultLayout(vault_root=vault, paths=VaultPaths(), personal_docs={}))

    assert loader.build_system_blocks("INSTRUCTION") == [
        {"type": "text", "text": "INSTRUCTION"}
    ]
    assert loader.build_system_text("INSTRUCTION") == "INSTRUCTION"
