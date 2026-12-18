# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.io.exporters
#
#  Export de datos desde DB SQLite a CSV.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from loguru import logger

from emoparse.core.schemas import semiosis_from_config
from emoparse.genres.presentation import (
    GenrePresentation,
    presentation_from_config,
    presented_metadata,
)
from emoparse.storage.db import Database
from emoparse.storage.referencia import (
    marca_canonicos_index,
    resolver_canonico,
    resolver_canonicos,
)


def _json_or_empty(raw: str | None) -> Any:
    """Deserializa JSON o devuelve None si la columna es NULL."""
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def _csv_value(value: Any) -> str:
    """Serializa un valor de input sin depender de ``repr`` de Python."""
    if value is None:
        return ""
    if isinstance(value, tuple):
        value = list(value)
    elif isinstance(value, set):
        value = sorted(value, key=str)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def _run_genre_presentation(db: Database) -> GenrePresentation | None:
    """Lee el snapshot de presentación persistido con el run."""
    if not db.table_exists("runs"):
        return None
    row = db.execute("SELECT config FROM runs LIMIT 1").fetchone()
    config = _json_or_empty(row["config"]) if row is not None else None
    return presentation_from_config(config)


def _flat(value: Any, prefix: str, result: dict[str, str]) -> None:
    """Aplana un dict de un nivel a columnas con prefijo.

    Solo un nivel de profundidad.
    """
    if value is None:
        return
    if not isinstance(value, dict):
        result[prefix] = str(value)
        return
    for k, v in value.items():
        col = f"{prefix}__{k}" if prefix else k
        if isinstance(v, (dict, list)):
            result[col] = json.dumps(v, ensure_ascii=False)
        elif v is None:
            result[col] = ""
        else:
            result[col] = str(v)


def _flat2(value: Any, prefix: str, result: dict[str, str]) -> None:
    """Aplana un dict de dos niveles a columnas con prefijo.

    Pensado para payloads cuyo primer nivel agrupa sub-objetos
    homogéneos (p. ej. la configuración actancial, donde cada
    componente es a su vez un dict con `presente`, `tipo`,
    `justificacion`, ...). El resultado son columnas
    ``<prefix>__<componente>__<campo>``. Listas y dicts más profundos
    se serializan como JSON.
    """
    if not isinstance(value, dict):
        _flat(value, prefix, result)
        return
    for comp, sub in value.items():
        sub_prefix = f"{prefix}__{comp}" if prefix else comp
        if isinstance(sub, dict):
            _flat(sub, sub_prefix, result)
        elif sub is None:
            result[sub_prefix] = ""
        elif isinstance(sub, list):
            result[sub_prefix] = json.dumps(sub, ensure_ascii=False)
        else:
            result[sub_prefix] = str(sub)


# ── Export discursos ──────────────────────────────────────────────────────────

#: Columnas fijas de input que siempre existen (vienen del CSV de input).
_DISCURSO_INPUT_COLS = ("codigo", "contenido", "titulo", "fecha", "url")

#: Stages que operan a nivel discurso y cuyos payloads se flatten.
_DISCURSO_STAGES = ("summarizer", "metadata", "enunciation")


def export_discursos_csv(db: Database, output_path: Path) -> int:
    """Exporta la tabla `discursos` a CSV con payloads flatten."""
    rows = db.execute(
        """
        SELECT
            codigo, input,
            summarizer_payload, summarizer_error,
            metadata_payload, metadata_error,
            enunciation_payload, enunciation_error,
            created_at, updated_at
        FROM discursos
        ORDER BY codigo
        """
    ).fetchall()

    if not rows:
        logger.warning("[export_discursos_csv] No hay discursos en la DB.")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("", encoding="utf-8")
        return 0

    records: list[dict[str, str]] = []
    all_keys: list[str] = []
    seen_keys: set[str] = set()

    for row in rows:
        record: dict[str, str] = {}

        input_data = _json_or_empty(row["input"]) or {}
        for k in _DISCURSO_INPUT_COLS:
            record[k] = str(input_data.get(k, "") or "")
        record["codigo"] = str(row["codigo"] or "")
        for k, v in input_data.items():
            if k not in _DISCURSO_INPUT_COLS:
                record[f"input__{k}"] = _csv_value(v)

        for stage in _DISCURSO_STAGES:
            payload = _json_or_empty(row[f"{stage}_payload"])
            _flat(payload, stage, record)
            record[f"{stage}__error"] = str(row[f"{stage}_error"] or "")

        record["created_at"] = str(row["created_at"] or "")
        record["updated_at"] = str(row["updated_at"] or "")

        for k in record:
            if k not in seen_keys:
                seen_keys.add(k)
                all_keys.append(k)

        records.append(record)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=all_keys, extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            writer.writerow({k: rec.get(k, "") for k in all_keys})

    logger.info(f"[export_discursos_csv] {len(records)} filas → {output_path}")
    return len(records)


