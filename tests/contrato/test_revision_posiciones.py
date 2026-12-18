"""Revisión de posicionamientos, agrupación de objetos y vínculos entre actores."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from emoparse.analysis import objetos
from emoparse.analysis import valoraciones as analisis
from emoparse.app import data, recortes
from emoparse.app.components._marcas import Tramo, marcar, ubicar
from emoparse.storage.db import Database
from emoparse.storage.models import RunContext
from emoparse.storage.runs import RunsRepository
from emoparse.storage.valoraciones import (
    RevisionRepository,
    UnidadAnalizable,
    ValoracionesRepository,
)

TEXTOS = {
    "a": "Milei arruinó la economía del país.",
    "b": "Javier Milei salvó la economía.",
    "c": "Hoy llueve.",
}
TABLAS_NUEVAS = (
    "valoracion_revisiones",
    "objeto_grupos",
    "objeto_referentes",
    "objeto_descartes",
)


def _posicion(codigo: str, objeto: str, orientacion: str, ancla: str) -> dict[str, Any]:
    texto = TEXTOS[codigo]
    lugar = [texto.index(ancla), texto.index(ancla) + len(ancla)]
    return {
        "responsable": "enunciador",
        "fuente": None,
        "objeto": objeto,
        "orientacion": orientacion,
        "justificacion": "",
        "ancla": ancla,
        "deteccion": "localizada",
        "evidencias": [{"tramo": [0, len(texto)], "texto": texto}],
        "tramos_ancla": [lugar],
        "variantes": [],
    }


POSICIONES = {
    "a": [
        _posicion("a", "Milei", "desfavorable", "Milei"),
        _posicion("a", "la economía del país", "favorable", "la economía del país"),
    ],
    "b": [_posicion("b", "Javier Milei", "favorable", "Javier Milei")],
    "c": [],
}


def _guardar(ruta: Path, posiciones: dict[str, list[dict[str, Any]]]) -> None:
    base = Database(ruta)
    ValoracionesRepository(base).guardar(
        [
            {
                "codigo": c,
                "indice": 0,
                "texto": TEXTOS[c],
                "estado": "analizada",
                "posiciones": propias,
            }
            for c, propias in posiciones.items()
        ],
        "prueba",
    )
    base.close_thread_connection()


@pytest.fixture
def corrida(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ruta = tmp_path / "corrida.sqlite"
    base = Database(ruta)
    RunsRepository(base).bootstrap(
        RunContext(run_id="corrida", started_at=datetime.now(UTC), config={"genre": "tuit"})
    )
    ValoracionesRepository(base).preparar(
        UnidadAnalizable(c, 0, texto, (0,)) for c, texto in TEXTOS.items()
    )
    base.close_thread_connection()
    with closing(sqlite3.connect(ruta)) as con:
        for (codigo, texto), enunciador in zip(TEXTOS.items(), ("Ana", "Beto", "Ana"), strict=True):
            con.execute(
                "INSERT INTO discursos (codigo, input, enunciation_payload) VALUES (?, ?, ?)",
                (codigo, json.dumps({"contenido": texto}), json.dumps({"enunciador": enunciador})),
            )
            con.execute(
                "INSERT INTO frases (codigo, unit_idx, frase) VALUES (?, 0, ?)", (codigo, texto)
            )
        con.commit()
    _guardar(ruta, POSICIONES)
    return ruta


def _repo(ruta: Path) -> RevisionRepository:
    return RevisionRepository(Database(ruta))


def _lugar(ruta: Path, objeto: str) -> tuple[str, int, str]:
    tabla = data.get_posiciones(ruta, con_rechazadas=True)
    fila = tabla[tabla["objeto"] == objeto].iloc[0]
    return fila["codigo"], int(fila["indice"]), fila["clave_posicion"]


def _modelo(ruta: Path) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(ruta)) as con:
        return con.execute("SELECT * FROM valoraciones ORDER BY codigo, orden").fetchall()


# ── Decisiones ──────────────────────────────────────────────────────────────


def test_las_decisiones_se_combinan_sin_tocar_lo_que_propuso_el_modelo(corrida: Path) -> None:
    antes = _modelo(corrida)
    repo = _repo(corrida)
    repo.decidir(*_lugar(corrida, "Milei"), "rechazada")
    repo.decidir(*_lugar(corrida, "Javier Milei"), "aceptada")
    repo.decidir(
        *_lugar(corrida, "la economía del país"), "corregida", {"objeto": "la economía argentina"}
    )
    repo.agregar("c", 0, _posicion("c", "la lluvia", "ambivalente", "llueve"))

    vistas = data.get_posiciones(corrida).set_index("objeto")["revision"].to_dict()
    assert vistas == {
        "Javier Milei": "aceptada",
        "la economía argentina": "corregida",
        "la lluvia": "agregada",
    }
    assert "Milei" in set(data.get_posiciones(corrida, con_rechazadas=True)["objeto"])
    assert _modelo(corrida) == antes


def test_una_decision_se_deshace(corrida: Path) -> None:
    lugar = _lugar(corrida, "Milei")
    _repo(corrida).decidir(*lugar, "rechazada")
    _repo(corrida).deshacer(*lugar)
    assert set(data.get_posiciones(corrida)["revision"]) == {"sin_revisar"}


def test_la_revision_sobrevive_a_otro_analisis(corrida: Path) -> None:
    repo = _repo(corrida)
    repo.decidir(*_lugar(corrida, "Milei"), "aceptada")
    repo.decidir(*_lugar(corrida, "Javier Milei"), "rechazada")
    nueva = _posicion("a", "el gobierno", "desfavorable", "arruinó")
    _guardar(corrida, {"a": [nueva, *POSICIONES["a"]], "b": []})

    vistas = data.get_posiciones(corrida).set_index("objeto")["revision"].to_dict()
    assert vistas == {
        "el gobierno": "sin_revisar",
        "Milei": "aceptada",
        "la economía del país": "sin_revisar",
    }
    assert data.get_revisiones_sueltas(corrida) == 1


def test_lo_agregado_no_se_duplica_si_despues_lo_encuentra_el_modelo(corrida: Path) -> None:
    posicion = _posicion("c", "la lluvia", "ambivalente", "llueve")
    _repo(corrida).agregar("c", 0, posicion)
    _guardar(corrida, {"c": [posicion]})
    propias = data.get_posiciones(corrida).query("codigo == 'c'")
    assert list(propias["revision"]) == ["aceptada"]


def test_lo_agregado_no_se_marca_en_un_texto_que_cambio(corrida: Path) -> None:
    _repo(corrida).agregar("c", 0, _posicion("c", "la lluvia", "ambivalente", "llueve"))
    base = Database(corrida)
    ValoracionesRepository(base).preparar([UnidadAnalizable("c", 0, "Otro texto entero.", (0,))])
    base.close_thread_connection()
    assert "la lluvia" not in set(data.get_posiciones(corrida)["objeto"])


def test_una_corrida_anterior_se_lee_y_recibe_las_tablas_al_decidir(corrida: Path) -> None:
    with closing(sqlite3.connect(corrida)) as con:
        for tabla in TABLAS_NUEVAS:
            con.execute(f"DROP TABLE {tabla}")
        con.commit()
    assert set(data.get_posiciones(corrida)["revision"]) == {"sin_revisar"}
    assert data.get_objetos_decididos(corrida) == ({}, {}, set())
    _repo(corrida).decidir(*_lugar(corrida, "Milei"), "aceptada")
    assert "aceptada" in set(data.get_posiciones(corrida)["revision"])


def test_el_recorte_lleva_las_decisiones(corrida: Path) -> None:
    repo = _repo(corrida)
    repo.decidir(*_lugar(corrida, "Milei"), "rechazada")
    repo.juntar(["economia del pais"], "La economía")
    copia = data.get_posiciones(recortes.materializar(corrida, ("a",)))
    assert list(copia["objeto_visible"]) == ["La economía"]


# ── Objetos ─────────────────────────────────────────────────────────────────


def _objeto(clave_texto: str, objeto: str, inicio: int, fin: int) -> tuple[Any, ...]:
    return clave_texto, 0, objeto, [[inicio, fin]]


def _sugeridas(*filas: tuple[Any, ...], descartes: Any = ()) -> list[tuple[str, ...]]:
    return [s.claves for s in objetos.sugerir(objetos.reunir(filas), descartes)]


def test_se_sugiere_el_nombre_corto_de_la_misma_persona() -> None:
    assert _sugeridas(_objeto("a", "Milei", 0, 5), _objeto("b", "Javier Milei", 0, 12)) == [
        ("javier milei", "milei")
    ]


@pytest.mark.parametrize(
    "uno, otro",
    [
        ("Argentina", "la ciencia argentina"),
        ("Fernán Saguier", "Julio, Alejandro y Fernán Saguier"),
        ("el gobierno", "la oposición"),
    ],
)
def test_no_se_confunden_objetos_distintos(uno: str, otro: str) -> None:
    assert _sugeridas(_objeto("a", uno, 0, 9), _objeto("a", otro, 20, 40)) == []


def test_el_nucleo_sugiere_dentro_de_un_texto_y_no_entre_textos() -> None:
    corto, largo = "la reforma", "la reforma laboral del gobierno"
    assert _sugeridas(_objeto("a", corto, 5, 15), _objeto("a", largo, 5, 36))
    assert not _sugeridas(_objeto("a", corto, 5, 15), _objeto("b", largo, 5, 36))


def test_lo_que_se_separo_no_vuelve_a_sugerirse(corrida: Path) -> None:
    _repo(corrida).separar(["milei", "javier milei"])
    _, _, descartes = data.get_objetos_decididos(corrida)
    filas = (_objeto("a", "Milei", 0, 5), _objeto("b", "Javier Milei", 0, 12))
    assert _sugeridas(*filas, descartes=descartes) == []


def test_un_grupo_se_arma_se_renombra_y_se_deshace(corrida: Path) -> None:
    repo = _repo(corrida)
    repo.juntar(["milei", "javier milei"], "Milei")
    repo.intervienen("Milei", ["javier_milei"])
    repo.renombrar("Milei", "El presidente")
    grupos, referentes, _ = data.get_objetos_decididos(corrida)
    assert set(grupos.values()) == {"El presidente"}
    assert referentes == {"El presidente": ["javier_milei"]}

    repo.soltar(["milei", "javier milei"])
    assert data.get_objetos_decididos(corrida)[:2] == ({}, {})


# ── Vínculos ────────────────────────────────────────────────────────────────


def test_los_vinculos_separan_coincidencias_de_enfrentamientos(corrida: Path) -> None:
    assert analisis.posturas(data.get_posiciones(corrida)).empty
    _repo(corrida).juntar(["milei", "javier milei"], "Milei")
    pares = analisis.vinculos(analisis.posturas(data.get_posiciones(corrida)))
    (par,) = pares.itertuples(index=False)
    assert {par.uno, par.otro} == {"Ana", "Beto"}
    assert (list(par.coinciden), list(par.se_enfrentan)) == ([], ["Milei"])


def test_quien_esta_dividido_no_coincide_ni_se_enfrenta() -> None:
    posiciones = pd.DataFrame(
        [
            ("Ana", "x", "favorable"),
            ("Ana", "x", "desfavorable"),
            ("Beto", "x", "favorable"),
            ("Caro", "x", "favorable"),
            ("Caro", "x", "ambivalente"),
        ],
        columns=["quien", "objeto_visible", "orientacion"],
    ).assign(responsable="enunciador")
    pares = analisis.vinculos(analisis.posturas(posiciones))
    con_ana = pares[(pares["uno"] == "Ana") | (pares["otro"] == "Ana")]
    assert not con_ana["coinciden"].map(bool).any()
    assert not con_ana["se_enfrentan"].map(bool).any()


def test_principales_elige_a_quienes_mas_comparten() -> None:
    nada = float("nan")
    tabla = pd.DataFrame(
        {"Ana": [1, 1, -1], "Beto": [1, -1, nada], "Caro": [nada, 1, 1], "Dora": [1, nada, nada]},
        index=["x", "y", "z"],
    )
    elegida = analisis.principales(tabla, actores=3, objetos=1)
    assert list(elegida.columns) == ["Ana", "Beto", "Caro"]
    assert list(elegida.index) == ["y"]


# ── Marcas en el texto ──────────────────────────────────────────────────────


def test_marcar_numera_resalta_y_escapa() -> None:
    texto = "<b>El plan</b> es malo"
    assert marcar(texto, [Tramo(3, 10, "mark", 1), Tramo(6, 10, "u")]) == (
        "&lt;b&gt;<sup class='ep-llamada'>1</sup><mark>El </mark>"
        "<mark><u>plan</u></mark>&lt;/b&gt; es malo"
    )


def test_ubicar_pide_palabras_enteras() -> None:
    assert list(ubicar("Nos dijo que nosotros no", "nos")) == [(0, 3)]
    assert list(ubicar("Sí, sí.", "sí")) == [(0, 2), (4, 6)]
    assert list(ubicar("Hola", "")) == []


def test_las_marcas_de_una_emocion_avisan_cuando_no_se_pueden_ubicar() -> None:
    pytest.importorskip("streamlit")
    from emoparse.app.components.tab_revision import _con_marcas

    emocion = {"emocion_idx": 2, "experienciador_marca": "vos", "fuente_marca": "el ajuste"}
    texto, avisos = _con_marcas("El ajuste, siempre el ajuste.", [emocion])
    assert texto.count("<mark>") == 2
    assert "más de una vez" in avisos and "«vos» (#2)" in avisos


# ── Pantallas ───────────────────────────────────────────────────────────────


def test_las_pantallas_revisan_y_agrupan(corrida: Path) -> None:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def revisar(ruta: object) -> None:
        from emoparse.app.components import tab_revisar_posiciones

        tab_revisar_posiciones.render(ruta)

    def agrupar(ruta: object) -> None:
        from emoparse.app.components import tab_objetos

        tab_objetos.render(ruta)

    def coincidencias(ruta: object) -> None:
        from emoparse.app.components import tab_valoraciones

        tab_valoraciones.render_coincidencias(ruta, ruta)

    def pulsar(prueba: Any, etiqueta: str) -> Any:
        next(b for b in prueba.button if b.label == etiqueta).click()
        prueba.run()
        assert not prueba.exception, [e.value for e in prueba.exception]
        return prueba

    prueba = AppTest.from_function(revisar, args=(corrida,), default_timeout=60).run()
    pulsar(prueba, "Aceptar")
    assert list(data.get_posiciones(corrida)["revision"]).count("aceptada") == 1

    prueba = AppTest.from_function(agrupar, args=(corrida,), default_timeout=60).run()
    pulsar(prueba, "Juntar")
    grupos, _, _ = data.get_objetos_decididos(corrida)
    assert set(grupos) == {"milei", "javier milei"}

    prueba = AppTest.from_function(coincidencias, args=(corrida,), default_timeout=60).run()
    assert not prueba.exception, [e.value for e in prueba.exception]
    assert any("se enfrentan en algo: 1" in c.value for c in prueba.caption)
