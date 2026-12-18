# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.cli.commands.run_cmd
#
#  Subcomando `run`: orquesta el pipeline completo desde CLI.
#
#  Flujo:
#  1) Cargar config YAML (validado por Pydantic).
#  2) Resolver el género: --genre <id> o default ('discurso_presidencial').
#  3) Cargar y validar el input según el género.
#  4) Acotar el input si se pasó --select.
#  5) Resolver path de la DB (default: <runs_dir>/<run_id>.sqlite).
#  6) Construir KnowledgeLoader.
#  7) Construir PipelineRunner con enabled_stages parseado y el género.
#  8) Ingest + run.
#  9) Imprimir reporte final.
#
#  Flag --genre <id>: define el género del pipeline.
#  Default: 'discurso_presidencial'. Si se especifica otro, se resuelve vía registry.
#  Si no existe, error explícito con lista de géneros disponibles.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from loguru import logger

from emoparse.config import ConfigError, load_config
from emoparse.config.models import con_marca
from emoparse.core import versiones
from emoparse.genres import (
    Genre,
    GenreRegistryError,
    default_genre,
    get_genre,
)
from emoparse.inputs import (
    InputError,
    SeleccionError,
    aplicar_seleccion,
    load_discursos,
    load_seleccion,
)
from emoparse.inputs.posts_loader import (
    PostsBundle,
    load_posts,
    posts_to_discursos,
)
from emoparse.knowledge import KnowledgeLoader
from emoparse.pipeline import (
    DEFAULT_ENABLED_STAGES,
    STAGE_ORDER,
    PipelineRunner,
)
from emoparse.pipeline.thread_builder import build_threads
from emoparse.pipeline.token_budget import TokenBudgetReached
from emoparse.storage.db import Database
from emoparse.storage.runs import RunsRepository


