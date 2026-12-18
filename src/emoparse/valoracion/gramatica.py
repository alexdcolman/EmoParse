# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.gramatica
#
#  Gramáticas GBNF con dominios literales: el modelo sólo puede copiar tramos
#  que existen en la unidad o en su contexto. Las reglas son diccionarios
#  nombre -> cuerpo hasta que se emiten como texto.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Iterable
from functools import cache
from math import gcd
from typing import Any

from pydantic import BaseModel

from emoparse.analysis.gramatica_c7_compacta import _Compacta
from emoparse.core.grammar import GrammarError

Reglas = dict[str, str]

MAX_BYTES = 262_144
MAX_NOMBRE = 240
MAX_ANIDADAS = 100
WS = r"[ \t\n]{0,1}"

_SIMBOLO = re.compile(r'"(?:\\.|[^"\\])*"|[A-Za-z][A-Za-z0-9-]*|[^"A-Za-z]+')
_CITADO = re.compile(r'"(?:\\.|[^"\\])*"')
_NOMBRE = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_TERMINO = re.compile(r'"(?:\\.|[^"\\])*"|[A-Za-z][A-Za-z0-9_-]*|[()|?]')
_PALABRA = re.compile(r"\w+(?:[’'-]\w+)*", re.UNICODE)


class GramaticaExcesiva(ValueError):
    """La gramática de esta unidad supera lo que admite el servidor."""


def literal(texto: str) -> str:
    """Literal GBNF con ese contenido exacto."""
    return json.dumps(texto, ensure_ascii=False)


def valor(dato: str) -> str:
    """Literal GBNF de un string JSON, comillas incluidas."""
    return literal(json.dumps(dato, ensure_ascii=False))


def _caracter(letra: str) -> str:
    return literal(literal(letra)[1:-1])


# ── Reglas y schemas ─────────────────────────────────────────────────────────


def leer(gramatica: str) -> Reglas:
    return dict(
        linea.split(" ::= ", 1)
        for linea in gramatica.splitlines()
        if " ::= " in linea and not linea.startswith("#")
    )


def emitir(reglas: Reglas) -> str:
    texto = "\n".join(f"{nombre} ::= {cuerpo}" for nombre, cuerpo in reglas.items()) + "\n"
    if len(texto.encode()) > MAX_BYTES:
        raise GramaticaExcesiva(f"{len(texto.encode())} bytes; el máximo es {MAX_BYTES}")
    return texto


class _Ordenada(_Compacta):
    """Conversor de EmoParse, con los campos en el orden declarado."""

    def _visit_object(self, node: dict[str, Any], *, path: str) -> str:
        reservado = self._reserved_name
        self._reserved_name = None
        propiedades = node.get("properties", {})
        if set(propiedades) != set(node.get("required", [])):
            raise GrammarError("Los contratos de valoración no admiten campos opcionales")
        campos = []
        for nombre, propiedad in propiedades.items():
            regla = self._visit(propiedad, path=f"{path}/properties/{nombre}")
            campos.append(f'{self._json_string_literal(nombre)} ws ":" ws {regla}')
        propia = reservado or self._make_rule_name(node, path=path, prefix="obj")
        self._rules[propia] = r'"{" ws ' + r' ws "," ws '.join(campos) + r' ws "}"'
        return propia


def desde_schema(schema: type[BaseModel]) -> Reglas:
    return leer(_Ordenada(schema.model_json_schema()).build())


def ligar(reglas: Reglas, rama: str, campo: str, maximo: int, destino: str) -> None:
    """Sustituye la cadena libre de un campo por un dominio literal."""
    clave = literal(f'"{campo}"') + ' ws ":" ws '
    anterior = f"{clave}string-max-1-{maximo}"
    if anterior not in reglas[rama]:
        raise GrammarError(f"Campo no localizado: {rama}/{campo}")
    reglas[rama] = reglas[rama].replace(anterior, clave + destino, 1)


