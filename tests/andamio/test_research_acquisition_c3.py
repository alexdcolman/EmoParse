"""Contratos focales del constructor de corpus C3, sin acceso a red."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from emoparse.acquisition.base import DiscursoRecord
from emoparse.acquisition.post_record import PostRecord
from emoparse.acquisition.research_plan import (
    PLAN_VERSION,
    ResearchPlan,
    accepts_article,
    accepts_post,
    execute,
    matches,
)


def _plan(source: str, tmp_path: Path, **updates: object) -> ResearchPlan:
    options: dict[str, object] = {
        "version": PLAN_VERSION,
        "source": source,
        "output": str(tmp_path / ("p.jsonl" if source == "bluesky" else "a.csv")),
        "limit": 6,
        "max_examined": 20,
        "accounts": ["uno.bsky.social", "dos.bsky.social"] if source == "bluesky" else [],
        "sections": ["economia"] if source == "pagina12" else [],
    }
    options.update(updates)
    return ResearchPlan.from_dict(options)


def _post(idx: int, author: str, text: str, date: str = "2026-10-12") -> PostRecord:
    return PostRecord(
        id=f"at://p/{idx}",
        plataforma="bluesky",
        autor_handle=author,
        texto=text,
        fecha=date,
        lang="es",
    )


class FakePosts:
    def __init__(self, posts: list[PostRecord]):
        self.posts = posts

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def fetch_user(self, handle, **_):
        return (p for p in self.posts if p.autor_handle == handle)

    def search(self, query, **_):
        return (p for p in self.posts if query.casefold().strip('"') in p.texto.casefold())


class FakeArticles:
    def __init__(self, docs):
        self.docs = docs

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def list_discursos(self, **_):
        return iter(self.docs)

    def fetch_discurso(self, url):
        return self.docs[url]

    def accepts_record(self, _):
        return True

    def counts_toward_max(self, _):
        return True


def test_bad_plan_rejected_before_io(tmp_path):
    with pytest.raises(ValueError, match="Bluesky requiere"):
        _plan("bluesky", tmp_path, accounts=[])
    with pytest.raises(ValueError, match="from no puede"):
        _plan("pagina12", tmp_path, **{"from": "2026-11-01", "to": "2026-10-01"})
    with pytest.raises(ValueError, match="desconocida"):
        _plan("pagina12", tmp_path, sections=["inventada"])
    with pytest.raises(ValueError, match="Página/12 no admite"):
        _plan("pagina12", tmp_path, accounts=["persona"])


def test_keywords_phrases_and_hashtags_are_distinct(tmp_path):
    plan = _plan(
        "bluesky", tmp_path, keywords=["paro"], phrases=["paz social"], hashtags=["#salud"]
    )
    ok, found = matches(plan, "Paro, PAZ social y #SALUD pública")
    assert ok and len(found) == 3
    assert not matches(plan, "amparo de la paz socialistas")[0]
    assert matches(plan, "paro")[0]


def test_match_all_requires_every_selector(tmp_path):
    plan = _plan("bluesky", tmp_path, keywords=["salud", "trabajo"], match="all")
    assert matches(plan, "Salud y TRABAJO")[0]
    assert not matches(plan, "Solo salud")[0]


def test_strict_dates_account_and_lang(tmp_path):
    plan = _plan("bluesky", tmp_path, **{"from": "2026-10-01", "to": "2026-10-31", "lang": "es"})
    assert accepts_post(plan, _post(1, "uno.bsky.social", "Hola"))[0]
    assert not accepts_post(plan, _post(2, "tercero.bsky.social", "Hola"))[0]
    assert not accepts_post(plan, _post(3, "uno.bsky.social", "Hola", "2026-09-30"))[0]
    assert not accepts_post(plan, _post(4, "uno.bsky.social", "Hola", ""))[0]


def test_articles_title_vs_body(tmp_path):
    article = DiscursoRecord(
        "01",
        "https://p12/a",
        "Reformas económicas",
        "2026-10-02",
        "La discusión se concentra en los salarios",
        "pagina12",
    )
    title = _plan("pagina12", tmp_path, keywords=["reformas"], text_field="title")
    body = _plan("pagina12", tmp_path, keywords=["reformas"], text_field="body")
    assert accepts_article(title, article)[0]
    assert not accepts_article(body, article)[0]


def test_posts_multiple_accounts_balanced_and_report(tmp_path):
    posts = [*_posts("uno.bsky.social", 1, 5), *_posts("dos.bsky.social", 11, 5)]
    plan = _plan("bluesky", tmp_path, limit=6)
    summary = execute(plan, posts_adapter=FakePosts(posts))
    assert summary["status"] == "completed"
    assert summary["written"] == 6
    assert [s["written"] for s in summary["sources"]] == [3, 3]
    output = Path(plan.output)
    assert len(output.read_text(encoding="utf-8").splitlines()) == 6
    assert len(summary["selection"]) == 6
    assert Path(summary["report_path"]).is_file()
    second = execute(plan, posts_adapter=FakePosts(posts))
    assert second["written"] == 0
    assert len(output.read_text(encoding="utf-8").splitlines()) == 6


def _posts(author, start, n):
    return [_post(start + i, author, f"Publicación {i}") for i in range(n)]


def test_posts_search_and_filtered_plan(tmp_path):
    plan = _plan(
        "bluesky",
        tmp_path,
        accounts=[],
        keywords=["energía"],
        **{"from": "2026-10-01", "to": "2026-10-31"},
    )
    posts = [
        _post(1, "c.bsky.social", "Energía renovable"),
        _post(2, "d.bsky.social", "energía", "2026-09-01"),
    ]
    summary = execute(plan, posts_adapter=FakePosts(posts))
    assert summary["written"] == 1
    assert summary["filtered"] == 1


def test_articles_filtered_and_no_overwrite(tmp_path):
    docs = {
        f"https://p12/{i}": DiscursoRecord(
            str(i),
            f"https://p12/{i}",
            "Economía y salario" if i % 2 else "Otros",
            "2026-11-01",
            "Texto de la noticia",
            "pagina12",
        )
        for i in range(5)
    }
    plan = _plan("pagina12", tmp_path, keywords=["salario"], text_field="title")
    result = execute(plan, article_adapter=FakeArticles(docs))
    assert result["written"] == 2
    assert len(result["selection"]) == 2
    again = execute(plan, article_adapter=FakeArticles(docs))
    assert again["written"] == 0


def test_plan_roundtrip_has_stable_fingerprint(tmp_path):
    plan = _plan("bluesky", tmp_path, keywords=["salud"])
    saved = tmp_path / "plan.json"
    saved.write_text(json.dumps(plan.to_dict()), encoding="utf-8")
    assert ResearchPlan.load(saved).fingerprint() == plan.fingerprint()


def test_existing_foreign_output_rejected(tmp_path):
    plan = _plan("bluesky", tmp_path)
    Path(plan.output).write_text("material anterior", encoding="utf-8")
    with pytest.raises(ValueError, match="otro archivo"):
        execute(plan, posts_adapter=FakePosts([]))
    assert Path(plan.output).read_text(encoding="utf-8") == "material anterior"


def test_change_of_plan_cannot_mix_corpora(tmp_path):
    plan = _plan("bluesky", tmp_path)
    first = execute(plan, posts_adapter=FakePosts([_post(1, "uno.bsky.social", "hola")]))
    assert first["written"] == 1
    another = _plan("bluesky", tmp_path, keywords=["otra"])
    with pytest.raises(ValueError, match="otro plan"):
        execute(another, posts_adapter=FakePosts([]))


def test_source_failure_is_recorded_without_discarding_previous_data(tmp_path):
    class Partial(FakePosts):
        def fetch_user(self, handle, **kw):
            if handle.startswith("dos"):
                raise RuntimeError("API interrumpida")
            return super().fetch_user(handle, **kw)

    plan = _plan("bluesky", tmp_path)
    summary = execute(plan, posts_adapter=Partial([_post(1, "uno.bsky.social", "hola")]))
    assert summary["status"] == "partial_error"
    assert summary["written"] == 1
    assert "API interrumpida" in json.dumps(summary)
    assert Path(summary["report_path"]).is_file()


def test_reruns_preserve_per_account_quota(tmp_path):
    plan = _plan("bluesky", tmp_path, limit=6)
    first = execute(plan, posts_adapter=FakePosts(_posts("uno.bsky.social", 1, 5)))
    assert first["written"] == 3
    second = execute(
        plan,
        posts_adapter=FakePosts(
            [*_posts("uno.bsky.social", 1, 5), *_posts("dos.bsky.social", 11, 5)]
        ),
    )
    assert second["written"] == 3
    assert [s["written"] for s in second["sources"]] == [0, 3]
    assert len(Path(plan.output).read_text(encoding="utf-8").splitlines()) == 6
    selection = Path(plan.output + ".selection.jsonl")
    assert len(selection.read_text(encoding="utf-8").splitlines()) == 6
