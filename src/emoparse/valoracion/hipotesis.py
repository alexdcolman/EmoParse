# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.hipotesis
#
#  Tramos de la unidad que el modelo puede elegir como evidencia. Son
#  alternativas sintácticas superpuestas, no segmentación semiótica.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Any

from emoparse.valoracion.sintaxis import MAX_CARACTERES, Grafo

Grupos = dict[str, list[str]]

_FIN = {".", "?", "!"}
_CORTES = {",", ";", ":", "—", "–", "-", "/", "|"}
_LEXICAS = {"NOUN", "PROPN", "VERB", "ADJ", "AUX", "PRON", "ADV", "NUM"}
_ARGUMENTOS = {"nsubj", "obj", "iobj"}


def limites(tramo: str) -> tuple[int, int]:
    """``u:3-7`` o ``3-7`` -> (3, 7)."""
    bajo, alto = tramo.split(":")[-1].split("-")
    return int(bajo), int(alto)


def indices(tramo: str) -> set[int]:
    bajo, alto = limites(tramo)
    return set(range(bajo, alto + 1))


def dep(token: Grafo) -> str:
    return str(token["dep"]).split(":")[0]


def finito(token: Grafo) -> bool:
    return "VerbForm=Fin" in token["morph"]


def intervalos(superficie: Grafo) -> dict[str, Grafo]:
    """Intervalos de palabras de hasta 240 caracteres que no cruzan líneas."""
    texto, tokens = superficie["text"], superficie["tokens"]
    resultado = {}
    for i, token in enumerate(tokens, 1):
        inicio = token["start"]
        for j in range(i, len(tokens) + 1):
            fin = tokens[j - 1]["end"]
            if fin - inicio > MAX_CARACTERES:
                break
            if "\n" not in texto[inicio:fin]:
                resultado[f"{i}-{j}"] = {"start": inicio, "end": fin, "text": texto[inicio:fin]}
    return resultado


def descendientes(tokens: list[Grafo], cabeza: int) -> set[int]:
    alcanzados = {cabeza}
    while nuevos := {t["i"] for t in tokens if t["head"] in alcanzados} - alcanzados:
        alcanzados |= nuevos
    return alcanzados


def auxiliares(superficie: Grafo) -> Grupos:
    """Predicaciones, oraciones y cobertura de lo que ninguna permite citar."""
    tokens, tramos = superficie["tokens"], intervalos(superficie)
    opciones: set[tuple[str, ...]] = set()
    for predicacion in superficie["predicaciones"]:
        ids = tuple(predicacion["spans"])
        if not 1 <= len(ids) <= 2 or any(x not in tramos for x in ids):
            continue
        if len(ids) == 2 and limites(ids[1])[0] <= limites(ids[0])[1] + 1:
            continue
        opciones.add(ids)
    primero = 1
    for token in tokens:
        fin = token["i"]
        if token["text"] in _FIN or fin == len(tokens):
            if f"{primero}-{fin}" in tramos:
                opciones.add((f"{primero}-{fin}",))
            primero = fin + 1
    opciones = _dividir_punto_y_coma(opciones, tokens, tramos)
    if not opciones and f"1-{len(tokens)}" in tramos:
        opciones.add((f"1-{len(tokens)}",))
    grupos = {f"P{i}": list(ids) for i, ids in enumerate(sorted(opciones), 1)}
    return _completar(grupos, tokens)


