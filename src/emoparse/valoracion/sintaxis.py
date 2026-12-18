# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.sintaxis
#
#  Análisis sintáctico en CPU: palabras, designaciones y predicaciones
#  candidatas. No decide valoraciones ni responsables. También se ejecuta como
#  script con el intérprete de un entorno aparte, para no sumar spaCy al
#  entorno de EmoParse; por eso sólo importa la biblioteca estándar.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

Grafo = dict[str, Any]

MODELO = "es_core_news_sm"
VERSION_MODELO = "3.8.0"
MAX_CARACTERES = 240
_NOMINALES = {"NOUN", "PROPN", "PRON"}
_EXPANSION = {
    "det", "amod", "nmod", "case", "flat", "fixed", "compound", "appos", "conj", "cc", "nummod",
}  # fmt: skip
_PREDICATIVAS = {"ROOT", "ccomp", "xcomp", "advcl", "conj", "acl"}


def _grupo_nominal(token: Any) -> tuple[int, int] | None:
    """Expansión nominal, con coordinación, sin atravesar cláusulas."""
    nodos, pila = {token.i}, [token]
    while pila:
        for hijo in pila.pop().children:
            nominal = hijo.dep_.split(":")[0] in _EXPANSION
            if nominal and hijo.pos_ not in {"VERB", "AUX", "SCONJ"}:
                nodos.add(hijo.i)
                pila.append(hijo)
    bajo, alto = min(nodos), max(nodos)
    return (bajo + 1, alto + 1) if len(nodos) == alto - bajo + 1 else None


def _designaciones(doc: Any, tokens: list[Grafo], prefijo: str) -> Grafo:
    tramos = {(t.i + 1, t.i + 1) for t in doc if t.pos_ in _NOMINALES}
    tramos |= {g for t in doc if t.pos_ in _NOMINALES if (g := _grupo_nominal(t))}
    tramos |= {(c.start + 1, c.end) for c in (*doc.noun_chunks, *doc.ents)}
    resultado = {}
    for bajo, alto in sorted(tramos):
        inicio, fin = tokens[bajo - 1]["start"], tokens[alto - 1]["end"]
        texto = doc.text[inicio:fin]
        if len(texto) <= MAX_CARACTERES and "\n" not in texto:
            resultado[f"{prefijo}:{bajo}-{alto}"] = {"start": inicio, "end": fin, "text": texto}
    return resultado


def _predicaciones(doc: Any) -> list[Grafo]:
    """Predicados con sus complementos; las cláusulas coordinadas van por separado."""
    resultado: list[Grafo] = []
    for token in doc:
        if token.pos_ not in {"VERB", "ADJ", "NOUN"} or not (
            token.pos_ == "VERB"
            or token.dep_.split(":")[0] in _PREDICATIVAS
            or any(hijo.dep_ == "cop" for hijo in token.children)
        ):
            continue
        nodos, pila = {token.i}, [token]
        while pila:
            for hijo in pila.pop().children:
                dep = hijo.dep_.split(":")[0]
                if dep == "parataxis" or (dep == "conj" and hijo.pos_ in {"VERB", "ADJ"}):
                    continue
                if dep != "punct":
                    nodos.add(hijo.i)
                    pila.append(hijo)
        bajo, alto = min(nodos), max(nodos)
        corridas: list[list[int]] = []
        for i in range(bajo, alto + 1):
            if i in nodos or doc[i].pos_ == "PUNCT":
                if corridas and corridas[-1][1] == i:
                    corridas[-1][1] = i + 1
                else:
                    corridas.append([i + 1, i + 1])
        if len(corridas) <= 2:
            resultado.append({"head": token.i + 1, "spans": [f"{a}-{b}" for a, b in corridas]})
        envolvente = {"head": token.i + 1, "spans": [f"{bajo + 1}-{alto + 1}"]}
        if not resultado or resultado[-1] != envolvente:
            resultado.append(envolvente)
    return resultado


def superficie(doc: Any, prefijo: str) -> Grafo:
    tokens = [
        {
            "i": t.i + 1,
            "text": t.text,
            "start": t.idx,
            "end": t.idx + len(t.text),
            "head": t.head.i + 1,
            "dep": t.dep_,
            "pos": t.pos_,
            "morph": str(t.morph),
        }
        for t in doc
    ]
    return {
        "text": doc.text,
        "tokens": tokens,
        "candidates": _designaciones(doc, tokens, prefijo),
        "predicaciones": _predicaciones(doc),
    }


def analizar(textos: list[tuple[str, str]]) -> list[Grafo]:
    """Un grafo por par (unidad, vecindad)."""
    import spacy

    nlp = spacy.load(MODELO)
    if nlp.meta["version"] != VERSION_MODELO or not spacy.__version__.startswith("3.8."):
        raise ValueError(f"Se requiere spaCy 3.8 con {MODELO} {VERSION_MODELO}")
    return [
        {"u": superficie(nlp(unidad), "u"), "c": superficie(nlp(vecindad), "c")}
        for unidad, vecindad in textos
    ]


if __name__ == "__main__":
    entrada, salida = map(Path, sys.argv[1:3])
    grafos = analizar(json.loads(entrada.read_text(encoding="utf-8")))
    salida.write_text(json.dumps(grafos, ensure_ascii=False), encoding="utf-8")
