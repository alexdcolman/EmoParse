"""Versiones de prompts y etapas rehechas: lo único que cambia es lo que se editó."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from emoparse.analysis import cambios
from emoparse.app import data, edicion, etapas, rehacer
from emoparse.cli.__main__ import main
from emoparse.core import versiones
from emoparse.core.backend.exceptions import BackendError
from emoparse.core.backend.registry import BackendRegistry
from emoparse.core.prompts import _loader
from emoparse.knowledge.loader import KnowledgeLoader
from tests.factories import BackendDeHuella

RAIZ = Path(__file__).resolve().parents[2]
ETAPAS = (
    "technoparse,emoji_affect,hashtag_semiotics,tecno_usage,summarizer,metadata,enunciation,"
    "actors,emotions,explode_emotions,deixis,normalize_emotions,characterizer,reframing,actants,"
    "judge,semas"
)


def _posts() -> list[dict[str, object]]:
    """Dos hilos de tres posts, cuatro sueltos, una cita y un reposteo sin texto."""
    textos = (
        ("ana", "Otra vez suben las tarifas 😡😡 Es una VERGÜENZA #tarifazo", "", ""),
        ("beto", "@ana.test hay que mirar los números antes de enojarse", "0", ""),
        ("ana", "@beto.test los números no pagan mi factura 🙃", "1", ""),
        ("caro", "Qué ORGULLO ver la escuela llena de pibes 💪 #educación", "", ""),
        ("dani", "@caro.test ojalá dure, la última vez nos prometieron lo mismo", "3", ""),
        ("caro", "@dani.test esta vez lo hicimos nosotros", "4", ""),
        ("eva", "Tengo miedo de que cierren el hospital #salud", "", ""),
        ("fede", "Ganamos!!! No lo puedo creer 😂 #mundial", "", ""),
        ("gabi", "Nadie se acuerda de los jubilados #tarifazo", "", ""),
        ("hugo", "Miren lo que dicen, es increíble", "", "6"),
        ("ines", "Me da tristeza la plaza vacía un domingo", "", ""),
        ("juan", "", "", "7"),
    )
    codigo = "at://did:plc:{}/app.bsky.feed.post/{}".format
    codigos = [codigo(quien, i) for i, (quien, *_) in enumerate(textos)]
    salida = []
    for i, (quien, texto, responde, otro) in enumerate(textos):
        salida.append(
            {
                "id": codigos[i],
                "plataforma": "bluesky",
                "autor_handle": f"{quien}.test",
                "texto": texto,
                "fecha": f"2026-05-{i + 1:02d}T12:00:00Z",
                "lang": "es",
                "tipo": "reply"
                if responde
                else "quote"
                if otro and texto
                else "repost"
                if otro
                else "original",
                "conversacion_id": codigos[3 * (i // 3)] if responde else None,
                "en_respuesta_a": codigos[int(responde)] if responde else None,
                "cita_a": codigos[int(otro)] if otro and texto else None,
                "reposteo_a": codigos[int(otro)] if otro and not texto else None,
                "media": [],
            }
        )
    return salida


@pytest.fixture
def modelo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> BackendDeHuella:
    """Un modelo de mentira, en una carpeta de trabajo con los recursos del proyecto."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(versiones.VARIABLE, raising=False)
    monkeypatch.delenv("EMOPARSE_KNOWLEDGE_DIR", raising=False)
    (tmp_path / "knowledge").symlink_to(RAIZ / "knowledge")
    backend = BackendDeHuella("prueba")
    monkeypatch.setattr(BackendRegistry, "get", lambda self, alias: backend)
    return backend


@pytest.fixture
def corrida(modelo: BackendDeHuella, tmp_path: Path) -> Path:
    """Doce posts inventados, con hilos, citas y marcas, y todas sus etapas."""
    lineas = [json.dumps(p, ensure_ascii=False) for p in _posts()]
    (tmp_path / "posts.jsonl").write_text("\n".join(lineas), "utf-8")
    stages = {e: "prueba" for e in ETAPAS.split(",")}
    config = {
        "models": {"prueba": {"backend": "lmstudio", "context_length": 4096}},
        "pipeline": {"stages": stages, "cache_enabled": False, "max_retries": 0},
        "versions": {"prompt": "p1", "ontology": "o1", "schema": "s1"},
    }
    (tmp_path / "config.yaml").write_text(json.dumps(config), "utf-8")
    argumentos = ["-q", "--no-log-file", "run", "--config", "config.yaml", "--input", "posts.jsonl"]
    argumentos += ["--genre", "tuit", "--run-id", "base", "--db", "runs/base.sqlite"]
    assert main([*argumentos, "--stages", ETAPAS]) == 0
    modelo.calls.clear()
    return tmp_path / "runs/base.sqlite"


