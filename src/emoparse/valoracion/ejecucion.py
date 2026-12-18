# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.ejecucion
#
#  Corrida sobre un corpus: una línea por unidad, reanudable. Escribe sólo en
#  su carpeta de salida; nunca en la base de EmoParse.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import csv
import hashlib
import json
import time
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path
from typing import Any

from emoparse.valoracion import VERSION
from emoparse.valoracion.analisis import analizar
from emoparse.valoracion.instrucciones import instruccion
from emoparse.valoracion.modelo import MUESTREO, FalloTecnico, Servidor
from emoparse.valoracion.sintaxis import Grafo
from emoparse.valoracion.unidades import Unidad, ventanas

Analizador = Callable[[list[tuple[str, str]]], list[Grafo]]

RESULTADOS, TRAZA, FICHA, TABLA = (
    "unidades.jsonl", "solicitudes.jsonl", "ejecucion.json", "posiciones.csv",
)  # fmt: skip
COLUMNAS = (
    "codigo", "indice", "genero", "responsable", "fuente", "objeto", "orientacion",
    "justificacion", "evidencia", "ancla", "deteccion", "variantes", "texto",
)  # fmt: skip
_INSTRUCCIONES = (
    "voces", "voces_ocurrencia", "voces_fuente", "nota", "deteccion_directa",
    "deteccion_localizada", "deteccion_auxiliar", "objeto", "orientacion", "aviso_nota",
)  # fmt: skip


def _huella(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def ficha() -> dict[str, Any]:
    """Lo que debe coincidir para que dos corridas sean la misma."""
    return {
        "version": VERSION,
        "instrucciones": _huella("\0".join(map(instruccion, _INSTRUCCIONES))),
        "muestreo": MUESTREO,
    }


def _agregar(ruta: Path, fila: dict[str, Any]) -> None:
    with ruta.open("a", encoding="utf-8") as salida:
        salida.write(json.dumps(fila, ensure_ascii=False) + "\n")


def _cerrar_linea(ruta: Path) -> None:
    """Si un corte dejó una línea a medias, evita que la siguiente se le pegue."""
    if ruta.exists() and (datos := ruta.read_bytes()) and not datos.endswith(b"\n"):
        ruta.write_bytes(datos + b"\n")


def _trazar(carpeta: Path, clave: str, traza: dict[str, Any]) -> None:
    _agregar(carpeta / TRAZA, {"id": clave, **traza})


def leer_resultados(carpeta: Path) -> dict[str, dict[str, Any]]:
    """Último resultado de cada unidad."""
    ruta, filas = carpeta / RESULTADOS, {}
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            try:
                fila = json.loads(linea)
            except ValueError:
                continue  # línea cortada por una interrupción
            filas[fila["id"]] = fila
    return filas


def _entrada(unidad: Unidad) -> str:
    partes = [unidad.texto, unidad.anterior, unidad.posterior, unidad.resumen, unidad.marco]
    return _huella(json.dumps(partes, ensure_ascii=False))


def _analizar(unidad: Unidad, grafos: list[Grafo], servidor: Servidor) -> dict[str, Any]:
    base = {
        "id": unidad.id,
        "codigo": unidad.codigo,
        "indice": unidad.indice,
        "texto": unidad.texto,
        "metadatos": unidad.metadatos,
        "entrada": _entrada(unidad),
    }
    try:
        resultado = analizar(unidad, grafos, servidor)
    except (FalloTecnico, ValueError, RecursionError) as error:
        if not servidor.disponible():
            raise ConnectionError(
                "El servidor dejó de responder; la corrida se puede reanudar"
            ) from error
        return {**base, "estado": "no_analizada", "motivo": str(error), "posiciones": []}
    return {
        **base,
        "estado": "analizada",
        "posiciones": resultado.posiciones,
        "nota": resultado.nota,
        "desacuerdos": resultado.desacuerdos,
        "fuentes_no_localizadas": resultado.fuentes_no_localizadas,
    }


def tabla(carpeta: Path) -> int:
    """Una fila por posición, para leer o filtrar en una planilla."""
    total = 0
    with (carpeta / TABLA).open("w", encoding="utf-8-sig", newline="") as salida:
        filas = csv.DictWriter(salida, COLUMNAS)
        filas.writeheader()
        for unidad in leer_resultados(carpeta).values():
            for x in unidad["posiciones"]:
                total += 1
                filas.writerow(
                    {
                        "codigo": unidad["codigo"],
                        "indice": unidad["indice"],
                        "genero": unidad["metadatos"].get("genero", ""),
                        **{k: x[k] for k in COLUMNAS if k in x and k != "variantes"},
                        "evidencia": " […] ".join(e["texto"] for e in x["evidencias"]),
                        "variantes": len(x["variantes"]),
                        "texto": unidad["texto"],
                    }
                )
    return total


def ejecutar(
    unidades: Iterable[Unidad],
    carpeta: Path,
    servidor: Servidor,
    analizador: Analizador,
    *,
    informar: Callable[[str], None] = print,
) -> dict[str, int]:
    """Analiza lo pendiente. Una unidad fallida no detiene el resto."""
    carpeta.mkdir(parents=True, exist_ok=True)
    actual, ruta = ficha(), carpeta / FICHA
    if ruta.exists():
        if json.loads(ruta.read_text(encoding="utf-8")) != actual:
            raise ValueError(f"{carpeta} tiene resultados de otra versión: usar otra carpeta")
    else:
        ruta.write_text(json.dumps(actual, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for nombre in (RESULTADOS, TRAZA):
        _cerrar_linea(carpeta / nombre)
    previos, todas = leer_resultados(carpeta), list(unidades)
    pendientes = [
        u
        for u in todas
        if (p := previos.get(u.id)) is None
        or p["estado"] != "analizada"
        or p["entrada"] != _entrada(u)
    ]
    informar(f"{len(todas)} unidades, {len(pendientes)} pendientes")
    vistas = [ventanas(u) for u in pendientes]
    grafos = iter(analizador([(v.texto, v.vecindad) for grupo in vistas for v in grupo])
                  if pendientes else [])  # fmt: skip
    inicio = time.monotonic()
    for i, (unidad, grupo) in enumerate(zip(pendientes, vistas, strict=True), 1):
        propios = [next(grafos) for _ in grupo]
        servidor.registrar = partial(_trazar, carpeta, unidad.id)
        fila = _analizar(unidad, propios, servidor)
        _agregar(carpeta / RESULTADOS, fila)
        minutos = (time.monotonic() - inicio) / i * (len(pendientes) - i) / 60
        detalle = fila.get("motivo") or f"{len(fila['posiciones'])} posiciones"
        informar(f"[{i}/{len(pendientes)}] {unidad.id}: {detalle} (faltan ~{minutos:.0f} min)")
    finales = [x for u in todas if (x := leer_resultados(carpeta).get(u.id))]
    return {
        "unidades": len(todas),
        "analizadas": sum(x["estado"] == "analizada" for x in finales),
        "no_analizadas": sum(x["estado"] != "analizada" for x in finales),
        "posiciones": tabla(carpeta),
    }
