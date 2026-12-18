# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.objetos
#
#  Objetos que nombran lo mismo con otras palabras: sugerencias para agruparlos.
#
#  Sólo propone; agrupar lo decide una persona. Las reglas salen de medir cada
#  señal por separado sobre objetos reales (LAB_OBJETOS). El núcleo, «reforma» en
#  «la reforma laboral», es la que sirve. Compartir el fragmento del texto o
#  muchas palabras sólo ayuda si además coincide el núcleo, y el parecido entre
#  vectores no agregó nada.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from itertools import combinations

from emoparse.analysis.valoraciones import VACIAS, clave_objeto

_DEMOSTRATIVOS = frozenset("este esta estos estas ese esa esos esas aquel aquella".split())
#: Anteceden al núcleo sin decir de qué se habla: «nuestro», «gran».
_ANTEPUESTAS = frozenset(
    "mi tu nuestro nuestra nuestros nuestras todo toda todos todas gran verdadero".split()
)


@dataclass(frozen=True)
class Objeto:
    """Un objeto distinto de la corrida. `lugares`: texto, unidad y tramo de cada ancla."""

    clave: str
    formas: tuple[str, ...]
    lugares: tuple[tuple[str, int, int, int], ...] = ()

    @cached_property
    def nucleo(self) -> str:
        """Primera palabra plena, sin la «s» del plural."""
        for palabra in self.clave.split():
            if palabra not in VACIAS | _DEMOSTRATIVOS | _ANTEPUESTAS:
                return palabra.removesuffix("s")
        return ""

    @cached_property
    def palabras(self) -> frozenset[str]:
        return frozenset(self.clave.split()) - VACIAS - _DEMOSTRATIVOS


@dataclass(frozen=True)
class Sugerencia:
    """Objetos que podrían ser el mismo. `nombre`: la forma más breve."""

    claves: tuple[str, ...]
    nombre: str
    textos: int = field(compare=False, default=0)


def mismo_fragmento(uno: Objeto, otro: Objeto) -> bool:
    """Si se apoyan en el mismo lugar de un texto: la mitad o más de la marca más corta."""
    for codigo, indice, a, z in uno.lugares:
        for otro_codigo, otro_indice, b, y in otro.lugares:
            if (codigo, indice) == (otro_codigo, otro_indice):
                comun = min(z, y) - max(a, b)
                if comun > 0 and comun >= 0.5 * min(z - a, y - b):
                    return True
    return False


def _mismo_nombre(uno: Objeto, otro: Objeto) -> bool:
    """«Milei» y «Javier Milei», pero no «Argentina» y «la ciencia argentina»."""
    corto, largo = sorted((uno, otro), key=lambda o: len(o.clave.split()))
    corta, larga = corto.clave.split(), largo.clave.split()
    if not corta or len(corta) == len(larga) or larga[-len(corta) :] != corta:
        return False
    if VACIAS & set(larga[: -len(corta)]):  # «Julio, Alejandro y Fernán Saguier» son tres
        return False
    return any(
        all(p[:1].isupper() for p in re.findall(r"\w+", forma) if p.lower() not in VACIAS)
        for forma in largo.formas
    )


def parecidos(uno: Objeto, otro: Objeto) -> bool:
    """Si conviene proponer que dos objetos son el mismo."""
    if uno.palabras and uno.palabras == otro.palabras:
        return True
    if _mismo_nombre(uno, otro):
        return True
    if not uno.nucleo or uno.nucleo != otro.nucleo:
        return False
    textos, otros = ({lugar[0] for lugar in o.lugares} for o in (uno, otro))
    if not textos & otros:
        # Entre textos distintos el núcleo casi no informa: hay muchos «gobierno de…».
        return False
    juntas = uno.palabras | otro.palabras
    return mismo_fragmento(uno, otro) or len(uno.palabras & otro.palabras) >= 0.5 * len(juntas)


def sugerir(
    objetos: Sequence[Objeto],
    descartados: Collection[frozenset[str]] = (),
) -> list[Sugerencia]:
    """Grupos posibles, de mayor a menor. `descartados`: pares que alguien ya separó."""
    por_pista: dict[str, list[Objeto]] = defaultdict(list)
    for objeto in objetos:
        # Todo par posible comparte el núcleo o la última palabra.
        for pista in {objeto.nucleo, *objeto.clave.split()[-1:]} - {""}:
            por_pista[pista].append(objeto)
    vecinos: dict[str, set[str]] = defaultdict(set)
    for grupo in por_pista.values():
        for uno, otro in combinations(grupo, 2):
            if frozenset((uno.clave, otro.clave)) in descartados:
                continue
            if parecidos(uno, otro):
                vecinos[uno.clave].add(otro.clave)
                vecinos[otro.clave].add(uno.clave)

    por_clave = {o.clave: o for o in objetos}
    salida, vistas = [], set()
    for objeto in objetos:
        if objeto.clave in vistas or objeto.clave not in vecinos:
            continue
        miembros, pendientes = set(), [objeto.clave]
        while pendientes:
            clave = pendientes.pop()
            if clave in miembros:
                continue
            miembros.add(clave)
            pendientes += vecinos[clave] - miembros
        vistas |= miembros
        propios = [por_clave[c] for c in sorted(miembros)]
        formas = sorted((f for o in propios for f in o.formas), key=lambda f: (len(f), f))
        textos = {lugar[0] for o in propios for lugar in o.lugares}
        salida.append(Sugerencia(tuple(sorted(miembros)), formas[0], len(textos)))
    return sorted(salida, key=lambda s: (-len(s.claves), s.nombre))


def reunir(filas: Iterable[tuple[str, int, str, Sequence[Sequence[int]]]]) -> list[Objeto]:
    """Objetos distintos a partir de (texto, unidad, objeto, tramos de su ancla)."""
    formas: dict[str, dict[str, None]] = defaultdict(dict)
    lugares: dict[str, dict[tuple[str, int, int, int], None]] = defaultdict(dict)
    for codigo, indice, objeto, tramos in filas:
        clave = clave_objeto(objeto)
        formas[clave][objeto] = None
        for inicio, fin in tramos or [(0, 0)]:
            lugares[clave][codigo, indice, inicio, fin] = None
    return [Objeto(c, tuple(formas[c]), tuple(lugares[c])) for c in formas]
