# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.storage.recursos
#
#  Texto de los prompts, ontologías y heurísticas que usó cada etapa. Cada texto
#  se guarda una sola vez, identificado por su contenido.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import UTC, datetime

from emoparse.storage.db import Database

#: Muestra de la primera consulta de la etapa; se reemplaza en cada ejecución.
CONSULTA = "consulta"


class RecursosRepository:
    """Acceso a `recursos` y `stage_recursos`."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def guardar(self, stage: str, textos: Mapping[tuple[str, str], str]) -> None:
        """Anota lo que usó una etapa.

        Si un recurso cambió entre dos ejecuciones de la misma corrida, quedan
        las dos versiones con su fecha.
        """
        ahora = datetime.now(UTC).isoformat(timespec="seconds")
        with self._db.transaction() as cur:
            for (tipo, nombre), texto in textos.items():
                huella = hashlib.sha256(texto.encode("utf-8")).hexdigest()
                cur.execute(
                    "INSERT INTO recursos (huella, texto) VALUES (?, ?) ON CONFLICT DO NOTHING",
                    (huella, texto),
                )
                if tipo == CONSULTA:
                    cur.execute(
                        "DELETE FROM stage_recursos WHERE stage = ? AND tipo = ? AND nombre = ?",
                        (stage, tipo, nombre),
                    )
                cur.execute(
                    "INSERT INTO stage_recursos (stage, tipo, nombre, huella, desde) "
                    "VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (stage, tipo, nombre, huella, ahora),
                )
            cur.execute(
                "DELETE FROM recursos WHERE huella NOT IN (SELECT huella FROM stage_recursos)"
            )
