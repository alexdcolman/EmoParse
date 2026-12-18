# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.core.prompts.summarizer
#
#  Wrapper Jinja2 de los dos pasos del resumen.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from emoparse.core.prompts._loader import render


def render_system_fragmento() -> str:
    """SYSTEM del primer paso: un resumen por fragmento."""
    return render("summarizer_system_fragmento")


def render_system_global() -> str:
    """SYSTEM del segundo paso: integra los parciales."""
    return render("summarizer_system_global")


def render_user_fragmento(
    fragmento: str,
    contexto_genero: str | None = None,
    contexto_hilo: str | None = None,
) -> str:
    """USER del primer paso, con contexto de género opcional."""
    return render(
        "summarizer_user_fragmento",
        fragmento=fragmento,
        contexto_genero=contexto_genero,
        contexto_hilo=contexto_hilo,
    )


def render_user_global(
    titulo: str,
    fecha: str,
    resumenes_parciales: str,
    contexto_genero: str | None = None,
) -> str:
    """USER del segundo paso, con contexto de género opcional."""
    return render(
        "summarizer_user_global",
        titulo=titulo,
        fecha=fecha,
        resumenes_parciales=resumenes_parciales,
        contexto_genero=contexto_genero,
    )
