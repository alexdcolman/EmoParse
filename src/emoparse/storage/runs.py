# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.storage.runs
#
#  Repositorio de la tabla `runs` + bootstrap del esquema completo.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from emoparse.storage.db import Database
from emoparse.storage.models import RunContext, Versions
from emoparse.storage.schema import (
    ALL_TABLES_DDL,
    CREATE_CANONICO_SEMAS,
    CREATE_CANONICO_SEMAS_CANONICAL_INDEX,
    CREATE_CANONICO_SEMAS_DIMENSION_INDEX,
    CREATE_CANONICO_SEMAS_SEMA_INDEX,
)


class RunsRepository:
    """Repositorio de la tabla runs e inicialización del esquema."""

    def __init__(self, db: Database) -> None:
        self._db = db

    # ── Bootstrap ────────────────────────────────────────────────────────────

    def bootstrap(self, ctx: RunContext) -> None:
        """Inicializa la DB para un run nuevo."""
        # Debe ocurrir antes de crear índices que usan `dimension`: una DB
        # histórica puede tener `canonico_semas` sin esa columna.
        self._migrate_canonico_semas_dimension()
        with self._db.transaction() as cur:
            for ddl in ALL_TABLES_DDL:
                cur.execute(ddl)

        self._apply_additive_migrations()

        existing = self._db.execute("SELECT run_id FROM runs").fetchone()
        if existing is not None:
            existing_id = existing["run_id"]
            if existing_id != ctx.run_id:
                raise RuntimeError(
                    f"La DB ya contiene el run '{existing_id}' y se intentó "
                    f"abrir como '{ctx.run_id}'. Una DB = un run. "
                    f"Usá un archivo distinto."
                )
            self._sync_runtime_config(ctx.config)
            return

        with self._db.transaction() as cur:
            cur.execute(
                """
                INSERT INTO runs (
                    run_id, started_at, status,
                    knowledge_version, prompt_version,
                    ontology_version, schema_version,
                    config, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ctx.run_id,
                    ctx.started_at,
                    "running",
                    ctx.versions.knowledge,
                    ctx.versions.prompt,
                    ctx.versions.ontology,
                    ctx.versions.schema,
                    json.dumps(ctx.config, ensure_ascii=False, default=str),
                    ctx.notes,
                ),
            )

    def sync_runtime_config(self, incoming: dict[str, Any]) -> None:
        """Sincroniza la sección reservada `_emoparse` de un run existente.

        Se usa para completar metadata observable después del bootstrap, por
        ejemplo el perfil real de un llama-server cuando el backend se carga.
        """
        self._sync_runtime_config(incoming)

    def _sync_runtime_config(self, incoming: dict[str, Any]) -> None:
        """Actualiza metadata reservada sin reescribir el config del usuario."""
        runtime = incoming.get("_emoparse")
        if not isinstance(runtime, dict):
            return

        row = self._db.execute("SELECT config FROM runs LIMIT 1").fetchone()
        stored_raw = row["config"] if row is not None else None
        try:
            stored = json.loads(stored_raw) if stored_raw else {}
        except (json.JSONDecodeError, TypeError):
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        if stored.get("_emoparse") == runtime:
            return

        stored["_emoparse"] = runtime
        with self._db.transaction() as cur:
            cur.execute(
                "UPDATE runs SET config = ?",
                (json.dumps(stored, ensure_ascii=False, default=str),),
            )

    # ── Migraciones additive ─────────────────────────────────────────────────

    def ensure_migrations(self) -> None:
        """Aplica las migraciones aditivas sobre una DB existente (idempotente).

        Útil para comandos post-hoc que operan sobre un run ya creado (p. ej.
        `emoparse modalidad`) y necesitan columnas o tablas nuevas sin
        re-bootstrapear. Todo el DDL es `CREATE TABLE IF NOT EXISTS`, por lo
        que crear las tablas faltantes también es idempotente.
        """
        self._migrate_canonico_semas_dimension()
        with self._db.transaction() as cur:
            for ddl in ALL_TABLES_DDL:
                cur.execute(ddl)
        self._apply_additive_migrations()

    def _apply_additive_migrations(self) -> None:
        """Agrega columnas nuevas a tablas preexistentes.

        Convención de versionado: cuando se agrega una columna a un
        schema, también se registra acá. Las DBs nuevas obtienen la
        columna vía CREATE TABLE; las existentes, vía ALTER TABLE.
        """
        self._add_column_if_missing(
            table="frases",
            column="emociones_pass2_payload",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="frases",
            column="emociones_pass2_version",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="frases",
            column="emociones_pass2_error",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="llm_cache",
            column="latency_ms",
            type_def="REAL",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="deixis_tipo",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="modalidad",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="naturaleza",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="modalidad_origin",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="modalidad_version",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="modalidad_review_reason",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="semas_version",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="mencion_canonico",
            column="semas_error",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="estatuto_realizacion",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="tipo_emocion_canonico",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="normalize_emotions_version",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="experienciador_canonico",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="experienciador_canonico_origin",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="fuente_canonico",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="fuente_canonico_origin",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="tipo_configuracion",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="actantes_payload",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="actantes_version",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="emociones",
            column="actantes_error",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="judgments",
            column="sugerencias",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="posts",
            column="reframing_payload",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="posts",
            column="reframing_version",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="posts",
            column="reframing_error",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="runs",
            column="alcance",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="run_metrics",
            column="model_alias",
            type_def="TEXT",
        )
        self._add_column_if_missing(
            table="run_metrics",
            column="estimated_cost_usd",
            type_def="REAL",
        )

    def _migrate_canonico_semas_dimension(self) -> None:
        """Migra `canonico_semas` al contrato dimensionado, sin perder datos.

        El schema histórico no almacenaba la dimensión y usaba
        UNIQUE(canonical_id, sema). No es posible reconstruir con seguridad la
        dimensión de filas previas cuando un valor pertenece a más de una; por
        eso se preservan honestamente como `dimension='legacy'`.
        """
        if not self._db.table_exists("canonico_semas"):
            return

        cols = {
            row["name"] for row in self._db.execute("PRAGMA table_info(canonico_semas)").fetchall()
        }
        row = self._db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='canonico_semas'"
        ).fetchone()
        ddl = str(row["sql"] or "") if row is not None else ""
        normalized = "".join(ddl.lower().split())
        triple_unique = "unique(canonical_id,dimension,sema)" in normalized
        if "dimension" in cols and triple_unique:
            return

        had_dimension = "dimension" in cols
        with self._db.transaction() as cur:
            cur.execute("DROP INDEX IF EXISTS idx_canonico_semas_canonical")
            cur.execute("DROP INDEX IF EXISTS idx_canonico_semas_dimension")
            cur.execute("DROP INDEX IF EXISTS idx_canonico_semas_sema")
            cur.execute("DROP TABLE IF EXISTS canonico_semas_pre_dimension")
            cur.execute("ALTER TABLE canonico_semas RENAME TO canonico_semas_pre_dimension")
            cur.execute(CREATE_CANONICO_SEMAS)
            if had_dimension:
                cur.execute(
                    "INSERT INTO canonico_semas "
                    "(canonical_id, dimension, sema, status, origin, created_at) "
                    "SELECT canonical_id, "
                    "CASE WHEN TRIM(COALESCE(dimension, '')) = '' THEN 'legacy' ELSE dimension END, "
                    "sema, status, origin, created_at FROM canonico_semas_pre_dimension"
                )
            else:
                cur.execute(
                    "INSERT INTO canonico_semas "
                    "(canonical_id, dimension, sema, status, origin, created_at) "
                    "SELECT canonical_id, 'legacy', sema, status, origin, created_at "
                    "FROM canonico_semas_pre_dimension"
                )
            cur.execute("DROP TABLE canonico_semas_pre_dimension")
            cur.execute(CREATE_CANONICO_SEMAS_CANONICAL_INDEX)
            cur.execute(CREATE_CANONICO_SEMAS_DIMENSION_INDEX)
            cur.execute(CREATE_CANONICO_SEMAS_SEMA_INDEX)

    def _add_column_if_missing(
        self,
        table: str,
        column: str,
        type_def: str,
    ) -> None:
        """Agrega una columna si no existe."""
        existing = {
            row["name"] for row in self._db.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column in existing:
            return
        with self._db.transaction() as cur:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {type_def}")

    # ── Lookup ───────────────────────────────────────────────────────────────

    def get_run(self) -> RunContext | None:
        """Devuelve el RunContext de la DB, o None si no se inicializó."""
        if not self._db.table_exists("runs"):
            return None
        row = self._db.execute("SELECT * FROM runs LIMIT 1").fetchone()
        if row is None:
            return None
        config_str = row["config"]
        config: dict[str, Any] = json.loads(config_str) if config_str else {}
        return RunContext(
            run_id=row["run_id"],
            versions=Versions(
                knowledge=row["knowledge_version"],
                prompt=row["prompt_version"],
                ontology=row["ontology_version"],
                schema=row["schema_version"],
            ),
            started_at=row["started_at"],
            config=config,
            notes=row["notes"] or "",
        )

    # ── Alcance de las corridas ──────────────────────────────────────────────

    def registrar_alcance(
        self,
        seleccion: str | None,
        n_input: int,
        n_en_alcance: int,
    ) -> None:
        """Asienta qué parte del input cubrió esta corrida.

        Una DB corrida parcialmente se ve igual que una completa: sin este
        registro, dos runs comparados más adelante pueden estar midiendo
        universos distintos sin que nada lo indique. Se acumula una entrada
        por corrida porque el alcance de una DB es la unión de lo que
        cubrió cada pasada.
        """
        entradas = self.list_alcance()
        entradas.append(
            {
                "fecha": datetime.now(UTC).isoformat(),
                "seleccion": seleccion,
                "n_input": n_input,
                "n_en_alcance": n_en_alcance,
            }
        )
        with self._db.transaction() as cur:
            cur.execute(
                "UPDATE runs SET alcance = ?",
                (json.dumps(entradas, ensure_ascii=False),),
            )

    def list_alcance(self) -> list[dict[str, Any]]:
        """Corridas asentadas, de la más vieja a la más reciente."""
        if not self._db.table_exists("runs"):
            return []
        row = self._db.execute("SELECT alcance FROM runs LIMIT 1").fetchone()
        if row is None or not row["alcance"]:
            return []
        cargado = json.loads(row["alcance"])
        return cargado if isinstance(cargado, list) else []

    # ── Status updates ───────────────────────────────────────────────────────

    def mark_running_if_paused(self) -> None:
        """Reactiva una corrida pausada por presupuesto al reanudarla."""
        with self._db.transaction() as cur:
            cur.execute(
                """
                UPDATE runs SET status = 'running', finished_at = NULL
                WHERE status = 'paused_budget'
                """
            )

    def mark_budget_paused(self, *, spent: int, limit: int) -> None:
        """Marca una pausa controlada sin convertirla en fallo del run."""
        note = f"\n\n[PAUSED_BUDGET] tokens={spent} limit={limit}"
        with self._db.transaction() as cur:
            cur.execute(
                """
                UPDATE runs SET
                    status = 'paused_budget',
                    finished_at = NULL,
                    notes = COALESCE(notes, '') || ?
                """,
                (note,),
            )

    def mark_completed(self) -> None:
        """Marca el run como completado exitosamente."""
        with self._db.transaction() as cur:
            cur.execute(
                """
                UPDATE runs SET
                    status = 'completed',
                    finished_at = ?
                """,
                (datetime.now(UTC),),
            )

    def mark_failed(self, reason: str = "") -> None:
        """Marca el run como fallido y concatena reason a notes."""
        with self._db.transaction() as cur:
            cur.execute(
                """
                UPDATE runs SET
                    status = 'failed',
                    finished_at = ?,
                    notes = COALESCE(notes, '') || ? || ?
                """,
                (
                    datetime.now(UTC),
                    "\n\n[FAILED] " if reason else "",
                    reason,
                ),
            )
