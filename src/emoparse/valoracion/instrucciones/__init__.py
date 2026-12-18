"""Instrucciones de la combinación acreditada. No se editan sin volver a medir."""

from __future__ import annotations

from functools import cache
from pathlib import Path


def nombres() -> list[str]:
    """Instrucciones disponibles."""
    return sorted(p.stem for p in Path(__file__).parent.glob("*.txt"))


@cache
def instruccion(nombre: str) -> str:
    texto = (Path(__file__).parent / f"{nombre}.txt").read_text(encoding="utf-8")
    return texto.removesuffix("\n")
