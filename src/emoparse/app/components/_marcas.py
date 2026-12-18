"""Texto con fragmentos resaltados y numerados, para leerlo junto a sus fichas."""

from __future__ import annotations

import html
from collections.abc import Iterable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Tramo:
    """Un fragmento. `estilo`: «mark» lo resalta y «u» lo subraya."""

    inicio: int
    fin: int
    estilo: str = "mark"
    numero: int | None = None


def marcar(texto: str, tramos: Iterable[Tramo]) -> str:
    """HTML del texto, con los tramos marcados aunque se superpongan."""
    utiles = [t for t in tramos if 0 <= t.inicio < t.fin <= len(texto)]
    cortes = sorted({0, len(texto), *(t.inicio for t in utiles), *(t.fin for t in utiles)})
    numeros: dict[int, list[int]] = {}
    for tramo in utiles:
        if tramo.numero is not None:
            numeros.setdefault(tramo.inicio, []).append(tramo.numero)
    partes = []
    for inicio, fin in zip(cortes, cortes[1:], strict=False):
        trozo = html.escape(texto[inicio:fin]).replace("\n", "<br>")
        estilos = {t.estilo for t in utiles if t.inicio <= inicio and fin <= t.fin}
        for estilo in ("u", "mark"):
            if estilo in estilos:
                trozo = f"<{estilo}>{trozo}</{estilo}>"
        llamadas = "".join(
            f"<sup class='ep-llamada'>{n}</sup>" for n in sorted(set(numeros.get(inicio, ())))
        )
        partes.append(llamadas + trozo)
    return "".join(partes)


def ubicar(texto: str, marca: str) -> Sequence[tuple[int, int]]:
    """Dónde aparece una marca literal, sin distinguir mayúsculas y como palabra entera."""
    buscada, plano = marca.strip().lower(), texto.lower()
    if not buscada or len(plano) != len(texto):
        return []
    halladas, desde = [], 0
    while (inicio := plano.find(buscada, desde)) >= 0:
        fin = inicio + len(buscada)
        pegada = (inicio and plano[inicio - 1].isalnum() and buscada[0].isalnum()) or (
            fin < len(plano) and plano[fin].isalnum() and buscada[-1].isalnum()
        )
        if not pegada:
            halladas.append((inicio, fin))
        desde = inicio + 1
    return halladas
