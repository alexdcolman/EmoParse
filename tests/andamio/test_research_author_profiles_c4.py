"""C4: datos públicos de autor sobreviven al recorrido JSONL → SQLite."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from emoparse.inputs.posts_loader import load_posts
from emoparse.pipeline.runner import PipelineRunner
from emoparse.storage.db import Database
from emoparse.storage.models import RunContext
from emoparse.storage.posts import PostsRepository
from emoparse.storage.runs import RunsRepository


def _bundle(tmp_path: Path, rows: list[dict[str, object]]):
    path = tmp_path / "posts.jsonl"
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8"
    )
    return load_posts(path)


def test_perfiles_se_recuperan_desde_jsonl(tmp_path: Path) -> None:
    bundle = _bundle(
        tmp_path,
        [
            {
                "id": "a",
                "autor_handle": "cuenta.bsky.social",
                "texto": "Un post",
                "autor_display": "Cuenta",
                "autor_bio": "Cuenta de noticias",
                "autor_seguidores": 127,
                "autor_siguiendo": 0,
                "autor_verificado": False,
            },
            {"id": "b", "autor_handle": "cuenta.bsky.social", "texto": "Otro post"},
        ],
    )
    assert bundle.posts.loc[0, "autor_bio"] == "Cuenta de noticias"
    author = bundle.autores.iloc[0]
    assert author["bio"] == "Cuenta de noticias"
    assert author["seguidores"] == 127
    assert author["siguiendo"] == 0
    assert author["verificado"] == 0
    assert author["n_posts"] == 2


def test_faltantes_no_se_convierten_en_valores_inventados(tmp_path: Path) -> None:
    bundle = _bundle(tmp_path, [{"id": "c", "autor_handle": "otra.bsky.social", "texto": "Hola"}])
    author = bundle.autores.iloc[0]
    assert author["bio"] is None
    assert author["seguidores"] is None
    assert author["siguiendo"] is None
    assert author["verificado"] is None


def test_conservacion_en_sqlite_sin_migracion(tmp_path: Path) -> None:
    bundle = _bundle(
        tmp_path,
        [
            {
                "id": "p",
                "plataforma": "bluesky",
                "autor_handle": "identidad.bsky.social",
                "texto": "Test",
                "autor_bio": "Organización pública",
                "autor_seguidores": 42,
                "autor_siguiendo": 8,
                "autor_verificado": True,
            }
        ],
    )
    db = Database(tmp_path / "db.sqlite")
    try:
        RunsRepository(db).bootstrap(RunContext(run_id="profile_c4"))
        posts = PostsRepository(db)
        # Se prueba el método real que conecta el loader con el repositorio.
        runner = SimpleNamespace(_p_repo=posts, _h_repo=None)
        PipelineRunner.ingest_posts(runner, bundle)
        stored = posts.get_autor("identidad.bsky.social")
        assert stored is not None
        assert stored["bio"] == "Organización pública"
        assert stored["seguidores"] == 42
        assert stored["siguiendo"] == 8
        assert stored["verificado"] == 1
    finally:
        db.close_thread_connection()


def test_matriz_investigacion_expone_perfil_sin_alterar_sqlite(tmp_path: Path) -> None:
    from emoparse.analysis.investigacion import analizar

    db = Database(tmp_path / "run.sqlite")
    try:
        RunsRepository(db).bootstrap(RunContext(run_id="prueba_perfil"))
        PostsRepository(db).upsert_autores(
            [
                {
                    "plataforma": "bluesky",
                    "handle": "publica.bsky.social",
                    "bio": "Cuenta pública",
                    "seguidores": 100,
                    "siguiendo": 30,
                    "verificado": 0,
                }
            ]
        )
    finally:
        db.close_thread_connection()
    matrices = analizar(tmp_path / "run.sqlite", genero="tuit")
    assert len(matrices["perfiles_publicos"]) == 1
    assert matrices["perfiles_publicos"][0]["bio"] == "Cuenta pública"
    assert matrices["perfiles_publicos"][0]["verificado"] == 0