def cadena_exacta(reglas: Reglas, campo: str, maximo: int) -> None:
    """Texto libre con el máximo declarado.

    La regla común reserva un separador por carácter visible y sólo admite la
    mitad de lo que declara: una justificación larga terminaba cortada.
    """
    clave = literal(f'"{campo}"') + f' ws ":" ws string-max-1-{maximo}'
    ramas = [nombre for nombre, cuerpo in reglas.items() if clave in cuerpo]
    if len(ramas) != 1:
        raise GrammarError(f"Campo no localizado: {campo}")
    ligar(reglas, ramas[0], campo, maximo, "texto")
    reglas["texto-1"] = "strchar"
    for largo in range(2, maximo + 1):
        visible = f"strchar texto-{largo - 1}?"
        espaciado = f" | strchar strsep texto-{largo - 2}" if largo > 2 else ""
        reglas[f"texto-{largo}"] = visible + espaciado
    reglas["texto"] = f'"\\"" texto-{maximo} "\\""'


# ── Tramos literales ─────────────────────────────────────────────────────────


def _citado(texto: str) -> str:
    return literal(literal(texto)[1:-1])


class Tramos:
    """Todos los tramos contiguos de un texto hasta un máximo, con reglas compartidas.

    Con ``palabras`` los bordes sólo pueden caer entre palabras completas.
    """

    def __init__(self, texto: str, prefijo: str, *, palabras: bool = False) -> None:
        self.texto, self.prefijo = texto, prefijo
        self.reglas: Reglas = {}
        self._compartidas: dict[str, str] = {}
        visibles = {i for i, c in enumerate(texto) if not c.isspace()}
        self._inicios = self._finales = visibles
        if palabras:
            halladas = list(_PALABRA.finditer(texto))
            self._inicios = {p.start() for p in halladas}
            self._finales = {p.end() - 1 for p in halladas}
        self._entero = cache(self._entero_)
        self._prefijos = cache(self._prefijos_)
        self._sufijos = cache(self._sufijos_)
        self._interior = cache(self._interior_)
        self._prefijos_bloque = cache(self._prefijos_bloque_)

    def _regla(self, *alternativas: str | None) -> str | None:
        partes = tuple(dict.fromkeys(x for x in alternativas if x is not None))
        if len(partes) < 2:
            return partes[0] if partes else None
        return self._nombrar(" | ".join(partes))

    def _nombrar(self, cuerpo: str) -> str:
        if cuerpo not in self._compartidas:
            nombre = f"{self.prefijo}{len(self._compartidas):x}"
            self._compartidas[cuerpo] = nombre
            self.reglas[nombre] = cuerpo
        return self._compartidas[cuerpo]

    def _entero_(self, a: int, z: int) -> str:
        if z - a <= 16:
            return _citado(self.texto[a:z])
        if a % 40 == 0 and z % 40 == 0 and z - a > 40:
            return self._nombrar(" ".join(self._entero(i, i + 40) for i in range(a, z, 40)))
        return self._nombrar(_citado(self.texto[a:z]))

    def _prefijos_(self, a: int, z: int) -> str | None:
        if z - a == 1:
            return self._entero(a, z) if a in self._finales else None
        medio = (a + z) // 2
        derecha = self._prefijos(medio, z)
        completo = self._entero(a, medio) + " " + derecha if derecha else None
        return self._regla(self._prefijos(a, medio), completo)

    def _sufijos_(self, a: int, z: int) -> str | None:
        if z - a == 1:
            return self._entero(a, z) if a in self._inicios else None
        medio = (a + z) // 2
        izquierda = self._sufijos(a, medio)
        completo = izquierda + " " + self._entero(medio, z) if izquierda else None
        return self._regla(self._sufijos(medio, z), completo)

    def _interior_(self, a: int, z: int) -> str | None:
        inicios: list[str] = []
        cola: str | None = None
        for i in range(z - 1, a - 1, -1):
            letra = self._entero(i, i + 1)
            if i not in self._finales:
                cola = self._nombrar(letra + " " + cola) if cola else None
            else:
                cola = self._nombrar(letra + " " + cola + "?") if cola else letra
            if i in self._inicios and cola:
                inicios.append(cola)
        return self._regla(*inicios)

    def _prefijos_bloque_(self, a: int, z: int, paso: int) -> str | None:
        fin = min(a + paso, z)
        izquierda = self._prefijos(a, fin)
        if fin == z:
            return izquierda
        derecha = self._prefijos_bloque(fin, z, paso)
        completo = self._entero(a, fin) + " " + derecha if derecha else None
        return self._regla(izquierda, completo)

    def _cruces(self, a: int, b: int, paso: int) -> str | None:
        tope = min(b + paso, len(self.texto))
        medio = self._entero(a + paso, b) if a + paso < b else None

        def visitar(bajo: int, alto: int) -> str | None:
            if alto - bajo <= 1 or b + bajo >= tope:
                return None
            centro = (bajo + alto) // 2
            x = self._sufijos(a + centro, a + alto)
            y = self._prefijos(b + bajo, min(b + centro, tope))
            partes = [x]
            if a + alto < a + paso:
                partes.append(self._entero(a + alto, a + paso))
            if medio:
                partes.append(medio)
            if bajo:
                partes.append(self._entero(b, b + bajo))
            partes.append(y)
            cruce = " ".join(p for p in partes if p) if x and y else None
            return self._regla(visitar(bajo, centro), cruce, visitar(centro, alto))

        return visitar(0, paso)

    def hasta(self, maximo: int) -> str | None:
        """Nombre de la regla que admite cualquier tramo de hasta ``maximo`` caracteres."""
        n = len(self.texto)
        if not n:
            return None
        paso = 40 if maximo >= n else gcd(maximo, 40)
        partes: list[str | None] = []
        for a in range(0, n, paso):
            z = min(a + paso, n)
            partes.append(self._interior(a, z))
            tope = min(a + maximo, n)
            if z < tope:
                izquierda = self._sufijos(a, z)
                derecha = self._prefijos_bloque(z, tope, paso)
                if izquierda and derecha:
                    partes.append(izquierda + " " + derecha)
            if a + maximo < n:
                partes.append(self._cruces(a, a + maximo, paso))
        return self._regla(*partes)


