"""C5: continuidad temporal, trazabilidad, identidades observadas y reanudación."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

import pytest

from emoparse.acquisition.post_record import PostRecord
from emoparse.acquisition.research_plan import ResearchPlan, accepts_post
from emoparse.acquisition.seguimiento import (
    capture_window,
    post_did,
    rebuild_indices,
    window_plan,
)


def _plan() -> ResearchPlan:
    return ResearchPlan.from_dict(
        {
            "version": "emoparse.corpus_plan.v1",
            "source": "bluesky",
            "output": "data/observaciones.jsonl",
            "accounts": ["alice.bsky.social", "bob.bsky.social"],
            "keywords": ["economía"],
            "limit": 10,
            "max_examined": 30,
        }
    )


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _fake_executor(plan: ResearchPlan) -> dict[str, object]:
    """Simula C3 sin hacer llamadas ni modificar otros archivos."""
    output = Path(plan.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if output.exists():
        existing = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    dates = (plan.start, plan.end)
    assert dates[0] is not None and dates[1] is not None
    data = [
        {
            "id": f"at://did:plc:alice/app.bsky.feed.post/{dates[0].isoformat()}",
            "autor_handle": "alice.bsky.social",
            "autor_display": "Alice",
            "texto": "Economía",
            "fecha": dates[0].isoformat() + "T10:00:00Z",
            "autor_bio": "Observación pública",
            "autor_seguidores": 0,
            "autor_siguiendo": 20,
            "autor_verificado": False,
        }
    ]
    existing_ids = {row["id"] for row in existing}
    added = [row for row in data if row["id"] not in existing_ids]
    with output.open("a", encoding="utf-8") as file:
        for row in added:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {
        "status": "completed",
        "sources": [
            {
                "type": "cuenta",
                "seed": "alice.bsky.social",
                "examined": 1,
                "written": len(added),
                "scan_limit_reached": False,
            },
            {
                "type": "cuenta",
                "seed": "bob.bsky.social",
                "examined": 0,
                "written": 0,
                "scan_limit_reached": False,
            },
        ],
        "warnings": [],
        "report_path": str(output) + ".informe.json",
    }


def test_requiere_bsky_y_cuentas(tmp_path: Path) -> None:
    plan = _plan().to_dict()
    plan["accounts"] = []
    plan["keywords"] = ["economía"]
    with pytest.raises(ValueError, match="cuentas explícitas"):
        window_plan(ResearchPlan.from_dict(plan), tmp_path, date(2026, 11, 1), date(2026, 11, 7))


def test_no_crea_datos_en_dry_plan(tmp_path: Path) -> None:
    root = tmp_path / "seguimiento"
    result = window_plan(_plan(), root, date(2026, 11, 1), date(2026, 11, 7))
    assert result.output.endswith("2026-11-01__2026-11-07/posts.jsonl")
    assert not root.exists()


def test_dos_ventanas_y_cobertura_sin_inferir_actividad_cero(tmp_path: Path) -> None:
    root = tmp_path / "seguimiento"
    one = capture_window(
        _plan(), root, date(2026, 11, 1), date(2026, 11, 2), executor=_fake_executor
    )
    two = capture_window(
        _plan(), root, date(2026, 11, 3), date(2026, 11, 4), executor=_fake_executor
    )
    assert one["indices"]["ventanas"] == 1
    assert two["indices"]["posts_unicos"] == 2
    coverage = _read_csv(root / "cobertura.csv")
    assert len(coverage) == 4
    assert {row["estado_captura"] for row in coverage} == {
        "con_posts_capturados",
        "sin_posts_capturados",
    }
    assert sum(int(row["posts_en_corpus"]) for row in coverage) == 2
    assert not any(row["estado_captura"] == "sin_actividad" for row in coverage)
    identities = _read_csv(root / "identidades.csv")
    assert identities[0]["autor_DID"] == "did:plc:alice"
    assert identities[0]["n_posts"] == "2"
    profiles = _read_csv(root / "perfiles_observados.csv")
    assert len(profiles) == 2  # una observación de perfil por captura
    assert profiles[0]["seguidores"] == "0" and profiles[0]["verificado"] == "False"


def test_repetir_ventana_no_duplica_posts(tmp_path: Path) -> None:
    root = tmp_path / "seguimiento"
    start, end = date(2026, 11, 1), date(2026, 11, 2)
    capture_window(_plan(), root, start, end, executor=_fake_executor)
    capture_window(_plan(), root, start, end, executor=_fake_executor)
    assert len(_read_csv(root / "publicaciones.csv")) == 1
    assert len(_read_csv(root / "cobertura.csv")) == 2
    assert len((root / "historial_capturas.jsonl").read_text().splitlines()) == 2


def test_ventanas_solapadas_rechazadas_sin_tocar_datos(tmp_path: Path) -> None:
    root = tmp_path / "seguimiento"
    capture_window(_plan(), root, date(2026, 11, 1), date(2026, 11, 4), executor=_fake_executor)
    before = (root / "publicaciones.csv").read_bytes()
    with pytest.raises(ValueError, match="superpone"):
        capture_window(_plan(), root, date(2026, 11, 4), date(2026, 11, 7), executor=_fake_executor)
    assert (root / "publicaciones.csv").read_bytes() == before


def test_no_mezcla_planes_incompatibles(tmp_path: Path) -> None:
    root = tmp_path / "seguimiento"
    capture_window(_plan(), root, date(2026, 11, 1), date(2026, 11, 2), executor=_fake_executor)
    altered = _plan().to_dict()
    altered["keywords"] = ["salud"]
    with pytest.raises(ValueError, match="otros criterios"):
        capture_window(
            ResearchPlan.from_dict(altered),
            root,
            date(2026, 11, 3),
            date(2026, 11, 4),
            executor=_fake_executor,
        )


def test_reindex_sin_red_y_did_invalido(tmp_path: Path) -> None:
    root = tmp_path / "seguimiento"
    capture_window(_plan(), root, date(2026, 11, 1), date(2026, 11, 2), executor=_fake_executor)
    assert post_did({"id": "https://ejemplo.test/post/12"}) == ""
    assert post_did({"id": "at://did:plc:abc/app.bsky.feed.post/xyz"}) == "did:plc:abc"
    assert rebuild_indices(root, _plan())["posts_unicos"] == 1
    assert not (root / ".seguimiento.lock").exists()


def test_registra_error_sin_cero_actividad(tmp_path: Path) -> None:
    def broken(plan: ResearchPlan) -> dict[str, object]:
        return {"status": "partial_error", "sources": [], "warnings": ["No respondió la API"]}

    root = tmp_path / "seguimiento"
    capture_window(_plan(), root, date(2026, 11, 1), date(2026, 11, 2), executor=broken)
    rows = _read_csv(root / "cobertura.csv")
    assert len(rows) == 2
    assert all(r["estado_captura"] == "sin_consultar" for r in rows)
    assert all(r["detalle_error"] for r in rows)


def test_identidad_did_permanece_si_cambia_handle(tmp_path: Path) -> None:
    data = _plan().to_dict()
    data["accounts"] = ["did:plc:alice"]
    plan = ResearchPlan.from_dict(data)
    post = PostRecord(
        id="at://did:plc:alice/app.bsky.feed.post/123",
        plataforma="bluesky",
        autor_handle="alias-nuevo.bsky.social",
        texto="Economía",
        fecha="2026-11-03",
    )
    other = PostRecord(
        id="at://did:plc:otra/app.bsky.feed.post/123",
        plataforma="bluesky",
        autor_handle="alias-nuevo.bsky.social",
        texto="Economía",
        fecha="2026-11-03",
    )
    assert accepts_post(plan, post)[0]
    assert not accepts_post(plan, other)[0]
    assert not tmp_path.exists() or not list(tmp_path.iterdir())


def test_captura_de_cuenta_por_did_aun_si_cambia_el_handle(tmp_path: Path) -> None:
    data = _plan().to_dict()
    data["accounts"] = ["did:plc:alice"]
    plan = ResearchPlan.from_dict(data)

    def capture_by_did(period: ResearchPlan) -> dict[str, object]:
        output = Path(period.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        post = {
            "id": "at://did:plc:alice/app.bsky.feed.post/20261103",
            "autor_handle": "nuevo-handle.bsky.social",
            "fecha": "2026-11-03T12:00:00Z",
            "texto": "economía",
        }
        output.write_text(json.dumps(post) + "\n", encoding="utf-8")
        return {
            "status": "completed",
            "sources": [
                {
                    "type": "cuenta",
                    "seed": "did:plc:alice",
                    "examined": 1,
                    "written": 1,
                    "scan_limit_reached": False,
                }
            ],
            "warnings": [],
        }

    root = tmp_path / "seguimiento"
    capture_window(plan, root, date(2026, 11, 3), date(2026, 11, 4), executor=capture_by_did)
    coverage = _read_csv(root / "cobertura.csv")
    assert coverage[0]["cuenta_consultada"] == "did:plc:alice"
    assert coverage[0]["posts_en_corpus"] == "1"
    assert json.loads(coverage[0]["handles_observados"]) == ["nuevo-handle.bsky.social"]
