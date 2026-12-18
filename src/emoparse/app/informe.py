# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.informe
#
#  De una corrida a un informe escrito: lee, calcula los hechos y aplica la
#  plantilla. Lo usan la página Informes y `emoparse informe`. Sin Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from emoparse.analysis import hechos, informes
from emoparse.app import data, graficos_informe, recortes
from emoparse.app._knowledge import _knowledge_dir
from emoparse.app.etiquetas import POR_MARCA, REENCUADRE, nombre

#: Con qué se arman los grupos, del más útil al menos, según lo que haya.
AGRUPAR = ("cuentas", "seccion", "autoria", "medio", "documentos")

Grupo = tuple[str, Sequence[str]]


def plantillas() -> dict[str, informes.Plantilla]:
    """Plantillas disponibles. `PlantillaError` si el archivo no se puede leer."""
    return informes.leer_plantillas(_knowledge_dir() / "informes.json")


def asociaciones() -> list[dict[str, Any]]:
    """Reglas para señalar relaciones entre posiciones; ninguna si falta el archivo."""
    ruta = _knowledge_dir() / "asociaciones.json"
    if not ruta.is_file():
        return []
    try:
        return list(json.loads(ruta.read_text(encoding="utf-8"))["reglas"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        raise informes.PlantillaError(f"No se puede leer {ruta}: {error!r}") from error


def facetas(db_path: Path) -> dict[str, recortes.Faceta]:
    """Maneras de agrupar los textos que dan al menos dos grupos, las más útiles primero."""
    indice = recortes.indexar(db_path)
    utiles = {k: f for k, f in indice.facetas.items() if len(f.textos) > 1}
    orden = [k for k in AGRUPAR if k in utiles]
    return {k: utiles[k] for k in [*orden, *(k for k in utiles if k not in orden)]}


def falta(db_path: Path, plantilla: informes.Plantilla) -> str:
    """Qué le falta a la corrida para esta plantilla; vacío si nada."""
    if plantilla.requiere == "posts" and not data.has_posts(db_path):
        return "Este informe es para corridas de posts."
    if plantilla.requiere == "valoraciones" and data.get_valoracion_unidades(db_path).empty:
        return "Falta la etapa de valoraciones: se suma a la corrida con `emoparse valorar`."
    if plantilla.requiere == "dos_grupos" and not facetas(db_path):
        return "Hacen falta al menos dos textos."
    return ""


def elegir_grupos(
    db_path: Path, agrupar: str = "", pedidos: Sequence[str] = ()
) -> tuple[Grupo, Grupo]:
    """Los dos grupos pedidos por su nombre o, si no se pide ninguno, los que tienen más textos."""
    disponibles = facetas(db_path)
    if agrupar and agrupar not in disponibles:
        raise ValueError(f"No se puede agrupar por {agrupar}. Hay: {', '.join(disponibles)}")
    faceta = disponibles.get(agrupar) or next(iter(disponibles.values()))
    por_nombre = {faceta.nombre(v): tuple(sorted(c)) for v, c in faceta.textos.items()}
    if pedidos:
        if ajenos := [p for p in pedidos if p not in por_nombre]:
            raise ValueError(
                f"No existe {', '.join(ajenos)}. Hay: {', '.join(list(por_nombre)[:20])}"
            )
        elegidos = list(pedidos)
    else:
        elegidos = sorted(por_nombre, key=lambda n: (-len(por_nombre[n]), n))[:2]
    return (elegidos[0], por_nombre[elegidos[0]]), (elegidos[1], por_nombre[elegidos[1]])


def armar(
    db_path: Path,
    plantilla: informes.Plantilla,
    *,
    emociones: pd.DataFrame | None = None,
    comparar: tuple[Grupo, Grupo] | None = None,
    agrupar: str = "",
    subtitulo: str = "",
    con_graficos: bool = True,
) -> tuple[informes.Informe, pd.DataFrame]:
    """El informe y las unidades que cita.

    `emociones` permite pasar las ya filtradas; `agrupar` elige la faceta de
    «Diferencias entre grupos» y `comparar`, los dos grupos de la comparación.
    """
    unidades = data.get_unidades(db_path)
    if emociones is None:
        emociones = data.get_emociones_filtrables(db_path)
    emociones = hechos.preparar(emociones)
    valores = hechos.del_corpus(unidades, data.get_control(db_path))
    valores |= hechos.de_emociones(unidades, emociones, data.get_objetadas(db_path))
    momentos = {
        str(c): str(f)[:10] for c, f in zip(unidades["codigo"], unidades["fecha"], strict=True)
    }
    valores |= hechos.de_la_evolucion(unidades, emociones, momentos)
    valores |= hechos.de_los_grupos(_grupos(db_path, agrupar), unidades, emociones)
    valores |= _de_posiciones(db_path, emociones)
    valores |= _de_circulacion(db_path)
    if comparar is not None:
        valores |= hechos.de_una_comparacion(*comparar, unidades, emociones)
    pedidos: Collection[str] = plantilla.graficos if con_graficos else ()
    figuras, propios, faltan = graficos_informe.dibujar(
        pedidos,
        graficos_informe.Datos(
            unidades,
            emociones,
            momentos,
            data.get_posiciones(db_path),
            data.get_posts_con_foria(db_path),
            comparar,
        ),
    )
    return informes.redactar(plantilla, valores | propios, subtitulo, figuras, faltan), unidades


def _grupos(db_path: Path, agrupar: str) -> dict[str, Sequence[str]]:
    disponibles = facetas(db_path)
    if not disponibles:
        return {}
    faceta = disponibles.get(agrupar) or next(iter(disponibles.values()))
    return {faceta.nombre(v): tuple(codigos) for v, codigos in faceta.textos.items()}


def _de_posiciones(db_path: Path, emociones: pd.DataFrame) -> dict[str, Any]:
    posiciones = data.get_posiciones(db_path)
    if posiciones.empty:
        return hechos.de_posiciones(
            pd.DataFrame(columns=["orientacion"]), {}
        ) | hechos.de_asociaciones([], posiciones, {}, emociones)
    estados = data.get_valoracion_unidades(db_path)["estado"]
    interviene = {
        quien: set(posiciones.loc[posiciones["objeto"].isin(objetos), "objeto_visible"])
        for quien, objetos in data.get_intervinientes(db_path, posiciones).items()
    }
    return hechos.de_posiciones(
        posiciones, interviene, int((estados != "analizada").sum())
    ) | hechos.de_asociaciones(asociaciones(), posiciones, interviene, emociones)


def _de_circulacion(db_path: Path) -> dict[str, Any]:
    posts = data.get_posts_con_foria(db_path)
    reencuadres = {
        codigo: nombre(REENCUADRE, p["reframing"].get("operacion")).lower()
        for codigo, p in posts.items()
        if isinstance(p.get("reframing"), dict) and str(p.get("texto") or "").strip()
    }
    usos = {
        tipo: {valor: e.nombre for valor, e in etiquetas.items()}
        for tipo, etiquetas in POR_MARCA.items()
    }
    return hechos.de_circulacion(posts, data.get_marcas(db_path), reencuadres, usos)