def tramos(texto: str, nombre: str, maximo: int, *, palabras: bool = False) -> Reglas:
    """Regla ``nombre``: string JSON con un tramo literal del texto. Vacío si no hay."""
    constructor = Tramos(texto, nombre + "-", palabras=palabras)
    raiz = constructor.hasta(maximo)
    if raiz is None:
        return {}
    constructor.reglas[nombre] = f'"\\"" {raiz} "\\""'
    return compactar(constructor.reglas, raices=(nombre,), prefijo=nombre + "-z")


def _base36(n: int) -> str:
    digitos, resultado = "0123456789abcdefghijklmnopqrstuvwxyz", ""
    while n >= 36:
        n, resto = divmod(n, 36)
        resultado = digitos[resto] + resultado
    return digitos[n] + resultado


def _referencias(cuerpo: str) -> list[str]:
    return [m.group() for m in _SIMBOLO.finditer(cuerpo) if m.group()[0].isalpha()]


def _reescribir(cuerpo: str, cambio: Callable[[str], str]) -> str:
    return _SIMBOLO.sub(
        lambda m: cambio(m.group()) if m.group()[0].isalpha() else m.group(), cuerpo
    )


def _unir_literales(cuerpo: str) -> str:
    """Une literales contiguos; un ``?`` posterior sólo afecta al último."""
    piezas = [m.group() for m in _SIMBOLO.finditer(cuerpo)]
    unidas: list[str] = []
    i = 0
    while i < len(piezas):
        if not piezas[i].startswith('"'):
            unidas.append(piezas[i])
            i += 1
            continue
        fin = i + 1
        while fin + 1 < len(piezas) and not piezas[fin].strip() and piezas[fin + 1].startswith('"'):
            fin += 2
        if fin < len(piezas) and piezas[fin].lstrip().startswith("?"):
            fin = max(i + 1, fin - 2)
        if fin > i + 1:
            contenido = "".join(json.loads(x) for x in piezas[i:fin] if x.startswith('"'))
            unidas.append(literal(contenido))
        else:
            unidas.append(piezas[i])
        i = fin
    return "".join(unidas)


