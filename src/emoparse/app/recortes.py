# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.recortes
#
#  Recortes del corpus: qué textos de una corrida se miran.
#
#  Un recorte es un conjunto de criterios con nombre. Se resuelve contra la
#  corrida cada vez que se usa, y se guarda al lado de ella sin modificarla.
#  Las vistas no saben que existe: reciben una copia de la corrida que sólo
#  contiene los textos elegidos, de modo que todas lo respetan por igual.
#
#  Qué inferencias se ven dentro de esos textos es otra decisión y vive en
#  `emoparse.app.filtros`.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from emoparse.app import data

VERSION = 1

#: Copias que se conservan en disco; las más viejas se borran.
MAX_COPIAS = 8

#: Campos del input que sirven para elegir textos, con su nombre visible.
_CAMPOS_INPUT = {"medio": "Medio", "seccion": "Sección", "autoria": "Autoría", "autor": "Autor"}

#: La caché de respuestas del modelo no aporta nada a las vistas y es lo más pesado.
_SIN_FILAS = frozenset({"llm_cache"})


@dataclass(frozen=True)
class Faceta:
    """Una manera de elegir textos: sus valores y los textos de cada uno."""

    etiqueta: str
    textos: dict[str, frozenset[str]]
    nombres: dict[str, str] = field(default_factory=dict)

    def nombre(self, valor: str) -> str:
        return self.nombres.get(valor, valor)


@dataclass(frozen=True)
class Indice:
    """Todo lo que hace falta para resolver un recorte sobre una corrida."""

    codigos: tuple[str, ...]
    facetas: dict[str, Faceta]
    fechas: dict[str, str]


