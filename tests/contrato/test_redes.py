"""Redes y circulación: qué une a los puntos, vínculos entre posts y marcas del dispositivo."""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

import pandas as pd
import pytest

from emoparse.analysis import marcas, redes, relaciones
from emoparse.app import data, etiquetas, recortes
from emoparse.cli.commands import network_cmd
from emoparse.core import schemas
from emoparse.inputs.posts_loader import load_posts
from emoparse.network import simulacro_similarity as sim
from emoparse.pipeline.stages import _agregar_analisis_hashtag
from emoparse.storage.db import Database
from emoparse.storage.models import RunContext
from emoparse.storage.runs import RunsRepository

pytest.importorskip("networkx")
pytest.importorskip("scipy")

#: código: (cuenta, texto, tipo de discurso, referencias, emociones).
POSTS: dict[str, tuple[str, str, str, dict[str, str], list[tuple[str, str, str]]]] = {
    "p1": ("ana", "Bajan las tarifas #ahora", "politico", {}, [("alegría", "euforico", "baja")]),
    "p2": (
        "beto",
        "Mentira #ahora @ana",
        "politico",
        {"en_respuesta_a": "p1"},
        [("indignación", "disforico", "mentira")],
    ),
    "p3": (
        "ana",
        "Es verdad",
        "politico",
        {"en_respuesta_a": "p2"},
        [("orgullo", "euforico", "baja")],
    ),
    "p4": (
        "caro",
        "Otra mentira",
        "deportivo",
        {"cita_a": "afuera"},
        [("indignación", "disforico", "mentira")],
    ),
    "p5": ("dora", "Miren", "deportivo", {"cita_a": "p4"}, []),
    "r1": ("eva", "", "", {"reposteo_a": "p1"}, []),
}


def _marca(tipo: str, valor: str, texto: str, extra: dict[str, Any]) -> tuple[Any, ...]:
    inicio = texto.index(valor)
    return tipo, valor, valor.lstrip("#@"), inicio, inicio + len(valor), json.dumps(extra)