def _volcar(ruta: Path, consulta: str) -> list[tuple]:
    with closing(sqlite3.connect(ruta)) as con:
        return con.execute(consulta).fetchall()


_RESULTADOS = {
    "summarizer": "SELECT codigo, summarizer_payload FROM discursos",
    "metadata": "SELECT codigo, metadata_payload FROM discursos",
    "enunciation": "SELECT codigo, enunciation_payload FROM discursos",
    "actors": "SELECT codigo, unit_idx, actores_payload FROM frases",
    "emotions": "SELECT codigo, frase_idx, emocion_idx, tipo_emocion, experienciador, "
    "fuente_inferencia, tipo_emocion_canonico FROM emociones",
    "characterizer": "SELECT codigo, frase_idx, emocion_idx, caracterizacion_payload FROM emociones",
    "actants": "SELECT codigo, frase_idx, emocion_idx, actantes_payload FROM emociones",
    "judge": "SELECT codigo, frase_idx, emocion_idx, coherente, sugerencias FROM judgments",
    "reframing": "SELECT post_id, reframing_payload FROM posts",
    "tecno_usage": "SELECT codigo, inicio, json_extract(extra, '$.uso') FROM tecno_entidades",
    "emoji_affect": "SELECT codigo, inicio, json_remove(json_extract(extra, '$.afecto'), "
    "'$.version') FROM tecno_entidades",
}


def _rehacer(pedido: rehacer.Pedido) -> Path:
    origen, config = rehacer.revisar(pedido)
    destino, cuales = rehacer.preparar(pedido)
    rehacer.ejecutar(destino, cuales, origen, config)
    return destino


@pytest.mark.parametrize("etapa", list(_RESULTADOS))
def test_rehacer_sin_cambios_da_lo_mismo(corrida: Path, etapa: str) -> None:
    """Con el mismo contexto, la consulta es idéntica letra por letra."""
    con_datos = _volcar(corrida, _RESULTADOS[etapa])
    assert any(f[-1] is not None for f in con_datos)
    codigos = [c for c, _ in data.list_discursos(corrida)]
    # Estas etapas mandan varios posts juntos: con otros al lado, la consulta es otra.
    juntos = ("reframing", "tecno_usage", "emoji_affect")
    elegidos = tuple(codigos if etapa in juntos else codigos[4:7])
    destino = _rehacer(rehacer.Pedido(corrida, etapa, textos=elegidos))
    incluidos = set(rehacer.con_contexto(corrida, elegidos))
    assert set(elegidos) <= incluidos
    esperado = {f for f in con_datos if f[0] in incluidos}
    assert {f for f in _volcar(destino, _RESULTADOS[etapa]) if f[0] in incluidos} == esperado


def test_solo_cambia_lo_que_se_edito(corrida: Path) -> None:
    """Una regla nueva en la heurística llega al modelo; el resto de la consulta es igual."""
    clave = ("heuristica", "heuristicas/characterizer.md")
    original = (RAIZ / "knowledge" / clave[1]).read_text("utf-8")
    versiones.guardar("foria-1", {clave: original + "\nLa burla es disfórica.\n"}, nota="Ironía")
    antes = corrida.read_bytes()
    destino = _rehacer(rehacer.Pedido(corrida, "characterizer", "foria-1"))

    viejos, nuevos = (
        {
            (f.tipo, f.nombre): f.texto
            for f in data.get_recursos(ruta).itertuples(index=False)
            if f.stage == "characterizer"
        }
        for ruta in (corrida, destino)
    )
    assert {c for c in viejos if viejos[c] != nuevos[c]} == {clave, ("consulta", "sistema")}
    assert nuevos["consulta", "sistema"].count("La burla es disfórica.") == 1
    assert _volcar(destino, _RESULTADOS["emotions"]) == _volcar(corrida, _RESULTADOS["emotions"])
    assert _volcar(destino, "SELECT DISTINCT caracterizacion_version FROM emociones") == [
        ("p1+foria-1",)
    ]
    assert not _volcar(destino, "SELECT * FROM judgments")  # juzgaban la caracterización anterior
    assert corrida.read_bytes() == antes
    assert (RAIZ / "knowledge" / clave[1]).read_text("utf-8") == original


