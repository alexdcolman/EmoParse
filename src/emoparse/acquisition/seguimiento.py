"""Capturas repetibles de cuentas públicas de Bluesky para investigación longitudinal.

Cada ventana usa el adquisidor C3 y conserva su propio corpus y plan. Los índices
registran cobertura de *captura* y la identidad DID observada; no presuponen
exhaustividad histórica, actividad cero ni un perfil psicológico de las cuentas.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import tempfile
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from emoparse.acquisition.research_plan import ResearchPlan, execute

VERSION = "emoparse.seguimiento.v1"
_DID_RE = re.compile(r"^at://(did:(?:plc|web):[^/]+)/app\.bsky\.feed\.post/[^/]+$")
_COVERAGE = (
    "desde",
    "hasta",
    "cuenta_consultada",
    "estado_captura",
    "candidatos_examinados",
    "incorporados_en_intento",
    "posts_en_corpus",
    "limite_inspeccion",
    "limite_global_alcanzado",
    "DID_observados",
    "handles_observados",
    "fecha_captura_utc",
    "detalle_error",
)
_POSTS = (
    "post_id",
    "autor_DID",
    "autor_handle",
    "fecha_publicacion",
    "tipo",
    "url",
    "primera_ventana",
    "ultima_ventana",
    "n_ventanas",
    "ventanas",
)
_IDENTITIES = ("autor_DID", "handles_observados", "primera_ventana", "ultima_ventana", "n_posts")
_PROFILES = (
    "desde",
    "hasta",
    "fecha_captura_utc",
    "autor_DID",
    "autor_handle",
    "display",
    "bio",
    "seguidores",
    "siguiendo",
    "verificado",
)


def _signature(plan: ResearchPlan) -> str:
    """La ventana y la ruta del corpus no alteran la definición de la muestra."""
    data = plan.to_dict()
    for key in ("output", "from", "to"):
        data.pop(key, None)
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _validate_plan(plan: ResearchPlan) -> None:
    if plan.source != "bluesky" or not plan.accounts:
        raise ValueError("El seguimiento requiere un plan Bluesky con cuentas explícitas")


def _window_dates(plan: ResearchPlan, start: date, end: date) -> None:
    if start > end:
        raise ValueError("La fecha inicial de la ventana es posterior a la final")
    if plan.start is not None and start < plan.start:
        raise ValueError("La ventana comienza antes del límite del plan")
    if plan.end is not None and end > plan.end:
        raise ValueError("La ventana termina después del límite del plan")
    if end > datetime.now(UTC).date():
        raise ValueError("No se puede registrar como consultada una ventana futura")


def window_plan(plan: ResearchPlan, root: Path, start: date, end: date) -> ResearchPlan:
    """Deriva un plan de C3, con un corpus independiente por ventana."""
    _validate_plan(plan)
    _window_dates(plan, start, end)
    name = f"{start.isoformat()}__{end.isoformat()}"
    data = plan.to_dict()
    data.update(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "output": str(root.resolve() / "ventanas" / name / "posts.jsonl"),
        }
    )
    return ResearchPlan.from_dict(data)


def _read_json(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Formato JSON inválido: {path}")
    return raw


def _root_guard(root: Path, plan: ResearchPlan, *, create: bool) -> None:
    marker = root / "proyecto.json"
    fingerprint = _signature(plan)
    if marker.is_file():
        stored = _read_json(marker)
        if stored.get("version") != VERSION or stored.get("criterios_sha256") != fingerprint:
            raise ValueError("La carpeta contiene un proyecto de seguimiento con otros criterios")
        return
    if not create:
        raise ValueError("No existe el registro del proyecto de seguimiento")
    if root.exists() and any(root.iterdir()):
        raise ValueError("Carpeta no vacía sin proyecto identificado: se preserva intacta")
    root.mkdir(parents=True, exist_ok=True)
    with marker.open("x", encoding="utf-8") as file:
        json.dump(
            {
                "version": VERSION,
                "criterios_sha256": fingerprint,
                "plan_base": plan.to_dict(),
                "creado_utc": datetime.now(UTC).isoformat(),
            },
            file,
            ensure_ascii=False,
            indent=2,
        )


@contextmanager
def _exclusive_lock(root: Path) -> Iterator[None]:
    path = root / ".seguimiento.lock"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ValueError("Existe otra operación de seguimiento o un lock pendiente") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(f"pid={os.getpid()}\n")
        yield
    finally:
        path.unlink(missing_ok=True)  # Sólo el lock creado por esta operación.


def _manifest_paths(root: Path) -> list[Path]:
    return sorted((root / "ventanas").glob("*__*/captura.json"))


def _check_overlap(root: Path, start: date, end: date) -> None:
    for path in _manifest_paths(root):
        manifest = _read_json(path)
        previous_start = date.fromisoformat(str(manifest["desde"]))
        previous_end = date.fromisoformat(str(manifest["hasta"]))
        if (previous_start, previous_end) == (start, end):
            continue  # Reintento exacto: C3 deduplica y conserva historial.
        if start <= previous_end and previous_start <= end:
            raise ValueError(
                "La ventana se superpone con otra ya registrada; no se mezcla la cobertura"
            )


def _save_json_atomic(path: Path, content: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=".temporal_", delete=False
    ) as file:
        temporary = Path(file.name)
        json.dump(content, file, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


def _save_csv_atomic(
    root: Path, name: str, fields: tuple[str, ...], rows: list[dict[str, Any]]
) -> None:
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=root, prefix=".temporal_", delete=False
    ) as file:
        temp = Path(file.name)
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(temp, root / name)


def _post_rows(path: Path) -> Iterator[dict[str, Any]]:
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as file:
        for lineno, line in enumerate(file, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL inválido en {path}:{lineno}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"El registro en {path}:{lineno} no es un objeto")
            yield record


def post_did(record: dict[str, Any]) -> str:
    """DID del autor del post propio a partir de su URI AT; sin inferir por handle."""
    match = _DID_RE.match(str(record.get("id") or ""))
    return match.group(1) if match else ""


def rebuild_indices(root: Path, plan: ResearchPlan) -> dict[str, int]:
    """Regenera índices propios a partir de capturas conservadas, sin acceder a la red."""
    _validate_plan(plan)
    _root_guard(root, plan, create=False)
    coverage: list[dict[str, Any]] = []
    by_post: dict[str, dict[str, Any]] = {}
    did_handles: dict[str, set[str]] = defaultdict(set)
    profiles: list[dict[str, Any]] = []
    windows = 0
    for capture in _manifest_paths(root):
        entry = _read_json(capture)
        windows += 1
        start, end = str(entry["desde"]), str(entry["hasta"])
        name = f"{start}__{end}"
        post_rows = list(_post_rows(capture.parent / "posts.jsonl"))
        by_handle: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_did: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for post in post_rows:
            uri = str(post.get("id") or "")
            if not uri:
                raise ValueError(f"Post sin id en {capture.parent}")
            handle = str(post.get("autor_handle") or "").casefold().lstrip("@")
            did = post_did(post)
            by_handle[handle].append(post)
            if did:
                by_did[did].append(post)
            if did and handle:
                did_handles[did].add(handle)
            if uri not in by_post:
                by_post[uri] = {
                    "post_id": uri,
                    "autor_DID": did,
                    "autor_handle": handle,
                    "fecha_publicacion": post.get("fecha") or "",
                    "tipo": post.get("tipo") or "",
                    "url": post.get("url") or "",
                    "primera_ventana": start,
                    "ultima_ventana": end,
                    "_windows": {name},
                }
            else:
                by_post[uri]["_windows"].add(name)
                if start < by_post[uri]["primera_ventana"]:
                    by_post[uri]["primera_ventana"] = start
                if end > by_post[uri]["ultima_ventana"]:
                    by_post[uri]["ultima_ventana"] = end
            if any(
                post.get(key) is not None
                for key in ("autor_bio", "autor_seguidores", "autor_siguiendo", "autor_verificado")
            ):
                profiles.append(
                    {
                        "desde": start,
                        "hasta": end,
                        "fecha_captura_utc": entry.get("fecha_captura_utc", ""),
                        "autor_DID": did,
                        "autor_handle": handle,
                        "display": post.get("autor_display") or "",
                        "bio": post.get("autor_bio") or "",
                        "seguidores": post.get("autor_seguidores"),
                        "siguiendo": post.get("autor_siguiendo"),
                        "verificado": post.get("autor_verificado"),
                    }
                )
        source_entries = {
            str(item.get("seed", "")).casefold().lstrip("@"): item
            for item in entry.get("sources", [])
            if item.get("type") == "cuenta"
        }
        global_limit = bool(entry.get("limite_global_alcanzado"))
        for account in plan.accounts:
            handle = account.casefold().lstrip("@")
            source = source_entries.get(handle)
            items = (
                by_did.get(handle, []) if handle.startswith("did:") else by_handle.get(handle, [])
            )
            source_error = str(entry.get("status", "")) != "completed"
            if source is None:
                state = "sin_consultar"
            elif source_error:
                state = "parcial"
            elif source.get("scan_limit_reached") or global_limit:
                state = "limite_alcanzado"
            elif items:
                state = "con_posts_capturados"
            else:
                state = "sin_posts_capturados"
            coverage.append(
                {
                    "desde": start,
                    "hasta": end,
                    "cuenta_consultada": account,
                    "estado_captura": state,
                    "candidatos_examinados": int(source.get("examined", 0)) if source else 0,
                    "incorporados_en_intento": int(source.get("written", 0)) if source else 0,
                    "posts_en_corpus": len(items),
                    "limite_inspeccion": int(bool(source.get("scan_limit_reached")))
                    if source
                    else "",
                    "limite_global_alcanzado": int(global_limit),
                    "DID_observados": json.dumps(
                        sorted({post_did(p) for p in items if post_did(p)})
                    ),
                    "handles_observados": json.dumps(
                        sorted({str(p.get("autor_handle")) for p in items})
                    ),
                    "fecha_captura_utc": entry.get("fecha_captura_utc", ""),
                    "detalle_error": json.dumps(entry.get("warnings", []), ensure_ascii=False)
                    if source_error
                    else "",
                }
            )
    post_export: list[dict[str, Any]] = []
    identity_posts: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for post in by_post.values():
        windows_set = sorted(post.pop("_windows"))
        post["n_ventanas"] = len(windows_set)
        post["ventanas"] = json.dumps(windows_set)
        post_export.append(post)
        if post["autor_DID"]:
            identity_posts[post["autor_DID"]].append(post)
    identities = [
        {
            "autor_DID": did,
            "handles_observados": json.dumps(sorted(did_handles[did])),
            "primera_ventana": min(post["primera_ventana"] for post in posts),
            "ultima_ventana": max(post["ultima_ventana"] for post in posts),
            "n_posts": len(posts),
        }
        for did, posts in sorted(identity_posts.items())
    ]
    # Un perfil representa una observación en la captura. Evitar duplicar
    # snapshots cuando varios posts traen exactamente los mismos metadatos.
    unique_profiles = {tuple(str(row.get(key)) for key in _PROFILES): row for row in profiles}
    _save_csv_atomic(root, "cobertura.csv", _COVERAGE, coverage)
    _save_csv_atomic(
        root, "publicaciones.csv", _POSTS, sorted(post_export, key=lambda x: x["post_id"])
    )
    _save_csv_atomic(root, "identidades.csv", _IDENTITIES, identities)
    _save_csv_atomic(root, "perfiles_observados.csv", _PROFILES, list(unique_profiles.values()))
    return {
        "ventanas": windows,
        "posts_unicos": len(post_export),
        "identidades_DID": len(identities),
    }


def capture_window(
    plan: ResearchPlan,
    root: Path,
    start: date,
    end: date,
    *,
    executor: Callable[[ResearchPlan], dict[str, Any]] = execute,
) -> dict[str, Any]:
    """Ejecuta la adquisición existente y registra cobertura por cuenta y período."""
    candidate = window_plan(plan, root, start, end)
    _root_guard(root, plan, create=True)
    with _exclusive_lock(root):
        _check_overlap(root, start, end)
        result = executor(candidate)
        now = datetime.now(UTC).isoformat()
        window_dir = Path(candidate.output).parent
        sources = result.get("sources", [])
        _save_json_atomic(
            window_dir / "captura.json",
            {
                "version": VERSION,
                "desde": start.isoformat(),
                "hasta": end.isoformat(),
                "fecha_captura_utc": now,
                "status": result.get("status", "unknown"),
                "sources": sources,
                "warnings": result.get("warnings", []),
                "limite_global_alcanzado": any(
                    "Límite global" in str(warning) for warning in result.get("warnings", [])
                ),
                "informe_adquisicion": result.get("report_path", ""),
            },
        )
        with (root / "historial_capturas.jsonl").open("a", encoding="utf-8") as file:
            file.write(
                json.dumps(
                    {
                        "desde": start.isoformat(),
                        "hasta": end.isoformat(),
                        "fecha_captura_utc": now,
                        "status": result.get("status", "unknown"),
                        "informe_adquisicion": result.get("report_path", ""),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        indices = rebuild_indices(root, plan)
        return {**result, "indices": indices, "directorio": str(root.resolve())}