def handle(args: argparse.Namespace) -> int:
    """Maneja `emoparse run`. Devuelve exit code."""
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        logger.error(f"Config inválido: {e}")
        return 1

    try:
        if args.genre is None:
            genre = default_genre()
            logger.info(f"[run] Género: {genre.genre_id} ({genre.display_name}) [default]")
        else:
            genre = get_genre(args.genre)
            logger.info(f"[run] Género: {genre.genre_id} ({genre.display_name})")
    except GenreRegistryError as e:
        logger.error(f"Género inválido: {e}")
        return 1

    try:
        df_input, posts_bundle = _load_input(
            args.input,
            genre=genre,
            mapping=getattr(args, "mapping", None),
        )
    except InputError as e:
        logger.error(f"Input inválido: {e}")
        return 1

    n_input = len(df_input)
    seleccion = None
    resumen_seleccion: str | None = None
    if args.select is not None:
        try:
            seleccion = load_seleccion(args.select)
            df_input = aplicar_seleccion(df_input, seleccion)
        except SeleccionError as e:
            logger.error(f"Selección inválida: {e}")
            return 1
        resumen_seleccion = seleccion.leer()
        if seleccion.input_filters():
            logger.info(
                f"[run] Ingesta seleccionada: {len(df_input)} de {n_input} "
                f"unidad(es) ({resumen_seleccion})."
            )
        if seleccion.payload_filters():
            logger.info(
                "[run] Los filtros de payload se resolverán etapa por etapa "
                "cuando sus productores queden completos."
            )

    db_path = _resolve_db_path(args.db, cfg.paths.runs_dir, args.run_id)
    accion = _resolver_db_existente(db_path, args)
    if accion == "cancelar":
        logger.info("[run] Cancelado por el usuario (DB existente).")
        return 1
    if accion == "sobrescribir":
        _borrar_db(db_path)
        logger.info(f"[run] DB existente eliminada: {db_path}")
    logger.info(f"[run] DB: {db_path}")

    if args.prepare_only and args.stages:
        logger.error("[run] --prepare-only no se combina con --stages.")
        return 1

    if args.prepare_only:
        enabled: tuple[str, ...] = ()
    elif args.stages:
        try:
            enabled = _parse_stages(args.stages)
        except ValueError as e:
            logger.error(str(e))
            return 1
    else:
        enabled = DEFAULT_ENABLED_STAGES

    if genre.stages_invalidas:
        pedidas_invalidas = [s for s in enabled if s in genre.stages_invalidas]
        if pedidas_invalidas:
            logger.error(
                f"[run] Stage(s) inválida(s) para el género "
                f"'{genre.genre_id}': {', '.join(pedidas_invalidas)}. "
                f"No aplican a este género; sacalas de --stages."
            )
            return 1

    if not genre.summarizer and "summarizer" in enabled:
        enabled = tuple(s for s in enabled if s != "summarizer")
        logger.info(
            f"[run] Género '{genre.genre_id}' desactiva summarizer (genre.summarizer=False)."
        )

    if not args.prepare_only and genre.technoparse and not args.stages:
        # Solo sobre los defaults: un --stages explícito se respeta tal cual.
        # emoji_affect degrada a léxico-only si no tiene modelo asignado.
        agregar = tuple(s for s in ("technoparse", "emoji_affect") if s not in enabled)
        if agregar:
            enabled = (*agregar, *enabled)
            logger.info(
                f"[run] Género '{genre.genre_id}' habilita "
                f"{', '.join(agregar)} (genre.technoparse=True)."
            )

    if "valoraciones" in enabled:
        from emoparse.pipeline.valoraciones import Origen

        try:
            if getattr(args, "budget_tokens", None) is not None:
                raise ValueError("`valoraciones` no admite --budget-tokens.")
            Origen.desde_config(cfg).comprobar()
        except ValueError as e:
            logger.error(str(e))
            return 1

    emotion_scope = None if args.prepare_only else _collect_emotion_scope(args)
    if emotion_scope is not None:
        logger.info(
            f"[run] Alcance de detección de emociones: "
            f"{', '.join(emotion_scope)} (aplica a emotions y emotions_pass2)."
        )

    budget_tokens = getattr(args, "budget_tokens", None)
    if budget_tokens is not None and not cfg.pipeline.cache_enabled:
        logger.error(
            "[run] --budget-tokens requiere pipeline.cache_enabled=true para "
            "reanudar respuestas ya pagadas sin volver a consumir tokens."
        )
        return 1

    knowledge_dir = Path(cfg.paths.knowledge_dir).expanduser().resolve()
    if not knowledge_dir.is_dir():
        logger.error(
            f"Knowledge dir no encontrado: {knowledge_dir}. "
            "Verificar `paths.knowledge_dir` en el config."
        )
        return 1
    loader = KnowledgeLoader(knowledge_dir)

    version = None
    if nombre := getattr(args, "con_version", None):
        try:
            version = versiones.abrir(nombre)
        except versiones.VersionError as e:
            logger.error(str(e))
            return 1
        cfg = con_marca(cfg, version.nombre)
        logger.info(f"[run] Con la versión {version.nombre}: {len(version.claves)} texto(s).")

    with (
        versiones.usar(version),
        PipelineRunner(
            run_id=args.run_id,
            config=cfg,
            knowledge=loader,
            db_path=db_path,
            enabled_stages=enabled,
            genre=genre,
            emotion_scope=emotion_scope,
            embed_context=bool(getattr(args, "embed", False)),
            selection=seleccion,
            token_budget=budget_tokens,
        ) as runner,
    ):
        runner.ingest(df_input)
        _registrar_alcance(db_path, resumen_seleccion, n_input, len(df_input))
        if posts_bundle is not None:
            runner.ingest_posts(posts_bundle)
        paused_budget: TokenBudgetReached | None = None
        try:
            prepared_units = runner.chunk_into_frases() if args.prepare_only else None
            report = runner.run()
        except TokenBudgetReached as pause:
            paused_budget = pause
            report = {}
        except SeleccionError as e:
            logger.error(f"Selección inválida durante el pipeline: {e}")
            return 1

    if paused_budget is not None:
        print()
        print(f"=== Run {args.run_id} pausado por presupuesto ===")
        print(f"DB:      {db_path}")
        print(f"Tokens:  {paused_budget.spent} / {paused_budget.limit}")
        print(
            "Estado:   pausa controlada; los ítems no resueltos siguen pendientes. "
            "Para continuar, usá --resume con un --budget-tokens acumulado mayor."
        )
        return 0

    if args.prepare_only:
        print()
        print(f"=== Base {args.run_id} preparada sin LLM ===")
        print(f"DB:      {db_path}")
        print(f"Género:  {genre.genre_id} ({genre.display_name})")
        print(f"Textos:  {len(df_input)}")
        print(f"Unidades: {prepared_units}")
        print("Stages:  ninguna")
        return 0

    print()
    print(f"=== Run {args.run_id} completado ===")
    print(f"DB:    {db_path}")
    print(f"Género: {genre.genre_id} ({genre.display_name})")
    if resumen_seleccion:
        print(f"Selección: {resumen_seleccion}")
        print(f"Ingesta:   {len(df_input)} de {n_input} unidades del input")
    print()
    print("Stages procesadas (items ok):")
    for stage_name in STAGE_ORDER:
        if stage_name in report:
            n = report[stage_name]
            mark = "✓" if n > 0 else "·"
            print(f"  {mark} {stage_name:<25s} {n}")
        else:
            print(f"    {stage_name:<25s} (saltada)")

    return 0


