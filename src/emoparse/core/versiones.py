# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.core.versiones
#
#  Versiones de prompts, heurísticas y ontologías.
#
#  Una versión es una carpeta con los textos que cambian y nada más: el resto
#  sale de los archivos del proyecto, que nunca se pisan. Se usa entera o no se
#  usa, y una vez guardada no se modifica; para cambiarla se hace otra a partir
#  de ella. Quien lee un texto pregunta acá si la versión activa lo reemplaza.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

VARIABLE = "EMOPARSE_VERSIONES_DIR"
_FICHA = "version.json"
_NOMBRE = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")

#: Tipo y nombre de un texto, como los anota la corrida que lo usa.
Clave = tuple[str, str]


class VersionError(ValueError):
    """La versión no existe, está dañada o no se puede guardar así."""


@dataclass(frozen=True)
class Version:
    """Los textos que cambia y para qué se hizo."""

    nombre: str
    ruta: Path
    nota: str = ""
    creada: str = ""
    desde: str = ""
    claves: tuple[Clave, ...] = ()

    def texto(self, clave: Clave) -> str:
        return _archivo(self.ruta, clave).read_text(encoding="utf-8")

    def textos(self) -> dict[Clave, str]:
        return {clave: self.texto(clave) for clave in self.claves}

    @property
    def huella(self) -> str:
        """Identifica el contenido, por si alguien edita la carpeta a mano."""
        partes = [f"{t}\0{n}\0{x}" for (t, n), x in sorted(self.textos().items())]
        return hashlib.sha256("\0".join(partes).encode("utf-8")).hexdigest()[:16]


def carpeta() -> Path:
    return Path(os.environ.get(VARIABLE, "versiones"))


def _archivo(base: Path, clave: Clave) -> Path:
    """Dónde está un texto dentro de una versión. No deja salir de la carpeta."""
    tipo, nombre = clave
    relativa = (
        Path("plantillas") / f"{nombre}.jinja2"
        if tipo == "plantilla"
        else Path("conocimiento") / nombre
    )
    if relativa.is_absolute() or ".." in relativa.parts:
        raise VersionError(f"Nombre no válido: {nombre}")
    return base / relativa


def abrir(nombre: str) -> Version:
    """Una versión guardada. `VersionError` si no está o no se entiende."""
    if not _NOMBRE.fullmatch(nombre):
        raise VersionError(f"«{nombre}» no es un nombre de versión.")
    ruta = carpeta() / nombre
    try:
        ficha = json.loads((ruta / _FICHA).read_text(encoding="utf-8"))
        claves = tuple((str(t), str(n)) for t, n in ficha["textos"])
        version = Version(
            nombre,
            ruta,
            str(ficha.get("nota") or ""),
            str(ficha.get("creada") or ""),
            str(ficha.get("desde") or ""),
            claves,
        )
    except FileNotFoundError as error:
        hay = ", ".join(v.nombre for v in listar()) or "ninguna"
        raise VersionError(
            f"No existe la versión «{nombre}» en {carpeta()}/. Hay: {hay}."
        ) from error
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise VersionError(f"No se puede leer la versión «{nombre}»: {error}") from error
    if faltan := [n for t, n in claves if not _archivo(ruta, (t, n)).is_file()]:
        raise VersionError(f"A la versión «{nombre}» le faltan archivos: {', '.join(faltan)}")
    return version


def listar() -> list[Version]:
    """Las que se pueden leer, de la más nueva a la más vieja."""
    base = carpeta()
    salida = []
    for ruta in sorted(base.iterdir()) if base.is_dir() else ():
        if (ruta / _FICHA).is_file():
            try:
                salida.append(abrir(ruta.name))
            except VersionError:
                continue
    return sorted(salida, key=lambda v: v.creada, reverse=True)


def guardar(
    nombre: str, textos: Mapping[Clave, str], *, nota: str = "", desde: Version | None = None
) -> Version:
    """Crea una versión con `textos`, sumados a los de `desde`. Nunca pisa otra."""
    if not _NOMBRE.fullmatch(nombre):
        raise VersionError(
            "El nombre puede llevar minúsculas sin tilde, números, guion y guion bajo, hasta 40."
        )
    if not textos:
        raise VersionError("No hay ningún cambio para guardar.")
    base = carpeta()
    destino = base / nombre
    if destino.exists():
        raise VersionError(f"Ya hay una versión «{nombre}». Las versiones no se pisan: usá otro.")
    completos = {**(desde.textos() if desde else {}), **textos}
    base.mkdir(parents=True, exist_ok=True)
    provisoria = Path(tempfile.mkdtemp(dir=base, prefix=".nueva-"))
    try:
        for clave, texto in completos.items():
            archivo = _archivo(provisoria, clave)
            archivo.parent.mkdir(parents=True, exist_ok=True)
            archivo.write_text(texto, encoding="utf-8")
        ficha = {
            "nombre": nombre,
            "nota": nota.strip(),
            "creada": datetime.now().astimezone().isoformat(timespec="seconds"),
            "desde": desde.nombre if desde else "",
            "textos": [list(c) for c in sorted(completos)],
        }
        contenido = json.dumps(ficha, ensure_ascii=False, indent=2) + "\n"
        (provisoria / _FICHA).write_text(contenido, encoding="utf-8")
        provisoria.chmod(0o755)
        provisoria.rename(destino)
    finally:
        shutil.rmtree(provisoria, ignore_errors=True)
    return abrir(nombre)


# ══════════════════════════════════════════════════════════════════════════════
#  Versión activa
# ══════════════════════════════════════════════════════════════════════════════

#: No es una variable de contexto porque las consultas salen de un pool de hilos.
_activa: Version | None = None


def activa() -> Version | None:
    return _activa


@contextmanager
def usar(version: Version | None) -> Iterator[None]:
    """Mientras dura el bloque, los textos de `version` reemplazan a los del proyecto."""
    global _activa
    anterior, _activa = _activa, version
    try:
        yield
    finally:
        _activa = anterior


def reemplazo(tipo: str, nombre: str) -> Path | None:
    """El archivo de la versión activa para ese texto, si lo cambia."""
    if _activa is None or (tipo, nombre) not in _activa.claves:
        return None
    return _archivo(_activa.ruta, (tipo, nombre))
