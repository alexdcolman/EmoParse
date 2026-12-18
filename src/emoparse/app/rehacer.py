# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.rehacer
#
#  Rehace una etapa en algunos textos de una corrida, en una corrida aparte.
#
#  La corrida nueva copia los textos elegidos con todo lo anterior a la etapa,
#  borra lo que ella y las siguientes habían dejado, y vuelve a ejecutarla con
#  otra versión de sus textos. Así la única diferencia con la corrida de origen
#  es el cambio que se quiere probar. La de origen no se toca. Sin Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import shlex
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Any

from emoparse.app import data, etapas, recortes
from emoparse.config.models import RunConfig, con_marca
from emoparse.core import versiones
from emoparse.genres.presentation import RUNTIME_CONFIG_KEY, presentation_from_config
from emoparse.storage.db import Database


class RehacerError(ValueError):
    """No se puede rehacer con estos datos; el mensaje dice por qué."""


@dataclass(frozen=True)
class Pedido:
    """Qué etapa se rehace, con qué versión y en qué textos."""

    origen: Path
    etapa: str
    version: str = ""
    textos: tuple[str, ...] = ()
    #: Sólo algunas unidades de un texto; un texto que no está va entero.
    unidades: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    siguientes: bool = False
    nombre: str = ""

    def destino(self) -> Path:
        return self.origen.parent / f"{self.nombre or self.sugerido()}.sqlite"

    def sugerido(self) -> str:
        return f"{self.origen.stem}__{self.etapa}__{self.version or 'sin_cambios'}"

    def a_dict(self) -> dict[str, Any]:
        return {
            "origen": str(self.origen),
            "etapa": self.etapa,
            "version": self.version,
            "textos": list(self.textos),
            "unidades": {c: list(u) for c, u in self.unidades.items()},
            "siguientes": self.siguientes,
            "nombre": self.nombre,
        }

    @classmethod
    def desde_dict(cls, d: Mapping[str, Any]) -> Pedido:
        return cls(
            Path(d["origen"]),
            str(d["etapa"]),
            str(d.get("version") or ""),
            tuple(map(str, d.get("textos") or ())),
            {str(c): tuple(map(int, u)) for c, u in (d.get("unidades") or {}).items()},
            bool(d.get("siguientes")),
            str(d.get("nombre") or ""),
        )


# ══════════════════════════════════════════════════════════════════════════════
#  El pedido, guardado
# ══════════════════════════════════════════════════════════════════════════════


def guardar_pedido(pedido: Pedido) -> Path:
    """Lo deja junto a la corrida de origen: la orden de terminal sólo lleva su ruta."""
    carpeta = pedido.origen.parent / pedido.origen.stem / "pedidos"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{pedido.destino().stem}.json"
    ruta.write_text(json.dumps(pedido.a_dict(), ensure_ascii=False, indent=2) + "\n", "utf-8")
    return ruta


