from __future__ import annotations

from pathlib import Path

import pytest

from emoparse.app.components.run_selector import _brand_markup
from emoparse.app.main import _identidad
from emoparse.version import __version__

_RUTA = Path("runs/corpus_p12.sqlite")


def test_sidebar_brand_uses_canonical_version() -> None:
    markup = _brand_markup()

    assert f"v{__version__}" in markup
    assert "v0.6.5" not in markup


@pytest.mark.parametrize(
    ("nombre", "inferido", "esperado"),
    [
        ("Artículo periodístico", False, "corpus_p12 · Artículo periodístico"),
        ("articulo_periodistico", True, "corpus_p12 · articulo_periodistico (inferido)"),
    ],
)
def test_header_marks_only_legacy_genre_as_inferred(
    nombre: str, inferido: bool, esperado: str
) -> None:
    stats = {
        "genre_id": "articulo_periodistico",
        "genre_display_name": nombre,
        "genre_inferred": inferido,
    }

    assert _identidad(_RUTA, stats) == esperado
