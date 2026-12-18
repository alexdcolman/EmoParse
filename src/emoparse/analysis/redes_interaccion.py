"""Red de interacción observada entre publicaciones, con anotaciones de origen.

Los enlaces representan operaciones registradas (respuesta, cita, repost).
Los destinos no capturados no se convierten en cuentas ficticias. Los estados
emocionales y las posturas pertenecen a la publicación de origen, cuando hay
un análisis verificablemente asociado a su texto.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from emoparse.analysis.investigacion import _iso_week, leer_matrices
from emoparse.analysis.posicionamientos import VERSION_CONTRATO, validar_revisiones

VINCULOS = (
    "plataforma",
    "post_origen",
    "url_origen",
    "cuenta_origen",
    "fecha",
    "semana",
    "tipo_enlace",
    "post_destino",
    "cuenta_destino",
    "estado_destino",
    "url_destino",
    "repost_puro",
    "origen_analizado",
    "n_relaciones_emocionales_origen",
    "n_posiciones_c7_origen",
    "n_posiciones_c7_revisadas_origen",
)
CUENTAS = (
    "plataforma",
    "cuenta_origen",
    "cuenta_destino",
    "semana",
    "tipo_enlace",
    "estado_destino",
    "n_enlaces",
    "n_posts_origen_distintos",
    "n_enlaces_con_origen_analizado",
    "n_enlaces_origen_con_emociones",
    "n_relaciones_emocionales_de_origen",
    "base_recuento",
)
SERIES = (
    "plataforma",
    "cuenta",
    "semana",
    "posts_observados",
    "posts_analizados",
    "posts_no_analizados",
    "reposts_puros",
    "posts_analizados_con_emocion",
    "relaciones_emocionales",
    "enlaces_emitidos",
    "enlaces_a_posts_capturados",
    "enlaces_a_posts_no_capturados",
    "enlaces_recibidos_en_muestra",
    "cobertura",
)
POSICIONES = (
    "post_origen",
    "post_destino",
    "tipo_enlace",
    "cuenta_origen",
    "cuenta_destino",
    "semana",
    "objeto",
    "orientacion",
    "voz",
    "tipo_voz",
    "evidencia",
    "revision_estado",
    "clave_posicion",
    "alcance",
)
COBERTURA = ("indicador", "cantidad", "interpretacion")
TABLAS = {
    "vinculos": VINCULOS,
    "cuentas_enlaces": CUENTAS,
    "cuentas_semanas": SERIES,
    "vinculos_posicionamientos": POSICIONES,
    "cobertura": COBERTURA,
}
REFERENCIAS = (
    ("en_respuesta_a", "respuesta"),
    ("cita_a", "cita"),
    ("reposteo_a", "repost"),
)


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def _posts(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ValueError(f"No existe la base: {path}")
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        columns = {str(x[1]) for x in con.execute("PRAGMA table_info(posts)")}
        required = {
            "post_id",
            "plataforma",
            "autor_handle",
            "texto",
            "fecha",
            "url",
            "en_respuesta_a",
            "cita_a",
            "reposteo_a",
            "es_repost_puro",
        }
        if not required.issubset(columns):
            raise ValueError(
                "La base no contiene la tabla posts con los campos de interacción requeridos"
            )
        return [dict(row) for row in con.execute("SELECT * FROM posts ORDER BY post_id")]
    finally:
        con.close()


def _c7(
    carpeta: Path | None,
    revision: Path | None,
    base: Path,
    unidades: Sequence[Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    if revision is not None and carpeta is None:
        raise ValueError("Una revisión C7 requiere --c7")
    if carpeta is None:
        return {}
    manifest = json.loads((carpeta / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("contrato") != VERSION_CONTRATO or str(manifest.get("origen", "")) != str(
        base.resolve()
    ):
        raise ValueError("El resultado C7 debe pertenecer a esta SQLite y conservar su contrato")
    proposals = _csv(carpeta / "posiciones.csv")
    if revision is not None:
        proposals = validar_revisiones(proposals, _csv(revision))
    indexed_units = {(str(u["codigo"]), int(u["unidad_idx"])): str(u["texto"]) for u in unidades}
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen: set[str] = set()
    for p in proposals:
        code = str(p["codigo"])
        key = (code, int(p["unidad_idx"]))
        if key not in indexed_units or indexed_units[key] != p["texto"]:
            raise ValueError("Una propuesta C7 no coincide con el texto de la unidad original")
        if p["clave"] in seen:
            raise ValueError("Claves de posicionamiento duplicadas")
        seen.add(p["clave"])
        result[code].append(p)
    return result


def analizar_red(
    db: Path,
    *,
    c7: Path | None = None,
    revision: Path | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Cruza solo identificadores observados y textos coincidentes, sin escribir en SQLite."""
    posts = _posts(db)
    matrices = leer_matrices(db, genero="tuit")
    unidades = matrices["unidades"]
    relations = matrices["relaciones_emocionales"]
    unit_ids = {str(u["codigo"]) for u in unidades}
    emotions = Counter(str(r["codigo"]) for r in relations)
    positions = _c7(c7, revision, db, unidades)
    indexed: dict[tuple[str, str], dict[str, Any]] = {}
    for post in posts:
        key = (str(post["plataforma"]), str(post["post_id"]))
        if key in indexed:
            raise ValueError("Dos publicaciones comparten plataforma e identificador")
        indexed[key] = post

    edges: list[dict[str, Any]] = []
    crossed: list[dict[str, Any]] = []
    for post in posts:
        source = str(post["post_id"])
        platform = str(post["plataforma"])
        date = str(post["fecha"] or "")
        for field, relation in REFERENCIAS:
            dest_id = str(post.get(field) or "").strip()
            if not dest_id:
                continue
            dest = indexed.get((platform, dest_id))
            observed = dest is not None
            included = source in unit_ids
            c7_values = [
                p for p in positions.get(source, []) if p["revision_estado"] != "rechazada"
            ]
            reviewed = [p for p in c7_values if p["revision_estado"] in {"aprobada", "modificada"}]
            base = {
                "plataforma": platform,
                "post_origen": source,
                "url_origen": str(post["url"] or ""),
                "cuenta_origen": str(post["autor_handle"]),
                "fecha": date,
                "semana": _iso_week(date),
                "tipo_enlace": relation,
                "post_destino": dest_id,
                "cuenta_destino": str(dest["autor_handle"]) if dest else "",
                "estado_destino": "capturado" if observed else "no_capturado",
                "url_destino": str(dest["url"] or "") if dest else "",
                "repost_puro": bool(post["es_repost_puro"]),
                "origen_analizado": included,
                "n_relaciones_emocionales_origen": emotions[source] if included else "",
                "n_posiciones_c7_origen": len(c7_values) if c7 else "",
                "n_posiciones_c7_revisadas_origen": len(reviewed) if c7 else "",
            }
            edges.append(base)
            for proposal in c7_values:
                crossed.append(
                    {
                        "post_origen": source,
                        "post_destino": dest_id,
                        "tipo_enlace": relation,
                        "cuenta_origen": base["cuenta_origen"],
                        "cuenta_destino": base["cuenta_destino"],
                        "semana": base["semana"],
                        "objeto": proposal["objeto"],
                        "orientacion": proposal["orientacion_revisada"] or proposal["orientacion"],
                        "voz": proposal["voz_revisada"] or proposal["voz"],
                        "tipo_voz": proposal["tipo_voz"],
                        "evidencia": proposal["evidencia"],
                        "revision_estado": proposal["revision_estado"],
                        "clave_posicion": proposal["clave"],
                        "alcance": "posicion_atribuida_en_post_origen; no_al_destinatario",
                    }
                )

    grouped: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for edge in edges:
        key = tuple(
            str(edge[col])
            for col in (
                "plataforma",
                "cuenta_origen",
                "cuenta_destino",
                "semana",
                "tipo_enlace",
                "estado_destino",
            )
        )
        grouped[key].append(edge)
    accounts = []
    for key, rows in sorted(grouped.items()):
        included = [r for r in rows if r["origen_analizado"]]
        accounts.append(
            dict(
                zip(
                    (
                        "plataforma",
                        "cuenta_origen",
                        "cuenta_destino",
                        "semana",
                        "tipo_enlace",
                        "estado_destino",
                    ),
                    key,
                    strict=True,
                )
            )
            | {
                "n_enlaces": len(rows),
                "n_posts_origen_distintos": len({str(r["post_origen"]) for r in rows}),
                "n_enlaces_con_origen_analizado": len(included),
                "n_enlaces_origen_con_emociones": sum(
                    int(r["n_relaciones_emocionales_origen"] > 0) for r in included
                ),
                "n_relaciones_emocionales_de_origen": sum(
                    int(r["n_relaciones_emocionales_origen"]) for r in included
                ),
                "base_recuento": "aristas_observadas; emociones_del_post_origen_repetidas_por_arista",
            }
        )

    by_account: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for post in posts:
        by_account[
            (
                str(post["plataforma"]),
                str(post["autor_handle"]),
                _iso_week(str(post["fecha"] or "")),
            )
        ].append(post)
    incoming = Counter(
        (str(r["plataforma"]), str(r["cuenta_destino"]), str(r["semana"]))
        for r in edges
        if r["estado_destino"] == "capturado"
    )
    outgoing: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in edges:
        outgoing[(str(row["plataforma"]), str(row["cuenta_origen"]), str(row["semana"]))].append(
            row
        )
    series = []
    for platform, account, week in sorted(set(by_account) | set(incoming)):
        own_posts = by_account.get((platform, account, week), [])
        ids = {str(p["post_id"]) for p in own_posts}
        analyzed = ids & unit_ids
        own_edges = outgoing[(platform, account, week)]
        series.append(
            {
                "plataforma": platform,
                "cuenta": account,
                "semana": week,
                "posts_observados": len(own_posts),
                "posts_analizados": len(analyzed),
                "posts_no_analizados": len(ids - analyzed),
                "reposts_puros": sum(bool(p["es_repost_puro"]) for p in own_posts),
                "posts_analizados_con_emocion": sum(emotions[code] > 0 for code in analyzed),
                "relaciones_emocionales": sum(emotions[code] for code in analyzed),
                "enlaces_emitidos": len(own_edges),
                "enlaces_a_posts_capturados": sum(
                    e["estado_destino"] == "capturado" for e in own_edges
                ),
                "enlaces_a_posts_no_capturados": sum(
                    e["estado_destino"] == "no_capturado" for e in own_edges
                ),
                "enlaces_recibidos_en_muestra": incoming[(platform, account, week)],
                "cobertura": "posts_capturados_en_esta_sqlite; sin_inferencia_sobre_actividad_externa",
            }
        )
    notes = (
        ("posts_capturados", len(posts), "Incluye reposts sin texto propio"),
        (
            "posts_analizados",
            len({p["post_id"] for p in posts} & unit_ids),
            "Coincidencia exacta post_id/codigo",
        ),
        ("enlaces_observados", len(edges), "Respuesta, cita o repost con identificador explícito"),
        (
            "destinos_capturados",
            sum(e["estado_destino"] == "capturado" for e in edges),
            "Destinatario identificable por post presente",
        ),
        (
            "destinos_no_capturados",
            sum(e["estado_destino"] == "no_capturado" for e in edges),
            "Cuenta destinataria desconocida",
        ),
        (
            "posturas_c7_en_enlaces",
            len(crossed),
            "Relaciones C7 del post de origen; pendientes hasta revisión",
        ),
    )
    coverage = [
        {"indicador": name, "cantidad": count, "interpretacion": desc}
        for name, count, desc in notes
    ]
    return {
        "vinculos": edges,
        "cuentas_enlaces": accounts,
        "cuentas_semanas": series,
        "vinculos_posicionamientos": crossed,
        "cobertura": coverage,
    }


