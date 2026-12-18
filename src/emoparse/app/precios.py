# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.precios
#
#  Precios de modelos externos, en dólares por millón de tokens.
#
#  Viven en `knowledge/precios_modelos.json`, con su fecha. Se actualizan con
#  `emoparse precios --actualizar` desde una lista pública de terceros, o a
#  mano. Sirven para calcular un tope antes de gastar, no para facturar.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

from emoparse.app._knowledge import _knowledge_dir

FUENTE = (
    "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
)
PROVEEDORES = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
#: Pasados estos días, la página avisa que conviene actualizarlos.
VIGENCIA = 30
#: Variantes que no sirven para leer un informe, y versiones repetidas con fecha.
_DESCARTAR = re.compile(
    r"audio|search|realtime|image|^ft:|/|preview|latest|\d{4}-\d{2}-\d{2}|-\d{8}$"
)


@dataclass(frozen=True)
class Precio:
    proveedor: str
    entrada: float
    salida: float
    a_mano: bool = False


@dataclass(frozen=True)
class Lista:
    actualizado: str
    modelos: dict[str, Precio]

    def dias(self, hoy: date | None = None) -> int:
        return ((hoy or date.today()) - date.fromisoformat(self.actualizado)).days


def archivo() -> Path:
    return _knowledge_dir() / "precios_modelos.json"


def leer() -> Lista | None:
    """La lista guardada, o `None` si no está. `ValueError` si está dañada."""
    ruta = archivo()
    if not ruta.is_file():
        return None
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        lista = Lista(
            str(datos["actualizado"]), {m: Precio(**p) for m, p in datos["modelos"].items()}
        )
        lista.dias()
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"No se puede leer {ruta}: {error}") from error
    return lista


def guardar(lista: Lista) -> None:
    contenido = {
        "descripcion": "Dólares por millón de tokens. Los que dicen «a_mano» no se pisan al "
        "actualizar.",
        "fuente": FUENTE,
        "actualizado": lista.actualizado,
        "modelos": {m: asdict(p) for m, p in sorted(lista.modelos.items())},
    }
    ruta = archivo()
    provisorio = ruta.with_suffix(".tmp")
    provisorio.write_text(json.dumps(contenido, ensure_ascii=False, indent=1) + "\n", "utf-8")
    os.replace(provisorio, ruta)


def interpretar(publicados: Mapping[str, Any], hoy: str) -> dict[str, Precio]:
    """Modelos de conversación vigentes de los proveedores admitidos."""
    salida = {}
    for modelo, datos in publicados.items():
        if not isinstance(datos, dict) or _DESCARTAR.search(modelo):
            continue
        entrada, salida_ = datos.get("input_cost_per_token"), datos.get("output_cost_per_token")
        if (
            datos.get("litellm_provider") not in PROVEEDORES
            or datos.get("mode") != "chat"
            or not entrada
            or not salida_
            or str(datos.get("deprecation_date") or "9999") <= hoy
        ):
            continue
        salida[modelo] = Precio(
            datos["litellm_provider"],
            round(float(entrada) * 1e6, 4),
            round(float(salida_) * 1e6, 4),
        )
    return salida


def actualizar(hoy: date | None = None) -> Lista:
    """Baja la lista pública y conserva los precios puestos a mano."""
    import httpx

    momento = (hoy or date.today()).isoformat()
    respuesta = httpx.get(FUENTE, timeout=60, follow_redirects=True)
    respuesta.raise_for_status()
    nuevos = interpretar(respuesta.json(), momento)
    if not nuevos:
        raise ValueError("La lista pública no trae ningún modelo utilizable; no se cambió nada.")
    previa = leer()
    propios = {m: p for m, p in previa.modelos.items() if p.a_mano} if previa else {}
    lista = Lista(momento, nuevos | propios)
    guardar(lista)
    return lista


def poner(modelo: str, proveedor: str, entrada: float, salida: float) -> Lista:
    """Agrega o corrige un precio a mano."""
    if proveedor not in PROVEEDORES:
        raise ValueError(f"Proveedor desconocido: {proveedor}. Hay: {', '.join(PROVEEDORES)}")
    previa = leer()
    modelos = dict(previa.modelos) if previa else {}
    modelos[modelo] = Precio(proveedor, entrada, salida, a_mano=True)
    lista = Lista(previa.actualizado if previa else date.today().isoformat(), modelos)
    guardar(lista)
    return lista