def _registrar_alcance(
    db_path: Path,
    seleccion: str | None,
    n_input: int,
    n_en_alcance: int,
) -> None:
    """Asienta en la DB qué parte del input cubrió esta corrida.

    Se escribe apenas ingestado el input, antes de procesar: si el run se
    interrumpe, el alcance ya quedó registrado. El registro es informativo,
    así que un fallo acá no aborta el run.
    """
    try:
        RunsRepository(Database(db_path)).registrar_alcance(seleccion, n_input, n_en_alcance)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[run] No pude registrar el alcance de la corrida: {e}")


def _resolver_db_existente(db_path: Path, args: argparse.Namespace) -> str:
    """Decide qué hacer si la DB del run ya existe.

    Devuelve 'nueva' (no existe), 'reanudar', 'sobrescribir' o 'cancelar'.
    Con flags explícitas (--overwrite-db / --resume) no pregunta; sin flags,
    pregunta por consola si hay TTY, y sin TTY falla con instrucciones
    (evita el pisado silencioso de corpus distintos sobre el mismo archivo).
    """
    if not db_path.exists():
        return "nueva"
    if getattr(args, "overwrite_db", False):
        return "sobrescribir"
    if getattr(args, "resume", False):
        return "reanudar"
    import sys

    if not sys.stdin.isatty():
        logger.error(
            f"La DB ya existe: {db_path}. Elegí explícitamente: --resume "
            "para reanudar ese run, u --overwrite-db para empezar de cero "
            "(elimina la DB)."
        )
        return "cancelar"
    print(f"\nLa DB del run ya existe: {db_path}")
    print("  [r] reanudar (seguir desde donde quedó; corpus debe ser el mismo)")
    print("  [s] sobrescribir (eliminar la DB y empezar de cero)")
    print("  [c] cancelar")
    while True:
        eleccion = input("¿Qué hacés? [r/s/c]: ").strip().lower()
        if eleccion in ("r", "reanudar"):
            return "reanudar"
        if eleccion in ("s", "sobrescribir"):
            confirmar = (
                input(f"Se elimina {db_path.name} y todo su análisis. ¿Seguro? [s/N]: ")
                .strip()
                .lower()
            )
            if confirmar in ("s", "si", "sí", "y", "yes"):
                return "sobrescribir"
        elif eleccion in ("c", "cancelar", ""):
            return "cancelar"


def _borrar_db(db_path: Path) -> None:
    """Elimina la DB y sus archivos satélite de SQLite (-wal, -shm)."""
    for sufijo in ("", "-wal", "-shm"):
        f = Path(str(db_path) + sufijo)
        if f.exists():
            f.unlink()