def test_con_las_siguientes_se_completa_la_corrida(corrida: Path) -> None:
    prompt = _loader.fuente("emotions_system_tuit")
    versiones.guardar("otro", {("plantilla", "emotions_system_tuit"): "Atención.\n" + prompt})
    destino = _rehacer(rehacer.Pedido(corrida, "emotions", "otro", siguientes=True))
    dato = rehacer.procedencia(destino)
    assert dato and {"emotions", "characterizer", "actants", "judge"} <= set(dato["ejecutadas"])
    for etapa in ("emotions", "characterizer", "actants", "judge"):
        assert _volcar(destino, _RESULTADOS[etapa]) != _volcar(corrida, _RESULTADOS[etapa])
        assert etapa in ("emotions", "judge") or all(
            f[-1] is not None for f in _volcar(destino, _RESULTADOS[etapa])
        )
    # La plantilla del proyecto vuelve a valer apenas termina.
    assert _loader.fuente("emotions_system_tuit") == prompt


def test_una_corrida_cortada_sigue_donde_quedo(
    corrida: Path, modelo: BackendDeHuella, monkeypatch: pytest.MonkeyPatch
) -> None:
    pedido = rehacer.Pedido(corrida, "actors")
    origen, config = rehacer.revisar(pedido)
    destino, cuales = rehacer.preparar(pedido)
    responder, cuenta = modelo.generate, iter(range(100))

    def cortar(*args, **kw):
        if next(cuenta) == 4:
            raise KeyboardInterrupt
        return responder(*args, **kw)

    monkeypatch.setattr(modelo, "generate", cortar)
    with pytest.raises(KeyboardInterrupt):
        rehacer.ejecutar(destino, cuales, origen, config)
    hechas = len(_volcar(destino, "SELECT 1 FROM frases WHERE actores_payload NOT NULL"))
    assert 0 < hechas < len(_volcar(corrida, "SELECT 1 FROM frases"))
    monkeypatch.setattr(modelo, "generate", responder)
    assert rehacer.preparar(pedido) == (destino, cuales)
    rehacer.ejecutar(destino, cuales, origen, config)
    assert _volcar(destino, _RESULTADOS["actors"]) == _volcar(corrida, _RESULTADOS["actors"])


def test_repetir_la_orden_reintenta_lo_que_fallo(
    corrida: Path, modelo: BackendDeHuella, monkeypatch: pytest.MonkeyPatch
) -> None:
    responder, cuenta = modelo.generate, iter(range(1000))

    def fallar(*args, **kw):
        if next(cuenta) < 3:
            raise BackendError("no respondió")
        return responder(*args, **kw)

    monkeypatch.setattr(modelo, "generate", fallar)
    destino = _rehacer(rehacer.Pedido(corrida, "characterizer"))
    assert rehacer.fallidas(destino).get("characterizer")
    _rehacer(rehacer.Pedido(corrida, "characterizer"))
    assert not rehacer.fallidas(destino).get("characterizer")
    igual = _RESULTADOS["characterizer"]
    assert _volcar(destino, igual) == _volcar(corrida, igual)


def test_una_corrida_de_otro_pedido_no_se_pisa(corrida: Path) -> None:
    rehacer.preparar(rehacer.Pedido(corrida, "actors", nombre="prueba"))
    with pytest.raises(rehacer.RehacerError, match="es de otro pedido"):
        rehacer.preparar(rehacer.Pedido(corrida, "characterizer", nombre="prueba"))
    with pytest.raises(rehacer.RehacerError, match="es de otro pedido"):
        rehacer.preparar(rehacer.Pedido(corrida, "actors", nombre="base"))
    with pytest.raises(rehacer.RehacerError, match="no tiene estos textos"):
        rehacer.preparar(rehacer.Pedido(corrida, "actors", textos=("nada",)))


