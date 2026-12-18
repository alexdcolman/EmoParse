# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.lectura
#
#  Lectura opcional de un informe con un modelo externo, con tope de gasto.
#
#  Sólo se envía el informe ya escrito, nunca los textos del corpus. El tope se
#  calcula antes: si la entrada más la salida máxima lo superan, se acorta la
#  salida o no se llama. Cada lectura queda anotada al lado de la corrida.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from emoparse.analysis.informes import PlantillaError
from emoparse.app._knowledge import _knowledge_dir
from emoparse.app.precios import PROVEEDORES, Precio
from emoparse.core.backend.registry import build_backend

#: Caracteres por token, por lo bajo: en español suelen ser cerca de cuatro.
_POR_TOKEN = 3
#: Con menos salida que ésta no entra una lectura.
SALIDA_MINIMA = 400


@dataclass(frozen=True)
class Presupuesto:
    """Cuánto puede costar, como máximo, una lectura."""

    entrada: int
    salida: int
    maximo: float

    @property
    def alcanza(self) -> bool:
        return self.salida >= SALIDA_MINIMA


def instrucciones() -> str:
    ruta = _knowledge_dir() / "informes.json"
    try:
        return str(json.loads(ruta.read_text(encoding="utf-8"))["lectura"]["instrucciones"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        raise PlantillaError(f"{ruta} no trae las instrucciones de lectura: {error!r}") from error


def presupuestar(texto: str, precio: Precio, tope_dolares: float, tope_salida: int) -> Presupuesto:
    """Reserva la entrada y acorta la salida para no pasar el tope."""
    entrada = math.ceil(len(texto) / _POR_TOKEN) + 50
    costo_entrada = entrada * precio.entrada / 1e6
    resto = tope_dolares - costo_entrada
    salida = min(tope_salida, int(resto * 1e6 / precio.salida)) if resto > 0 else 0
    return Presupuesto(entrada, salida, costo_entrada + salida * precio.salida / 1e6)


def falta_clave(precio: Precio) -> str:
    """Variable de entorno con la clave, si no está definida."""
    variable = PROVEEDORES[precio.proveedor]
    return "" if os.environ.get(variable) else variable


def archivo(db_path: Path) -> Path:
    """Dónde quedan las lecturas de una corrida."""
    return db_path.parent / db_path.stem / "lecturas.jsonl"


def anteriores(db_path: Path) -> list[dict[str, Any]]:
    """Lecturas ya hechas, la última primero."""
    ruta = archivo(db_path)
    if not ruta.is_file():
        return []
    salida = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        try:
            salida.append(json.loads(linea))
        except json.JSONDecodeError:  # una línea cortada no invalida las demás
            continue
    return salida[::-1]


def leer(
    db_path: Path, informe: str, titulo: str, modelo: str, precio: Precio, presupuesto: Presupuesto
) -> dict[str, Any]:
    """Pide la lectura, la anota con su costo y la devuelve. No reintenta."""
    if not presupuesto.alcanza:
        raise ValueError("El tope no alcanza para una lectura.")
    configuracion = {
        "backend": precio.proveedor,
        "model_id": modelo,
        "temperature": None,
        "timeout": 180,
    }
    with build_backend(modelo, configuracion) as backend:
        respuesta = backend.generate(instrucciones(), informe, max_tokens=presupuesto.salida)
    uso = respuesta.usage
    registro = {
        "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
        "informe": titulo,
        "modelo": modelo,
        "tokens_entrada": uso.prompt_tokens,
        "tokens_salida": uso.completion_tokens,
        "dolares": round(
            (uso.prompt_tokens * precio.entrada + uso.completion_tokens * precio.salida) / 1e6, 6
        ),
        "completa": respuesta.finish_reason != "length",
        "texto": respuesta.raw.strip(),
    }
    ruta = archivo(db_path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a", encoding="utf-8") as destino:
        destino.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return registro