@dataclass(frozen=True)
class Recorte:
    """Criterios: dentro de uno alcanza con un valor; entre varios, se cumplen todos."""

    nombre: str = ""
    criterios: dict[str, tuple[str, ...]] = field(default_factory=dict)
    desde: str = ""
    hasta: str = ""

    @property
    def vacio(self) -> bool:
        return not (any(self.criterios.values()) or self.desde or self.hasta)

    def a_dict(self) -> dict[str, Any]:
        return {
            "nombre": self.nombre,
            "criterios": {k: list(v) for k, v in self.criterios.items() if v},
            "desde": self.desde,
            "hasta": self.hasta,
        }

    @classmethod
    def desde_dict(cls, datos: dict[str, Any]) -> Recorte:
        criterios = datos.get("criterios") or {}
        return cls(
            nombre=str(datos.get("nombre") or ""),
            criterios={str(k): tuple(map(str, v)) for k, v in criterios.items() if v},
            desde=str(datos.get("desde") or ""),
            hasta=str(datos.get("hasta") or ""),
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Índice y resolución
# ══════════════════════════════════════════════════════════════════════════════


def _dia(valor: object) -> str:
    """Fecha ISO (día) o cadena vacía si no se puede ubicar en el calendario."""
    hallada = re.match(r"\d{4}-\d{2}-\d{2}", str(valor or "").strip())
    return hallada.group() if hallada else ""


def _valores(valor: object) -> list[str]:
    lista = valor if isinstance(valor, (list, tuple)) else [valor]
    return [str(x).strip() for x in lista if str(x or "").strip()]


def indexar(db_path: Path) -> Indice:
    """Lee de la corrida las maneras disponibles de elegir textos."""
    discursos = data.get_discursos(db_path)
    if discursos.empty:
        return Indice((), {}, {})
    codigos = tuple(discursos["codigo"].astype(str))
    grupos: dict[str, dict[str, set[str]]] = {}
    fechas: dict[str, str] = {}

    def sumar(faceta: str, valor: str, codigo: str) -> None:
        grupos.setdefault(faceta, {}).setdefault(valor, set()).add(codigo)

    for fila in discursos.to_dict(orient="records"):
        codigo = str(fila["codigo"])
        fechas[codigo] = _dia(fila.get("input__fecha"))
        for campo in _CAMPOS_INPUT:
            crudo = fila.get(f"input__{campo}")
            if isinstance(crudo, float):  # columna ausente en este texto
                continue
            if isinstance(crudo, str) and crudo.startswith("["):
                with contextlib.suppress(json.JSONDecodeError):
                    crudo = json.loads(crudo)
            for valor in _valores(crudo):
                sumar(campo, valor, codigo)
        tipo = fila.get("metadata__tipo_discurso")
        if isinstance(tipo, str) and tipo.strip():
            sumar("tipo_discurso", tipo.strip(), codigo)

    etiquetas = {**_CAMPOS_INPUT, "tipo_discurso": "Tipo de discurso"}
    nombres: dict[str, dict[str, str]] = {}
    contexto = data.get_post_contexto(db_path)
    if not contexto.empty:
        etiquetas |= {"cuentas": "Cuentas", "hilos": "Hilos", "hashtags": "Hashtags"}
        presentes = set(codigos)
        for fila in contexto.to_dict(orient="records"):
            codigo = str(fila["codigo"])
            if codigo not in presentes:
                continue
            fechas[codigo] = _dia(fila.get("fecha")) or fechas.get(codigo, "")
            sumar("cuentas", str(fila["autor_handle"]), codigo)
            if fila.get("conversacion_id"):
                sumar("hilos", str(fila["conversacion_id"]), codigo)
        for fila in data.get_post_hashtags(db_path).to_dict(orient="records"):
            if str(fila["codigo"]) in presentes:
                sumar("hashtags", str(fila["hashtag"]), str(fila["codigo"]))
        # Un post suelto no es un hilo.
        grupos["hilos"] = {k: v for k, v in grupos.get("hilos", {}).items() if len(v) > 1}
        textos = dict(
            zip(codigos, discursos.get("input__contenido", discursos["codigo"]), strict=True)
        )
        nombres["hilos"] = {
            hilo: f"{_resumen(textos.get(min(posts, key=lambda c: (fechas[c], c))))} "
            f"({len(posts)} posts)"
            for hilo, posts in grupos["hilos"].items()
        }
        nombres["hashtags"] = {tag: f"#{tag}" for tag in grupos.get("hashtags", {})}

    facetas = {
        clave: Faceta(
            etiquetas[clave],
            {v: frozenset(c) for v, c in sorted(grupos[clave].items())},
            nombres.get(clave, {}),
        )
        for clave in etiquetas
        if len(grupos.get(clave, {})) > (0 if clave in ("hilos", "hashtags") else 1)
    }
    titulos = data.codigo_labels(db_path)
    facetas["documentos"] = Faceta(
        "Textos", {c: frozenset({c}) for c in codigos}, {c: titulos.get(c, c) for c in codigos}
    )
    return Indice(codigos, facetas, fechas)


def _resumen(texto: object, largo: int = 48) -> str:
    limpio = " ".join(str(texto or "").split())
    return limpio if len(limpio) <= largo else limpio[:largo].rsplit(" ", 1)[0] + "…"


def resolver(indice: Indice, recorte: Recorte) -> tuple[str, ...]:
    """Textos que cumplen todos los criterios, en el orden de la corrida.

    Con un límite de fechas, los textos sin fecha quedan afuera. Un criterio que
    la corrida ya no ofrece no se ignora: deja el recorte sin textos.
    """
    elegidos = set(indice.codigos)
    for clave, valores in recorte.criterios.items():
        if not valores:
            continue
        faceta = indice.facetas.get(clave)
        textos = faceta.textos if faceta else {}
        elegidos &= set().union(*(textos.get(v, frozenset()) for v in valores))
    if recorte.desde:
        elegidos = {c for c in elegidos if indice.fechas.get(c, "") >= recorte.desde}
    if recorte.hasta:
        elegidos = {c for c in elegidos if "" < indice.fechas.get(c, "") <= recorte.hasta}
    return tuple(c for c in indice.codigos if c in elegidos)


def describir(indice: Indice, recorte: Recorte) -> str:
    """Resumen de un recorte para el encabezado."""
    if recorte.vacio:
        return "todo el corpus"
    if recorte.nombre:
        return recorte.nombre
    partes = []
    for clave, valores in recorte.criterios.items():
        faceta = indice.facetas.get(clave)
        if not valores or faceta is None:
            continue
        visibles = ", ".join(_resumen(faceta.nombre(v), 32) for v in valores[:2])
        resto = f" y {len(valores) - 2} más" if len(valores) > 2 else ""
        partes.append(f"{faceta.etiqueta.lower()}: {visibles}{resto}")
    if recorte.desde or recorte.hasta:
        partes.append(
            f"desde {recorte.desde}" * bool(recorte.desde)
            + " " * bool(recorte.desde and recorte.hasta)
            + f"hasta {recorte.hasta}" * bool(recorte.hasta)
        )
    return "; ".join(partes)


# ══════════════════════════════════════════════════════════════════════════════
#  Recortes guardados
# ══════════════════════════════════════════════════════════════════════════════


def archivo(db_path: Path) -> Path:
    """Archivo de recortes de una corrida, en la carpeta de sus revisiones."""
    return Path(db_path).parent / Path(db_path).stem / "recortes.json"


def guardados(db_path: Path) -> dict[str, Recorte]:
    """Recortes guardados, por nombre. `ValueError` si el archivo está dañado."""
    ruta = archivo(db_path)
    if not ruta.is_file():
        return {}
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
        recortes = [Recorte.desde_dict(x) for x in contenido["recortes"]]
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"No se puede leer {ruta}: {error}") from error
    return {r.nombre: r for r in recortes}