# ── Export metadata de género ─────────────────────────────────────────────────

_METADATA_GENERO_FIELDS = (
    "codigo",
    "genero",
    "genero_nombre",
    "campo",
    "etiqueta",
    "valor",
    "presente",
)


def export_metadata_genero_csv(db: Database, output_path: Path) -> int:
    """Exporta la metadata declarada por el género en formato largo.

    Una fila representa un campo de un discurso. Se incluyen también los
    valores ausentes para que la cobertura pueda medirse sin conocer de
    antemano el schema de cada género.
    """
    presentation = _run_genre_presentation(db)
    rows = db.execute("SELECT codigo, input FROM discursos ORDER BY codigo").fetchall()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, str]] = []
    if presentation is not None:
        for row in rows:
            payload = _json_or_empty(row["input"]) or {}
            for item in presented_metadata(presentation, payload, include_missing=True):
                records.append(
                    {
                        "codigo": str(row["codigo"] or ""),
                        "genero": presentation.genre_id,
                        "genero_nombre": presentation.display_name,
                        "campo": item["field"],
                        "etiqueta": item["label"],
                        "valor": _csv_value(item["value"]),
                        "presente": "1" if item["present"] else "0",
                    }
                )

    with output_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=_METADATA_GENERO_FIELDS)
        writer.writeheader()
        writer.writerows(records)

    if presentation is None:
        logger.info(
            "[export_metadata_genero_csv] El run no contiene una declaración "
            "de presentación de género; se escribió un archivo sin filas."
        )
    logger.info(f"[export_metadata_genero_csv] {len(records)} filas → {output_path}")
    return len(records)


# ── Export frases ─────────────────────────────────────────────────────────────


def export_frases_csv(db: Database, output_path: Path) -> int:
    """Exporta la tabla `frases` a CSV."""
    rows = db.execute(
        """
        SELECT
            codigo, unit_idx, frase,
            actores_payload, actores_version, actores_error,
            emociones_payload, emociones_version, emociones_error,
            emociones_pass2_payload, emociones_pass2_version, emociones_pass2_error,
            created_at, updated_at
        FROM frases
        ORDER BY codigo, unit_idx
        """
    ).fetchall()

    if not rows:
        logger.warning("[export_frases_csv] No hay frases en la DB.")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("", encoding="utf-8")
        return 0

    fieldnames = [
        "codigo",
        "unit_idx",
        "frase",
        "actores_payload",
        "actores_version",
        "actores_error",
        "emociones_payload",
        "emociones_version",
        "emociones_error",
        "emociones_pass2_payload",
        "emociones_pass2_version",
        "emociones_pass2_error",
    ]
    fieldnames += ["created_at", "updated_at"]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            record: dict[str, str] = {
                "codigo": row["codigo"],
                "unit_idx": row["unit_idx"],
                "frase": row["frase"],
                "actores_payload": row["actores_payload"] or "",
                "actores_version": row["actores_version"] or "",
                "actores_error": row["actores_error"] or "",
                "emociones_payload": row["emociones_payload"] or "",
                "emociones_version": row["emociones_version"] or "",
                "emociones_error": row["emociones_error"] or "",
                "emociones_pass2_payload": row["emociones_pass2_payload"] or "",
                "emociones_pass2_version": row["emociones_pass2_version"] or "",
                "emociones_pass2_error": row["emociones_pass2_error"] or "",
                "created_at": str(row["created_at"] or ""),
                "updated_at": str(row["updated_at"] or ""),
            }
            writer.writerow(record)

    logger.info(f"[export_frases_csv] {len(rows)} filas → {output_path}")
    return len(rows)


def _has_columns(db: Database, table: str, columns: tuple[str, ...]) -> bool:
    """True si la tabla tiene todas las columnas indicadas."""
    existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})").fetchall()}
    return all(c in existing for c in columns)


# ── Export emociones ──────────────────────────────────────────────────────────