@pytest.fixture
def corrida(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ruta = tmp_path / "corrida.sqlite"
    base = Database(ruta)
    RunsRepository(base).bootstrap(
        RunContext(run_id="corrida", started_at=datetime.now(UTC), config={"genre": "tuit"})
    )
    base.close_thread_connection()
    with closing(sqlite3.connect(ruta)) as con:
        for dia, (codigo, (cuenta, texto, tipo, referencias, emociones)) in enumerate(
            POSTS.items(), start=1
        ):
            columnas = ["post_id", "plataforma", "autor_handle", "texto", "fecha", "tipo"]
            valores = [codigo, "bluesky", cuenta, texto, f"2026-01-0{dia}"]
            valores.append("original" if texto else "repost")
            con.execute(
                f"INSERT INTO posts ({', '.join([*columnas, *referencias])}) "
                f"VALUES ({', '.join('?' * (len(columnas) + len(referencias)))})",
                [*valores, *referencias.values()],
            )
            if not texto:
                continue
            con.execute(
                "INSERT INTO discursos (codigo, input, metadata_payload, enunciation_payload) "
                "VALUES (?, ?, ?, ?)",
                (
                    codigo,
                    json.dumps({"contenido": texto}),
                    json.dumps({"tipo_discurso": tipo}),
                    json.dumps({"enunciador": cuenta}),
                ),
            )
            con.execute(
                "INSERT INTO frases (codigo, unit_idx, frase) VALUES (?, 0, ?)", (codigo, texto)
            )
            for i, (emocion, foria, fuente) in enumerate(emociones):
                con.execute(
                    "INSERT INTO emociones (codigo, frase_idx, emocion_idx, experienciador, "
                    "experienciador_marca, tipo_emocion, fuente_marca, fuente_inferencia, "
                    "modo_existencia, tipo_configuracion, caracterizacion_payload) "
                    "VALUES (?, 0, ?, ?, '', ?, '', ?, '', '', ?)",
                    (codigo, i, cuenta, emocion, fuente, json.dumps({"foria": foria})),
                )
            if "#ahora" in texto:
                funcion = {"funcion": "topico", "foria_entorno": foria}
                fila = _marca("hashtag", "#ahora", texto, {"funcion": funcion})
                con.execute(
                    "INSERT INTO tecno_entidades "
                    "(codigo, unit_idx, tipo, valor, valor_norm, inicio, fin, extra) "
                    "VALUES (?, 0, ?, ?, ?, ?, ?, ?)",
                    (codigo, *fila),
                )
            if "@ana" in texto:
                uso = {"uso": {"uso": "confrontar", "justificacion": "Dice que miente."}}
                con.execute(
                    "INSERT INTO tecno_entidades "
                    "(codigo, unit_idx, tipo, valor, valor_norm, inicio, fin, extra) "
                    "VALUES (?, 0, ?, ?, ?, ?, ?, ?)",
                    (codigo, *_marca("mencion", "@ana", texto, uso)),
                )
        con.execute("UPDATE posts SET es_repost_puro = 1 WHERE tipo = 'repost'")
        con.commit()
    return ruta


def _red_de_cuentas(ruta: Path, tipo: str) -> redes.Red:
    posts, entidades = data.get_posts(ruta), data.get_marcas(ruta)
    vinculos, medidas = redes.medir(
        redes.vinculos_de_interaccion(posts, entidades, tipo), dirigida=True
    )
    return redes.Red(vinculos, medidas, redes.detras_de_cuentas(posts, medidas["nodo"]))


# ── Redes ───────────────────────────────────────────────────────────────────


def test_el_tablero_calcula_lo_mismo_que_la_terminal(corrida: Path) -> None:
    analizador = argparse.ArgumentParser()
    network_cmd.register(analizador.add_subparsers())
    opciones = ["network", "--db", str(corrida), "--similitud", "--similitud-umbral", "0.5"]
    assert network_cmd.run(analizador.parse_args(opciones)) == 0

    emociones = data.get_emociones_filtrables(corrida)
    componentes = [
        c for c in sim.COMPONENTES_DEFAULT if c in sim.componentes_disponibles(emociones)
    ]
    historia = redes.medir(redes.vinculos_de_historia(emociones, componentes, 0.5), dirigida=False)[
        1
    ]
    for grafo, medidas in (
        ("reply", _red_de_cuentas(corrida, "reply").medidas),
        ("mention", _red_de_cuentas(corrida, "mention").medidas),
        ("rt", _red_de_cuentas(corrida, "rt").medidas),
        ("simulacro", historia),
    ):
        guardadas = data.get_red_metricas(corrida, grafo).set_index("nodo").sort_index()
        propias = medidas.set_index("nodo").sort_index()
        assert list(guardadas.index) == list(propias.index), grafo
        assert guardadas["pagerank"].tolist() == pytest.approx(propias["pagerank"].tolist())
        assert (guardadas["comunidad"] + 1).tolist() == propias["comunidad"].tolist(), grafo


def test_cada_comunidad_lleva_a_sus_publicaciones_y_emociones(corrida: Path) -> None:
    red = _red_de_cuentas(corrida, "reply")
    emociones = data.get_emociones_filtrables(corrida)
    detalle = redes.publicaciones(red, data.get_unidades(corrida), emociones)
    assert list(detalle["codigo"]) == ["p1", "p2", "p3"]
    assert list(detalle["emociones"]) == ["alegría", "indignación", "orgullo"]
    perfil = redes.perfil(detalle, emociones)
    assert perfil.groupby("foria")["n"].sum().to_dict() == {"disforico": 1, "euforico": 2}


def test_en_la_historia_emocional_cada_emocion_cuenta_en_su_comunidad(corrida: Path) -> None:
    emociones = data.get_emociones_filtrables(corrida)
    vinculos = redes.vinculos_de_historia(emociones, ["tipo_emocion", "fuente"], 0.9)
    red = redes.Red(*redes.medir(vinculos, dirigida=False))
    assert len(red.comunidades) == 2  # las dos indignaciones; alegría y orgullo quedan solas
    perfil = redes.perfil_de_historia(emociones, red.comunidades)
    assert perfil.to_dict(orient="records") == [
        {"comunidad": 1, "emocion": "indignación", "foria": "disforico", "n": 2}
    ]
    assert redes.resumen_de_historia(emociones, red.comunidades) == {
        1: "indignación ante «mentira»"
    }


def test_las_posiciones_unen_si_se_coincide_mas_de_lo_que_se_discute() -> None:
    pares = pd.DataFrame(
        [("Ana", "Beto", ("x", "y"), ("z",)), ("Ana", "Caro", ("x",), ("y",))],
        columns=["uno", "otro", "coinciden", "se_enfrentan"],
    )
    assert redes.vinculos_de_posiciones(pares).to_dict(orient="records") == [
        {"origen": "Ana", "destino": "Beto", "peso": 1.0}
    ]


def test_un_vinculo_guardado_solo_une_lo_que_esta_a_la_vista() -> None:
    vinculos = pd.DataFrame([("a", "b", 1.0), ("a", "c", 1.0)], columns=redes.VINCULO)
    assert redes.entre(vinculos, ["A", "b"])["destino"].tolist() == ["b"]


# ── Vínculos entre posts ────────────────────────────────────────────────────


def test_las_interacciones_dicen_que_se_sabe_del_otro_post(corrida: Path) -> None:
    tabla = relaciones.internas(data.get_posts_con_foria(corrida)).set_index("origen")
    assert tabla["estado"].to_dict() == {
        "p2": relaciones.CAPTURADO,
        "p3": relaciones.CAPTURADO,
        "p4": relaciones.FALTA,
        "p5": relaciones.CAPTURADO,
        "r1": relaciones.CAPTURADO,
    }
    tonos = relaciones.tonos(tabla)
    assert tonos.loc["euforico", "disforico"] == 1 and tonos.loc["disforico", "euforico"] == 1
    assert tonos.to_numpy().sum() == 2  # los otros no tienen emociones en las dos puntas


def test_el_corpus_citado_no_repite_los_vinculos_internos() -> None:
    def vinculo(desde: str, hasta: str, donde: str, estado: str) -> dict[str, Any]:
        return {
            "source_post_id": desde,
            "target_post_id": hasta,
            "relation": "quote",
            "status": estado,
            "source_location": "origin",
            "target_location": donde,
        }

    post = {"autor_handle": "ana", "texto": "x", "foria_dominante": "euforico"}
    tabla = relaciones.con_satelite(
        [
            vinculo("a", "b", "origin", "resolved"),
            vinculo("a", "s", "satellite", "resolved"),
            vinculo("a", "perdido", "external", "unavailable"),
            vinculo("fuera_del_recorte", "s", "satellite", "resolved"),
        ],
        {"a": post, "b": post},
        {"s": post},
        analizado=False,
    )
    assert list(zip(tabla["destino"], tabla["estado"], strict=True)) == [
        ("s", relaciones.SIN_ANALIZAR),
        ("perdido", relaciones.FALTA),
    ]


def test_los_posts_exportados_se_vuelven_a_cargar_iguales(corrida: Path, tmp_path: Path) -> None:
    archivo = tmp_path / "posts.jsonl"
    archivo.write_text(data.posts_en_jsonl(corrida), encoding="utf-8")
    cargados = load_posts(archivo).posts.set_index("post_id")
    originales = data.get_posts(corrida).set_index("post_id")
    for columna in ("autor_handle", "texto", "fecha", "en_respuesta_a", "cita_a", "reposteo_a"):
        esperado = originales[columna].fillna("").to_dict()
        assert cargados[columna].fillna("").to_dict() == esperado, columna


# ── Marcas ──────────────────────────────────────────────────────────────────


def test_el_uso_dominante_sigue_la_regla_de_la_etapa() -> None:
    for usos in (["topico"], ["topico", "ironico"], ["topico", "ironico", "campania"], ["a"] * 3):
        etapa = _agregar_analisis_hashtag([{"funcion": u} for u in usos])["funcion"]
        assert marcas.dominante(pd.Series(usos)) == etapa


def test_el_resumen_cuenta_posts_y_apariciones(corrida: Path) -> None:
    tabla = marcas.resumen(data.get_marcas(corrida), posts=5).set_index("tipo")
    assert tabla.loc["hashtag", ["apariciones", "distintas", "posts"]].tolist() == [2, 1, 2]
    assert tabla.loc["hashtag", "parte"] == pytest.approx(0.4)
    assert tabla.loc["mencion", "uso"] == "confrontar"


def test_todas_las_etiquetas_del_analisis_tienen_definicion() -> None:
    assert set(get_args(schemas.OperacionReframing)) <= set(etiquetas.REENCUADRE)
    assert set(get_args(schemas.EmocionesCitadasReframing)) <= set(etiquetas.AFECTO_CITADO)
    tecno = {**etiquetas.MENCION, **etiquetas.GRAFICO, **etiquetas.ENLACE}
    assert set(get_args(schemas.UsoTecno)) == set(tecno)
    assert etiquetas.nombre(etiquetas.HASHTAG, "queja_propia") == "Queja propia"


# ── Recorte y pantallas ─────────────────────────────────────────────────────


def test_el_recorte_conserva_los_reposteos_de_lo_elegido(corrida: Path) -> None:
    copia = recortes.materializar(corrida, ("p1",))
    assert set(data.get_posts(copia)["post_id"]) == {"p1", "r1"}
    assert set(data.get_posts(recortes.materializar(corrida, ("p4",)))["post_id"]) == {"p4"}


def _abrir(ruta: Path, modulo: str, funcion: str, datos: int = 1) -> Any:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def dibujar(ruta: object, modulo: str, funcion: str, datos: int) -> None:
        from importlib import import_module

        vista = import_module(f"emoparse.app.components.{modulo}")
        getattr(vista, funcion)(*[ruta] * datos)

    prueba = AppTest.from_function(
        dibujar, args=(ruta, modulo, funcion, datos), default_timeout=60
    ).run()
    assert not prueba.exception, [e.value for e in prueba.exception]
    return prueba


def test_la_red_se_puede_unir_de_cuatro_maneras(corrida: Path) -> None:
    prueba = _abrir(corrida, "tab_red", "render", 2)
    assert any("Puntos: 2." in c.value for c in prueba.caption)
    for une in ("Contenido", "Historia emocional", "Posiciones"):
        prueba.session_state["red_une"] = une
        prueba.run()
        assert not prueba.exception, [e.value for e in prueba.exception]


def test_sin_el_componente_de_redes_la_pagina_lo_explica(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    streamlit = pytest.importorskip("streamlit")
    from emoparse.network import metrics

    streamlit.cache_data.clear()

    def falta() -> None:
        raise metrics.NetworkUnavailableError("networkx")

    monkeypatch.setattr(metrics, "_nx", falta)
    prueba = _abrir(corrida, "tab_red", "render", 2)
    assert any("Falta el componente de redes" in i.value for i in prueba.info)


def test_las_citas_muestran_que_quiere_decir_cada_etiqueta(corrida: Path) -> None:
    with closing(sqlite3.connect(corrida)) as con:
        reencuadre = {"operacion": "denuncia", "emociones_citadas": "semiotizadas"}
        con.execute(
            "UPDATE posts SET reframing_payload = ? WHERE post_id = 'p5'", (json.dumps(reencuadre),)
        )
        con.commit()
    prueba = _abrir(corrida, "tab_hilos", "render_citas")
    texto = " ".join(m.value for m in prueba.markdown)
    assert etiquetas.REENCUADRE["denuncia"].definicion in texto
    assert etiquetas.AFECTO_CITADO["semiotizadas"].ejemplo in texto


def test_el_tipo_de_discurso_filtra_toda_la_seccion(corrida: Path) -> None:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def dibujar(ruta: object) -> None:
        import streamlit as st

        from emoparse.app import data
        from emoparse.app.components import elegir_recorte

        st.write(
            ",".join(sorted(data.get_posts(elegir_recorte.por_tipo_de_discurso(ruta))["post_id"]))
        )

    prueba = AppTest.from_function(dibujar, args=(corrida,), default_timeout=60).run()
    assert prueba.markdown[0].value == "p1,p2,p3,p4,p5,r1"
    prueba.multiselect[0].set_value(["deportivo"]).run()
    assert prueba.markdown[0].value == "p4,p5"