def leer_pedido(ruta: Path) -> Pedido:
    try:
        return Pedido.desde_dict(json.loads(ruta.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise RehacerError(f"No se puede leer el pedido {ruta}: {error}") from error


def orden(ruta: Path) -> str:
    return f"emoparse rehacer --pedido {shlex.quote(str(ruta))}"


# ══════════════════════════════════════════════════════════════════════════════
#  Lo que hace falta de la corrida de origen
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Origen:
    """Con qué se hizo la corrida: configuración, género y opciones."""

    config: RunConfig | None
    genero: str | None
    alcance: tuple[str, ...] | None = None
    adjuntos: bool = False
    #: Falso si la corrida es anterior a que se anotaran sus opciones.
    con_opciones: bool = False
    #: Último modelo que se vio usar a cada etapa.
    modelos: Mapping[str, str] = field(default_factory=dict)


def leer_origen(db_path: Path) -> Origen:
    with closing(_abrir(db_path)) as con:
        fila = con.execute("SELECT config FROM runs LIMIT 1").fetchone()
        try:
            vistos = con.execute(
                "SELECT stage_name, model_alias FROM run_metrics "
                "WHERE model_alias IS NOT NULL AND n_items_ok > 0 ORDER BY recorded_at"
            ).fetchall()
        except sqlite3.OperationalError:
            vistos = []
    crudo = json.loads(fila["config"]) if fila and fila["config"] else {}
    propio = crudo.pop(RUNTIME_CONFIG_KEY, {}) or {}
    presentacion = presentation_from_config({RUNTIME_CONFIG_KEY: propio})
    if isinstance(v := crudo.get("versions"), dict) and "schema_" in v:
        v["schema"] = v.pop("schema_")
    try:
        config = RunConfig.model_validate(crudo) if crudo.get("models") else None
    except ValueError:  # una corrida de otra versión puede tener campos que ya no existen
        config = None
    opciones = propio.get("opciones")
    return Origen(
        config,
        presentacion.genre_id if presentacion else None,
        tuple(opciones["emotion_scope"]) or None if opciones else None,
        bool(opciones and opciones["embed_context"]),
        opciones is not None,
        {f["stage_name"]: f["model_alias"] for f in vistos},
    )


def _abrir(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def con_contexto(db_path: Path, codigos: Iterable[str]) -> tuple[str, ...]:
    """Suma los posts que el análisis lee al lado de cada uno: a qué responde o cita, y la raíz.

    Sin ellos, la consulta al modelo no sería la misma que en la corrida de origen.
    """
    elegidos = dict.fromkeys(codigos)
    with closing(_abrir(db_path)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'posts'").fetchone():
            return tuple(elegidos)
        posts = {
            f["post_id"]: (f["en_respuesta_a"], f["cita_a"], f["reposteo_a"], f["conversacion_id"])
            for f in con.execute(
                "SELECT post_id, en_respuesta_a, cita_a, reposteo_a, conversacion_id FROM posts"
            )
        }
    pendientes = list(elegidos)
    while pendientes:
        for otro in posts.get(pendientes.pop(), ()):
            if otro in posts and otro not in elegidos:
                elegidos[otro] = None
                pendientes.append(otro)
    return tuple(elegidos)


def revisar(pedido: Pedido, config: RunConfig | None = None) -> tuple[Origen, RunConfig | None]:
    """Comprueba que el pedido se pueda cumplir antes de crear nada."""
    if not pedido.origen.is_file():
        raise RehacerError(f"No existe la corrida {pedido.origen}")
    if pedido.etapa not in etapas.ETAPAS:
        raise RehacerError(f"No se puede rehacer «{pedido.etapa}». Hay: {', '.join(etapas.ETAPAS)}")
    origen = leer_origen(pedido.origen)
    config = config or origen.config
    ejecutar = etapas.a_rehacer(
        pedido.etapa, pedido.siguientes, etapas.con_resultados(pedido.origen)
    )
    con_modelo = [e for e in ejecutar if e in etapas.ETAPAS and etapas.ETAPAS[e].con_modelo]
    if not con_modelo:
        return origen, config
    if config is None:
        raise RehacerError(
            "La corrida no guarda su configuración: indicá el archivo con --config config.yaml"
        )
    stages = dict(config.pipeline.stages)
    for etapa in con_modelo:
        # Si la corrida se retomó con otra configuración, vale el modelo que se usó de verdad.
        visto = origen.modelos.get(etapa)
        if visto in config.models:
            stages[etapa] = str(visto)
        # Los emojis conocidos se resuelven con el léxico: sin modelo, quedan los ambiguos.
        if stages.get(etapa) not in config.models and etapa != "emoji_affect":
            raise RehacerError(
                f"La configuración no asigna un modelo a «{etapa}». Se agrega en pipeline.stages."
            )
    return origen, config.model_copy(
        update={"pipeline": config.pipeline.model_copy(update={"stages": stages})}
    )


# ══════════════════════════════════════════════════════════════════════════════
#  La corrida nueva
# ══════════════════════════════════════════════════════════════════════════════

_EXPLOTADAS = (
    "DELETE FROM judgments",
    "DELETE FROM emociones",
    "DELETE FROM mencion_funcion WHERE mencion_id IN "
    "(SELECT id FROM menciones WHERE origin != 'technoparse')",
    "DELETE FROM mencion_canonico WHERE mencion_id IN "
    "(SELECT id FROM menciones WHERE origin != 'technoparse')",
    "DELETE FROM menciones WHERE origin != 'technoparse'",
)


def _vaciar(tabla: str, prefijo: str, otras: str = "") -> str:
    return (
        f"UPDATE {tabla} SET {prefijo}_payload = NULL, {prefijo}_version = NULL, "
        f"{prefijo}_error = NULL{otras}"
    )


def _sin_claves(*claves: str) -> str:
    rutas = ", ".join(f"'$.{c}'" for c in claves)
    return (
        f"UPDATE tecno_entidades SET extra = json_remove(extra, {rutas}) "
        "WHERE extra IS NOT NULL AND json_valid(extra)"
    )


#: Cómo se borra lo que dejó cada etapa. Las decisiones humanas sobre vínculos se conservan.
_LIMPIAR: dict[str, tuple[str, ...]] = {
    "summarizer": (_vaciar("discursos", "summarizer"),),
    "metadata": (_vaciar("discursos", "metadata"),),
    "enunciation": (_vaciar("discursos", "enunciation"),),
    "actors": (_vaciar("frases", "actores"),),
    "emotions": (_vaciar("frases", "emociones"),),
    "emotions_pass2": (_vaciar("frases", "emociones_pass2"),),
    "explode_emotions": _EXPLOTADAS,
    "normalize_emotions": (
        "UPDATE emociones SET tipo_emocion_canonico = NULL, normalize_emotions_version = NULL",
    ),
    "characterizer": (_vaciar("emociones", "caracterizacion"),),
    "actants": (_vaciar("emociones", "actantes"),),
    "judge": ("DELETE FROM judgments",),
    "deixis": ("DELETE FROM mencion_canonico WHERE origin = 'deixis_llm' AND status = 'proposed'",),
    "modalidad": (
        "UPDATE mencion_canonico SET modalidad = NULL, modalidad_origin = NULL, "
        "modalidad_version = NULL, modalidad_review_reason = NULL "
        "WHERE COALESCE(modalidad_origin, '') != 'human'",
    ),
    "semas": (
        "DELETE FROM canonico_semas WHERE origin != 'human'",
        "UPDATE mencion_canonico SET semas_version = NULL, semas_error = NULL",
    ),
    "reframing": (_vaciar("posts", "reframing"),),
    "vision_describe": (_vaciar("media", "descripcion", ", ocr_text = NULL"),),
    "emoji_affect": (_sin_claves("afecto", "afecto_error", "repeticion"),),
    "tecno_usage": (_sin_claves("uso"),),
    "hashtag_semiotics": (
        _vaciar("hashtags", "analisis", ", funcion = NULL, acoplamiento = NULL"),
        _sin_claves("funcion"),
    ),
}

#: Qué tabla y columna anota los errores de cada etapa: con un error escrito no se reintenta.
_ERRORES = {
    "summarizer": ("discursos", "summarizer_error"),
    "metadata": ("discursos", "metadata_error"),
    "enunciation": ("discursos", "enunciation_error"),
    "actors": ("frases", "actores_error"),
    "emotions": ("frases", "emociones_error"),
    "characterizer": ("emociones", "caracterizacion_error"),
    "actants": ("emociones", "actantes_error"),
    "judge": ("judgments", "judge_error"),
    "semas": ("mencion_canonico", "semas_error"),
    "reframing": ("posts", "reframing_error"),
    "vision_describe": ("media", "descripcion_error"),
    "hashtag_semiotics": ("hashtags", "analisis_error"),
}

#: Columnas que ubican una fila en una unidad del texto.
_POR_UNIDAD = {
    "judgments": "frase_idx",
    "emociones": "frase_idx",
    "menciones": "unit_idx",
    "tecno_entidades": "unit_idx",
    "frases": "unit_idx",
}

_PROCEDENCIA = """
CREATE TABLE IF NOT EXISTS rehecha (
    origen TEXT NOT NULL, ruta TEXT NOT NULL, etapa TEXT NOT NULL, ejecutadas TEXT NOT NULL,
    version TEXT NOT NULL, nota TEXT NOT NULL, huella TEXT NOT NULL,
    pedidos TEXT NOT NULL, unidades TEXT NOT NULL, creada TEXT NOT NULL
)
"""


def _es_de(
    pedido: Pedido, destino: Path, ejecutar: tuple[str, ...], version: versiones.Version | None
) -> bool:
    """Si esa corrida salió de un pedido igual, y entonces se puede retomar."""
    previa = procedencia(destino)
    return previa is not None and (
        previa["etapa"],
        previa["version"],
        previa["huella"],
        tuple(previa["ejecutadas"]),
        set(previa["pedidos"]),
        {c: tuple(u) for c, u in previa["unidades"].items()},
    ) == (
        pedido.etapa,
        pedido.version,
        version.huella if version else "",
        ejecutar,
        set(pedido.textos),
        {c: tuple(u) for c, u in pedido.unidades.items()},
    )


def acomodar(pedido: Pedido) -> Pedido:
    """El mismo pedido con un nombre libre, o con el de la corrida que ya lo cumplió."""
    version = versiones.abrir(pedido.version) if pedido.version else None
    ejecutar = etapas.a_rehacer(
        pedido.etapa, pedido.siguientes, etapas.con_resultados(pedido.origen)
    )
    for i in count(1):
        nombre = pedido.sugerido() + (f"__{i}" if i > 1 else "")
        propio = replace(pedido, nombre=nombre)
        destino = propio.destino()
        if not destino.exists() or _es_de(propio, destino, ejecutar, version):
            return propio
    raise AssertionError  # count() no termina


def preparar(pedido: Pedido) -> tuple[Path, tuple[str, ...]]:
    """Crea la corrida nueva, lista para ejecutar, o retoma la de un pedido igual."""
    destino = pedido.destino()
    version = versiones.abrir(pedido.version) if pedido.version else None
    ejecutar = etapas.a_rehacer(
        pedido.etapa, pedido.siguientes, etapas.con_resultados(pedido.origen)
    )
    conocidos = {c for c, _ in data.list_discursos(pedido.origen)}
    elegidos = pedido.textos or tuple(sorted(conocidos))
    if ajenos := [c for c in elegidos if c not in conocidos]:
        raise RehacerError(f"La corrida no tiene estos textos: {', '.join(ajenos[:5])}")
    if destino.exists():
        if not _es_de(replace(pedido, textos=elegidos), destino, ejecutar, version):
            raise RehacerError(f"Ya existe {destino.name} y es de otro pedido: usá otro nombre.")
        _reintentar(destino, ejecutar)
        return destino, ejecutar
    provisoria = destino.with_name(f".{destino.name}.tmp")
    provisoria.unlink(missing_ok=True)
    try:
        recortes.copiar(pedido.origen, provisoria, con_contexto(pedido.origen, elegidos))
        with closing(sqlite3.connect(provisoria)) as con:
            _completar_esquema(provisoria)
            _dejar_unidades(con, pedido.unidades)
            _limpiar(con, pedido.etapa)
            _identificar(con, pedido, destino.stem, ejecutar, elegidos, version)
            con.commit()
        provisoria.rename(destino)
    finally:
        provisoria.unlink(missing_ok=True)
        for resto in ("-wal", "-shm"):
            provisoria.with_name(provisoria.name + resto).unlink(missing_ok=True)
    return destino, ejecutar


def _reintentar(destino: Path, cuales: Iterable[str]) -> None:
    """Borra los errores, para que repetir la orden vuelva a probar lo que falló."""
    with closing(sqlite3.connect(destino)) as con:
        for tabla, columna in (_ERRORES[e] for e in cuales if e in _ERRORES):
            con.execute(f"UPDATE {tabla} SET {columna} = NULL WHERE {columna} IS NOT NULL")
        con.commit()


def fallidas(db_path: Path) -> dict[str, int]:
    """Cuántas unidades quedaron con error en cada etapa."""
    return {s.stage: s.failed for s in data.get_stage_statuses(db_path) if s.failed}


def _completar_esquema(ruta: Path) -> None:
    """Una corrida vieja puede no tener todas las columnas que se van a limpiar."""
    from emoparse.storage.runs import RunsRepository

    base = Database(ruta)
    RunsRepository(base).ensure_migrations()
    base.close_thread_connection()


def _dejar_unidades(con: sqlite3.Connection, unidades: Mapping[str, tuple[int, ...]]) -> None:
    for codigo, quedan in unidades.items():
        marcas = ",".join("?" * len(quedan))
        for tabla, columna in _POR_UNIDAD.items():
            con.execute(
                f"DELETE FROM {tabla} WHERE codigo = ? AND {columna} NOT IN ({marcas})",
                (codigo, *quedan),
            )
    if unidades:
        for tabla in ("mencion_funcion", "mencion_canonico"):
            con.execute(f"DELETE FROM {tabla} WHERE mencion_id NOT IN (SELECT id FROM menciones)")


def _limpiar(con: sqlite3.Connection, etapa: str) -> None:
    for cual in (etapa, *etapas.dependientes(etapa)):
        for sentencia in _LIMPIAR[cual]:
            con.execute(sentencia)
        con.execute("DELETE FROM stage_checkpoints WHERE stage_name = ?", (cual,))
        con.execute("DELETE FROM stage_recursos WHERE stage = ?", (cual,))
        con.execute("DELETE FROM run_metrics WHERE stage_name = ?", (cual,))
    for tabla in ("validation_issues", "eval_reports"):  # evalúan a la corrida de origen
        con.execute(f"DELETE FROM {tabla}")


def _identificar(
    con: sqlite3.Connection,
    pedido: Pedido,
    nombre: str,
    ejecutar: tuple[str, ...],
    elegidos: Iterable[str],
    version: versiones.Version | None,
) -> None:
    ahora = datetime.now().astimezone().isoformat(timespec="seconds")
    con.execute(
        "UPDATE runs SET run_id = ?, started_at = ?, finished_at = NULL, status = 'running', "
        "notes = NULL, alcance = NULL",
        (nombre, ahora),
    )
    con.execute("UPDATE run_metrics SET run_id = ?", (nombre,))
    con.execute("DROP TABLE IF EXISTS rehecha")
    con.execute(_PROCEDENCIA)
    con.execute(
        "INSERT INTO rehecha VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            pedido.origen.stem,
            str(pedido.origen.resolve()),
            pedido.etapa,
            json.dumps(ejecutar),
            pedido.version,
            version.nota if version else "",
            version.huella if version else "",
            json.dumps(list(elegidos)),
            json.dumps({c: list(u) for c, u in pedido.unidades.items()}),
            ahora,
        ),
    )


def tiempo(db_path: Path, cuales: Iterable[str], pedido: Pedido) -> float | None:
    """Segundos que tardarían esas etapas, según lo que tardaron en la corrida de origen."""
    if procedencia(db_path) is not None:  # sus tiempos son de otra cantidad de textos
        return None
    codigos = con_contexto(db_path, pedido.textos)
    with closing(_abrir(db_path)) as con:
        total = con.execute("SELECT COUNT(*) FROM frases").fetchone()[0]
        propias = sum(
            len(pedido.unidades.get(c) or ())
            or con.execute("SELECT COUNT(*) FROM frases WHERE codigo = ?", (c,)).fetchone()[0]
            for c in codigos
        )
        marcas = ",".join("?" * len(cuales := tuple(cuales)))
        try:
            ms = con.execute(
                f"SELECT SUM(total_latency_ms) FROM run_metrics WHERE stage_name IN ({marcas})",
                cuales,
            ).fetchone()[0]
        except sqlite3.OperationalError:
            ms = None
    return ms / 1000 * propias / total if ms and total else None


def procedencia(db_path: Path) -> dict[str, Any] | None:
    """De dónde salió una corrida rehecha; nulo si no lo es."""
    with closing(_abrir(db_path)) as con:
        try:
            fila = con.execute("SELECT * FROM rehecha").fetchone()
        except sqlite3.OperationalError:
            return None
    if fila is None:
        return None
    d = dict(fila)
    return d | {k: json.loads(d[k]) for k in ("ejecutadas", "pedidos", "unidades")}


def ruta_de_origen(db_path: Path, dato: Mapping[str, Any]) -> Path | None:
    """La corrida de origen, también si la carpeta se movió entera."""
    for ruta in (db_path.parent / f"{dato['origen']}.sqlite", Path(dato["ruta"])):
        if ruta.is_file():
            return ruta
    return None


def ejecutar(destino: Path, cuales: tuple[str, ...], origen: Origen, config: RunConfig | None):
    """Ejecuta las etapas pendientes con la versión del pedido. Devuelve cuántas unidades hizo."""
    from emoparse.genres import default_genre, get_genre
    from emoparse.knowledge import KnowledgeLoader
    from emoparse.pipeline import PipelineRunner

    dato = procedencia(destino)
    if dato is None:
        raise RehacerError(f"{destino.name} no es una corrida rehecha.")
    version = versiones.abrir(dato["version"]) if dato["version"] else None
    if config is None:  # sólo etapas sin modelo
        config = RunConfig.model_validate({"models": {"ninguno": {"backend": "llama_server"}}})
    config = con_marca(config, version.nombre if version else "rehecha")
    with (
        versiones.usar(version),
        PipelineRunner(
            run_id=destino.stem,
            config=config,
            knowledge=KnowledgeLoader(config.paths.knowledge_dir),
            db_path=destino,
            enabled_stages=cuales,
            genre=get_genre(origen.genero) if origen.genero else default_genre(),
            emotion_scope=origen.alcance,
            embed_context=origen.adjuntos,
        ) as corredor,
    ):
        return corredor.run()
