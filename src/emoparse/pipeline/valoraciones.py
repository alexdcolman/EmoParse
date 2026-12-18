# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.pipeline.valoraciones
#
#  Conecta el módulo `emoparse.valoracion` con una corrida.
#
#  No repite el análisis: llama al mismo recorrido que el módulo suelto, que
#  deja su traza en la carpeta de la corrida y se puede reanudar, y copia el
#  resultado a las tablas. Por eso las posiciones son las mismas por los dos
#  caminos. Necesita un llama-server propio: cada consulta lleva una gramática
#  hecha a medida del texto, que los demás backends no reciben.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loguru import logger

from emoparse.config.models import RunConfig
from emoparse.core.recursos import avisar
from emoparse.pipeline.stages import Stage
from emoparse.storage.db import Database
from emoparse.storage.valoraciones import UnidadAnalizable, ValoracionesRepository
from emoparse.valoracion import VERSION, ejecucion, servidor
from emoparse.valoracion import parser as analizador
from emoparse.valoracion.instrucciones import instruccion, nombres
from emoparse.valoracion.modelo import CONTEXTO, Servidor
from emoparse.valoracion.unidades import Unidad, desde_base

NOMBRE = "valoraciones"

#: Ruta a llama-server, si el config no asigna un modelo a la etapa.
VARIABLE = "EMOPARSE_LLAMA_SERVER"


@dataclass(frozen=True)
class Origen:
    """De dónde sale el servidor: uno ya iniciado o un binario que se abre y se cierra."""

    url: str = ""
    binario: Path | None = None

    @classmethod
    def desde_config(cls, config: RunConfig) -> Origen:
        """El alias de `pipeline.stages.valoraciones` o, si no hay, la variable de entorno."""
        alias = config.pipeline.stages.get(NOMBRE)
        if alias is not None:
            modelo = config.models.get(alias)
            if modelo is None or modelo.backend != "llama_server":
                raise ValueError(f"'{NOMBRE}' necesita un modelo con backend llama_server: {alias}")
            return cls(url=(modelo.base_url or "http://127.0.0.1:8080").rstrip("/"))
        if ruta := os.environ.get(VARIABLE):
            return cls(binario=Path(ruta).expanduser())
        raise ValueError(
            f"La etapa '{NOMBRE}' necesita llama-server: definí {VARIABLE} con la ruta al "
            f"programa, o asigná a `pipeline.stages.{NOMBRE}` un modelo llama_server ya iniciado."
        )

    def comprobar(self) -> None:
        """Falla antes de empezar si falta algo, en lugar de hacerlo al final de la corrida."""
        if self.binario is not None and not self.binario.is_file():
            raise ValueError(f"No existe el programa {self.binario}")
        if not analizador.interprete().exists():
            raise ValueError(
                "Falta el analizador sintáctico. Se instala una sola vez con: "
                "python -m emoparse.valoracion preparar"
            )

    @contextlib.contextmanager
    def abrir(self, registro: Path) -> Iterator[Servidor]:
        contexto = (
            servidor.propio(self.binario, registro)
            if self.binario is not None
            else contextlib.nullcontext(self.url)
        )
        with contexto as url, Servidor(url) as cliente:
            if not cliente.disponible():
                raise ConnectionError(f"No hay un llama-server en {url}")
            admite = cliente.contexto()
            if admite is not None and admite < CONTEXTO:
                raise ValueError(
                    f"El servidor admite {admite} tokens por consulta; hacen falta {CONTEXTO}"
                )
            yield cliente


def carpeta(db_path: Path) -> Path:
    """Traza y resultados del módulo, junto a las revisiones de la corrida."""
    return db_path.parent / db_path.stem / NOMBRE


# ══════════════════════════════════════════════════════════════════════════════
#  Unidades
# ══════════════════════════════════════════════════════════════════════════════


def analizables(db: Database, unidades: list[Unidad]) -> list[UnidadAnalizable]:
    """Une cada unidad con las frases de la corrida que abarca."""
    frases: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for fila in db.execute("SELECT codigo, unit_idx, frase FROM frases ORDER BY codigo, unit_idx"):
        frases[fila["codigo"]].append((int(fila["unit_idx"]), str(fila["frase"] or "")))
    propias: dict[str, list[Unidad]] = defaultdict(list)
    for unidad in unidades:
        propias[unidad.codigo].append(unidad)
    salida = []
    for codigo, grupo in propias.items():
        abarcadas = _abarcadas([u.texto for u in grupo], frases[codigo])
        salida += [
            UnidadAnalizable(codigo, u.indice, u.texto, f)
            for u, f in zip(grupo, abarcadas, strict=True)
        ]
    return salida


