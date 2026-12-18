"""Valoraciones conectadas a una corrida: mismas posiciones, reanudación e importación."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from emoparse.analysis import valoraciones as analisis
from emoparse.app import data, recortes
from emoparse.pipeline import DEFAULT_ENABLED_STAGES, STAGE_ORDER
from emoparse.pipeline import valoraciones as conexion
from emoparse.pipeline.status import collect_from_path
from emoparse.pipeline.valoraciones import Origen, ValoracionesStage, importar
from emoparse.storage.db import Database
from emoparse.storage.models import RunContext
from emoparse.storage.runs import RunsRepository
from emoparse.valoracion import ejecucion
from emoparse.valoracion.modelo import FalloTecnico
from emoparse.valoracion.unidades import Unidad

CASOS = json.loads(Path(__file__).with_name("valoracion_congelada.json").read_text("utf-8"))


class ServidorGrabado:
    """Responde lo que Gemma respondió en la campaña medida."""

    def __init__(self, casos: list[dict[str, Any]], *, falla_en: int | None = None) -> None:
        self._respuestas: Iterator[dict[str, Any]] = (c for x in casos for c in x["consultas"])
        self._quedan = falla_en
        self.registrar = lambda _: None

    def disponible(self) -> bool:
        return self._quedan is None or self._quedan > 0

    def __call__(self, fase: str, sistema: str, usuario: str, contrato: Any, tokens: int) -> Any:
        if self._quedan is not None:
            self._quedan -= 1
            if self._quedan <= 0:
                raise FalloTecnico("se cortó")
        previa = next(self._respuestas)
        assert previa["fase"] == fase
        self.registrar({"fase": fase, "tokens_entrada": 10, "tokens_salida": 2, "ms": 5})
        return contrato[0].model_validate_json(previa["respuesta"]).model_dump()


@pytest.fixture
def corrida(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Corrida de posts con los textos de los casos grabados, uno por unidad."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ruta = tmp_path / "corrida.sqlite"
    base = Database(ruta)
    RunsRepository(base).bootstrap(
        RunContext(run_id="corrida", started_at=datetime.now(UTC), config={"genre": "tuit"})
    )
    base.close_thread_connection()
    unidades = [Unidad(**{**c["unidad"], "codigo": f"u{i}"}) for i, c in enumerate(CASOS)]
    with closing(sqlite3.connect(ruta)) as con:
        for u in unidades:
            con.execute(
                "INSERT INTO discursos (codigo, input, enunciation_payload) VALUES (?, ?, ?)",
                (u.codigo, json.dumps({"contenido": u.texto}), json.dumps({"enunciador": "Ana"})),
            )
            con.execute(
                "INSERT INTO frases (codigo, unit_idx, frase) VALUES (?, ?, ?)",
                (u.codigo, u.indice, u.texto),
            )
        con.commit()
    monkeypatch.setattr(conexion, "desde_base", lambda *_: iter(unidades))
    grafos = {v["u"]["text"]: v for c in CASOS for v in c["grafos"]}
    monkeypatch.setattr(
        conexion.analizador, "analizar", lambda textos: [grafos[t] for t, _ in textos]
    )
    return ruta


def _analizar(ruta: Path, monkeypatch: pytest.MonkeyPatch, servidor: Any, **opciones: Any) -> Any:
    monkeypatch.setattr(Origen, "abrir", lambda *_: nullcontext(servidor))
    etapa = ValoracionesStage(
        Database(ruta), ruta, Origen("x"), informar=lambda _: None, **opciones
    )
    etapa.run_pending()
    return etapa.metrics.snapshot()


def _guardadas(ruta: Path) -> dict[str, list[dict[str, Any]]]:
    """Posiciones tal como las devuelve el módulo, rearmadas desde las tablas."""
    salida: dict[str, list[dict[str, Any]]] = {f"u{i}": [] for i in range(len(CASOS))}
    with closing(sqlite3.connect(ruta)) as con:
        con.row_factory = sqlite3.Row
        for fila in con.execute("SELECT * FROM valoraciones ORDER BY codigo, indice, orden"):
            datos = dict(fila)
            codigo = datos.pop("codigo")
            del datos["indice"], datos["orden"]
            salida[codigo].append(json.loads(datos.pop("detalle")) | datos)
    return salida


def _estados(ruta: Path) -> dict[str, int]:
    with closing(sqlite3.connect(ruta)) as con:
        consulta = "SELECT estado, COUNT(*) FROM valoracion_unidades GROUP BY estado"
        return dict(con.execute(consulta).fetchall())


# ── Equivalencia ────────────────────────────────────────────────────────────


def test_la_corrida_guarda_las_mismas_posiciones_que_el_modulo(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    metricas = _analizar(corrida, monkeypatch, ServidorGrabado(CASOS))

    assert _guardadas(corrida) == {f"u{i}": c["posiciones"] for i, c in enumerate(CASOS)}
    assert sum(len(c["posiciones"]) for c in CASOS) > 0
    assert metricas.n_items_ok == len(CASOS)
    assert metricas.cache_misses == sum(len(c["consultas"]) for c in CASOS)


def test_una_interrupcion_conserva_lo_hecho_y_se_reanuda(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    primera = len(CASOS[0]["consultas"])
    with pytest.raises(ConnectionError):
        _analizar(corrida, monkeypatch, ServidorGrabado(CASOS, falla_en=primera + 2))
    assert _estados(corrida) == {"analizada": 1, "pendiente": len(CASOS) - 1}

    estado = next(s for s in collect_from_path(corrida) if s.stage == "valoraciones")
    assert (estado.completed, estado.pending, estado.ejecutada) == (1, len(CASOS) - 1, True)

    _analizar(corrida, monkeypatch, ServidorGrabado(CASOS[1:]))
    assert _guardadas(corrida) == {f"u{i}": c["posiciones"] for i, c in enumerate(CASOS)}


def test_el_maximo_avanza_sobre_lo_que_falta(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _analizar(corrida, monkeypatch, ServidorGrabado(CASOS[:1]), maximo=1)
    _analizar(corrida, monkeypatch, ServidorGrabado(CASOS[1:2]), maximo=1)
    assert _estados(corrida).get("analizada") == 2


def test_importar_una_carpeta_da_lo_mismo_que_analizar(
    corrida: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    suelta = tmp_path / "suelta"
    ejecucion.ejecutar(
        conexion.desde_base(),
        suelta,
        ServidorGrabado(CASOS),  # type: ignore[arg-type]
        conexion.analizador.analizar,
        informar=lambda _: None,
    )
    resultado = importar(Database(corrida), corrida, suelta)

    assert resultado == {"en_carpeta": len(CASOS), "guardadas": len(CASOS)}
    assert _guardadas(corrida) == {f"u{i}": c["posiciones"] for i, c in enumerate(CASOS)}


def test_no_se_importan_resultados_de_otros_textos(corrida: Path, tmp_path: Path) -> None:
    ajena = tmp_path / "ajena"
    ajena.mkdir()
    fila = {"id": "u0::0", "codigo": "u0", "indice": 0, "texto": "otro", "estado": "analizada"}
    (ajena / ejecucion.RESULTADOS).write_text(json.dumps({**fila, "posiciones": []}) + "\n")
    with pytest.raises(ValueError, match="Ninguna unidad coincide"):
        importar(Database(corrida), corrida, ajena)
    with pytest.raises(ValueError, match="no tiene resultados"):
        importar(Database(corrida), corrida, tmp_path)


# ── Conexión con el pipeline ────────────────────────────────────────────────


def test_es_optativa_y_corre_ultima() -> None:
    assert "valoraciones" not in DEFAULT_ENABLED_STAGES
    assert STAGE_ORDER[-1] == "valoraciones"


def test_un_parrafo_se_une_con_sus_frases() -> None:
    textos = ["Una cosa. Otra cosa.", "Una cosa."]
    frases = [(0, "Una cosa."), (1, "Otra  cosa."), (2, "perdida"), (3, "Una cosa.")]
    assert conexion._abarcadas(textos, frases) == [(0, 1), (3,)]


# ── Lectura ─────────────────────────────────────────────────────────────────


def test_el_tablero_lee_las_posiciones_y_respeta_el_recorte(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _analizar(corrida, monkeypatch, ServidorGrabado(CASOS))
    posiciones = data.get_posiciones(corrida)
    con_posiciones = [f"u{i}" for i, c in enumerate(CASOS) if c["posiciones"]]

    assert set(posiciones["codigo"]) == set(con_posiciones)
    assert set(posiciones.loc[posiciones["responsable"] == "enunciador", "quien"]) <= {"Ana"}
    copia = recortes.materializar(corrida, (con_posiciones[0],))
    assert set(data.get_posiciones(copia)["codigo"]) == {con_posiciones[0]}


def test_las_vistas_abren_con_posiciones(corrida: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    _analizar(corrida, monkeypatch, ServidorGrabado(CASOS))

    def abrir(ruta: object) -> None:
        from emoparse.app.components import tab_valoraciones

        tab_valoraciones.render(ruta, ruta)
        tab_valoraciones.render_emocion(ruta, ruta)

    prueba = AppTest.from_function(abrir, args=(corrida,), default_timeout=60).run()
    assert not prueba.exception, [e.value for e in prueba.exception]
    total = sum(len(c["posiciones"]) for c in CASOS)
    assert any(f"Se ven {total} de {total} posiciones" in c.value for c in prueba.caption)


def test_intervenir_no_es_ser_valorado_y_no_confunde_palabras() -> None:
    objetos = ["la acción de votar a Milei", "la combinación de Milei y Trump", "el país avanza"]
    hallados = analisis.intervienen(objetos, ["javier_milei", "la_libertad_avanza", "Trump", "y"])
    assert hallados == {"javier_milei": set(objetos[:2]), "Trump": {objetos[1]}}


def test_los_objetos_se_juntan_solo_si_dicen_lo_mismo() -> None:
    claves = {
        analisis.clave_objeto(o)
        for o in ("La reforma laboral", "reforma  laboral", "Reforma Laboral.")
    }
    assert claves == {"reforma laboral"}
    assert analisis.clave_objeto("tu reforma laboral") != "reforma laboral"


def test_el_cruce_cuenta_frases_y_puede_exigir_el_mismo_actor() -> None:
    posiciones = pd.DataFrame(
        {
            "codigo": ["d", "d", "d"],
            "frases": [[0], [0], [1]],
            "responsable": ["enunciador", "enunciador", "otro_actor"],
            "fuente": [None, None, "Pérez"],
            "orientacion": ["favorable", "favorable", "desfavorable"],
        }
    )
    emociones = pd.DataFrame(
        {
            "codigo": ["d", "d", "d"],
            "frase_idx": [0, 0, 1],
            "emocion": ["alegría", "miedo", "bronca"],
            "rol_experienciador": ["enunciador", "otro", "otro"],
            "experienciador_efectivo": ["Ana", "jubilados", "Juan Pérez"],
        }
    )
    tabla = analisis.tabla_cruzada(analisis.cruzar(posiciones, emociones))
    assert tabla.loc["alegría", "favorable"] == 1  # dos posiciones, una sola frase
    assert tabla.loc["miedo", "favorable"] == 1

    propios = analisis.cruzar(posiciones, emociones, mismo_actor=True)
    assert set(propios["emocion"]) == {"alegría", "bronca"}


def test_la_evidencia_se_ubica_en_su_frase() -> None:
    texto = "Primera frase. Segunda frase."
    frases = [(7, "Primera  frase."), (8, "Segunda frase.")]
    assert analisis.frases_de(texto, frases, [[15, 22]]) == [8]
    assert analisis.frases_de(texto, frases, [[8, 20]]) == [7, 8]
    assert analisis.frases_de(texto, [(7, "otra")], [[0, 3]]) == [7]


EJEMPLO = Path(__file__).parents[2] / "data/ejemplos/posicionamientos"


@pytest.mark.skipif(not EJEMPLO.is_dir(), reason="el ejemplo no está en esta copia")
def test_el_ejemplo_publicado_se_abre_sin_modelos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Las dos órdenes de la documentación dejan las posiciones en una corrida nueva."""
    from emoparse.cli.__main__ import main

    raiz = EJEMPLO.parents[2]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("EMOPARSE_KNOWLEDGE_DIR", str(raiz / "knowledge"))
    preparar = ["run", "--config", str(raiz / "config.example.yaml"), "--prepare-only"]
    preparar += ["--input", str(EJEMPLO / "discursos.csv"), "--run-id", "ejemplo"]
    assert main([*preparar, "--genre", "discurso_presidencial"]) == 0
    ruta = tmp_path / "runs/ejemplo.sqlite"
    assert main(["valorar", "--db", str(ruta), "--importar", str(EJEMPLO / "resultados")]) == 0
    with closing(sqlite3.connect(ruta)) as con:
        posiciones = con.execute("SELECT COUNT(*) FROM valoraciones").fetchone()[0]
        estados = con.execute("SELECT DISTINCT estado FROM valoracion_unidades").fetchall()
    assert (posiciones, estados) == (30, [("analizada",)])