def test_dos_pruebas_de_la_misma_version_no_se_confunden(corrida: Path) -> None:
    """Con otros textos es otra corrida; con los mismos, la que ya está."""
    uno, otro = [c for c, _ in data.list_discursos(corrida)][:2]
    primero = rehacer.acomodar(rehacer.Pedido(corrida, "actors", textos=(uno,)))
    rehacer.preparar(primero)
    assert rehacer.acomodar(rehacer.Pedido(corrida, "actors", textos=(uno,))) == primero
    segundo = rehacer.acomodar(rehacer.Pedido(corrida, "actors", textos=(otro,)))
    assert segundo.nombre == primero.nombre + "__2"


def test_los_posts_van_con_su_contexto(corrida: Path) -> None:
    respuesta = next(
        (c, a)
        for c, a in _volcar(corrida, "SELECT post_id, en_respuesta_a FROM posts")
        if a and _volcar(corrida, f"SELECT 1 FROM discursos WHERE codigo = '{a}'")
    )
    destino, _ = rehacer.preparar(rehacer.Pedido(corrida, "emotions", textos=respuesta[:1]))
    assert set(respuesta) <= {c for (c,) in _volcar(destino, "SELECT codigo FROM discursos")}
    dato = rehacer.procedencia(destino)
    assert dato and dato["pedidos"] == [respuesta[0]]


def test_se_puede_rehacer_una_parte_de_un_texto(corrida: Path) -> None:
    codigo, unidad = _volcar(corrida, "SELECT codigo, frase_idx FROM emociones")[0]
    with closing(sqlite3.connect(corrida)) as con:
        con.execute("INSERT INTO frases (codigo, unit_idx, frase) VALUES (?, 9, 'x')", (codigo,))
        con.commit()
    pedido = rehacer.Pedido(corrida, "actors", textos=(codigo,), unidades={codigo: (unidad,)})
    destino, _ = rehacer.preparar(pedido)
    quedan = _volcar(destino, f"SELECT unit_idx FROM frases WHERE codigo = '{codigo}'")
    assert quedan == [(unidad,)]


def test_la_orden_que_arma_el_tablero_se_puede_ejecutar(corrida: Path) -> None:
    import shlex

    ruta = rehacer.guardar_pedido(rehacer.Pedido(corrida, "actors"))
    palabras = shlex.split(rehacer.orden(ruta))
    assert palabras[0] == "emoparse"
    assert main(["-q", "--no-log-file", *palabras[1:]]) == 0
    nueva = corrida.parent / "base__actors__sin_cambios.sqlite"
    assert _volcar(nueva, _RESULTADOS["actors"]) == _volcar(corrida, _RESULTADOS["actors"])
    assert main(["-q", "--no-log-file", "rehacer", "--db", str(corrida), "--etapa", "nada"]) == 1


def test_el_catalogo_de_etapas_coincide_con_lo_que_usan(corrida: Path) -> None:
    recursos = data.get_recursos(corrida)
    for etapa in set(recursos["stage"]) & set(etapas.ETAPAS):
        segun_corrida = set(etapas.textos(etapa, "tuit", recursos))
        # Sin anotación se ofrece lo que podría usar, que incluye casos que no se dieron.
        assert segun_corrida - set(etapas.textos(etapa, "tuit")) <= {
            ("conocimiento", "emoji_afecto.json"),
            ("conocimiento", "referentes_kb.json"),
        }, etapa
    assert set(etapas.ETAPAS) <= set(rehacer._LIMPIAR)


# ── Versiones ───────────────────────────────────────────────────────────────


