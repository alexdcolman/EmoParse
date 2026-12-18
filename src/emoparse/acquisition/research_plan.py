"""Adquisición de corpus definidos por investigadoras: planes reproducibles.

No modifica el pipeline de análisis, ni agrega etapas o llamadas LLM. La
búsqueda remota descubre candidatos; el filtro local decide su inclusión.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from math import ceil
from pathlib import Path
from typing import Any

from emoparse.acquisition.base import DiscursoRecord
from emoparse.acquisition.post_record import PostRecord

PLAN_VERSION = "emoparse.corpus_plan.v1"
_ALLOWED_SECTIONS = frozenset(
    {
        "el-pais",
        "economia",
        "sociedad",
        "el-mundo",
        "deportes",
        "cultura",
        "universidad",
        "ciencia",
        "psicologia",
        "ajedrez",
        "la-ventana",
        "dialogos",
        "hoy",
        "plastica",
        "cartas-de-lectores",
    }
)


def _unique_strings(raw: Any, name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or any(not isinstance(x, str) for x in raw):
        raise ValueError(f"{name} debe ser una lista de textos")
    result: list[str] = []
    for item in raw:
        value = item.strip()
        if value and value.casefold() not in {x.casefold() for x in result}:
            result.append(value)
    return tuple(result)


def _optional_date(raw: Any, name: str) -> date | None:
    if raw in (None, ""):
        return None
    if not isinstance(raw, str):
        raise ValueError(f"{name} requiere una fecha AAAA-MM-DD")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{name} requiere una fecha AAAA-MM-DD válida") from exc


def _positive_int(raw: Any, name: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        raise ValueError(f"{name} debe ser un entero mayor que cero")
    return raw


@dataclass(frozen=True)
class ResearchPlan:
    """Un corpus con filtros explícitos; sin claves ni credenciales."""

    version: str
    source: str
    output: str
    start: date | None
    end: date | None
    limit: int
    max_examined: int
    max_per_seed: int | None
    accounts: tuple[str, ...]
    keywords: tuple[str, ...]
    phrases: tuple[str, ...]
    hashtags: tuple[str, ...]
    sections: tuple[str, ...]
    subtypes: tuple[str, ...]
    text_field: str
    match: str
    lang: str | None
    include_reposts: bool
    with_author_profile: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ResearchPlan:
        if not isinstance(data, dict) or data.get("version") != PLAN_VERSION:
            raise ValueError(f"version debe ser {PLAN_VERSION}")
        source = data.get("source")
        if source not in ("bluesky", "pagina12"):
            raise ValueError("source admite bluesky o pagina12")
        output = data.get("output")
        if not isinstance(output, str) or not output.strip():
            raise ValueError("output debe indicar un archivo de salida")
        suffix = ".jsonl" if source == "bluesky" else ".csv"
        if Path(output).suffix.lower() != suffix:
            raise ValueError(f"La salida de {source} debe terminar en {suffix}")
        start, end = _optional_date(data.get("from"), "from"), _optional_date(data.get("to"), "to")
        if start and end and start > end:
            raise ValueError("from no puede ser posterior a to")
        accounts = _unique_strings(data.get("accounts"), "accounts")
        keywords = _unique_strings(data.get("keywords"), "keywords")
        phrases = _unique_strings(data.get("phrases"), "phrases")
        hashtags = _unique_strings(data.get("hashtags"), "hashtags")
        sections = _unique_strings(data.get("sections"), "sections")
        subtypes = _unique_strings(data.get("subtypes"), "subtypes")
        if source == "bluesky":
            if not (accounts or keywords or phrases or hashtags):
                raise ValueError("Bluesky requiere cuentas o criterios de búsqueda")
            if sections or subtypes:
                raise ValueError("Las secciones y subtipos son exclusivos de Página/12")
        else:
            if accounts or hashtags:
                raise ValueError("Página/12 no admite cuentas ni hashtags en este plan")
            if sections and any(x not in _ALLOWED_SECTIONS for x in sections):
                raise ValueError("Sección de Página/12 desconocida")
            if any(x not in ("static", "lbp_article") for x in subtypes):
                raise ValueError("Subtipo de artículo desconocido")
        text_field = data.get("text_field", "either")
        if text_field not in ("title", "body", "either"):
            raise ValueError("text_field admite title, body o either")
        match = data.get("match", "any")
        if match not in ("any", "all"):
            raise ValueError("match admite any o all")
        language = data.get("lang")
        if language is not None and (
            not isinstance(language, str) or not re.fullmatch(r"[a-z]{2,3}", language)
        ):
            raise ValueError("lang debe ser un código de idioma de 2 o 3 letras")
        if source == "pagina12" and language is not None:
            raise ValueError("lang no está disponible para Página/12 en esta primera versión")
        for flag in ("include_reposts", "with_author_profile"):
            if flag in data and not isinstance(data[flag], bool):
                raise ValueError(f"{flag} debe ser booleano")
        if source != "bluesky" and (data.get("include_reposts") or data.get("with_author_profile")):
            raise ValueError("Los filtros de reposts y perfil son exclusivos de Bluesky")
        return cls(
            version=PLAN_VERSION,
            source=source,
            output=output.strip(),
            start=start,
            end=end,
            limit=_positive_int(data.get("limit", 100), "limit"),
            max_examined=_positive_int(data.get("max_examined", 500), "max_examined"),
            max_per_seed=(
                _positive_int(data["max_per_seed"], "max_per_seed")
                if data.get("max_per_seed") is not None
                else None
            ),
            accounts=tuple(x.lstrip("@") for x in accounts),
            keywords=keywords,
            phrases=phrases,
            hashtags=tuple("#" + x.lstrip("#") for x in hashtags),
            sections=sections,
            subtypes=subtypes,
            text_field=text_field,
            match=match,
            lang=language,
            include_reposts=data.get("include_reposts", False),
            with_author_profile=data.get("with_author_profile", False),
        )

    @classmethod
    def load(cls, path: Path | str) -> ResearchPlan:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("El plan debe ser un objeto JSON")
        return cls.from_dict(value)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "source": self.source,
            "output": self.output,
            "from": self.start.isoformat() if self.start else None,
            "to": self.end.isoformat() if self.end else None,
            "limit": self.limit,
            "max_examined": self.max_examined,
            "max_per_seed": self.max_per_seed,
            "accounts": list(self.accounts),
            "keywords": list(self.keywords),
            "phrases": list(self.phrases),
            "hashtags": list(self.hashtags),
            "sections": list(self.sections),
            "subtypes": list(self.subtypes),
            "text_field": self.text_field,
            "match": self.match,
            "lang": self.lang,
            "include_reposts": self.include_reposts,
            "with_author_profile": self.with_author_profile,
        }

    def fingerprint(self) -> str:
        content = json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    @property
    def has_text_filter(self) -> bool:
        return bool(self.keywords or self.phrases or self.hashtags)


def matching_terms(plan: ResearchPlan, text: str) -> list[str]:
    """Coincidencias observables: palabra completa, frase contigua, hashtag."""
    if not plan.has_text_filter:
        return []
    text_folded = " ".join(text.casefold().split())
    matched: list[str] = []
    for word in plan.keywords:
        if re.search(rf"(?<!\w){re.escape(word.casefold())}(?!\w)", text_folded):
            matched.append("palabra:" + word)
    for phrase in plan.phrases:
        phrase_folded = " ".join(phrase.casefold().split())
        if re.search(rf"(?<!\w){re.escape(phrase_folded)}(?!\w)", text_folded):
            matched.append("frase:" + phrase)
    for tag in plan.hashtags:
        if re.search(rf"(?<!\w){re.escape(tag.casefold())}(?!\w)", text_folded):
            matched.append("hashtag:" + tag)
    return matched


def matches(plan: ResearchPlan, text: str) -> tuple[bool, list[str]]:
    found = matching_terms(plan, text)
    if not plan.has_text_filter:
        return True, found
    total = len(plan.keywords) + len(plan.phrases) + len(plan.hashtags)
    return (bool(found) if plan.match == "any" else len(found) == total), found


def in_period(plan: ResearchPlan, raw: str | None) -> bool:
    if not (plan.start or plan.end):
        return True
    if not raw:
        return False  # período estricto: fecha ausente no se acepta silenciosamente
    try:
        parsed = date.fromisoformat(raw[:10])
    except ValueError:
        return False
    return not ((plan.start and parsed < plan.start) or (plan.end and parsed > plan.end))


def accepts_post(plan: ResearchPlan, post: PostRecord) -> tuple[bool, list[str]]:
    if not in_period(plan, post.fecha):
        return False, []
    if plan.lang and post.lang != plan.lang:
        return False, []
    if not plan.include_reposts and post.tipo == "repost":
        return False, []
    if plan.accounts:
        # La API admite handles o DIDs como actor. Para una cuenta seleccionada
        # por DID, comprobar el autor indicado por la URI AT del post.
        handle = post.autor_handle.casefold().lstrip("@")
        accepted = any(
            post.id.startswith(f"at://{account}/")
            if account.startswith("did:")
            else handle == account.casefold().lstrip("@")
            for account in plan.accounts
        )
        if not accepted:
            return False, []
    return matches(plan, post.texto)


def accepts_article(plan: ResearchPlan, record: DiscursoRecord) -> tuple[bool, list[str]]:
    if not in_period(plan, record.fecha):
        return False, []
    fields = {
        "title": record.titulo,
        "body": record.contenido,
        "either": record.titulo + "\n" + record.contenido,
    }
    return matches(plan, fields[plan.text_field])


def _query_seeds(plan: ResearchPlan) -> Iterable[tuple[str, str]]:
    if plan.accounts:
        for account in plan.accounts:
            yield "cuenta", account
    else:
        for word in plan.keywords:
            yield "busqueda", word
        for phrase in plan.phrases:
            yield "busqueda", '"' + phrase.replace('"', "") + '"'
        for tag in plan.hashtags:
            yield "busqueda", tag


def execute(
    plan: ResearchPlan, *, posts_adapter: Any = None, article_adapter: Any = None
) -> dict[str, Any]:
    """Adquiere un corpus con las fuentes reales o dobles de prueba.

    El informe se escribe aun si falla una fuente, para evitar aparentar una
    muestra completa. No altera SQLite ni incorpora ninguna etapa LLM.
    """
    from emoparse.acquisition import CsvAppender, JsonlAppender, get_post_source, get_source

    output = Path(plan.output).expanduser().resolve()
    if output.is_dir():
        raise ValueError("output debe ser un archivo, no un directorio")
    _guard_output(plan, output)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "plan": plan.to_dict(),
        "fingerprint": plan.fingerprint(),
        "created_utc": datetime.now(UTC).isoformat(),
        "status": "completed",
        "written": 0,
        "existing": 0,
        "examined": 0,
        "filtered": 0,
        "duplicates": 0,
        "sources": [],
        "warnings": [],
        "selection": [],
        "coverage": "No exhaustiva: depende del descubrimiento y los límites de la fuente",
    }
    if plan.source == "bluesky":
        adapter = posts_adapter if posts_adapter is not None else get_post_source("bluesky")
    else:
        adapter = (
            article_adapter
            if article_adapter is not None
            else get_source(
                "pagina12",
                sections=plan.sections or None,
                subtypes=plan.subtypes or None,
            )
        )
    try:
        if plan.source == "bluesky":
            _execute_posts(plan, adapter, output, summary, JsonlAppender)
        else:
            _execute_articles(plan, adapter, output, summary, CsvAppender)
    except KeyboardInterrupt:
        summary["status"] = "interrupted"
        summary["warnings"].append("Ejecución interrumpida; salida parcial conservada")
    except Exception as exc:
        summary["status"] = "partial_error"
        summary["warnings"].append(f"Error de adquisición: {type(exc).__name__}: {exc}")
    finally:
        # Un nombre único preserva el histórico de ejecuciones, incluidas reanudaciones.
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        report = output.with_name(output.name + f".adquisicion_{stamp}.json")
        summary["report_path"] = str(report)
        report.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def _execute_posts(
    plan: ResearchPlan, adapter: Any, output: Path, summary: dict[str, Any], appender_cls: Any
) -> None:
    from emoparse.acquisition.author_enrichment import AuthorEnricher

    enricher = AuthorEnricher(adapter) if plan.with_author_profile else None
    seeds = list(_query_seeds(plan))
    per_seed = plan.max_per_seed or ceil(plan.limit / len(seeds))
    provenance = output.with_name(output.name + ".selection.jsonl")
    previous_per_seed = _selection_counts(provenance)
    with (
        adapter,
        appender_cls(output) as appender,
        provenance.open("a", encoding="utf-8") as selection_file,
    ):
        existing = len(appender)
        summary["existing"] = existing
        if existing >= plan.limit:
            summary["warnings"].append("El corpus ya alcanzó el límite total; sin nuevas descargas")
            return
        for kind, seed in seeds:
            scanned = 0
            total_seed = previous_per_seed.get((kind, seed), 0)
            written = 0
            iterator = (
                adapter.fetch_user(seed, max_items=None, from_date=plan.start, to_date=plan.end)
                if kind == "cuenta"
                else adapter.search(
                    seed, max_items=None, from_date=plan.start, to_date=plan.end, lang=plan.lang
                )
            )
            try:
                for post in iterator:
                    if (
                        existing + summary["written"] >= plan.limit
                        or total_seed + written >= per_seed
                    ):
                        break
                    if scanned >= plan.max_examined:
                        break
                    scanned += 1
                    summary["examined"] += 1
                    allowed, terms = accepts_post(plan, post)
                    if not allowed:
                        summary["filtered"] += 1
                        continue
                    if appender.has_id(post.id):
                        summary["duplicates"] += 1
                        continue
                    if enricher is not None:
                        post = enricher.apply(post)
                    appender.append(post)
                    summary["written"] += 1
                    event = {"id": post.id, "seed_type": kind, "seed": seed, "matched_terms": terms}
                    summary["selection"].append(event)
                    selection_file.write(json.dumps(event, ensure_ascii=False) + "\n")
                    selection_file.flush()
                    written += 1
            except Exception as exc:
                summary["status"] = "partial_error"
                summary["warnings"].append(f"{kind} {seed}: {type(exc).__name__}: {exc}")
            summary["sources"].append(
                {
                    "type": kind,
                    "seed": seed,
                    "examined": scanned,
                    "written": written,
                    "previous": total_seed,
                    "capture_limit": per_seed,
                    "scan_limit_reached": scanned >= plan.max_examined,
                }
            )
            if scanned >= plan.max_examined:
                summary["warnings"].append(f"Límite de inspección alcanzado para {kind} {seed}")
            if existing + summary["written"] >= plan.limit:
                summary["warnings"].append(
                    "Límite global alcanzado; pueden quedar fuentes sin examinar"
                )
                break


def _execute_articles(
    plan: ResearchPlan, adapter: Any, output: Path, summary: dict[str, Any], appender_cls: Any
) -> None:
    scanned = 0
    provenance = output.with_name(output.name + ".selection.jsonl")
    with (
        adapter,
        appender_cls(output) as appender,
        provenance.open("a", encoding="utf-8") as selection_file,
    ):
        # El límite es sobre el corpus completo, no sobre cada reejecución.
        existing = _existing_article_count(output)
        summary["existing"] = existing
        if existing >= plan.limit:
            summary["warnings"].append("El corpus ya alcanzó el límite total; sin nuevas descargas")
            return
        try:
            urls = adapter.list_discursos(from_date=plan.start, to_date=plan.end)
            for url in urls:
                if existing + summary["written"] >= plan.limit or scanned >= plan.max_examined:
                    break
                scanned += 1
                summary["examined"] += 1
                if appender.has_url(url):
                    summary["duplicates"] += 1
                    continue
                try:
                    item = adapter.fetch_discurso(url)
                except Exception as exc:
                    summary["status"] = "partial_error"
                    summary["warnings"].append(f"URL {url}: {type(exc).__name__}: {exc}")
                    continue
                if item is None or not adapter.accepts_record(item):
                    summary["filtered"] += 1
                    continue
                if not adapter.counts_toward_max(item):
                    summary["filtered"] += 1
                    continue
                allowed, terms = accepts_article(plan, item)
                if not allowed:
                    summary["filtered"] += 1
                    continue
                appender.append(item)
                summary["written"] += 1
                event = {
                    "id": item.url,
                    "seed_type": "rss",
                    "seed": list(plan.sections),
                    "matched_terms": terms,
                }
                summary["selection"].append(event)
                selection_file.write(json.dumps(event, ensure_ascii=False) + "\n")
                selection_file.flush()
        except Exception as exc:
            summary["status"] = "partial_error"
            summary["warnings"].append(f"Descubrimiento: {type(exc).__name__}: {exc}")
    summary["sources"].append(
        {
            "type": "secciones",
            "seed": list(plan.sections),
            "examined": scanned,
            "written": summary["written"],
            "scan_limit_reached": scanned >= plan.max_examined,
        }
    )
    if scanned >= plan.max_examined:
        summary["warnings"].append("Límite de URLs examinadas alcanzado")
    if summary["existing"] + summary["written"] >= plan.limit:
        summary["warnings"].append("Límite global de artículos alcanzado")


def _existing_article_count(path: Path) -> int:
    """Cuenta registros ya incorporados antes de reanudar el mismo corpus."""
    if not path.is_file():
        return 0
    from emoparse.acquisition.persist import _ensure_large_csv_fields

    _ensure_large_csv_fields()
    with path.open(encoding="utf-8-sig", newline="") as file:
        return sum(1 for row in csv.DictReader(file) if row.get("url"))


def _guard_output(plan: ResearchPlan, output: Path) -> None:
    """Impide mezclar dos muestras definidas por planes diferentes."""
    lock = output.with_name(output.name + ".plan.json")
    if output.exists() and not lock.is_file():
        raise ValueError(
            f"Ya existe {output}, pero no tiene un plan de adquisición asociado. "
            "Elegí otro archivo para no mezclar corpus."
        )
    if lock.exists():
        try:
            previous = json.loads(lock.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("No se pudo verificar el plan asociado al corpus") from exc
        if not isinstance(previous, dict) or previous.get("fingerprint") != plan.fingerprint():
            raise ValueError("El archivo de salida pertenece a otro plan de adquisición")
        return
    if lock.parent.exists() and output.exists():
        raise ValueError("El corpus existente no tiene plan verificable")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("x", encoding="utf-8") as file:
        json.dump(
            {"fingerprint": plan.fingerprint(), "plan": plan.to_dict()},
            file,
            ensure_ascii=False,
            indent=2,
        )


def _selection_counts(path: Path) -> dict[tuple[str, str], int]:
    """Mantiene el límite por fuente aun si el plan se reanuda otra fecha."""
    counts: dict[tuple[str, str], int] = {}
    if not path.is_file():
        return counts
    with path.open(encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue  # línea final incompleta tras interrupción
            if not isinstance(event, dict):
                continue
            key = (str(event.get("seed_type", "")), str(event.get("seed", "")))
            if key[0] and key[1]:
                counts[key] = counts.get(key, 0) + 1
    return counts