def guardar(db_path: Path, recorte: Recorte) -> None:
    """Guarda un recorte; si ya había uno con ese nombre, lo reemplaza."""
    if not recorte.nombre.strip():
        raise ValueError("El recorte necesita un nombre.")
    _escribir(db_path, {**guardados(db_path), recorte.nombre: recorte})


def borrar(db_path: Path, nombre: str) -> None:
    actuales = guardados(db_path)
    if actuales.pop(nombre, None) is not None:
        _escribir(db_path, actuales)


def _escribir(db_path: Path, recortes: dict[str, Recorte]) -> None:
    ruta = archivo(db_path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    contenido = {"version": VERSION, "recortes": [r.a_dict() for r in recortes.values()]}
    provisorio = ruta.with_suffix(".tmp")
    provisorio.write_text(json.dumps(contenido, ensure_ascii=False, indent=2) + "\n", "utf-8")
    os.replace(provisorio, ruta)


# ══════════════════════════════════════════════════════════════════════════════
#  Copia de la corrida con los textos elegidos
# ══════════════════════════════════════════════════════════════════════════════


def carpeta_copias() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "emoparse" / "recortes"


def _huella(db_path: Path, codigos: Iterable[str]) -> str:
    """Cambia si cambian los textos elegidos o la corrida, incluido su diario."""
    partes = [str(db_path.resolve())]
    for ruta in (db_path, db_path.with_name(db_path.name + "-wal")):
        # Leer la corrida puede dejar un diario vacío, que no es un cambio.
        if ruta.exists() and (estado := ruta.stat()).st_size:
            partes.append(f"{estado.st_mtime_ns}:{estado.st_size}")
    partes.extend(sorted(codigos))
    return hashlib.sha256("\0".join(partes).encode("utf-8")).hexdigest()[:20]


def materializar(db_path: Path, codigos: tuple[str, ...], carpeta: Path | None = None) -> Path:
    """Devuelve una copia de la corrida que sólo contiene `codigos`.

    Conserva el nombre de archivo, que algunas vistas muestran. Si ya existe una
    copia vigente, la reutiliza.
    """
    destino = (carpeta or carpeta_copias()) / _huella(db_path, codigos)
    copia = destino / db_path.name
    if copia.is_file():
        os.utime(destino)
        return copia
    destino.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, nombre = tempfile.mkstemp(dir=destino, suffix=".tmp")
    os.close(descriptor)
    provisorio = Path(nombre)
    try:
        copiar(db_path, provisorio, codigos)
        os.replace(provisorio, copia)
    finally:
        provisorio.unlink(missing_ok=True)
    _depurar(destino.parent)
    return copia


def copiar(origen: Path, destino: Path, codigos: tuple[str, ...]) -> None:
    """Escribe en `destino` una corrida que sólo contiene esos textos."""
    with contextlib.closing(sqlite3.connect(destino, uri=True)) as con:
        con.execute("ATTACH ? AS origen", (f"{origen.resolve().as_uri()}?mode=ro",))
        con.execute("CREATE TEMP TABLE elegidos (codigo TEXT PRIMARY KEY)")
        con.executemany("INSERT INTO elegidos VALUES (?)", [(c,) for c in codigos])
        objetos = con.execute(
            "SELECT type, name, sql FROM origen.sqlite_master "
            "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        tablas = [(nombre, sql) for tipo, nombre, sql in objetos if tipo == "table"]
        columnas = {
            nombre: {c[1] for c in con.execute(f'PRAGMA origen.table_info("{nombre}")')}
            for nombre, _ in tablas
        }
        # Las menciones van antes que las tablas que dependen de ellas; los hilos
        # y hashtags, después de los posts que los definen.
        tablas.sort(key=lambda t: "mencion_id" in columnas[t[0]] or t[0] in ("hilos", "hashtags"))
        existentes = {nombre for nombre, _ in tablas}
        for nombre, sql in tablas:
            con.execute(sql)
            if nombre in _SIN_FILAS:
                continue
            condicion = _condicion(nombre, columnas[nombre], existentes)
            con.execute(f'INSERT INTO main."{nombre}" SELECT * FROM origen."{nombre}" {condicion}')
        for tipo, _, sql in objetos:
            if tipo != "table":
                con.execute(sql)
        con.commit()
        con.execute("DETACH origen")


def _condicion(tabla: str, columnas: set[str], tablas: set[str]) -> str:
    """Qué filas de una tabla corresponden a los textos elegidos."""
    if "codigo" in columnas:
        return "WHERE codigo IN (SELECT codigo FROM temp.elegidos)"
    if tabla == "posts":
        # Un reposteo sin texto no se analiza, pero es circulación de lo que repostea.
        return (
            "WHERE post_id IN (SELECT codigo FROM temp.elegidos) OR "
            "(es_repost_puro = 1 AND reposteo_a IN (SELECT codigo FROM temp.elegidos))"
        )
    if "post_id" in columnas:
        return "WHERE post_id IS NULL OR post_id IN (SELECT codigo FROM temp.elegidos)"
    if "mencion_id" in columnas and "menciones" in tablas:
        return "WHERE mencion_id IN (SELECT id FROM main.menciones)"
    if tabla == "hilos" and "posts" in tablas:
        return "WHERE conversacion_id IN (SELECT conversacion_id FROM main.posts)"
    if tabla == "hashtags" and "tecno_entidades" in tablas:
        return (
            "WHERE valor_norm IN "
            "(SELECT valor_norm FROM main.tecno_entidades WHERE tipo = 'hashtag')"
        )
    return ""


def _depurar(carpeta: Path) -> None:
    """Borra las copias más viejas. Sólo toca carpetas creadas por este módulo."""
    copias = [p for p in carpeta.iterdir() if p.is_dir() and re.fullmatch(r"[0-9a-f]{20}", p.name)]
    copias.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for vieja in copias[MAX_COPIAS:]:
        for archivo_viejo in vieja.iterdir():
            archivo_viejo.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            vieja.rmdir()
