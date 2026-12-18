# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.core.prompts._loader
#
#  Loader Jinja2 compartido por todos los prompts del proyecto.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, Template, meta

from emoparse.core import versiones
from emoparse.core.recursos import avisar

#: Path al directorio templates/.
_TEMPLATES_DIR: Path = Path(__file__).parent / "templates"


@lru_cache(maxsize=8)
def _env(carpeta: Path = _TEMPLATES_DIR) -> Environment:
    """Construye el Environment Jinja2 de una carpeta una sola vez por proceso."""
    return Environment(
        loader=FileSystemLoader(str(carpeta)),
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def get_template(name: str) -> Template:
    """Devuelve un Template compilado para <name>.jinja2, o el de la versión activa."""
    archivo = versiones.reemplazo("plantilla", name)
    return _env(archivo.parent if archivo else _TEMPLATES_DIR).get_template(f"{name}.jinja2")


def existe(name: str) -> bool:
    return (_TEMPLATES_DIR / f"{name}.jinja2").is_file()


def fuente(name: str) -> str:
    """Texto del template que se usaría ahora, sin renderizar."""
    archivo = versiones.reemplazo("plantilla", name) or _TEMPLATES_DIR / f"{name}.jinja2"
    return archivo.read_text(encoding="utf-8")


def compilar(texto: str) -> Template:
    """Compila un texto con las mismas reglas que los del proyecto."""
    return _env().from_string(texto)


def variables(texto: str) -> set[str]:
    """Los datos que el programa tiene que completar en un template."""
    return meta.find_undeclared_variables(_env().parse(texto))


def render(name: str, **context: object) -> str:
    """Renderiza un template y devuelve el string resultado."""
    tmpl = get_template(name)
    avisar("plantilla", name, lambda: fuente(name))
    return tmpl.render(**context)