def _abarcadas(textos: list[str], frases: list[tuple[int, str]]) -> list[tuple[int, ...]]:
    """Frases que caen en cada texto, buscadas en orden y sin contar los espacios."""
    juntos, finales = "", []
    for texto in textos:
        juntos += re.sub(r"\s+", "", texto)
        finales.append(len(juntos))
    halladas: list[list[int]] = [[] for _ in textos]
    cursor = 0
    for indice, frase in frases:
        buscada = re.sub(r"\s+", "", frase)
        inicio = juntos.find(buscada, cursor) if buscada else -1
        if inicio < 0:
            continue
        cursor = inicio + len(buscada)
        for i, final in enumerate(finales):
            comienzo = finales[i - 1] if i else 0
            if inicio < final and cursor > comienzo:
                halladas[i].append(indice)
    return [tuple(x) for x in halladas]


# ══════════════════════════════════════════════════════════════════════════════
#  Análisis
# ══════════════════════════════════════════════════════════════════════════════


def _avisar_instrucciones() -> None:
    for nombre in nombres():
        avisar("instruccion", nombre, instruccion(nombre))


class ValoracionesStage(Stage):
    """Analiza las unidades pendientes y guarda sus posiciones en la corrida."""

    NAME = NOMBRE

    def __init__(
        self,
        db: Database,
        db_path: Path,
        origen: Origen,
        *,
        genero: str | None = None,
        maximo: int | None = None,
        informar: Callable[[str], None] = logger.info,
    ) -> None:
        super().__init__()
        self._db, self._ruta, self._origen = db, db_path, origen
        self._genero, self._maximo, self._informar = genero, maximo, informar
        self._repo = ValoracionesRepository(db)

    def run_pending(self) -> int:
        unidades = list(desde_base(self._ruta, self._genero))
        en_alcance = set(self._scope_codes(sorted({u.codigo for u in unidades})))
        unidades = [u for u in unidades if u.codigo in en_alcance]
        self._repo.preparar(analizables(self._db, unidades))
        if self._maximo is not None:
            hechas = {
                (f["codigo"], f["indice"])
                for f in self._db.execute(
                    "SELECT codigo, indice FROM valoracion_unidades WHERE estado = 'analizada'"
                )
            }
            pendientes = [u for u in unidades if (u.codigo, u.indice) not in hechas]
            unidades = pendientes[: self._maximo]
        if not unidades:
            self._informar("No quedan unidades pendientes.")
            return 0
        _avisar_instrucciones()
        destino = carpeta(self._ruta)
        destino.mkdir(parents=True, exist_ok=True)
        traza = destino / ejecucion.TRAZA
        desde = traza.stat().st_size if traza.exists() else 0
        try:
            with self._origen.abrir(destino / "servidor.log") as cliente:
                resumen = ejecucion.ejecutar(
                    unidades, destino, cliente, analizador.analizar, informar=self._informar
                )
        finally:
            # También si se interrumpe: lo ya analizado queda en la corrida.
            self._repo.guardar(ejecucion.leer_resultados(destino).values(), VERSION)
            self._medir(traza, desde)
        for _ in range(resumen["analizadas"]):
            self.metrics.record_item_ok()
        for _ in range(resumen["no_analizadas"]):
            self.metrics.record_item_failed()
        return resumen["analizadas"]

    def _medir(self, traza: Path, desde: int) -> None:
        """Lleva a las métricas de la corrida las consultas hechas en esta ejecución."""
        if not traza.exists():
            return
        with traza.open("rb") as lineas:
            lineas.seek(desde)
            for linea in lineas:
                with contextlib.suppress(ValueError):  # línea cortada por una interrupción
                    consulta = json.loads(linea)
                    self.metrics.record_llm_call(
                        latency_ms=float(consulta.get("ms") or 0),
                        prompt_tokens=int(consulta.get("tokens_entrada") or 0),
                        completion_tokens=int(consulta.get("tokens_salida") or 0),
                        cache_hit=False,
                    )


def importar(
    db: Database, db_path: Path, origen: Path, genero: str | None = None
) -> dict[str, int]:
    """Suma a la corrida los resultados que el módulo suelto dejó en una carpeta."""
    resultados = ejecucion.leer_resultados(origen)
    if not resultados:
        raise ValueError(f"{origen} no tiene resultados del módulo ({ejecucion.RESULTADOS})")
    ficha = origen / ejecucion.FICHA
    datos: dict[str, Any] = json.loads(ficha.read_text("utf-8")) if ficha.exists() else {}
    repo = ValoracionesRepository(db)
    repo.preparar(analizables(db, list(desde_base(db_path, genero))))
    guardadas = repo.guardar(resultados.values(), str(datos.get("version") or VERSION))
    if not guardadas:
        raise ValueError("Ninguna unidad coincide con los textos de esta corrida: ¿es de otra?")
    if datos == json.loads(json.dumps(ejecucion.ficha())):
        _avisar_instrucciones()  # con otra versión del módulo, el texto no se conoce
    destino = carpeta(db_path)
    if not destino.exists():
        # Así, si después se analiza lo que falta, no se repite lo hecho.
        shutil.copytree(origen, destino)
    return {"en_carpeta": len(resultados), "guardadas": guardadas}
