"""Informes con reglas: cada cifra se puede rehacer contando sus unidades."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import zipfile
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from emoparse.analysis import graficos, hechos, informes
from emoparse.app import data, exportar_informe, graficos_informe, informe, lectura, precios
from emoparse.cli.commands import informe_cmd
from emoparse.core.backend.base import LLMResponse, TokenUsage
from emoparse.storage.db import Database
from emoparse.storage.models import RunContext
from emoparse.storage.runs import RunsRepository
from emoparse.storage.valoraciones import UnidadAnalizable, ValoracionesRepository
from emoparse.viz import informes as figuras_de_informe

CUENTAS = ("ana", "beto", "caro")
PELIGROSO = "</script><img src=x onerror=alert(1)> malo"


@pytest.fixture
def corrida(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Sesenta posts de tres cuentas: Ana festeja, las otras dos protestan."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ruta = tmp_path / "corrida.sqlite"
    base = Database(ruta)
    RunsRepository(base).bootstrap(
        RunContext(run_id="corrida", started_at=datetime.now(UTC), config={"genre": "tuit"})
    )
    repo = ValoracionesRepository(base)
    textos = {f"p{i:02d}": f"Texto {i} sobre el plan" for i in range(60)}
    textos["p05"] = PELIGROSO
    repo.preparar(UnidadAnalizable(c, 0, t, (0,)) for c, t in textos.items())
    filas = []
    with closing(sqlite3.connect(ruta)) as con:
        for i, (codigo, texto) in enumerate(textos.items()):
            quien = CUENTAS[i % 3]
            festeja = quien == "ana"
            con.execute(
                "INSERT INTO posts (post_id, plataforma, autor_handle, texto, fecha, en_respuesta_a, "
                "cita_a, reframing_payload) VALUES (?, 'bluesky', ?, ?, ?, ?, ?, ?)",
                (
                    codigo,
                    quien,
                    texto,
                    f"2026-01-{1 + i // 3:02d}",
                    f"p{i - 1:02d}" if i % 3 == 1 else None,
                    f"p{i - 2:02d}" if i % 3 == 2 else None,
                    json.dumps({"operacion": "denuncia"}) if i % 3 == 2 else None,
                ),
            )
            con.execute(
                "INSERT INTO discursos (codigo, input, enunciation_payload) VALUES (?, ?, ?)",
                (
                    codigo,
                    json.dumps({"titulo": f"Post {i}", "contenido": texto}),
                    json.dumps({"enunciador": quien}),
                ),
            )
            con.execute(
                "INSERT INTO frases (codigo, unit_idx, frase) VALUES (?, 0, ?)", (codigo, texto)
            )
            for j, emocion in enumerate(["orgullo"] if festeja else ["ira", "miedo"]):
                con.execute(
                    "INSERT INTO emociones (codigo, frase_idx, emocion_idx, experienciador, "
                    "experienciador_marca, tipo_emocion, fuente_marca, fuente_inferencia, "
                    "modo_existencia, estatuto_realizacion, tipo_configuracion, "
                    "caracterizacion_payload) "
                    "VALUES (?, 0, ?, ?, '', ?, '', 'el plan', '', 'realizada', '', ?)",
                    (
                        codigo,
                        j,
                        quien,
                        emocion,
                        json.dumps(
                            {
                                "foria": "euforico" if festeja else "disforico",
                                "intensidad": "alta" if j else "baja",
                                "tipo_atribucion": "auto_atribucion",
                            }
                        ),
                    ),
                )
            if i == 0:
                con.execute(
                    "INSERT INTO judgments (codigo, frase_idx, emocion_idx, coherente, confianza, "
                    "sugerencias) VALUES (?, 0, 0, 0, 'alta', '[]')",
                    (codigo,),
                )
            con.execute(
                "INSERT INTO tecno_entidades (codigo, unit_idx, tipo, valor, valor_norm, inicio, "
                "fin, extra) VALUES (?, 0, 'hashtag', '#x', 'x', 0, 2, ?)",
                (codigo, json.dumps({"funcion": {"funcion": "topico"}})),
            )
            # Ana apoya el plan salvo una vez; los demás lo rechazan.
            favorable = festeja and i != 0
            filas.append(
                {
                    "codigo": codigo,
                    "indice": 0,
                    "texto": texto,
                    "estado": "analizada",
                    "posiciones": [
                        {
                            "responsable": "enunciador",
                            "objeto": objeto,
                            "orientacion": "favorable" if favorable else "desfavorable",
                            "evidencias": [{"tramo": [0, 5], "texto": texto[:5]}],
                        }
                        for objeto in ("el plan", "el plan de Milei", "votar a Milei")[
                            : 3 if i < 12 else 1
                        ]
                    ],
                }
            )
        con.execute("INSERT INTO menciones (id, codigo, unit_idx, marca) VALUES (1, 'p00', 0, 'M')")
        con.execute(
            "INSERT INTO mencion_canonico (mencion_id, canonical_id, status, origin) "
            "VALUES (1, 'milei', 'accepted', 'human')"
        )
        con.commit()
    repo.guardar(filas, "prueba")
    base.close_thread_connection()
    return ruta


def _escribir(ruta: Path, cual: str, **opciones: Any) -> tuple[informes.Informe, pd.DataFrame]:
    plantilla = informe.plantillas()[cual]
    if plantilla.requiere == "dos_grupos":
        opciones.setdefault("comparar", informe.elegir_grupos(ruta, "cuentas", ("ana", "beto")))
    return informe.armar(ruta, plantilla, **opciones)


# ── El motor ────────────────────────────────────────────────────────────────


def _con(oraciones: list[informes.Oracion], valores: dict[str, Any]) -> list[str]:
    plantilla = informes.Plantilla("x", "X", "", (informes.Seccion("S", tuple(oraciones)),))
    escrito = informes.redactar(plantilla, valores)
    return [r.texto for s in escrito.secciones for r in s.renglones]


def test_las_condiciones_comparan_con_numeros_y_con_otros_hechos() -> None:
    valores = {"a": informes.cuenta(3), "b": informes.cuenta(5)}
    oraciones = [
        informes.Oracion("{a|gato|gatos}", {"a": ">=3"}),
        informes.Oracion("no", {"a": ">b"}),
        informes.Oracion("sí", {"a": "<b", "b": "=5"}),
    ]
    assert _con(oraciones, valores) == ["3 gatos", "sí"]


def test_el_singular_la_conjuncion_y_los_miles() -> None:
    assert _con([informes.Oracion("{n|texto|textos}")], {"n": informes.cuenta(1)}) == ["1 texto"]
    lista = informes.enumerar([("miedo", 2, ()), ("ira", 1, ())])
    assert "".join(p.texto for p in lista.partes) == "miedo (2) e ira (1)"
    assert informes.nombres(["agua", "hielo"]) == "agua y hielo"
    assert informes.numero(12345) == "12.345"


@pytest.mark.parametrize(
    "oracion",
    [
        informes.Oracion("{nada}"),
        informes.Oracion("x", {"nada": ">0"}),
        informes.Oracion("x", {"a": "mayor que 3"}),
        informes.Oracion("x", cada="a"),
    ],
)
def test_una_plantilla_mal_escrita_se_explica(oracion: informes.Oracion) -> None:
    with pytest.raises(informes.PlantillaError):
        _con([oracion], {"a": informes.cuenta(1)})


# ── Los informes ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("cual", ["panorama", "posicionamientos", "circulacion", "comparacion"])
def test_cada_cifra_se_puede_comprobar(corrida: Path, cual: str) -> None:
    escrito, unidades = _escribir(corrida, cual)
    existentes = {(c, u) for c, u in zip(unidades["codigo"], unidades["unidad"], strict=True)}
    cifras = escrito.cifras()
    assert len(cifras) >= 4
    for _, _, renglon, parte in cifras:
        assert set(parte.lugares) <= existentes, renglon.texto
        if cual in ("panorama", "comparacion") and parte.texto.isdigit():
            # Cada texto tiene una o dos emociones.
            cantidad = int(parte.texto)
            assert cantidad / 2 <= len(parte.lugares) <= cantidad, renglon.texto


def test_el_panorama_dice_lo_que_hay(corrida: Path) -> None:
    texto = informes.a_markdown(_escribir(corrida, "panorama")[0], referencias=False)
    assert "60 textos, del 1/1/2026 al 20/1/2026" in texto
    assert "100 emociones en 60 unidades, el 100 %" in texto
    assert "ira (40), miedo (40) y orgullo (20)" in texto
    assert "80 % de las emociones, contra 20 % eufóricas" in texto
    assert "El 40 % tiene intensidad alta" in texto
    assert "1 emoción con objeciones" in texto
    assert "**ana**: 20 emociones en 20 textos" in texto


def test_las_posiciones_senalan_lo_que_conviene_mirar(corrida: Path) -> None:
    texto = informes.a_markdown(_escribir(corrida, "posicionamientos")[0], referencias=False)
    assert "84 posiciones sobre 3 objetos" in texto
    assert "**el plan**: 19 a favor y 41 en contra, de 3 actores" in texto
    assert "2 de los 3 objetos involucran a **milei**" in texto
    assert "**beto** y **caro** coinciden en 3 objetos" in texto
    assert "**ana** y **beto** se enfrentan en 3 objetos" in texto
    assert "ana valora «el plan» a favor y en contra." in texto
    assert "ana valora en contra «el plan» en una frase donde siente orgullo." in texto


def test_la_circulacion_cuenta_vinculos_y_tonos(corrida: Path) -> None:
    texto = informes.a_markdown(_escribir(corrida, "circulacion")[0], referencias=False)
    assert "20 respuestas, 20 citas y 0 reposteos" in texto
    assert "40 veces se contesta con algo disfórico a algo eufórico" in texto
    assert "20 citas analizadas: denuncia (20)" in texto


def test_la_comparacion_muestra_solo_diferencias_claras(corrida: Path) -> None:
    texto = informes.a_markdown(_escribir(corrida, "comparacion")[0], referencias=False)
    assert "**emociones disfóricas**: 0 % en ana y 100 % en beto" in texto
    iguales = informe.elegir_grupos(corrida, "cuentas", ("beto", "caro"))
    parejos = _escribir(corrida, "comparacion", comparar=iguales)[0]
    assert "No hay diferencias claras" in informes.a_markdown(parejos)


def test_los_filtros_cambian_el_informe(corrida: Path) -> None:
    emociones = data.get_emociones_filtrables(corrida)
    texto = informes.a_markdown(
        _escribir(corrida, "panorama", emociones=emociones[emociones["foria"] == "euforico"])[0],
        referencias=False,
    )
    assert "20 emociones en 20 unidades" in texto and "Son pocas" in texto


def test_una_corrida_vacia_no_inventa(corrida: Path) -> None:
    with closing(sqlite3.connect(corrida)) as con:
        for tabla in ("emociones", "valoraciones", "tecno_entidades", "judgments"):
            con.execute(f"DELETE FROM {tabla}")
        con.commit()
    for cual in ("panorama", "posicionamientos", "circulacion", "comparacion"):
        assert _escribir(corrida, cual)[0].secciones
    assert "No se detectaron emociones." in informes.a_markdown(_escribir(corrida, "panorama")[0])


def test_no_hay_hechos_sin_usar_ni_plantillas_sin_hechos(corrida: Path) -> None:
    """Todo nombre escrito en una plantilla existe, también dentro de las listas."""
    unidades = data.get_unidades(corrida)
    emociones = hechos.preparar(data.get_emociones_filtrables(corrida))
    posiciones = data.get_posiciones(corrida)
    nombres: set[str] = set()
    for valores in (
        hechos.del_corpus(unidades, {}),
        hechos.de_emociones(unidades, emociones),
        hechos.de_la_evolucion(unidades, emociones, {}),
        informe._de_circulacion(corrida),
        informe._de_posiciones(corrida, emociones),
        hechos.de_los_grupos(informe._grupos(corrida, "cuentas"), unidades, emociones),
        hechos.de_una_comparacion(
            *informe.elegir_grupos(corrida, "cuentas", ("ana", "beto")), unidades, emociones
        ),
    ):
        for clave, valor in valores.items():
            nombres.add(clave)
            if isinstance(valor, list) and valor:
                nombres |= set(valor[0])
    assert not posiciones.empty
    for plantilla in informe.plantillas().values():
        for seccion in plantilla.secciones:
            for o in seccion.oraciones:
                usados = set(re.findall(r"\{([a-z0-9_]+)", o.texto)) | set(o.si)
                usados |= {o.cada} - {""}
                usados |= {
                    v for c in o.si.values() if re.fullmatch(r"[a-z_]+", v := c.lstrip("<>= "))
                }
                assert usados <= nombres, (plantilla.id, o.texto, usados - nombres)


# ── Salidas ─────────────────────────────────────────────────────────────────


def test_la_pagina_no_ejecuta_lo_que_diga_un_texto(corrida: Path) -> None:
    pagina = informes.a_html(*_escribir(corrida, "panorama"))
    assert pagina.count("</script>") == 2
    assert "<img" not in pagina
    datos = json.loads(re.search(r'id="datos">(.*?)</script>', pagina, re.S)[1])
    assert PELIGROSO in [t for _, t in datos["textos"]]


def test_el_csv_lleva_el_mismo_numero_que_el_texto(corrida: Path) -> None:
    escrito, unidades = _escribir(corrida, "panorama")
    tabla = informes.evidencias(escrito, unidades)
    numeradas = {int(n) for n in re.findall(r"\[(\d+)\]", informes.a_markdown(escrito))}
    assert numeradas == set(tabla["cifra"]) == set(range(1, len(numeradas) + 1))


def test_la_orden_de_terminal_deja_los_tres_archivos(corrida: Path, tmp_path: Path) -> None:
    import argparse

    analizador = argparse.ArgumentParser()
    informe_cmd.register(analizador.add_subparsers())
    salida = tmp_path / "salida"
    orden = ["informe", "--db", str(corrida), "--plantilla", "comparacion", "--out", str(salida)]
    assert informe_cmd.handle(analizador.parse_args(orden)) == 0
    assert {p.suffix for p in salida.iterdir()} == {".html", ".md", ".csv"}
    for mala in (["--comparar", "ana", "nadie"], ["--sin", "Nada"]):
        assert informe_cmd.handle(analizador.parse_args([*orden, *mala])) == 1


# ── Gráficos ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("cual", "esperados"),
    [
        ("panorama", ["evolucion"]),
        ("posicionamientos", ["objetos"]),
        ("circulacion", ["cuentas", "tonos"]),
        ("comparacion", ["forias_frente"]),
    ],
)
def test_cada_grafico_se_dibuja_o_dice_por_que_no(
    corrida: Path, cual: str, esperados: list[str]
) -> None:
    pytest.importorskip("networkx")
    escrito = _escribir(corrida, cual)[0]
    hechos_ = [g.id for g in escrito.graficos]
    assert set(esperados) <= set(hechos_)
    assert len(hechos_) + len(escrito.faltan) == len(informe.plantillas()[cual].graficos)
    assert [g.numero for g in escrito.graficos] == list(range(1, len(hechos_) + 1))
    for g in escrito.graficos:
        assert g.figura.data and g.figura.layout.height
        assert g.como_se_lee and g.muestra and g.no_dice


def test_toda_explicacion_usa_hechos_de_su_grafico(corrida: Path) -> None:
    """Un nombre mal escrito en el archivo se ve acá y no al abrir un informe."""
    pytest.importorskip("networkx")
    unidades = data.get_unidades(corrida)
    emociones = hechos.preparar(data.get_emociones_filtrables(corrida))
    emociones["emocion"] = [f"e{i % 4}" for i in range(len(emociones))]
    posiciones = data.get_posiciones(corrida)
    posiciones = pd.concat([posiciones, posiciones.assign(quien="otro"), posiciones])
    posiciones["objeto_visible"] = [f"o{i % 2}" for i in range(len(posiciones))]
    comparar = informe.elegir_grupos(corrida, "cuentas", ("ana", "beto"))
    datos = graficos_informe.Datos(
        unidades, emociones, {}, posiciones, data.get_posts_con_foria(corrida), comparar
    )
    usados_en: dict[str, informes.Explicacion] = {}
    for plantilla in informe.plantillas().values():
        usados_en |= plantilla.graficos
    assert set(usados_en) == set(graficos_informe.GRAFICOS)
    for cual, explicacion in usados_en.items():
        nombres = set(graficos_informe.GRAFICOS[cual](datos)[1]) | {"a", "b"}
        for o in (*explicacion.como_se_lee, *explicacion.muestra):
            usados = set(re.findall(r"\{([a-z0-9_]+)", o.texto)) | set(o.si)
            assert usados <= nombres, (cual, o.texto, usados - nombres)


def test_las_cifras_de_un_grafico_tambien_se_comprueban(corrida: Path) -> None:
    pytest.importorskip("networkx")
    escrito, unidades = _escribir(corrida, "circulacion")
    cuentas = next(g for g in escrito.graficos if g.id == "cuentas")
    assert "La que más recibe es **ana**" in "".join(
        p.texto for r in cuentas.muestra for p in r.partes
    )
    vinculos = next(p for r in cuentas.muestra for p in r.partes if p.lugares)
    tabla = informes.evidencias(escrito, unidades)
    assert set(tabla.loc[tabla["valor"] == vinculos.texto, "codigo"]) >= {
        c for c, _ in vinculos.lugares
    }


def test_una_corrida_larga_se_lee_por_bloques() -> None:
    n = 2 * graficos.MAXIMO_UNIDADES
    unidades = pd.DataFrame(
        {"codigo": [f"t{i:04d}" for i in range(n)], "unidad": 0, "texto": "x", "titulo": ""}
    )
    emociones = pd.DataFrame(
        {
            "codigo": unidades["codigo"],
            "frase_idx": 0,
            "emocion_idx": 0,
            "intensidad": "alta",
            "foria": ["euforico"] * (n // 2) + ["disforico"] * (n // 2),
        }
    )
    tabla, propios = graficos.de_evolucion(unidades, emociones, {})
    assert tabla["unidades"].sum() == n and propios["g_bloque"].valor == n // len(tabla)
    assert propios["g_cambios"].valor == 1
    assert figuras_de_informe.por_bloques(tabla).data
    corta, propios = graficos.de_evolucion(unidades.head(100), emociones, {})
    assert not isinstance(corta, pd.DataFrame) and propios["g_bloque"].valor == 0


def test_un_empate_no_se_resuelve_por_orden_alfabetico() -> None:
    emociones = pd.DataFrame(
        {
            "codigo": [f"t{i}" for i in range(9)],
            "frase_idx": 0,
            "foria": "disforico",
            "emocion": ["ira", "miedo", "asco"] * 3,
        }
    )
    _, propios = graficos.de_frecuencias(emociones)
    assert propios["g_empatadas"].valor == 3
    assert propios["g_primeras"].partes[0].texto == "asco, ira y miedo"
    with pytest.raises(graficos.NoAlcanza, match="menos de 8"):
        graficos.de_frecuencias(emociones.head(5))


def test_se_elige_que_secciones_y_graficos_van(corrida: Path) -> None:
    completa = informe.plantillas()["panorama"]
    elegida = completa.sin(["Ante qué"], ["evolucion"])
    escrito, _ = informe.armar(corrida, elegida)
    assert "Ante qué" not in [s.titulo for s in escrito.secciones]
    assert "evolucion" not in [g.id for g in escrito.graficos]
    assert "Ante qué" in [s.titulo for s in completa.secciones]
    assert not informe.armar(corrida, completa, con_graficos=False)[0].graficos


def test_la_pagina_lleva_los_graficos_adentro(corrida: Path) -> None:
    escrito, unidades = _escribir(corrida, "panorama")
    pagina = exportar_informe.a_pagina(escrito, unidades)
    assert pagina.count("class='grafico'") == len(escrito.graficos) > 0
    assert not re.search(r"<script[^>]+src=", pagina)
    datos = json.loads(re.search(r'id="datos">(.*?)</script>', pagina, re.S)[1])
    assert len(datos["graficos"]) == len(escrito.graficos)
    sin = informe.armar(corrida, informe.plantillas()["panorama"], con_graficos=False)
    assert len(exportar_informe.a_pagina(*sin)) < len(pagina) / 10


def test_word_lleva_el_texto_las_imagenes_y_sus_epigrafes(corrida: Path) -> None:
    docx = pytest.importorskip("docx")
    import base64
    import io

    punto = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    escrito, _ = _escribir(corrida, "panorama")
    imagenes = {g.id: punto for g in escrito.graficos}
    documento = docx.Document(io.BytesIO(exportar_informe.a_docx(escrito, imagenes)))
    titulos = [p.text for p in documento.paragraphs if p.style.name == "Heading 1"]
    assert titulos == [s.titulo for s in escrito.secciones]
    epigrafes = [p for p in documento.paragraphs if p.style.name == "Caption"]
    assert len(documento.inline_shapes) == len(epigrafes) == len(escrito.graficos) > 0
    assert "**" not in "".join(p.text for p in documento.paragraphs)
    with zipfile.ZipFile(io.BytesIO(exportar_informe.a_zip(escrito, imagenes))) as z:
        assert len(z.namelist()) == len(escrito.graficos) + 1


def test_si_falta_un_componente_se_dice_como_instalarlo(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    escrito, _ = _escribir(corrida, "panorama")
    monkeypatch.setitem(sys.modules, "kaleido", None)
    monkeypatch.setitem(sys.modules, "docx", None)
    with pytest.raises(exportar_informe.FaltaComponente) as imagen:
        exportar_informe.a_imagenes(escrito.graficos)
    with pytest.raises(exportar_informe.FaltaComponente) as word:
        exportar_informe.a_docx(escrito, {})
    assert imagen.value.comando == word.value.comando == exportar_informe.INSTALAR
    assert exportar_informe.a_imagenes([]) == {}


def test_las_imagenes_salen_en_buena_resolucion(corrida: Path) -> None:
    pytest.importorskip("kaleido")
    escrito, _ = _escribir(corrida, "comparacion")
    try:
        imagenes = exportar_informe.a_imagenes(escrito.graficos[:1])
    except exportar_informe.FaltaComponente:
        pytest.skip("no hay Chrome")
    (imagen,) = imagenes.values()
    assert imagen.startswith(b"\x89PNG") and int.from_bytes(imagen[16:20], "big") >= 2000


# ── Lectura con un modelo externo ───────────────────────────────────────────


def test_el_tope_acorta_la_salida_o_frena() -> None:
    precio = precios.Precio("openai", 2.0, 10.0)
    holgado = lectura.presupuestar("x" * 3000, precio, 1.0, 2000)
    assert holgado.salida == 2000 and holgado.maximo < 1.0
    justo = lectura.presupuestar("x" * 3000, precio, 0.01, 2000)
    assert lectura.SALIDA_MINIMA <= justo.salida < 2000 and justo.maximo <= 0.01
    assert not lectura.presupuestar("x" * 3000, precio, 0.002, 2000).alcanza


def test_la_lectura_envia_solo_el_informe_y_anota_el_gasto(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pedidos: list[dict[str, Any]] = []

    class Falso:
        def __enter__(self) -> Falso:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def generate(self, system: str, user: str, *, max_tokens: int) -> LLMResponse:
            pedidos.append({"system": system, "user": user, "max_tokens": max_tokens})
            return LLMResponse(None, " Lectura. ", TokenUsage(1000, 500), 1.0, "m", False, "stop")

    monkeypatch.setattr(lectura, "build_backend", lambda *_: Falso())
    texto = informes.a_markdown(_escribir(corrida, "panorama")[0], referencias=False)
    precio = precios.Precio("openai", 2.0, 10.0)
    presupuesto = lectura.presupuestar(texto, precio, 0.05, 1500)
    registro = lectura.leer(corrida, texto, "Panorama", "m", precio, presupuesto)
    assert registro["dolares"] == pytest.approx(0.007) and registro["texto"] == "Lectura."
    assert lectura.anteriores(corrida) == [registro]
    assert pedidos[0]["max_tokens"] == 1500
    assert "Texto 7 sobre el plan" not in pedidos[0]["user"] + pedidos[0]["system"]


def test_un_modelo_sin_temperatura_no_la_recibe(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from emoparse.core.backend.registry import build_backend

    enviados: list[dict[str, Any]] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        enviados.append(json.loads(pedido.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "content": [{"type": "text", "text": "ok"}],
                "stop_reason": "end_turn",
                "usage": {},
            },
        )

    for proveedor in ("openai", "anthropic"):
        for configuracion, esperada in (({"temperature": None}, None), ({}, 0.0)):
            backend: Any = build_backend(
                "m", {"backend": proveedor, "model_id": "m", "api_key": "k", **configuracion}
            )
            backend._http = httpx.Client(
                base_url="https://prueba", transport=httpx.MockTransport(responder)
            )
            assert backend.generate("s", "u").raw == "ok"
            assert enviados[-1].get("temperature") == esperada


# ── Precios ─────────────────────────────────────────────────────────────────


def test_de_la_lista_publica_solo_quedan_modelos_utilizables() -> None:
    def modelo(**cambios: Any) -> dict[str, Any]:
        base = {
            "litellm_provider": "openai",
            "mode": "chat",
            "input_cost_per_token": 1e-6,
            "output_cost_per_token": 4e-6,
        }
        return base | cambios

    publicados = {
        "bueno": modelo(),
        "azure/bueno": modelo(),
        "bueno-2026-01-01": modelo(),
        "vencido": modelo(deprecation_date="2026-01-01"),
        "otro": modelo(litellm_provider="groq"),
        "vectores": modelo(mode="embedding"),
        "gratis": modelo(output_cost_per_token=0),
    }
    assert precios.interpretar(publicados, "2026-12-17") == {
        "bueno": precios.Precio("openai", 1.0, 4.0)
    }


def test_un_precio_puesto_a_mano_sobrevive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMOPARSE_KNOWLEDGE_DIR", str(tmp_path))
    assert precios.leer() is None
    precios.guardar(precios.Lista("2026-01-01", {"a": precios.Precio("openai", 1.0, 2.0)}))
    lista = precios.poner("propio", "anthropic", 3.0, 4.0)
    assert lista.modelos["propio"].a_mano and "a" in lista.modelos
    assert precios.leer() == lista
    assert lista.dias(date(2026, 2, 10)) == 40
    (tmp_path / "precios_modelos.json").write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="No se puede leer"):
        precios.leer()


def test_los_precios_que_vienen_se_leen() -> None:
    lista = precios.leer()
    assert lista is not None and {p.proveedor for p in lista.modelos.values()} == set(
        precios.PROVEEDORES
    )


# ── La página ───────────────────────────────────────────────────────────────


def test_la_pagina_de_informes_abre_con_la_lectura_apagada(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    for variable in precios.PROVEEDORES.values():
        monkeypatch.delenv(variable, raising=False)

    def abrir(ruta: object) -> None:
        from emoparse.app.components import tab_informes

        tab_informes.render(ruta, ruta)

    prueba = AppTest.from_function(abrir, args=(corrida,), default_timeout=60).run()
    for cual in ("panorama", "posicionamientos", "circulacion", "comparacion"):
        prueba.session_state["inf_plantilla"] = cual
        prueba.run()
        assert not prueba.exception, [e.value for e in prueba.exception]
    assert not prueba.error
    assert all(b.label != "Enviar" for b in prueba.button)
    prueba.toggle(key="inf_lectura").set_value(True).run()
    assert any("Falta la clave" in i.value for i in prueba.info)
    assert all(b.label != "Enviar" for b in prueba.button)


def test_la_pagina_deja_elegir_y_dice_que_falta_para_word(
    corrida: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def sin_navegador(_: object) -> dict[str, bytes]:
        raise exportar_informe.FaltaComponente("Falta Chrome.", "orden para instalarlo")

    monkeypatch.setattr(exportar_informe, "a_imagenes", sin_navegador)

    def abrir(ruta: object) -> None:
        from emoparse.app.components import tab_informes

        tab_informes.render(ruta, ruta)

    prueba = AppTest.from_function(abrir, args=(corrida,), default_timeout=60).run()
    prueba.button(key="inf_preparar").click().run()
    assert any("Falta Chrome." in i.value for i in prueba.info)
    assert any(c.value == "orden para instalarlo" for c in prueba.code)
    for casilla in prueba.checkbox:
        if casilla.key.startswith("inf_sec_"):
            casilla.set_value(False)
    prueba.run()
    assert not prueba.exception and any("al menos una sección" in i.value for i in prueba.info)