def test_una_version_no_se_pisa_y_hereda(modelo: BackendDeHuella, tmp_path: Path) -> None:
    uno = versiones.guardar("a", {("plantilla", "x"): "uno", ("heuristica", "h/y.md"): "dos"})
    dos = versiones.guardar("b", {("plantilla", "x"): "tres"}, desde=uno)
    assert dos.textos() == {("plantilla", "x"): "tres", ("heuristica", "h/y.md"): "dos"}
    assert [v.nombre for v in versiones.listar()] and uno.texto(("plantilla", "x")) == "uno"
    for nombre, textos in (("a", dos.textos()), ("Con Espacios", dos.textos()), ("c", {})):
        with pytest.raises(versiones.VersionError):
            versiones.guardar(nombre, textos)
    with pytest.raises(versiones.VersionError):
        versiones.guardar("mala", {("heuristica", "../../fuera.md"): "x"})
    assert not (tmp_path / "fuera.md").exists()
    assert sorted(p.name for p in (tmp_path / "versiones").iterdir()) == ["a", "b"]
    with pytest.raises(versiones.VersionError, match="Hay: "):
        versiones.abrir("zzz")


def test_la_version_vale_para_prompts_y_ontologias(modelo: BackendDeHuella) -> None:
    cargador = KnowledgeLoader("knowledge")
    clave = ("conocimiento", "emoji_afecto.json")
    version = versiones.guardar(
        "v", {("plantilla", "deixis_system"): "Hola {{ x }}", clave: '{"nuevo": {}}'}
    )
    antes = cargador.load_json("emoji_afecto.json")
    with versiones.usar(version):
        assert _loader.render("deixis_system", x="mundo") == "Hola mundo"
        assert cargador.load_json("emoji_afecto.json") == {"nuevo": {}}
        assert "nuevo" not in cargador.load_json("semas.json")
    assert cargador.load_json("emoji_afecto.json") == antes
    assert "Hola" not in _loader.fuente("deixis_system")


@pytest.mark.parametrize(
    ("clave", "antes", "ahora", "grave", "dice"),
    [
        (("plantilla", "p"), "A {{ frase }}", "A {{ frace }}", True, "no sabe completar"),
        (("plantilla", "p"), "A {{ frase }}", "A {{ frase }", True, "renglón 1"),
        (("plantilla", "p"), "A {{ frase }} {{ tema }}", "A {{ frase }}", False, "{{ tema }}"),
        (("conocimiento", "j"), '{"a": {"x": {}}}', '{"a": {"x": {},}}', True, "coma"),
        (
            ("conocimiento", "j"),
            '{"a": {"x": {}}}',
            '{"a": {"x": {}, "y": {}}}',
            False,
            "Se agrega: y",
        ),
        (("conocimiento", "j"), '{"v": 1, "a": {}}', '{"a": {}}', True, "Faltan secciones"),
        (("heuristica", "h"), "algo", "  ", True, "vacío"),
    ],
)
def test_un_error_se_explica_antes_de_guardar(
    clave: versiones.Clave, antes: str, ahora: str, grave: bool, dice: str
) -> None:
    (aviso,) = edicion.revisar(clave, ahora, antes)
    assert aviso.grave is grave and dice in aviso.texto