def _load_input(
    input_arg: str,
    *,
    genre: Genre,
    mapping: str | None = None,
) -> tuple[pd.DataFrame, PostsBundle | None]:
    """Carga el input según su extensión.

    - `.csv` / `.json`: corpus de discursos clásico → (df_discursos, None).
    - `.jsonl`: corpus de posts → reconstruye el árbol conversacional y
      deriva el DF de discursos que consume el pipeline (un post analizable
      por discurso; los reposts puros quedan solo en el bundle).
    """
    if Path(input_arg).suffix.lower() != ".jsonl":
        return load_discursos(input_arg, genre=genre, mapping=mapping), None
    if mapping is not None:
        raise InputError("--mapping solo se admite con corpus CSV de discursos/artículos.")

    bundle = load_posts(input_arg)
    df_posts, df_hilos = build_threads(bundle.posts)
    bundle = PostsBundle(posts=df_posts, autores=bundle.autores, hilos=df_hilos)
    df_input = posts_to_discursos(df_posts)
    n_hilos = int((df_hilos["n_posts"] > 1).sum()) if not df_hilos.empty else 0
    logger.info(
        f"[run] Corpus de posts: {len(df_posts)} posts → "
        f"{len(df_input)} analizables, {len(df_hilos)} conversaciones "
        f"({n_hilos} hilos con más de un post)."
    )
    return df_input, bundle


def _collect_emotion_scope(args: argparse.Namespace) -> tuple[str, ...] | None:
    """Reúne las flags de alcance en una tupla, o None si no se pasó ninguna.

    None significa "analizar emociones de todos los experienciadores"
    (comportamiento por defecto). Una tupla restringe el pase 1 a esas
    clases de experienciador.
    """
    scope: list[str] = []
    if getattr(args, "scope_enunciador", False):
        scope.append("enunciador")
    if getattr(args, "scope_enunciatarios", False):
        scope.append("enunciatarios")
    if getattr(args, "scope_actores", False):
        scope.append("actores")
    return tuple(scope) if scope else None


def _resolve_db_path(
    db_arg: str | None,
    runs_dir: str,
    run_id: str,
) -> Path:
    """Resuelve el path de la DB."""
    if db_arg is not None:
        return Path(db_arg).expanduser().resolve()
    return Path(runs_dir).expanduser().resolve() / f"{run_id}.sqlite"


def _parse_stages(raw: str) -> tuple[str, ...]:
    """Parsea la flag --stages: 'metadata,emotions' → ('metadata', 'emotions')."""
    parts = [s.strip() for s in raw.split(",") if s.strip()]
    if not parts:
        raise ValueError("--stages vacío.")
    unknown = [s for s in parts if s not in STAGE_ORDER]
    if unknown:
        raise ValueError(f"Stages desconocidas: {unknown}. Válidas: {', '.join(STAGE_ORDER)}")
    return tuple(parts)


def _positive_int(raw: str) -> int:
    """Entero CLI estrictamente positivo."""
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("debe ser un entero") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("debe ser mayor que cero")
    return value


