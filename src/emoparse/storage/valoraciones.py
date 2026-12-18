# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.storage.valoraciones
#
#  Posiciones valorativas de una corrida: qué se valora, quién lo hace, con qué
#  orientación y en qué palabras.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations
from typing import Any

from emoparse.storage.db import Database
from emoparse.storage.runs import RunsRepository

DECISIONES = ("aceptada", "corregida", "rechazada", "agregada")

#: Campos de una posición con columna propia; el resto va en `detalle`.
_COLUMNAS = (
    "responsable",
    "fuente",
    "objeto",
    "orientacion",
    "justificacion",
    "ancla",
    "deteccion",
)


@dataclass(frozen=True)
class UnidadAnalizable:
    """Unidad que entra en el análisis. `frases` son sus índices en la corrida.

    En los discursos la unidad es el párrafo y la corrida los guarda por oración;
    en los demás géneros coinciden.
    """

    codigo: str
    indice: int
    texto: str
    frases: tuple[int, ...]


class ValoracionesRepository:
    """Acceso a `valoracion_unidades` y `valoraciones`."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def preparar(self, unidades: Iterable[UnidadAnalizable]) -> None:
        """Registra las unidades como pendientes, sin tocar las ya analizadas.

        Si el texto de una unidad cambió, su resultado anterior deja de valer.
        """
        with self._db.transaction() as cur:
            for u in unidades:
                previa = cur.execute(
                    "SELECT texto FROM valoracion_unidades WHERE codigo = ? AND indice = ?",
                    (u.codigo, u.indice),
                ).fetchone()
                if previa is not None and previa["texto"] == u.texto:
                    continue
                cur.execute(
                    "DELETE FROM valoraciones WHERE codigo = ? AND indice = ?", (u.codigo, u.indice)
                )
                cur.execute(
                    "INSERT OR REPLACE INTO valoracion_unidades "
                    "(codigo, indice, texto, frases, estado) VALUES (?, ?, ?, ?, 'pendiente')",
                    (u.codigo, u.indice, u.texto, json.dumps(list(u.frases))),
                )

    def guardar(self, filas: Iterable[Mapping[str, Any]], version: str) -> int:
        """Guarda resultados del módulo de valoraciones, uno por unidad preparada.

        Ignora los que no corresponden al texto de la corrida. Devuelve cuántas
        unidades guardó.
        """
        ahora = _ahora()
        guardadas = 0
        with self._db.transaction() as cur:
            for fila in filas:
                clave = (fila["codigo"], int(fila["indice"]))
                cur.execute(
                    "UPDATE valoracion_unidades SET estado = ?, motivo = ?, nota = ?, "
                    "detalle = ?, version = ?, actualizada = ? "
                    "WHERE codigo = ? AND indice = ? AND texto = ?",
                    (
                        fila["estado"],
                        fila.get("motivo"),
                        fila.get("nota"),
                        _json(
                            {
                                k: fila.get(k) or []
                                for k in ("desacuerdos", "fuentes_no_localizadas")
                            }
                        ),
                        version,
                        ahora,
                        *clave,
                        fila["texto"],
                    ),
                )
                if not cur.rowcount:
                    continue
                guardadas += 1
                cur.execute("DELETE FROM valoraciones WHERE codigo = ? AND indice = ?", clave)
                for orden, posicion in enumerate(fila["posiciones"]):
                    detalle = {k: v for k, v in posicion.items() if k not in _COLUMNAS}
                    cur.execute(
                        "INSERT INTO valoraciones "
                        f"(codigo, indice, orden, {', '.join(_COLUMNAS)}, detalle) "
                        f"VALUES (?, ?, ?, {', '.join('?' * len(_COLUMNAS))}, ?)",
                        (
                            *clave,
                            orden,
                            *(posicion.get(c) for c in _COLUMNAS),
                            _json(detalle),
                        ),
                    )
        return guardadas


def huella(posicion: Mapping[str, Any]) -> str:
    """Identifica una posición por lo que dice, para reencontrarla si se repite el análisis."""
    partes = [
        posicion.get("responsable"),
        posicion.get("fuente") or "",
        posicion.get("objeto"),
        posicion.get("orientacion"),
        [list(e["tramo"]) for e in posicion.get("evidencias") or []],
    ]
    return hashlib.sha256(_json(partes).encode("utf-8")).hexdigest()[:16]


class RevisionRepository:
    """Decisiones de una persona sobre las posiciones y los objetos.

    Nunca modifica lo que propuso el modelo: queda aparte y se combina al leer.
    """

    def __init__(self, db: Database) -> None:
        self._db = db
        if not db.table_exists("objeto_descartes"):  # corrida anterior a la revisión
            RunsRepository(db).ensure_migrations()

    # ── Posiciones ───────────────────────────────────────────────────────────

    def decidir(
        self,
        codigo: str,
        indice: int,
        clave: str,
        decision: str,
        datos: Mapping[str, Any] | None = None,
    ) -> None:
        """Guarda una decisión; reemplaza la anterior sobre la misma posición."""
        if decision not in DECISIONES:
            raise ValueError(f"Decisión desconocida: {decision}")
        with self._db.transaction() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO valoracion_revisiones "
                "(codigo, indice, clave, decision, datos, revisada) VALUES (?, ?, ?, ?, ?, ?)",
                (codigo, indice, clave, decision, _json(dict(datos or {})), _ahora()),
            )

    def agregar(self, codigo: str, indice: int, posicion: Mapping[str, Any]) -> None:
        """Suma una posición que el modelo no encontró."""
        self.decidir(codigo, indice, huella(posicion), "agregada", posicion)

    def deshacer(self, codigo: str, indice: int, clave: str) -> None:
        with self._db.transaction() as cur:
            cur.execute(
                "DELETE FROM valoracion_revisiones WHERE codigo = ? AND indice = ? AND clave = ?",
                (codigo, indice, clave),
            )

    # ── Objetos ──────────────────────────────────────────────────────────────

    def juntar(self, claves: Iterable[str], grupo: str) -> None:
        """Reúne objetos bajo un nombre. Si el grupo existe, se suman a él."""
        nombre = " ".join(grupo.split())
        if not nombre:
            raise ValueError("El grupo necesita un nombre.")
        with self._db.transaction() as cur:
            for clave in claves:
                cur.execute(
                    "INSERT OR REPLACE INTO objeto_grupos (clave, grupo) VALUES (?, ?)",
                    (clave, nombre),
                )
            self._limpiar(cur)

    def soltar(self, claves: Iterable[str]) -> None:
        """Saca objetos de su grupo."""
        with self._db.transaction() as cur:
            for clave in claves:
                cur.execute("DELETE FROM objeto_grupos WHERE clave = ?", (clave,))
            self._limpiar(cur)

    def renombrar(self, grupo: str, nuevo: str) -> None:
        """Cambia el nombre de un grupo. Si el nuevo ya existe, los une."""
        nombre = " ".join(nuevo.split())
        if not nombre:
            raise ValueError("El grupo necesita un nombre.")
        with self._db.transaction() as cur:
            cur.execute("UPDATE objeto_grupos SET grupo = ? WHERE grupo = ?", (nombre, grupo))
            cur.execute(
                "UPDATE OR IGNORE objeto_referentes SET grupo = ? WHERE grupo = ?", (nombre, grupo)
            )
            self._limpiar(cur)

    def separar(self, claves: Iterable[str]) -> None:
        """Anota que estos objetos no son el mismo, para no volver a proponerlos."""
        with self._db.transaction() as cur:
            for una, otra in combinations(sorted(set(claves)), 2):
                cur.execute(
                    "INSERT INTO objeto_descartes (una, otra) VALUES (?, ?) ON CONFLICT DO NOTHING",
                    (una, otra),
                )

    def intervienen(self, grupo: str, referentes: Iterable[str]) -> None:
        """Fija qué referentes intervienen en un grupo de objetos."""
        with self._db.transaction() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO objeto_referentes (grupo, referentes) VALUES (?, ?)",
                (grupo, _json(sorted(set(referentes)))),
            )

    @staticmethod
    def _limpiar(cur: Any) -> None:
        cur.execute(
            "DELETE FROM objeto_referentes WHERE grupo NOT IN (SELECT grupo FROM objeto_grupos)"
        )


def _ahora() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _json(valor: object) -> str:
    return json.dumps(valor, ensure_ascii=False)