def test_si_el_proyecto_cambio_despues_no_se_mezcla(
    modelo: BackendDeHuella, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b, c = (("heuristica", n) for n in "abc")
    hoy = {a: "igual", b: "cambió después", c: "original"}
    monkeypatch.setattr(edicion, "del_proyecto", hoy.get)
    de_la_corrida = {a: "igual", b: "como era", c: "original"}
    assert edicion.para_guardar({c: "editado"}, de_la_corrida, None) == {
        b: "como era",
        c: "editado",
    }


# ── Qué cambió ──────────────────────────────────────────────────────────────


def _emocion(unidad: int, i: int, emocion: str, quien: str, **mas: str) -> cambios.Resultado:
    valores = {"tipo_emocion": emocion, "experienciador": quien, **mas}
    return cambios.Resultado("t", unidad, ("t", unidad, i), f"{emocion} ({quien})", valores)


def test_las_emociones_se_emparejan_aunque_cambien_de_numero() -> None:
    antes = [_emocion(0, 0, "ira", "Ana"), _emocion(0, 1, "miedo", "Beto", fuente_inferencia="x")]
    despues = [
        _emocion(0, 0, "Miedo", "el Beto", fuente_inferencia="y"),
        _emocion(0, 1, "orgullo", "Caro"),
        _emocion(1, 0, "ira", "Ana"),
    ]
    comparacion = cambios.Comparacion(tuple(cambios.emparejar(antes, despues, "emotions")))
    assert sorted(c.tipo for c in comparacion.cambios) == [
        "aparece",
        "aparece",
        "cambia",
        "desaparece",
    ]
    assert comparacion.pasajes() == [("fuente_inferencia", "x", "y", 1)]
    igual = cambios.Comparacion(tuple(cambios.emparejar(antes, antes, "emotions")))
    assert igual.iguales == 2 and igual.parte_cambiada == 0 and igual.tabla().empty


def test_las_correcciones_a_mano_miden_la_version() -> None:
    antes = [_emocion(0, 0, "ira", "Ana"), _emocion(0, 1, "asco", "Beto")]
    despues = [_emocion(0, 0, "indignación", "Ana")]
    comparacion = cambios.Comparacion(tuple(cambios.emparejar(antes, despues, "emotions")))
    correcciones = [
        ("t", 0, 0, {"tipo_emocion": "indignacion"}),
        ("t", 0, 1, {"experienciador": "Caro"}),
        ("otro", 0, 0, {"tipo_emocion": "ira"}),
    ]
    assert cambios.contra_correcciones(comparacion, correcciones) == (1, 2)
    assert cambios.contra_correcciones(comparacion, (), {("t", 0, 1), ("t", 0, 0)}) == (1, 2)


@pytest.mark.parametrize("etapa", sorted(etapas.ETAPAS))
def test_toda_etapa_se_puede_comparar(corrida: Path, etapa: str) -> None:
    misma = cambios.comparar(corrida, corrida, etapa)
    assert not misma.cambios
    if etapa not in ("vision_describe", "deixis", "modalidad"):
        assert misma.pares


# ── Páginas ─────────────────────────────────────────────────────────────────


def test_el_circuito_completo_en_el_tablero(corrida: Path) -> None:
    """De editar una heurística a decidir si conviene, sin salir del tablero más que una vez."""
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def editar(ruta: object) -> None:
        from emoparse.app.components import tab_edicion

        tab_edicion.render(ruta, ruta)

    def comparar(ruta: object) -> None:
        from emoparse.app.components import tab_cambios

        tab_cambios.render(ruta, ruta.parent)

    pagina = AppTest.from_function(editar, args=(corrida,), default_timeout=60).run()
    pagina.selectbox(key="edi_etapa").set_value("characterizer").run()
    texto = pagina.radio(key="edi_texto_characterizer")
    texto.set_value(("heuristica", "heuristicas/characterizer.md")).run()
    area = pagina.text_area[0]
    area.set_value(area.value + "\nLa burla es disfórica.").run()
    assert not pagina.exception and not pagina.code
    pagina.text_input(key="edi_nombre_characterizer").set_value("burla")
    pagina.text_input(key="edi_nota").set_value("Que la burla no salga eufórica")
    pagina.button(key="edi_guardar").click().run()
    assert pagina.selectbox(key="edi_desde").value == "burla"
    pagina.button(key="edi_orden").click().run()
    assert not pagina.exception
    (orden,) = (c.value for c in pagina.code)
    assert main(["-q", "--no-log-file", *orden.split()[1:]]) == 0

    nueva = corrida.parent / "base__characterizer__burla.sqlite"
    vista = AppTest.from_function(comparar, args=(corrida,), default_timeout=60).run()
    assert nueva.stem in set(vista.dataframe[0].value["Corrida"])
    vista = AppTest.from_function(comparar, args=(nueva,), default_timeout=60).run()
    assert not vista.exception
    escrito = " ".join(m.value for m in vista.markdown)
    assert "Que la burla no salga eufórica" in escrito and "Los cambios más repetidos" in escrito


def test_los_textos_del_corpus_no_se_interpretan_como_pagina() -> None:
    from emoparse.app.components.tab_cambios import _detalle

    malo = "<img src=x onerror=alert(1)>"
    uno = _emocion(0, 0, malo, malo, foria=malo)
    otro = _emocion(0, 0, malo, "Ana", foria="euforico")
    for cambio in (cambios.Cambio(uno, None), cambios.Cambio(uno, otro)):
        assert "<img" not in _detalle(cambio)
