"""Módulo de valoración: equivalencia congelada, límites y corrida sin modelo."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from emoparse.storage.schema import ALL_TABLES_DDL
from emoparse.valoracion import anotacion, contratos, ejecucion, modelo, parser
from emoparse.valoracion.analisis import agrupar, analizar
from emoparse.valoracion.deteccion import cruzar
from emoparse.valoracion.gramatica import GramaticaExcesiva
from emoparse.valoracion.unidades import Unidad, desde_base, desde_jsonl, parrafos, ventanas

CASOS = json.loads(Path(__file__).with_name("valoracion_congelada.json").read_text("utf-8"))


def _huella(*partes: str) -> str:
    return hashlib.sha256("\0".join(partes).encode()).hexdigest()[:16]


@pytest.mark.contract
@pytest.mark.parametrize("caso", CASOS, ids=[str(i) for i in range(len(CASOS))])
def test_mismas_consultas_y_mismo_resultado(caso: dict[str, Any]) -> None:
    """Instrucciones, textos, gramáticas y límites son los de la versión medida."""
    pendientes = iter(caso["consultas"])

    def consultar(
        fase: str, sistema: str, usuario: str, contrato: contratos.Contrato, tokens: int
    ) -> dict[str, Any]:
        previa = next(pendientes)
        assert fase == previa["fase"]
        assert _huella(sistema, usuario, contrato[1], str(tokens)) == previa["huella"], fase
        return contrato[0].model_validate_json(previa["respuesta"]).model_dump()

    resultado = analizar(Unidad(**caso["unidad"]), caso["grafos"], consultar)
    assert next(pendientes, None) is None
    assert json.loads(json.dumps(resultado.posiciones)) == caso["posiciones"]


@pytest.mark.contract
def test_los_casos_recorren_todas_las_fases() -> None:
    fases = {re.sub(r"\d+", "N", x["fase"]) for caso in CASOS for x in caso["consultas"]}
    assert fases == {
        "NOTA_C", "POL_MARCO", "POL_G_N_OCURRENCIA", "POL_G_N_FUENTE", "POL_AP_N_OCURRENCIA",
        "POL_AP_N_FUENTE", "D_POS", "D_REC_N", "O_POS", "O_REC_N", "L_POS", "L_REC_N",
        "OBJETO_CTX", "ORIENTACION_E",
    }  # fmt: skip


@pytest.mark.contract
def test_las_evidencias_son_literales() -> None:
    for caso in CASOS:
        texto = caso["unidad"]["texto"]
        for posicion in caso["posiciones"]:
            for x in [posicion, *posicion["variantes"]]:
                assert all(texto[slice(*e["tramo"])] == e["texto"] for e in x["evidencias"])
                assert all(texto[slice(*tramo)] == x["ancla"] for tramo in x["tramos_ancla"])


@pytest.mark.contract
def test_el_modulo_no_carga_el_pipeline() -> None:
    codigo = (
        "import sys, emoparse.valoracion.__main__;"
        "assert not [m for m in sys.modules if m.startswith(('emoparse.pipeline', 'spacy'))]"
    )
    subprocess.run([sys.executable, "-c", codigo], check=True)


@pytest.mark.unit
def test_ventanas() -> None:
    unidad = Unidad("d", 0, "Una. Dos. Tres. Cuatro. Cinco.", "Antes.", "Después.")
    vistas = ventanas(unidad)
    assert [v.texto for v in vistas] == ["Una. Dos. Tres.", "Tres. Cuatro. Cinco."]
    assert vistas[1].vecindad == "Antes.\nUna. Dos.\nDespués."
    assert all(unidad.texto[v.desde :].startswith(v.texto) for v in vistas)
    assert [v.texto for v in ventanas(Unidad("d", 0, "Una sola"))] == ["Una sola"]


@pytest.mark.unit
def test_anotacion_reversible() -> None:
    for caso in CASOS:
        for superficie in (x[k] for x in caso["grafos"] for k in ("u", "c")):
            numeradas = {t["i"] for t in superficie["tokens"]}
            anotado, cruzadas = anotacion.anotar(superficie, numeradas)
            texto, finales, tramos = anotacion.leer(anotado)
            assert texto == superficie["text"]
            assert finales == {t["i"]: t["end"] for t in superficie["tokens"]}
            assert len(tramos) + len(cruzadas) == len(superficie["candidates"])


@pytest.mark.unit
def test_ancla_de_un_objeto_nombrado_sólo_en_el_contexto() -> None:
    schema, _ = contratos.objetos("Es el mejor de la historia.", "Habló de Adolfo Cambiaso.")
    objeto = {
        "objeto_raw": "Cambiaso", "justificacion": "Lo elogia.", "orientacion": "favorable",
    }  # fmt: skip
    schema.model_validate({"objetos": [{**objeto, "ancla_objeto": "Adolfo Cambiaso"}]})
    with pytest.raises(ValueError):
        schema.model_validate({"objetos": [{**objeto, "ancla_objeto": "Lionel Messi"}]})


@pytest.mark.unit
@pytest.mark.parametrize("texto", ["ja" * 100, "x" * 200, "Muy " * 200 + "bien."])
def test_textos_repetitivos(texto: str) -> None:
    voces = contratos.ContratosVoces(texto, "")
    for contrato in (
        voces.ocurrencia(None),
        voces.fuente(True),
        contratos.deteccion_directa(texto, ""),
        contratos.objetos(texto, ""),
    ):
        assert contrato[1].count("(" * 101) == 0


@pytest.mark.unit
def test_gramatica_excesiva() -> None:
    """Un caso degenerado se informa; no interrumpe la corrida ni se recorta."""
    with pytest.raises(GramaticaExcesiva):
        contratos.ContratosVoces("ja" * 400, "").ocurrencia(None)


@pytest.mark.unit
def test_rescate_y_desacuerdo() -> None:
    unidad = "El plan es bueno. El ministro miente."
    directas = [
        {"tipo_responsable": "enunciador", "orientacion": o, "ancla_objeto": a, "evidencia": e}
        for o, a, e in (
            ("desfavorable", "El plan", "El plan es bueno"),
            ("desfavorable", "El ministro", "El ministro miente"),
        )
    ]
    final = {
        "tipo_responsable": "enunciador", "orientacion": "favorable",
        "evidencias": [{"start": 0, "end": 17, "text": unidad[:17]}],
    }  # fmt: skip
    rescatadas, desacuerdos = cruzar(directas, [final], unidad, "")
    assert [x["ancla_objeto"] for x in rescatadas] == ["El ministro"]
    assert [x["ancla_objeto"] for x in desacuerdos] == ["El plan"]


@pytest.mark.unit
def test_agrupar_conserva_las_variantes() -> None:
    def posicion(objeto: str, orientacion: str = "favorable") -> dict[str, Any]:
        return {
            "responsable": "enunciador", "fuente": None, "tramo_fuente": None, "objeto": objeto,
            "orientacion": orientacion, "tramos_ancla": [[0, 7]],
            "evidencias": [{"tramo": [0, 16], "texto": "El plan es bueno"}],
        }  # fmt: skip

    grupos = agrupar([posicion("el plan"), posicion("plan"), posicion("el plan", "desfavorable")])
    assert [(x["orientacion"], len(x["variantes"])) for x in grupos] == [
        ("favorable", 1),
        ("desfavorable", 0),
    ]


# ── Servidor simulado ────────────────────────────────────────────────────────


class Simulado:
    """llama-server mínimo: cuenta palabras y responde siempre vacío."""

    def __init__(self, final: str = "stop", tokens: int = 100) -> None:
        self.final, self.tokens, self.vivo = final, tokens, True
        self.recibidas: list[dict[str, Any]] = []

    def __call__(self, solicitud: httpx.Request) -> httpx.Response:
        if not self.vivo:
            raise httpx.ConnectError("caído")
        if solicitud.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        datos = json.loads(solicitud.content)
        if solicitud.url.path == "/tokenize":
            return httpx.Response(200, json={"tokens": [0] * self.tokens})
        self.recibidas.append(datos)
        clave = re.search(r'^root ::= .*?"\\"(\w+)\\""', datos["grammar"], re.MULTILINE)
        assert clave is not None
        contenido = json.dumps({clave.group(1): []})
        opcion = {"message": {"content": contenido}, "finish_reason": self.final}
        return httpx.Response(200, json={"choices": [opcion]})

    def cliente(self) -> modelo.Servidor:
        return modelo.Servidor(transporte=httpx.MockTransport(self))


@pytest.mark.unit
def test_solicitud_y_traza() -> None:
    simulado, trazas = Simulado(), []
    with simulado.cliente() as servidor:
        servidor.registrar = trazas.append
        assert servidor("NOTA_C", "s", "u", contratos.nota(), 300) == {"notas": []}
    enviada = simulado.recibidas[0]
    assert enviada | modelo.MUESTREO == enviada
    assert enviada["max_tokens"] == 300 and enviada["grammar"] == contratos.nota()[1]
    assert [m["role"] for m in enviada["messages"]] == ["system", "user"]
    assert trazas[0]["tokens_entrada"] == 100 and "error" not in trazas[0]


@pytest.mark.unit
def test_lo_que_no_cabe_no_se_envia() -> None:
    simulado = Simulado(tokens=3800)
    with simulado.cliente() as servidor, pytest.raises(modelo.NoCabe):
        servidor("NOTA_C", "s", "u", contratos.nota(), 300)
    assert simulado.recibidas == []
    with Simulado(final="length").cliente() as servidor, pytest.raises(modelo.FalloTecnico):
        servidor("NOTA_C", "s", "u", contratos.nota(), 300)


def _grafos(textos: list[tuple[str, str]]) -> list[dict[str, Any]]:
    def superficie(texto: str) -> dict[str, Any]:
        tokens = [
            {
                "i": i, "text": m.group(), "start": m.start(), "end": m.end(), "head": 1,
                "dep": "ROOT" if i == 1 else "dep", "pos": "NOUN", "morph": "",
            }
            for i, m in enumerate(re.finditer(r"\w+|[^\w\s]", texto), 1)
        ]  # fmt: skip
        return {"text": texto, "tokens": tokens, "candidates": {}, "predicaciones": []}

    return [{"u": superficie(a), "c": superficie(b)} for a, b in textos]


@pytest.mark.contract
def test_corrida_reanudable(tmp_path: Path) -> None:
    unidades = [Unidad("a", i, f"Texto número {i}.") for i in range(3)]
    simulado, mensajes = Simulado(), []
    with simulado.cliente() as servidor:
        resumen = ejecucion.ejecutar(
            unidades[:2], tmp_path, servidor, _grafos, informar=mensajes.append
        )
        assert resumen == {
            "unidades": 2, "analizadas": 2, "no_analizadas": 0, "posiciones": 0,
        }  # fmt: skip
        hechas = len(simulado.recibidas)
        with (tmp_path / ejecucion.RESULTADOS).open("a") as salida:
            salida.write('{"id": "a::2", "cor')  # interrupción a mitad de una línea
        ejecucion.ejecutar(unidades, tmp_path, servidor, _grafos, informar=mensajes.append)
        assert "1 pendientes" in mensajes[-2] and len(simulado.recibidas) > hechas
        assert len(ejecucion.leer_resultados(tmp_path)) == 3
        simulado.tokens = 4000
        resumen = ejecucion.ejecutar(
            [*unidades, Unidad("b", 0, "Otro.")],
            tmp_path,
            servidor,
            _grafos,
            informar=mensajes.append,
        )
        assert (resumen["analizadas"], resumen["no_analizadas"]) == (3, 1)
        simulado.vivo = False
        with pytest.raises(ConnectionError):
            ejecucion.ejecutar([Unidad("c", 0, "Otro.")], tmp_path, servidor, _grafos, informar=str)
    ficha = tmp_path / ejecucion.FICHA
    ficha.write_text(ficha.read_text("utf-8").replace('"1.0"', '"0.9"'), "utf-8")
    with pytest.raises(ValueError, match="otra versión"):
        ejecucion.ejecutar([], tmp_path, servidor, _grafos, informar=str)


@pytest.mark.contract
def test_tabla(tmp_path: Path) -> None:
    caso = CASOS[0]
    fila = {
        "id": "x", "codigo": "x", "indice": 0, "texto": caso["unidad"]["texto"],
        "metadatos": {"genero": "tuit"}, "posiciones": caso["posiciones"],
    }  # fmt: skip
    (tmp_path / ejecucion.RESULTADOS).write_text(json.dumps(fila) + "\n", "utf-8")
    assert ejecucion.tabla(tmp_path) == len(caso["posiciones"]) > 0
    with (tmp_path / ejecucion.TABLA).open(encoding="utf-8-sig", newline="") as entrada:
        filas = list(csv.DictReader(entrada))
    assert [f["objeto"] for f in filas] == [x["objeto"] for x in caso["posiciones"]]


# ── Lectura del corpus ───────────────────────────────────────────────────────


def _base(ruta: Path, genero: str, documentos: dict[str, dict[str, Any]]) -> bytes:
    base = sqlite3.connect(ruta)
    for sentencia in ALL_TABLES_DDL:
        base.execute(sentencia)
    base.execute(
        "INSERT INTO runs (run_id, started_at, config) VALUES (?, ?, ?)",
        ("r", "2026-01-01", json.dumps({"genre": genero})),
    )
    for codigo, entrada in documentos.items():
        base.execute(
            "INSERT INTO discursos (codigo, input) VALUES (?, ?)", (codigo, json.dumps(entrada))
        )
        for i, frase in enumerate(entrada.get("frases", [entrada["contenido"]])):
            base.execute(
                "INSERT INTO frases (codigo, unit_idx, frase) VALUES (?, ?, ?)", (codigo, i, frase)
            )
    base.commit()
    base.close()
    return ruta.read_bytes()


@pytest.mark.contract
def test_discursos_por_parrafo_sin_tocar_la_base(tmp_path: Path) -> None:
    uno, dos = "Primer párrafo del discurso. Con dos oraciones.", "Segundo párrafo del discurso."
    ruta = tmp_path / "run.sqlite"
    entrada = {
        "contenido": f"{uno}\n\n{dos}", "titulo": "T", "fecha": "2026-01-01",
        "frases": ["Primer párrafo del discurso.", "Con dos oraciones.", dos],
    }  # fmt: skip
    antes = _base(ruta, "discurso_presidencial", {"d": entrada})
    unidades = list(desde_base(ruta, "discurso_presidencial"))
    assert [u.texto for u in unidades] == [uno, dos]
    assert (unidades[0].posterior, unidades[1].anterior) == (dos, uno)
    assert json.loads(unidades[0].marco)["titulo"] == "T"
    assert ruta.read_bytes() == antes


@pytest.mark.contract
def test_posts_con_su_hilo(tmp_path: Path) -> None:
    ruta = tmp_path / "run.sqlite"
    _base(ruta, "tuit", {k: {"contenido": f"Post {k}"} for k in ("raiz", "medio", "hoja")})
    base = sqlite3.connect(ruta)
    for codigo, padre in (("raiz", None), ("medio", "raiz"), ("hoja", "medio")):
        base.execute(
            "INSERT INTO posts (post_id, plataforma, autor_handle, texto, en_respuesta_a)"
            " VALUES (?, 'bluesky', 'cuenta', ?, ?)",
            (codigo, f"Post {codigo}", padre),
        )
    base.commit()
    base.close()
    unidades = {u.codigo: u for u in desde_base(ruta, "tuit")}
    assert (unidades["medio"].anterior, unidades["medio"].posterior) == ("Post raiz", "Post hoja")
    assert unidades["hoja"].anterior == "Post raiz\nPost medio"


@pytest.mark.unit
def test_parrafos_largos_se_dividen_entre_oraciones() -> None:
    oracion = "Esta oración tiene un largo considerable y termina acá."
    partes = parrafos(" ".join([oracion] * 60))
    assert len(partes) > 1 and all(len(p) <= 1300 and p.endswith(".") for p in partes)
    assert " ".join(partes) == " ".join([oracion] * 60)
    assert parrafos("Gracias.\r\n\r\n***\n¡Viva  la libertad!") == [
        "Gracias.",
        "¡Viva la libertad!",
    ]


@pytest.mark.unit
def test_jsonl(tmp_path: Path) -> None:
    ruta = tmp_path / "unidades.jsonl"
    ruta.write_text('{"codigo": "a", "texto": " Hola. ", "titulo": null}\n\n', "utf-8")
    assert list(desde_jsonl(ruta)) == [
        Unidad("a", 0, "Hola.", metadatos=dict.fromkeys(("genero", "fecha", "fuente", "titulo", "autor_handle"), ""))
    ]  # fmt: skip
    ruta.write_text('{"codigo": "a", "texto": "x"}\n{"codigo": "a", "texto": "y"}\n', "utf-8")
    with pytest.raises(ValueError, match="repetida"):
        list(desde_jsonl(ruta))


@pytest.mark.unit
def test_falta_el_analizador(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="preparar"):
        parser.analizar([("Hola.", "")], tmp_path)
