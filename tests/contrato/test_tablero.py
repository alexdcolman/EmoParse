"""Contratos del tablero: recortes, filtros básicos, mapa de páginas y vistas."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from emoparse.app import filtros, recortes
from emoparse.app._knowledge import _knowledge_dir
from emoparse.app.paginas import (
    PAGINAS,
    PORTADA,
    SECCIONES,
    Contexto,
    Pagina,
    de_portada,
    de_seccion,
)
from emoparse.app.recortes import Recorte
from emoparse.storage.db import Database
from emoparse.storage.models import RunContext
from emoparse.storage.runs import RunsRepository

#: código, cuenta, hilo, fecha, hashtag, emoción
POSTS = (
    ("p1", "ana", "h1", "2026-07-12T10:00:00Z", "Mundial", "indignación"),
    ("p2", "beto", "h1", "2026-07-13T10:00:00Z", None, "alegría"),
    ("p3", "ana", "h3", "2026-07-20T10:00:00Z", "Economia", "miedo"),
    ("p4", "ceci", "h4", None, None, "orgullo"),
)


@pytest.fixture(autouse=True)
def _cache_propia(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


@pytest.fixture
def corrida(tmp_path: Path) -> Path:
    """Corrida de cuatro posts con una emoción y una mención cada uno."""
    ruta = tmp_path / "corridas" / "posts.sqlite"
    ruta.parent.mkdir()
    base = Database(ruta)
    RunsRepository(base).bootstrap(
        RunContext(run_id="posts", started_at=datetime.now(UTC), config={"genre": "tuit"})
    )
    base.close_thread_connection()
    with closing(sqlite3.connect(ruta)) as con:
        for i, (codigo, cuenta, hilo, fecha, hashtag, emocion) in enumerate(POSTS, start=1):
            con.execute(
                "INSERT INTO discursos(codigo, input, enunciation_payload) VALUES (?, ?, ?)",
                (
                    codigo,
                    json.dumps({"titulo": f"Post {i}", "contenido": f"Texto {i}", "fecha": fecha}),
                    json.dumps({"enunciador": cuenta}),
                ),
            )
            con.execute(
                "INSERT INTO frases(codigo, unit_idx, frase) VALUES (?, 0, ?)",
                (codigo, f"Texto {i}"),
            )
            con.execute(
                "INSERT INTO emociones(codigo, frase_idx, emocion_idx, experienciador, "
                "experienciador_marca, tipo_emocion, fuente_marca, fuente_inferencia, "
                "modo_existencia, caracterizacion_payload) "
                "VALUES (?, 0, 0, ?, '', ?, '', '', '', ?)",
                (codigo, cuenta, emocion, json.dumps({"foria": "disforico", "intensidad": "alta"})),
            )
            con.execute(
                "INSERT INTO posts(post_id, plataforma, autor_handle, texto, fecha, tipo, "
                "conversacion_id) VALUES (?, 'bluesky', ?, ?, ?, 'original', ?)",
                (codigo, cuenta, f"Texto {i}", fecha, hilo),
            )
            con.execute(
                "INSERT INTO hilos(conversacion_id, post_raiz, n_posts) VALUES (?, ?, 1) "
                "ON CONFLICT DO NOTHING",
                (hilo, codigo),
            )
            if hashtag:
                con.execute(
                    "INSERT INTO tecno_entidades(codigo, unit_idx, tipo, valor, valor_norm, "
                    "inicio, fin) VALUES (?, 0, 'hashtag', ?, ?, 0, 0)",
                    (codigo, f"#{hashtag}", hashtag.lower()),
                )
                con.execute(
                    "INSERT INTO hashtags(valor_norm, n_usos) VALUES (?, 1)", (hashtag.lower(),)
                )
        con.commit()
    return ruta


def _codigos(ruta: Path, tabla: str, columna: str = "codigo") -> list[str]:
    with closing(sqlite3.connect(ruta)) as con:
        return [f[0] for f in con.execute(f"SELECT {columna} FROM {tabla} ORDER BY 1")]


# ── Recortes ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("recorte", "esperados"),
    [
        (Recorte(), ("p1", "p2", "p3", "p4")),
        (Recorte(criterios={"cuentas": ("ana",)}), ("p1", "p3")),
        (Recorte(criterios={"cuentas": ("ana", "beto")}), ("p1", "p2", "p3")),
        (Recorte(criterios={"cuentas": ("ana",), "hashtags": ("mundial",)}), ("p1",)),
        (Recorte(criterios={"hilos": ("h1",)}), ("p1", "p2")),
        (Recorte(desde="2026-07-13"), ("p2", "p3")),
        (Recorte(hasta="2026-07-13"), ("p1", "p2")),
        (Recorte(criterios={"cuentas": ("nadie",)}), ()),
        (Recorte(criterios={"criterio_viejo": ("x",)}), ()),
    ],
)
def test_resolver(corrida: Path, recorte: Recorte, esperados: tuple[str, ...]) -> None:
    assert recortes.resolver(recortes.indexar(corrida), recorte) == esperados


def test_un_post_suelto_no_se_ofrece_como_hilo(corrida: Path) -> None:
    assert set(recortes.indexar(corrida).facetas["hilos"].textos) == {"h1"}


def test_la_copia_tiene_solo_los_textos_elegidos_y_no_toca_la_corrida(corrida: Path) -> None:
    antes = hashlib.sha256(corrida.read_bytes()).hexdigest()

    copia = recortes.materializar(corrida, ("p1", "p3"))

    assert copia != corrida and copia.name == corrida.name
    for tabla in ("discursos", "frases", "emociones", "tecno_entidades"):
        assert _codigos(copia, tabla) == ["p1", "p3"], tabla
    assert _codigos(copia, "posts", "post_id") == ["p1", "p3"]
    assert _codigos(copia, "hilos", "conversacion_id") == ["h1", "h3"]
    assert _codigos(copia, "hashtags", "valor_norm") == ["economia", "mundial"]
    assert hashlib.sha256(corrida.read_bytes()).hexdigest() == antes


def test_la_copia_se_reutiliza_hasta_que_cambia_la_corrida(corrida: Path) -> None:
    primera = recortes.materializar(corrida, ("p1",))
    assert recortes.materializar(corrida, ("p1",)) == primera

    with closing(sqlite3.connect(corrida)) as con:
        con.execute("UPDATE emociones SET tipo_emocion = 'bronca' WHERE codigo = 'p1'")
        con.commit()

    segunda = recortes.materializar(corrida, ("p1",))
    assert segunda != primera
    assert _codigos(segunda, "emociones", "tipo_emocion") == ["bronca"]


def test_se_conservan_pocas_copias(corrida: Path) -> None:
    for i in range(recortes.MAX_COPIAS + 3):
        recortes.materializar(corrida, ("p1",), recortes.carpeta_copias())
        with closing(sqlite3.connect(corrida)) as con:
            con.execute("UPDATE frases SET frase = ? WHERE codigo = 'p1'", ("x" * (i + 1) * 5000,))
            con.commit()
    assert len(list(recortes.carpeta_copias().iterdir())) == recortes.MAX_COPIAS


def test_guardar_reemplazar_y_borrar(corrida: Path) -> None:
    recortes.guardar(corrida, Recorte("Ana", {"cuentas": ("ana",)}, desde="2026-07-01"))
    recortes.guardar(corrida, Recorte("Ana", {"cuentas": ("ana", "beto")}))
    recortes.guardar(corrida, Recorte("Julio", desde="2026-07-01"))

    assert recortes.guardados(corrida) == {
        "Ana": Recorte("Ana", {"cuentas": ("ana", "beto")}),
        "Julio": Recorte("Julio", desde="2026-07-01"),
    }
    recortes.borrar(corrida, "Ana")
    assert list(recortes.guardados(corrida)) == ["Julio"]
    with pytest.raises(ValueError, match="nombre"):
        recortes.guardar(corrida, Recorte(desde="2026-07-01"))


def test_un_archivo_de_recortes_danado_se_informa_y_no_se_pisa(corrida: Path) -> None:
    ruta = recortes.archivo(corrida)
    ruta.parent.mkdir()
    ruta.write_text("{roto", encoding="utf-8")

    with pytest.raises(ValueError, match="No se puede leer"):
        recortes.guardar(corrida, Recorte("Ana", {"cuentas": ("ana",)}))
    assert ruta.read_text(encoding="utf-8") == "{roto"


# ── Filtros básicos ─────────────────────────────────────────────────────────


def _emociones() -> pd.DataFrame:
    return filtros.agregar_columnas(
        pd.DataFrame(
            {
                "codigo": ["d1"] * 4,
                "experienciador": ["Milei", "nosotros", "Los jubilados", "enunciador"],
                "experienciador_canonicos": [["Javier Milei"], ["Los argentinos"], [], []],
                "tipo_emocion": ["bronca", "orgullo", "miedo", "alegría"],
                "tipo_emocion_canonico": ["ira", "orgullo", "miedo", None],
                "foria": ["disforico", "euforico", "disforico", None],
            }
        ),
        {"d1": {"enunciador": "Javier Milei", "destinatarios": ["los argentinos"]}},
    )


def test_el_rol_sale_de_comparar_con_la_enunciacion() -> None:
    assert _emociones()["rol_experienciador"].tolist() == [
        "enunciador",
        "enunciatario",
        "otro",
        "enunciador",
    ]


@pytest.mark.parametrize(
    ("experienciador", "enunciador", "rol"),
    [
        ("Milei", "Javier Milei", "enunciador"),
        ("@ana.bsky.social", "ana.bsky.social", "enunciador"),
        ("yo", "Ana Paz", "enunciador"),
        ("nosotros, los argentinos", "Javier Milei", "colectivo"),
        ("nuestro equipo", "Javier Milei", "colectivo"),
        ("ustedes", "Javier Milei", "enunciatario"),
        ("tu pueblo", "Javier Milei", "otro"),
        ("el presidente", "presidente de la Nación", "otro"),
        ("Nación", "presidente de la Nación", "otro"),
        ("Alberto Fernández", "Cristina Fernández", "otro"),
        ("", "Ana Paz", ""),
    ],
)
def test_rol_segun_como_se_nombra_a_quien_siente(
    experienciador: str, enunciador: str, rol: str
) -> None:
    emociones = pd.DataFrame(
        {"codigo": ["d1"], "experienciador": [experienciador], "tipo_emocion": ["miedo"]}
    )
    salida = filtros.agregar_columnas(emociones, {"d1": {"enunciador": enunciador}})
    assert salida["rol_experienciador"].tolist() == [rol]


@pytest.mark.parametrize(
    ("resuelto", "tipos", "rol"),
    [
        ([], {"enunciador"}, "enunciador"),
        ([], {"auditorio"}, "enunciatario"),
        ([], {"enunciador", "auditorio"}, "colectivo"),
        ([], {"colectivo_identificacion"}, "colectivo"),
        ([], {"enunciador", "colectivo_identificacion"}, "colectivo"),
        ([], set(), "colectivo"),
        # Con referente resuelto, la marca no decide por sí sola.
        (["javier_milei"], {"enunciador", "colectivo_identificacion"}, "enunciador"),
        (["la_libertad_avanza"], set(), "colectivo"),
        (["sindicatos"], {"enunciador"}, "otro"),
        # Destinatario y colectivo propio a la vez.
        (["los_argentinos"], set(), "enunciatario"),
        (["los_argentinos"], {"colectivo_identificacion"}, "colectivo"),
    ],
)
def test_nosotros_va_donde_lo_resolvio_deixis(
    resuelto: list[str], tipos: set[str], rol: str
) -> None:
    emociones = pd.DataFrame(
        {
            "codigo": ["d1"],
            "frase_idx": [3],
            "experienciador": ["nosotros"],
            "experienciador_marca": ["Nosotros"],
            "experienciador_canonicos": [resuelto],
            "tipo_emocion": ["miedo"],
        }
    )
    escena = {
        "enunciador": "Javier Milei",
        "destinatarios": ["Los argentinos"],
        "colectivos": ["La Libertad Avanza", "Los argentinos"],
    }
    salida = filtros.agregar_columnas(
        emociones, {"d1": escena}, deixis={("d1", 3, "nosotros"): frozenset(tipos)}
    )
    assert salida["rol_experienciador"].tolist() == [rol]


def test_los_filtros_se_combinan_y_vacios_no_filtran() -> None:
    tabla = _emociones()
    assert len(filtros.aplicar(tabla, {"foria": []})) == 4
    assert filtros.aplicar(tabla, {"foria": ["disforico"]}).index.tolist() == [0, 2]
    assert filtros.aplicar(
        tabla, {"foria": ["disforico"], "rol_experienciador": ["otro"]}
    ).index.tolist() == [2]
    assert filtros.aplicar(tabla, {"foria": [filtros.SIN_DATO]}).index.tolist() == [3]


def test_los_dominios_agrupan_emociones_canonicas_sin_repetirlas() -> None:
    catalogo = json.loads(
        (_knowledge_dir() / "catalogo_normalizacion_emociones.json").read_text("utf-8")
    )
    asignadas = [filtros.plegar(e) for lista in filtros.dominios().values() for e in lista]

    assert asignadas
    assert len(asignadas) == len(set(asignadas))
    assert set(asignadas) <= {filtros.plegar(e) for e in catalogo["emociones"]}


# ── Páginas ─────────────────────────────────────────────────────────────────


def test_cada_pagina_esta_completa_y_pertenece_a_una_seccion() -> None:
    assert len({p.id for p in PAGINAS}) == len(PAGINAS)
    assert {p.seccion for p in PAGINAS} == set(SECCIONES)
    assert all(de_seccion(s) for s in SECCIONES)
    for pagina in PAGINAS:
        assert pagina.titulo and pagina.lectura, pagina.id
        # En preparación: dice qué va a mostrar y cómo resolverlo hoy, sin datos de muestra.
        assert pagina.lista != bool(pagina.va_a_mostrar and pagina.mientras_tanto), pagina.id
        assert len(pagina.partes) < 2 or all(p.etiqueta for p in pagina.partes), pagina.id
        assert pagina.recorte or pagina.motivo_completo, pagina.id


def test_cada_pagina_declara_si_respeta_el_recorte() -> None:
    for pagina in PAGINAS:
        datos = {d for parte in pagina.partes for d in parte.datos}
        assert datos <= {"corridas", "original", "vista"}, pagina.id
        if pagina.lista:
            assert pagina.recorte == ("vista" in datos), pagina.id


def test_lo_que_guarda_correcciones_trabaja_sobre_la_corrida_original() -> None:
    """Escribir en la copia de un recorte perdería las correcciones."""
    escriben = {
        "tab_revision",
        "tab_referentes",
        "tab_enunciacion",
        "tab_deixis",
        "tab_revisar_posiciones",
        "tab_objetos",
    }
    for pagina in PAGINAS:
        for parte in pagina.partes:
            if parte.destino.split(":")[0] in escriben:
                assert "vista" not in parte.datos, pagina.id


def test_la_portada_reune_todas_las_secciones_una_vez() -> None:
    reunidas = [s for _, secciones in PORTADA for s in secciones]
    assert sorted(reunidas) == sorted(SECCIONES)
    assert all(de_portada(secciones) for _, secciones in PORTADA)


@pytest.mark.parametrize("pagina", [p for p in PAGINAS if p.lista], ids=lambda p: p.id)
def test_cada_pagina_abre_con_la_corrida_completa_y_recortada(
    pagina: Pagina, corrida: Path
) -> None:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def abrir(id_pagina: str, contexto: object) -> None:
        from emoparse.app.main import _dibujar
        from emoparse.app.paginas import PAGINAS

        _dibujar(next(p for p in PAGINAS if p.id == id_pagina), contexto)

    for vista in (corrida, recortes.materializar(corrida, ("p1",))):
        contexto = Contexto(
            corridas=corrida.parent,
            original=corrida,
            vista=vista,
            posts=True,
            articulos=True,
        )
        prueba = AppTest.from_function(abrir, args=(pagina.id, contexto), default_timeout=60)
        prueba.run()
        assert not prueba.exception, [e.value for e in prueba.exception]


@pytest.mark.parametrize(
    "destino",
    [
        "tab_evolucion:render",
        "tab_curva:render",
        "tab_actores:render",
        "tab_actores:render_foria",
        "tab_comparacion:render",
        "tab_correlacion:render",
        "tab_investigacion:render_referentes",
        "tab_investigacion:render_relaciones",
        "tab_investigacion:render_cuentas",
        "tab_simulacros:render",
    ],
)
def test_lo_filtrado_en_una_vista_vale_en_las_demas(destino: str, corrida: Path) -> None:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def abrir(destino: str, ruta: object) -> None:
        from emoparse.app.paginas import Parte

        Parte(destino).cargar()(ruta)

    prueba = AppTest.from_function(abrir, args=(destino, corrida), default_timeout=60)
    prueba.session_state["ep_filtros"] = {"rol_experienciador": ["otro"]}
    prueba.run()

    # En la corrida de prueba siempre siente quien escribe: con este filtro no queda nada.
    assert not prueba.exception, [e.value for e in prueba.exception]
    assert any(c.value.startswith("Se ven 0 de") for c in prueba.caption)
    quien = next(m for m in prueba.multiselect if m.label == "Quién siente")
    assert quien.value == ["otro"]


@pytest.mark.parametrize("genero", ["articulo_periodistico", "discurso_presidencial", "tuit"])
def test_el_comando_parte_del_genero_de_la_corrida(tmp_path: Path, genero: str) -> None:
    from emoparse.app.components import tab_ejecutar
    from emoparse.genres import attach_genre_presentation, get_genre

    ruta = tmp_path / "corrida.sqlite"
    base = Database(ruta)
    RunsRepository(base).bootstrap(
        RunContext(
            run_id="corrida",
            started_at=datetime.now(UTC),
            config=attach_genre_presentation({}, get_genre(genero)),
        )
    )
    base.close_thread_connection()
    generos = tab_ejecutar._generos_disponibles()
    assert generos[tab_ejecutar._indice_del_run(ruta, generos)] == genero