def _sin_cadenas(reglas: Reglas, unicas: set[str]) -> set[str]:
    """Corta las cadenas largas de reglas de un solo uso.

    Un texto muy repetitivo («jajaja…») produce una por carácter, y al integrarlas
    quedarían cientos de paréntesis anidados.
    """
    altura: dict[str, int] = {}
    pila = [(nombre, False) for nombre in unicas]
    while pila:
        nombre, lista = pila.pop()
        internas = [x for x in _referencias(reglas[nombre]) if x in unicas]
        if lista:
            alto = 1 + max((altura[x] for x in internas), default=0)
            altura[nombre] = 0 if alto > MAX_ANIDADAS else alto
        elif nombre not in altura:
            pila.append((nombre, True))
            pila.extend((x, False) for x in internas)
    return {nombre for nombre in unicas if altura[nombre]}


def compactar(
    reglas: Reglas,
    *,
    raices: Iterable[str] = ("root",),
    conservar: Iterable[str] = (),
    prefijo: str = "z",
) -> Reglas:
    """Quita reglas inalcanzables, integra las de un solo uso y acorta los nombres."""
    raices = tuple(raices)
    pendientes, alcanzables = list(raices), set()
    while pendientes:
        nombre = pendientes.pop()
        if nombre not in alcanzables:
            alcanzables.add(nombre)
            if nombre != "ws":
                pendientes.extend(_referencias(reglas[nombre]))
    reglas = {k: v for k, v in reglas.items() if k in alcanzables}
    protegidas = set(conservar) | set(raices) | {"ws"}
    usos = Counter(x for k, v in reglas.items() if k != "ws" for x in _referencias(v))
    unicas = {k for k in reglas if k not in protegidas and usos[k] == 1}
    unicas = _sin_cadenas(reglas, unicas)

    @cache
    def expandir(nombre: str) -> str:
        cuerpo = _reescribir(reglas[nombre], sustituir)
        simple = re.fullmatch(r'"(?:\\.|[^"\\])*"|[A-Za-z][A-Za-z0-9-]*', cuerpo)
        return cuerpo if simple else "(" + cuerpo + ")"

    def sustituir(nombre: str) -> str:
        return expandir(nombre) if nombre in unicas else nombre

    salida = {
        k: (v if k == "ws" else _reescribir(v, sustituir))
        for k, v in reglas.items()
        if k not in unicas
    }
    pesos = Counter(x for k, v in salida.items() if k != "ws" for x in _referencias(v))
    internas = sorted((k for k in salida if k not in protegidas), key=lambda k: -pesos[k])
    nombres = {k: prefijo + _base36(i) for i, k in enumerate(internas)}
    if set(nombres.values()) & protegidas:
        raise GrammarError("Colisión de nombres de reglas")
    resultado = {}
    for k, v in salida.items():
        if k != "ws":
            v = _reescribir(v, lambda n: nombres.get(n, n))
            v = _SIMBOLO.sub(
                lambda m: (
                    m.group() if m.group().startswith('"') else re.sub(r" *\| *", "|", m.group())
                ),
                v,
            )
            v = _unir_literales(v)
        resultado[nombres.get(k, k)] = v
    return resultado


def apariciones(texto: str, nombre: str) -> Reglas:
    """Tramo literal seguido del ordinal de su aparición en el texto.

    Autómata de sufijos: cada estado conoce cuántas veces aparece el tramo
    recorrido y sólo permite los ordinales que existen.
    """
    siguiente: list[dict[str, int]] = [{}]
    enlace, largo, cuenta, ultimo = [-1], [0], [0], 0
    for letra in texto:
        actual = len(siguiente)
        siguiente.append({})
        enlace.append(0)
        largo.append(largo[ultimo] + 1)
        cuenta.append(1)
        p = ultimo
        while p >= 0 and letra not in siguiente[p]:
            siguiente[p][letra] = actual
            p = enlace[p]
        if p >= 0:
            destino = siguiente[p][letra]
            if largo[p] + 1 == largo[destino]:
                enlace[actual] = destino
            else:
                copia = len(siguiente)
                siguiente.append(siguiente[destino].copy())
                enlace.append(enlace[destino])
                largo.append(largo[p] + 1)
                cuenta.append(0)
                while p >= 0 and siguiente[p].get(letra) == destino:
                    siguiente[p][letra] = copia
                    p = enlace[p]
                enlace[destino] = enlace[actual] = copia
        ultimo = actual
    orden = sorted(range(1, len(siguiente)), key=largo.__getitem__, reverse=True)
    for estado in orden:
        cuenta[enlace[estado]] += cuenta[estado]
    reglas: Reglas = {}
    cola: dict[int, tuple[str, str | None]] = {}
    for estado in orden:
        n = cuenta[estado]
        cierre = f"{nombre}-stop-{n}"
        if cierre not in reglas:
            opciones = [valor(str(i)) for i in range(1, n + 1)]
            if n > 1:
                opciones.append(valor("sin_resolver"))
            reglas[cierre] = (
                literal('"') + ' ws "," ws ' + literal('"ocurrencia"')
                + ' ws ":" ws (' + " | ".join(opciones) + ")"
            )  # fmt: skip
        propio = f"{nombre}-s{estado}"
        seguir = []
        for letra, j in sorted(siguiente[estado].items()):
            resto = cola[j][1] if letra.isspace() else cola[j][0]
            if resto is not None:
                seguir.append(_caracter(letra) + " " + resto)
        mas = propio + "-more" if seguir else None
        if mas:
            reglas[mas] = " | ".join(seguir)
        reglas[propio] = cierre + (" | " + mas if mas else "")
        cola[estado] = (propio, mas)
    inicios = [
        _caracter(letra) + " " + cola[j][0]
        for letra, j in sorted(siguiente[0].items())
        if not letra.isspace()
    ]
    reglas[nombre] = literal('"') + " (" + " | ".join(inicios) + ")"
    return reglas


