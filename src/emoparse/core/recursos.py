# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.core.recursos
#
#  Aviso de qué plantillas, ontologías y heurísticas se leen durante una etapa.
#
#  Quien lee un recurso avisa; quien ejecuta la etapa escucha y lo guarda en la
#  corrida. Así queda el texto exacto que se usó, aunque el archivo cambie
#  después, sin que cada agente tenga que ocuparse. Si nadie escucha, no hace nada.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager


class Registro:
    """Recursos leídos, una vez cada uno. Admite avisos desde varios hilos."""

    def __init__(self) -> None:
        self._cerrojo = threading.Lock()
        self._textos: dict[tuple[str, str], str] = {}

    def anotar(self, tipo: str, nombre: str, texto: str | Callable[[], str]) -> None:
        with self._cerrojo:
            if (tipo, nombre) not in self._textos:
                self._textos[tipo, nombre] = texto if isinstance(texto, str) else texto()

    def textos(self) -> dict[tuple[str, str], str]:
        with self._cerrojo:
            return dict(self._textos)


#: No es una variable de contexto porque las consultas salen de un pool de hilos.
_activos: list[Registro] = []


@contextmanager
def registrar() -> Iterator[Registro]:
    """Reúne los avisos que ocurran dentro del bloque."""
    registro = Registro()
    _activos.append(registro)
    try:
        yield registro
    finally:
        _activos.remove(registro)


def avisar(tipo: str, nombre: str, texto: str | Callable[[], str]) -> None:
    """Informa que se usó un recurso. `texto` puede ser una función, para no leerlo de más."""
    for registro in tuple(_activos):
        registro.anotar(tipo, nombre, texto)
