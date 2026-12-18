# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.unidades
#
#  Unidades que se analizan y sus ventanas. Se leen de un JSONL o de la base de
#  un run de EmoParse, que se abre en modo de sólo lectura.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from emoparse.analysis.investigacion import leer_matrices

#: Las unidades con que se midió el módulo tenían hasta 1.300 caracteres.
MAX_UNIDAD = 1300
METADATOS = ("genero", "fecha", "fuente", "titulo", "autor_handle")


@dataclass(frozen=True)
class Unidad:
    codigo: str
    indice: int
    texto: str
    anterior: str = ""
    posterior: str = ""
    resumen: str = ""
    metadatos: dict[str, str] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.codigo}::{self.indice}"

    @property
    def marco(self) -> str:
        datos = {k: self.metadatos.get(k, "") for k in METADATOS}
        return json.dumps(datos, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class Ventana:
    """Hasta tres oraciones de la unidad. El resto pasa a ser contexto."""

    texto: str
    vecindad: str
    marco: str
    desde: int


def _unir(*partes: str) -> str:
    return "\n".join(p for p in partes if p)


def ventanas(unidad: Unidad) -> list[Ventana]:
    """Ventanas de tres oraciones que avanzan de a dos: comparten la de los bordes."""
    texto, oraciones, inicio = unidad.texto, [], 0
    for oracion in re.split(r"(?<=[.!?]) ", texto):
        oraciones.append((inicio, inicio + len(oracion)))
        inicio += len(oracion) + 1
    resultado = []
    for i in range(0, max(1, len(oraciones) - 1), 2):
        a, z = oraciones[i][0], oraciones[min(i + 3, len(oraciones)) - 1][1]
        resultado.append(
            Ventana(
                texto=texto[a:z],
                vecindad=_unir(
                    _unir(unidad.anterior, texto[:a].strip()),
                    _unir(texto[z:].strip(), unidad.posterior),
                ),
                marco=f"{unidad.marco}\n{unidad.resumen}",
                desde=a,
            )
        )
    return resultado


# ── Lectura ──────────────────────────────────────────────────────────────────


def desde_jsonl(ruta: Path) -> Iterator[Unidad]:
    """Una unidad por línea: ``codigo`` y ``texto``; lo demás es opcional."""
    vistas: set[str] = set()
    with ruta.open(encoding="utf-8") as lineas:
        for numero, linea in enumerate(lineas, 1):
            if not linea.strip():
                continue
            fila = json.loads(linea)
            if not str(fila.get("codigo") or "") or not str(fila.get("texto") or "").strip():
                raise ValueError(f"{ruta}, línea {numero}: faltan 'codigo' o 'texto'")
            unidad = Unidad(
                codigo=str(fila["codigo"]),
                indice=int(fila.get("indice") or 0),
                texto=str(fila["texto"]).strip(),
                anterior=str(fila.get("anterior") or ""),
                posterior=str(fila.get("posterior") or ""),
                resumen=str(fila.get("resumen") or ""),
                metadatos={k: str(fila.get(k) or "") for k in METADATOS},
            )
            if unidad.id in vistas:
                raise ValueError(f"{ruta}, línea {numero}: unidad repetida {unidad.id}")
            vistas.add(unidad.id)
            yield unidad


def parrafos(texto: str) -> list[str]:
    """Párrafos de un discurso. Los muy largos se dividen entre oraciones."""
    bloques = re.split(r"\n+", texto.replace("\r", "\n"))
    resultado = []
    for bloque in bloques:
        bloque = re.sub(r"[ \t]+", " ", bloque).strip()
        if not any(letra.isalnum() for letra in bloque):
            continue
        actual = ""
        for oracion in re.split(r"(?<=[.!?]) ", bloque):
            if actual and len(actual) + 1 + len(oracion) > MAX_UNIDAD:
                resultado.append(actual)
                actual = ""
            actual = f"{actual} {oracion}" if actual else oracion
        resultado.append(actual)
    return resultado


def desde_base(ruta: Path, genero: str | None = None) -> Iterator[Unidad]:
    """Unidades de un run.

    Artículos: párrafos del run. Posts: el post, con el hilo disponible como
    contexto. Discursos: párrafos del texto original, porque el run los guarda
    por oración y el módulo se midió por párrafo.
    """
    filas = leer_matrices(ruta, genero=genero)["unidades"]
    uri = ruta.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conexion:
        entradas = {
            str(codigo): json.loads(entrada or "{}")
            for codigo, entrada in conexion.execute("SELECT codigo, input FROM discursos")
        }
        tablas = {n for (n,) in conexion.execute("SELECT name FROM sqlite_master")}
        posts: list[Any] = []
        if "posts" in tablas:
            consulta = (
                "SELECT post_id, texto, en_respuesta_a, cita_a FROM posts ORDER BY fecha, post_id"
            )
            posts = conexion.execute(consulta).fetchall()
    documentos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fila in filas:
        documentos[str(fila["codigo"])].append(fila)
    for codigo, grupo in documentos.items():
        entrada, primera = entradas.get(codigo, {}), grupo[0]
        metadatos = {
            "genero": str(primera["genero"]),
            "fecha": str(primera["fecha"]),
            "fuente": str(entrada.get("fuente") or ""),
            "titulo": str(primera["titulo"]),
            "autor_handle": str(primera["autor_cuenta"]),
        }
        if primera["genero"] == "tuit":
            antes, despues = _hilo(codigo, posts)
            textos = [(int(f["unidad_idx"]), str(f["texto"])) for f in grupo]
        else:
            if primera["genero"] == "discurso_presidencial":
                textos = list(enumerate(parrafos(str(entrada.get("contenido") or ""))))
            else:
                textos = [(int(f["unidad_idx"]), str(f["texto"])) for f in grupo]
            antes = despues = ""
        for i, (indice, texto) in enumerate(textos):
            if not texto.strip():
                continue
            yield Unidad(
                codigo=codigo,
                indice=indice,
                texto=texto.strip(),
                anterior=textos[i - 1][1].strip() if i else antes,
                posterior=textos[i + 1][1].strip() if i + 1 < len(textos) else despues,
                metadatos=metadatos,
            )


def _hilo(codigo: str, posts: Iterable[Any]) -> tuple[str, str]:
    """Ancestros y cita por un lado; respuestas directas por el otro."""
    filas = list(posts)
    por_id = {str(p[0]): p for p in filas}
    propio = por_id.get(codigo)
    if propio is None:
        return "", ""
    ancestros: list[str] = []
    vistos, actual = {codigo}, por_id.get(str(propio[2] or ""))
    while actual is not None and str(actual[0]) not in vistos:
        vistos.add(str(actual[0]))
        ancestros.insert(0, str(actual[1] or ""))
        actual = por_id.get(str(actual[2] or ""))
    cita = por_id.get(str(propio[3] or ""))
    respuestas = [str(p[1] or "") for p in filas if str(p[2] or "") == codigo]
    return _unir(*ancestros, str(cita[1] or "") if cita else ""), _unir(*respuestas)