def designaciones(textos: Iterable[str], nombre: str, prefijo: str) -> Reglas:
    """Regla ``nombre``: palabras completas de alguno de los textos. Vacío si no hay."""
    reglas: Reglas = {}
    opciones = []
    for i, texto in enumerate(textos):
        constructor = Tramos(texto, f"{prefijo}-{i}-", palabras=True)
        raiz = constructor.hasta(MAX_NOMBRE)
        if raiz:
            opciones.append(f'"\\"" {raiz} "\\""')
            reglas.update(constructor.reglas)
    if opciones:
        reglas[nombre] = " | ".join(opciones)
    return reglas


# ── Controles ────────────────────────────────────────────────────────────────


def exigir_finita(gramatica: str, inicio: str = "root") -> None:
    """Falla si un campo literal pudiera contener texto no enumerado."""
    reglas = leer(gramatica)
    pendientes = [(inicio, False)]
    activas: set[str] = set()
    listas: set[str] = set()
    while pendientes:
        nombre, salir = pendientes.pop()
        if salir:
            activas.remove(nombre)
            listas.add(nombre)
            continue
        if nombre in listas:
            continue
        if nombre in activas or nombre not in reglas:
            raise GrammarError(f"Regla recursiva o ausente: {nombre}")
        if nombre == "ws":
            if reglas[nombre].strip() != WS:
                raise GrammarError("Espacio JSON no acotado")
            listas.add(nombre)
            continue
        cuerpo = _CITADO.sub("", reglas[nombre])
        if not re.fullmatch(r"[\s()|?]*", _NOMBRE.sub("", cuerpo)):
            raise GrammarError(f"Regla no literal: {nombre}")
        activas.add(nombre)
        pendientes.append((nombre, True))
        pendientes.extend((ref, False) for ref in reversed(_NOMBRE.findall(cuerpo)))


def maximo_bytes(gramatica: str) -> int:
    """Salida más larga posible de una gramática finita, en bytes ASCII."""
    reglas = leer(gramatica)

    @cache
    def medir(nombre: str) -> int:
        if nombre == "ws":
            return 1
        terminos = _TERMINO.findall(reglas[nombre])
        posicion = 0

        def alternativas() -> int:
            nonlocal posicion
            mejor = total = 0
            while posicion < len(terminos) and terminos[posicion] != ")":
                termino = terminos[posicion]
                posicion += 1
                if termino == "|":
                    mejor, total = max(mejor, total), 0
                    continue
                if termino == "(":
                    largo = alternativas()
                    posicion += 1
                elif termino.startswith('"'):
                    largo = len(json.loads(termino).encode("ascii"))
                else:
                    largo = medir(termino)
                if posicion < len(terminos) and terminos[posicion] == "?":
                    posicion += 1
                total += largo
            return max(mejor, total)

        return alternativas()

    return medir("root")