def exportar_red(
    db: Path,
    destino: Path,
    *,
    c7: Path | None = None,
    revision: Path | None = None,
) -> dict[str, int]:
    if destino.exists():
        raise ValueError("La carpeta de salida ya existe")
    tables = analizar_red(db, c7=c7, revision=revision)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c8_tmp_", dir=destino.parent) as temporary:
        folder = Path(temporary)
        for name, header in TABLAS.items():
            with (folder / (name + ".csv")).open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=header, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(tables[name])
        (folder / "manifest.json").write_text(
            json.dumps(
                {
                    "origen_sqlite": str(db.resolve()),
                    "c7": str(c7.resolve()) if c7 else None,
                    "revision": str(revision.resolve()) if revision else None,
                    "contrato": "C8-1",
                    "tablas": {n: len(v) for n, v in tables.items()},
                    "metodo": "solo_referencias_explicitas_en_posts; atributos_de_origen",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        os.rename(folder, destino)
    return {name: len(rows) for name, rows in tables.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--c7", type=Path, help="Carpeta de resultado C7 del mismo run")
    parser.add_argument("--revision", type=Path, help="CSV de revisión humana C7")
    args = parser.parse_args()
    print(
        json.dumps(
            exportar_red(args.db, args.out, c7=args.c7, revision=args.revision),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