def _dividir_punto_y_coma(
    opciones: set[tuple[str, ...]], tokens: list[Grafo], tramos: dict[str, Grafo]
) -> set[tuple[str, ...]]:
    """Separa dos predicaciones con sujeto propio unidas por punto y coma."""

    def con_sujeto(bajo: int, alto: int) -> bool:
        return any(
            bajo <= t["i"] <= alto
            and bajo <= t["head"] <= alto
            and dep(t) == "nsubj"
            and tokens[t["head"] - 1]["pos"] in {"VERB", "AUX", "ADJ", "NOUN"}
            for t in tokens
        )

    for token in tokens:
        if token["text"] != ";":
            continue
        corte, nuevas = token["i"], set(opciones)
        for ids in opciones:
            bajo, alto = limites(ids[0])[0], limites(ids[-1])[1]
            if len(ids) != 1 or not bajo < corte < alto:
                continue
            izquierda, derecha = f"{bajo}-{corte - 1}", f"{corte + 1}-{alto}"
            propias = con_sujeto(bajo, corte - 1) and con_sujeto(corte + 1, alto)
            if izquierda in tramos and derecha in tramos and propias:
                nuevas.discard(ids)
                nuevas |= {(izquierda,), (derecha,)}
        opciones = nuevas
    return opciones


def _oraciones(tokens: list[Grafo]) -> list[list[Grafo]]:
    """Oraciones por línea, sin espacios en los bordes."""
    grupos: list[list[Grafo]] = [[]]
    for token in tokens:
        if "\n" in token["text"]:
            grupos.append([])
            continue
        grupos[-1].append(token)
        if token["text"] in _FIN:
            grupos.append([])
    resultado = []
    for grupo in grupos:
        while grupo and grupo[0]["pos"] == "SPACE":
            grupo = grupo[1:]
        while grupo and grupo[-1]["pos"] == "SPACE":
            grupo = grupo[:-1]
        if grupo:
            resultado.append(grupo)
    return resultado


def _partes(grupo: list[Grafo]) -> list[str]:
    """Tramos consecutivos dentro de la cota, cortados en puntuación si existe."""
    resultado = []
    while grupo:
        caben = [
            k for k, t in enumerate(grupo, 1) if t["end"] - grupo[0]["start"] <= MAX_CARACTERES
        ]
        if not caben:
            raise ValueError("Palabra más larga que el máximo de evidencia")
        corte = caben[-1]
        if corte < len(grupo):
            corte = next((k for k in reversed(caben) if grupo[k - 1]["text"] in _CORTES), corte)
        resultado.append(f"{grupo[0]['i']}-{grupo[corte - 1]['i']}")
        grupo = grupo[corte:]
    return resultado


def _completar(grupos: Grupos, tokens: list[Grafo]) -> Grupos:
    """Agrega las oraciones con palabras que ninguna hipótesis permite citar."""
    cubiertas = {i for ids in grupos.values() for tramo in ids for i in indices(tramo)}
    conocidas = {tuple(ids) for ids in grupos.values()}
    resultado = dict(grupos)
    for oracion in _oraciones(tokens):
        if not any(
            t["pos"] in _LEXICAS
            and t["i"] not in cubiertas
            and any(letra.isalpha() for letra in t["text"])
            for t in oracion
        ):
            continue
        partes = _partes(oracion)
        # Dos tramos consecutivos conservan la oración completa y sus operadores.
        for ids in [partes] if len(partes) <= 2 else [[parte] for parte in partes]:
            if tuple(ids) not in conocidas:
                conocidas.add(tuple(ids))
                resultado[f"P{len(resultado) + 1}"] = ids
    return resultado


def _agregar(grupos: Grupos, propuestas: set[tuple[str, ...]]) -> Grupos:
    resultado = dict(grupos)
    for ids in sorted(propuestas):
        resultado[f"P{len(resultado) + 1}"] = list(ids)
    return resultado