def register(subparsers: argparse._SubParsersAction) -> None:
    """Registra `run` como subcomando en el CLI principal."""
    p = subparsers.add_parser(
        "run",
        help="Ejecuta el pipeline completo sobre un input.",
        description=(
            "Carga la config, ingesta los discursos del input, y ejecuta "
            "todas las stages habilitadas. Si la DB ya existe (mismo "
            "run-id), reanuda desde donde quedó."
        ),
    )
    p.add_argument("--config", "-c", required=True, help="Path al YAML de config.")
    p.add_argument("--input", "-i", required=True, help="Path al CSV/JSON de discursos.")
    p.add_argument("--run-id", required=True, help="Identificador único del run.")
    p.add_argument(
        "--db",
        help="Path al .sqlite del run. Default: <runs_dir>/<run_id>.sqlite.",
    )
    p.add_argument(
        "--stages",
        help=(
            "Lista comma-separated de stages a correr. Válidas: "
            f"{','.join(STAGE_ORDER)}. Si se omite, se usan las stages por "
            "default; el género puede sumar etapas propias. Un --stages "
            "explícito se respeta tal como fue escrito y debe incluir las "
            "dependencias duras."
        ),
    )
    p.add_argument(
        "--prepare-only",
        action="store_true",
        help=(
            "Crea o amplía la DB con la ingesta y la segmentación del corpus, "
            "sin ejecutar stages ni cargar modelos. Se puede combinar con "
            "--resume mientras la base siga siendo de preparación."
        ),
    )
    p.add_argument(
        "--genre",
        default=None,
        help=(
            "ID del género de discurso a aplicar. Default: "
            "'discurso_presidencial'. Los géneros disponibles dependen "
            "de los entry-points 'emoparse.genres' instalados. El "
            "género determina los roles enunciativos válidos, la unidad "
            "de chunking (frase/parrafo/documento), y opcionalmente "
            "overrides de modelos y batch_sizes."
        ),
    )
    p.add_argument(
        "--select",
        default=None,
        metavar="ARCHIVO.yaml",
        help=(
            "Archivo YAML que acota qué unidades se analizan. Admite campos "
            "del input y payloads de stages previas con notación punto, por "
            "ejemplo metadata.tipo_discurso o enunciation.enunciador. Los "
            "filtros de payload empiezan a regir después de que su stage "
            "productora queda completa. Ver data/ejemplos/seleccion.yaml y "
            "seleccion_payload_v070.yaml."
        ),
    )
    p.add_argument(
        "--con-version",
        metavar="NOMBRE",
        default=None,
        help=(
            "Usa los prompts, heurísticas y ontologías de una versión guardada en "
            "versiones/. Se crean en el tablero, Taller, Edición."
        ),
    )
    p.add_argument(
        "--mapping",
        default=None,
        metavar="ARCHIVO.yaml",
        help=(
            "Mapping YAML para adaptar un CSV tabular de terceros sin reescribirlo. "
            "Define encoding, delimitador, fila de encabezado y columnas de origen. "
            "Puede generarse con `emoparse ingest-map`."
        ),
    )
    p.add_argument(
        "--enunciador",
        dest="scope_enunciador",
        action="store_true",
        help=(
            "Acota la detección de emociones (ambos pases) a las del enunciador. Combinable "
            "con --enunciatarios y --actores (se unen). Si no se pasa "
            "ninguna de las tres, se analizan todos los experienciadores."
        ),
    )
    p.add_argument(
        "--enunciatarios",
        dest="scope_enunciatarios",
        action="store_true",
        help="Acota la detección de emociones (ambos pases) a las de los enunciatarios.",
    )
    p.add_argument(
        "--actores",
        dest="scope_actores",
        action="store_true",
        help=(
            "Acota la detección de emociones (ambos pases) a las de otros actores "
            "(distintos del enunciador y los enunciatarios)."
        ),
    )
    p.add_argument(
        "--embed",
        action="store_true",
        help=(
            "Inyecta como contexto la información adjunta de cada post "
            "(título/descripción/sitio de links del campo embed, alt de "
            "imágenes) en emotions, emotions_pass2, enunciation y metadata. "
            "Las descripciones de vision_describe ya se inyectan solas si "
            "esa stage corrió antes."
        ),
    )
    p.add_argument(
        "--budget-tokens",
        type=_positive_int,
        default=None,
        metavar="N",
        help=(
            "Techo acumulado de tokens reales para esta DB/run. Al alcanzarlo no se "
            "inicia otra llamada LLM; el run queda pausado y puede reanudarse con "
            "--resume y un techo mayor. Requiere pipeline.cache_enabled=true."
        ),
    )
    p.add_argument(
        "--overwrite-db",
        action="store_true",
        help=(
            "Si la DB del run ya existe, la elimina y empieza de cero sin "
            "preguntar. Sin esta flag (ni --resume), una DB existente "
            "dispara una pregunta interactiva (o un error si no hay TTY)."
        ),
    )
    p.add_argument(
        "--resume",
        action="store_true",
        help=(
            "Si la DB del run ya existe, reanuda sin preguntar (el "
            "comportamiento clásico de re-correr el mismo run-id)."
        ),
    )
    p.set_defaults(handler=handle)