def export_emociones_csv(db: Database, output_path: Path) -> int:
    """Exporta la tabla `emociones` a CSV con caracterización flatten."""
    # Columnas agregadas en versiones posteriores. Se incluyen solo si
    # existen para no romper el export sobre DBs que aún no corrieron las
    # migraciones aditivas.
    has_estatuto = _has_columns(db, "emociones", ("estatuto_realizacion",))
    has_tipo_conf = _has_columns(db, "emociones", ("tipo_configuracion",))
    has_canonico = _has_columns(db, "emociones", ("tipo_emocion_canonico",))
    has_actantes = _has_columns(
        db,
        "emociones",
        ("actantes_payload", "actantes_version", "actantes_error"),
    )
    has_exp_canonico = _has_columns(db, "emociones", ("experienciador_canonico",))
    has_fte_canonico = _has_columns(db, "emociones", ("fuente_canonico",))

    extra_select = ""
    if has_estatuto:
        extra_select += ", estatuto_realizacion"
    if has_tipo_conf:
        extra_select += ", tipo_configuracion"
    if has_canonico:
        extra_select += ", tipo_emocion_canonico"
    if has_actantes:
        extra_select += ", actantes_payload, actantes_version, actantes_error"
    if has_exp_canonico:
        extra_select += ", experienciador_canonico"
    if has_fte_canonico:
        extra_select += ", fuente_canonico"

    # Vínculos marca↔referente del run: permiten exportar el referente
    # canónico de cada emoción junto a la inferencia cruda del modelo.
    exp_index = marca_canonicos_index(db, "experienciador")
    fte_index = marca_canonicos_index(db, "fuente")

    rows = db.execute(
        f"""
        SELECT
            codigo, frase_idx, emocion_idx,
            experienciador, experienciador_marca, tipo_emocion, fuente_marca,
            fuente_inferencia, modo_existencia,
            caracterizacion_payload, caracterizacion_version,
            caracterizacion_error
            {extra_select},
            created_at, updated_at
        FROM emociones
        ORDER BY codigo, frase_idx, emocion_idx
        """
    ).fetchall()

    if not rows:
        logger.warning("[export_emociones_csv] No hay emociones en la DB.")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("", encoding="utf-8")
        return 0

    records: list[dict[str, str]] = []
    all_keys: list[str] = []
    seen_keys: set[str] = set()

    base_keys = [
        "codigo",
        "frase_idx",
        "emocion_idx",
        "experienciador",
        "experienciador_marca",
        "experienciador_referente",
        "tipo_emocion",
        "fuente_marca",
        "fuente_inferencia",
        "fuente_referente",
        "modo_existencia",  # vacío en corridas v2; conservado para datos antiguos
        "estatuto_realizacion",
    ]
    for k in base_keys:
        seen_keys.add(k)
        all_keys.append(k)

    for row in rows:
        unidad = (row["codigo"], int(row["frase_idx"]))
        record: dict[str, str] = {
            "codigo": row["codigo"],
            "frase_idx": str(row["frase_idx"]),
            "emocion_idx": str(row["emocion_idx"]),
            "experienciador": row["experienciador"] or "",
            "experienciador_marca": row["experienciador_marca"] or "",
            "experienciador_referente": resolver_canonico(
                exp_index.get(unidad),
                row["experienciador_marca"],
                override=(row["experienciador_canonico"] if has_exp_canonico else None),
                inferencia=row["experienciador"],
            ),
            "tipo_emocion": row["tipo_emocion"] or "",
            "fuente_marca": row["fuente_marca"] or "",
            "fuente_inferencia": row["fuente_inferencia"] or "",
            "fuente_referente": "; ".join(
                resolver_canonicos(
                    fte_index.get(unidad),
                    row["fuente_marca"],
                    override=row["fuente_canonico"] if has_fte_canonico else None,
                    inferencia=row["fuente_inferencia"],
                )
            ),
            "modo_existencia": row["modo_existencia"] or "",
            "estatuto_realizacion": (row["estatuto_realizacion"] or "") if has_estatuto else "",
        }

        payload = _json_or_empty(row["caracterizacion_payload"])
        _flat(payload, "caracterizacion", record)

        record["caracterizacion_version"] = row["caracterizacion_version"] or ""
        record["caracterizacion_error"] = row["caracterizacion_error"] or ""

        if has_tipo_conf:
            record["tipo_configuracion"] = row["tipo_configuracion"] or ""
            semiotizacion, identificacion = semiosis_from_config(row["tipo_configuracion"])
            record["modo_semiotizacion"] = semiotizacion
            record["modo_identificacion"] = identificacion
        if has_canonico:
            record["tipo_emocion_canonico"] = row["tipo_emocion_canonico"] or ""
        if has_actantes:
            actantes_payload = _json_or_empty(row["actantes_payload"])
            _flat2(actantes_payload, "actantes", record)
            record["actantes_version"] = row["actantes_version"] or ""
            record["actantes_error"] = row["actantes_error"] or ""

        record["created_at"] = str(row["created_at"] or "")
        record["updated_at"] = str(row["updated_at"] or "")

        for k in record:
            if k not in seen_keys:
                seen_keys.add(k)
                all_keys.append(k)

        records.append(record)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=all_keys, extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            writer.writerow({k: rec.get(k, "") for k in all_keys})

    logger.info(f"[export_emociones_csv] {len(records)} filas → {output_path}")
    return len(records)


# ── Export full run ───────────────────────────────────────────────────────────


def export_full_run(db: Database, output_dir: Path) -> dict[str, int]:
    """Corre los exporters y devuelve conteos."""
    output_dir.mkdir(parents=True, exist_ok=True)
    return {
        "discursos": export_discursos_csv(db, output_dir / "discursos.csv"),
        "metadata_genero": export_metadata_genero_csv(db, output_dir / "metadata_genero.csv"),
        "frases": export_frases_csv(db, output_dir / "frases.csv"),
        "emociones": export_emociones_csv(db, output_dir / "emociones.csv"),
    }