def _nucleo_previo(grupos: Grupos, tokens: list[Grafo], tramos: dict[str, Grafo]) -> Grupos:
    """Núcleo anterior a una cláusula finita con marcador, separada por puntuación."""
    existentes = {tuple(ids) for ids in grupos.values()}
    propuestas: set[tuple[str, ...]] = set()
    for token in tokens:
        posicion = token["i"]
        if dep(token) not in {"advcl", "conj"} or not finito(token):
            continue
        padre = tokens[token["head"] - 1]
        if not finito(padre) or padre["i"] >= posicion:
            continue
        if not any(t["head"] == posicion and dep(t) in _ARGUMENTOS for t in tokens):
            continue
        marcadores = [
            t["i"]
            for t in tokens
            if t["head"] == posicion and dep(t) in {"mark", "cc"} and t["i"] < posicion
        ]
        if not marcadores:
            continue
        corte = min(marcadores) - 1
        if corte < 1 or tokens[corte - 1]["text"] not in {",", ";"}:
            continue
        for ids in grupos.values():
            bajo, alto = limites(ids[0])
            if len(ids) == 1 and bajo <= padre["i"] < corte < posicion <= alto:
                previo = (f"{bajo}-{corte - 1}",)
                if previo[0] in tramos and previo not in existentes:
                    propuestas.add(previo)
    return _agregar(grupos, propuestas)


def localizadas(superficie: Grafo) -> Grupos:
    """Hipótesis completas: las auxiliares más alternativas con motivo sintáctico."""
    tokens, tramos = superficie["tokens"], intervalos(superficie)
    grupos = _nucleo_previo(auxiliares(superficie), tokens, tramos)
    existentes = {tuple(ids) for ids in grupos.values()}
    propuestas: set[tuple[str, ...]] = set()

    def proponer(*ids: str) -> None:
        if all(x in tramos for x in ids) and ids not in existentes:
            propuestas.add(ids)

    simples = [limites(ids[0]) for ids in grupos.values() if len(ids) == 1]
    # Cláusula con argumentos propios: la que la precede también puede citarse sola.
    for token in tokens:
        i, padre = token["i"], token["head"]
        if dep(token) not in {"advcl", "conj"} or not finito(token) or padre >= i:
            continue
        if not all(
            any(t["head"] == cabeza and dep(t) in _ARGUMENTOS for t in tokens)
            for cabeza in (i, padre)
        ):
            continue
        borde = min(descendientes(tokens, i))
        while borde < i and tokens[borde - 1]["pos"] == "PUNCT":
            borde += 1
        corte = borde - 1
        if corte < 1 or tokens[corte - 1]["text"] not in {",", ";"}:
            continue
        for bajo, alto in simples:
            if bajo <= padre < corte < i <= alto:
                proponer(f"{bajo}-{corte - 1}")
    # Completiva con sujeto expreso, además de la construcción que la contiene.
    for token in tokens:
        i = token["i"]
        if dep(token) != "ccomp" or not finito(token):
            continue
        hijos = [t for t in tokens if t["head"] == i]
        if not any(dep(t) == "nsubj" for t in hijos):
            continue
        propios = descendientes(tokens, i) - {t["i"] for t in hijos if dep(t) == "mark"}
        propios = {j for j in propios if tokens[j - 1]["pos"] != "PUNCT"}
        if propios:
            proponer(f"{min(propios)}-{max(propios)}")
    # Grupo nominal interrumpido por un inciso finito: se une a su continuación.
    comas = [t["i"] for t in tokens if t["text"] == ","]
    for izquierda, derecha in zip(comas, comas[1:], strict=False):
        if not any(izquierda < t["i"] < derecha and finito(t) for t in tokens):
            continue
        for bajo, alto in simples:
            if bajo >= izquierda or alto <= derecha:
                continue
            previo, posterior = tokens[bajo - 1 : izquierda - 1], tokens[derecha:alto]
            if (
                any(t["pos"] in {"NOUN", "PROPN", "PRON"} for t in previo)
                and not any(finito(t) for t in previo)
                and any(finito(t) for t in posterior)
            ):
                proponer(f"{bajo}-{izquierda - 1}", f"{derecha + 1}-{alto}")
    return _agregar(grupos, propuestas)


def citar(superficie: Grafo, tramo: str) -> dict[str, Any]:
    bajo, alto = limites(tramo)
    inicio, fin = superficie["tokens"][bajo - 1]["start"], superficie["tokens"][alto - 1]["end"]
    return {"start": inicio, "end": fin, "text": superficie["text"][inicio:fin]}
