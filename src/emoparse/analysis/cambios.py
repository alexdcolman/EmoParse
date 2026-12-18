# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.cambios
#
#  Qué cambió en una etapa entre una corrida y otra hecha a partir de ella.
#
#  Cada etapa se lee como una lista de resultados con sus campos. Los que tienen
#  identidad propia se comparan uno a uno; las emociones y los actores, que cada
#  ejecución numera de nuevo, se emparejan por lo que tienen en común. Las
#  justificaciones se muestran pero no cuentan como cambio. No usa Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from emoparse.core.text import canonical_slug

CAMPOS = {
    "tipo_emocion": "Emoción",
    "experienciador": "Quién siente",
    "fuente_inferencia": "Ante qué",
    "estatuto_realizacion": "Realización",
    "tipo_configuracion": "Configuración",
    "tipo_emocion_canonico": "Nombre común",
    "foria": "Foria",
    "intensidad": "Intensidad",
    "dominancia": "Dominancia",
    "duracion": "Duración",
    "temporalidad": "Temporalidad",
    "aspecto": "Aspecto",
    "tipo_atribucion": "Atribución",
    "hipotetica": "Hipotética",
    "modo_semiotizacion": "Modo de aparición",
    "coherente": "Le parece coherente",
    "sugerencias": "Sugiere",
    "issues": "Objeción",
    "actor": "Actor",
    "tipo": "Tipo",
    "modo": "Modo",
    "enunciador": "Enunciador",
    "enunciatarios": "Enunciatarios",
    "auditorio": "Auditorio",
    "colectivos_identificacion": "Colectivos",
    "tipo_discurso": "Tipo de discurso",
    "operacion": "Qué hace con lo citado",
    "emociones_citadas": "Emociones citadas",
    "modalidad": "Modalidad",
    "referentes": "Refiere a",
    "funcion": "Función",
    "uso": "Uso",
    "candidato": "Emoción",
    "semas": "Semas",
}
#: No deciden nada por sí mismos: explican, ubican o identifican.
_AFUERA = ("justificacion", "confianza", "version", "origin", "evidencia", "posicion")
#: Cuánto pesa cada coincidencia al emparejar dos resultados sin identidad fija.
_PESOS = {"tipo_emocion": 3, "experienciador": 2, "fuente_inferencia": 1, "actor": 3, "marca": 2}


@dataclass(frozen=True)
class Resultado:
    """Una emoción, un actor, un juicio… tal como lo dejó una etapa."""

    codigo: str
    unidad: int | None
    clave: tuple[Any, ...]
    nombre: str
    valores: Mapping[str, str]
    motivo: str = ""


@dataclass(frozen=True)
class Cambio:
    """`antes` es nulo si aparece; `despues`, si desaparece."""

    antes: Resultado | None
    despues: Resultado | None

    @property
    def cual(self) -> Resultado:
        uno = self.despues or self.antes
        assert uno is not None
        return uno

    @property
    def tipo(self) -> str:
        return (
            "aparece" if self.antes is None else "desaparece" if self.despues is None else "cambia"
        )

    @property
    def campos(self) -> list[tuple[str, str, str]]:
        """Campo, antes y después. Vacío si es igual."""
        a = self.antes.valores if self.antes else {}
        b = self.despues.valores if self.despues else {}
        return [
            (c, a.get(c, ""), b.get(c, ""))
            for c in dict.fromkeys([*a, *b])
            if _plano(a.get(c, "")) != _plano(b.get(c, ""))
        ]


@dataclass(frozen=True)
class Comparacion:
    pares: tuple[Cambio, ...]
    textos: Mapping[tuple[str, int | None], str] = field(default_factory=dict)

    @property
    def cambios(self) -> list[Cambio]:
        return [p for p in self.pares if p.campos or p.antes is None or p.despues is None]

    @property
    def iguales(self) -> int:
        return len(self.pares) - len(self.cambios)

    @property
    def parte_cambiada(self) -> float:
        """Qué proporción de los resultados no quedó igual."""
        return len(self.cambios) / len(self.pares) if self.pares else 0.0

    def lugares(self) -> dict[tuple[str, int | None], list[Cambio]]:
        """Los cambios de cada unidad, en el orden del texto."""
        salida: dict[tuple[str, int | None], list[Cambio]] = defaultdict(list)
        for c in self.cambios:
            salida[c.cual.codigo, c.cual.unidad].append(c)
        return dict(sorted(salida.items(), key=lambda par: (par[0][0], par[0][1] or 0)))

    def pasajes(self) -> list[tuple[str, str, str, int]]:
        """Campo, de qué valor, a cuál y cuántas veces, de lo más a lo menos repetido."""
        cuenta = Counter(x for c in self.cambios if c.tipo == "cambia" for x in c.campos)
        return [(*k, n) for k, n in sorted(cuenta.items(), key=lambda p: (-p[1], p[0]))]

    def tabla(self) -> pd.DataFrame:
        filas = []
        for lugar, cambios in self.lugares().items():
            for c in cambios:
                campos = c.campos or [("", "", "")]
                for campo, antes, despues in campos:
                    filas.append(
                        {
                            "codigo": lugar[0],
                            "unidad": lugar[1],
                            "resultado": c.cual.nombre,
                            "cambio": c.tipo,
                            "campo": CAMPOS.get(campo, campo),
                            "antes": antes,
                            "despues": despues,
                            "motivo_antes": c.antes.motivo if c.antes else "",
                            "motivo_despues": c.despues.motivo if c.despues else "",
                            "texto": self.textos.get(lugar, ""),
                        }
                    )
        columnas = ["codigo", "unidad", "resultado", "cambio", "campo", "antes", "despues"]
        return pd.DataFrame(filas, columns=[*columnas, "motivo_antes", "motivo_despues", "texto"])


def _plano(valor: str) -> str:
    """Dos maneras de escribir el mismo nombre no son un cambio."""
    # Más largo no es un nombre: la clave lo cortaría y taparía una diferencia.
    return (len(valor) <= 60 and canonical_slug(valor)) or " ".join(valor.split())


# ══════════════════════════════════════════════════════════════════════════════
#  Lectura de cada etapa
# ══════════════════════════════════════════════════════════════════════════════


def _texto(valor: object) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, str) and valor[:1] in "[{":
        try:
            return _texto(json.loads(valor))
        except json.JSONDecodeError:
            return valor
    if isinstance(valor, Mapping):
        propios = [_texto(v) for k, v in valor.items() if not any(a in k for a in _AFUERA)]
        return ", ".join(x for x in propios if x)
    if isinstance(valor, list):
        return "; ".join(sorted(x for x in map(_texto, valor) if x))
    return str(valor)


def _partir(payload: Mapping[str, Any], prefijo: str = "") -> tuple[dict[str, str], str]:
    """Los campos de un resultado y, aparte, sus justificaciones."""
    valores: dict[str, str] = {}
    motivos: list[str] = []
    for clave, valor in payload.items():
        if "justificacion" in clave:
            motivos.append(str(valor or ""))
        elif any(a in clave for a in _AFUERA):
            continue
        elif isinstance(valor, Mapping):
            internos, motivo = _partir(valor, f"{prefijo}{clave}.")
            valores |= internos
            motivos.append(motivo)
        else:
            valores[f"{prefijo}{clave}"] = _texto(valor)
    return valores, " ".join(dict.fromkeys(m for m in motivos if m))


def _json(crudo: object) -> Any:
    try:
        return json.loads(str(crudo)) if crudo else None
    except json.JSONDecodeError:
        return None


def _de_textos(con: sqlite3.Connection, columna: str) -> Iterator[Resultado]:
    for f in con.execute(f"SELECT codigo, {columna} AS p FROM discursos WHERE {columna} NOT NULL"):
        payload = _json(f["p"])
        if isinstance(payload, dict):
            yield Resultado(f["codigo"], None, (f["codigo"],), "", *_partir(payload))


def _de_actores(con: sqlite3.Connection) -> Iterator[Resultado]:
    for f in con.execute(
        "SELECT codigo, unit_idx, actores_payload AS p FROM frases WHERE actores_payload NOT NULL"
    ):
        for i, actor in enumerate(_json(f["p"]) or ()):
            if isinstance(actor, dict):
                valores, motivo = _partir(actor)
                nombre = valores.get("actor") or valores.get("marca", "")
                yield Resultado(f["codigo"], f["unit_idx"], (i,), nombre, valores, motivo)


_EMOCION = (
    "tipo_emocion",
    "experienciador",
    "fuente_inferencia",
    "estatuto_realizacion",
    "tipo_configuracion",
)


def _nombre_de(f: sqlite3.Row) -> str:
    return f"{f['tipo_emocion']} ({f['experienciador']})"


def _de_emociones(con: sqlite3.Connection) -> Iterator[Resultado]:
    for f in con.execute("SELECT * FROM emociones ORDER BY codigo, frase_idx, emocion_idx"):
        valores = {c: _texto(f[c]) for c in _EMOCION}
        clave = (f["codigo"], f["frase_idx"], f["emocion_idx"])
        yield Resultado(f["codigo"], f["frase_idx"], clave, _nombre_de(f), valores)


def _de_cada_emocion(con: sqlite3.Connection, etapa: str) -> Iterator[Resultado]:
    """Lo que una etapa le agrega a cada emoción, que conserva su número."""
    columna = {
        "characterizer": "caracterizacion_payload",
        "actants": "actantes_payload",
        "normalize_emotions": "tipo_emocion_canonico",
    }[etapa]
    for f in con.execute(
        f"SELECT *, {columna} AS p FROM emociones ORDER BY codigo, frase_idx, emocion_idx"
    ):
        clave = (f["codigo"], f["frase_idx"], f["emocion_idx"])
        if etapa == "normalize_emotions":
            valores, motivo = {columna: _texto(f["p"])}, ""
        else:
            payload = _json(f["p"])
            if not isinstance(payload, dict):
                continue
            valores, motivo = _partir(payload)
        yield Resultado(f["codigo"], f["frase_idx"], clave, _nombre_de(f), valores, motivo)


def _de_juicios(con: sqlite3.Connection) -> Iterator[Resultado]:
    for f in con.execute(
        "SELECT j.*, e.tipo_emocion, e.experienciador FROM judgments j "
        "JOIN emociones e USING (codigo, frase_idx, emocion_idx) WHERE j.coherente NOT NULL"
    ):
        sugeridas = {
            str(s.get("campo", "")).split(".")[-1]: s.get("valor_sugerido")
            for s in _json(f["sugerencias"]) or ()
            if isinstance(s, dict)
        }
        valores = {
            "coherente": "sí" if f["coherente"] else "no",
            "sugerencias": "; ".join(
                f"{CAMPOS.get(c, c).lower()}: {v}" for c, v in sorted(sugeridas.items())
            ),
        }
        clave = (f["codigo"], f["frase_idx"], f["emocion_idx"])
        yield Resultado(
            f["codigo"], f["frase_idx"], clave, _nombre_de(f), valores, _texto(f["issues"])
        )


def _de_posts(con: sqlite3.Connection) -> Iterator[Resultado]:
    for f in con.execute(
        "SELECT post_id, reframing_payload AS p FROM posts WHERE reframing_payload NOT NULL"
    ):
        payload = _json(f["p"])
        if isinstance(payload, dict):
            yield Resultado(f["post_id"], 0, (f["post_id"],), "", *_partir(payload))


def _de_marcas(con: sqlite3.Connection, rama: str) -> Iterator[Resultado]:
    for f in con.execute(
        "SELECT codigo, unit_idx, tipo, valor, inicio, extra FROM tecno_entidades "
        "WHERE extra NOT NULL ORDER BY codigo, unit_idx, inicio"
    ):
        propio = (_json(f["extra"]) or {}).get(rama)
        if isinstance(propio, dict):
            clave = (f["codigo"], f["unit_idx"], f["tipo"], f["inicio"])
            yield Resultado(f["codigo"], f["unit_idx"], clave, f["valor"], *_partir(propio))


def _de_imagenes(con: sqlite3.Connection) -> Iterator[Resultado]:
    for f in con.execute(
        "SELECT post_id, id, descripcion_payload AS p FROM media WHERE descripcion_payload NOT NULL"
    ):
        payload = _json(f["p"])
        if isinstance(payload, dict):
            yield Resultado(f["post_id"], 0, (f["post_id"], f["id"]), "Imagen", *_partir(payload))


def _de_vinculos(con: sqlite3.Connection, etapa: str) -> Iterator[Resultado]:
    """Deixis: a quién refiere cada marca. Modalidad: cómo nombra a cada referente."""
    deixis = etapa == "deixis"
    condicion = "mc.origin = 'deixis_llm'" if deixis else "mc.modalidad NOT NULL"
    reunidos: dict[tuple[Any, ...], list[tuple[str, str]]] = defaultdict(list)
    for f in con.execute(
        "SELECT m.codigo, m.unit_idx, m.marca, mc.canonical_id, mc.modalidad "
        f"FROM mencion_canonico mc JOIN menciones m ON m.id = mc.mencion_id WHERE {condicion} "
        "ORDER BY m.codigo, m.unit_idx, m.id"
    ):
        referente = str(f["canonical_id"]).replace("_", " ")
        clave = (f["codigo"], f["unit_idx"], f["marca"])
        reunidos[clave if deixis else (*clave, referente)].append((referente, f["modalidad"]))
    for clave, vinculos in reunidos.items():
        if deixis:
            nombre, valores = clave[2], {"referentes": "; ".join(sorted(r for r, _ in vinculos))}
        else:
            nombre, valores = f"{clave[2]} → {clave[3]}", {"modalidad": str(vinculos[0][1])}
        yield Resultado(clave[0], clave[1], clave, f"«{nombre}»", valores)


def _de_semas(con: sqlite3.Connection) -> Iterator[Resultado]:
    """Un referente no está en una unidad: se ubica en la primera donde aparece."""
    semas: dict[str, list[str]] = defaultdict(list)
    for f in con.execute("SELECT * FROM canonico_semas WHERE status != 'rejected'"):
        semas[f["canonical_id"]].append(f"{f['dimension']}: {f['sema']}".replace("_", " "))
    for f in con.execute(
        "SELECT mc.canonical_id, m.codigo, MIN(m.unit_idx) AS unidad FROM mencion_canonico mc "
        "JOIN menciones m ON m.id = mc.mencion_id GROUP BY mc.canonical_id"
    ):
        if propios := semas.get(f["canonical_id"]):
            nombre = str(f["canonical_id"]).replace("_", " ")
            valores = {"semas": "; ".join(sorted(propios))}
            yield Resultado(f["codigo"], f["unidad"], (f["canonical_id"],), nombre, valores)


def leer(db_path: Path, etapa: str) -> list[Resultado]:
    """Los resultados de una etapa en una corrida."""
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        if etapa in ("summarizer", "metadata", "enunciation"):
            return list(_de_textos(con, f"{etapa}_payload"))
        if etapa in ("characterizer", "actants", "normalize_emotions"):
            return list(_de_cada_emocion(con, etapa))
        if etapa in ("deixis", "modalidad"):
            return list(_de_vinculos(con, etapa))
        if rama := {
            "emoji_affect": "afecto",
            "tecno_usage": "uso",
            "hashtag_semiotics": "funcion",
        }.get(etapa):
            return list(_de_marcas(con, rama))
        return list(
            {
                "actors": _de_actores,
                "emotions": _de_emociones,
                "judge": _de_juicios,
                "reframing": _de_posts,
                "vision_describe": _de_imagenes,
                "semas": _de_semas,
            }[etapa](con)
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Comparación
# ══════════════════════════════════════════════════════════════════════════════


def emparejar(antes: Iterable[Resultado], despues: Iterable[Resultado], etapa: str) -> list[Cambio]:
    """Une cada resultado con el que le corresponde en la otra corrida."""
    antes, despues = list(antes), list(despues)
    if etapa not in ("emotions", "actors"):
        nuevos = {r.clave: r for r in despues}
        pares = [Cambio(r, nuevos.pop(r.clave, None)) for r in antes]
        return pares + [Cambio(None, r) for r in nuevos.values()]
    libres: dict[tuple[str, int | None], list[Resultado]] = defaultdict(list)
    for r in despues:
        libres[r.codigo, r.unidad].append(r)
    por_lugar: dict[tuple[str, int | None], list[Resultado]] = defaultdict(list)
    for r in antes:
        por_lugar[r.codigo, r.unidad].append(r)
    pares = []
    for lugar in dict.fromkeys([*por_lugar, *libres]):
        viejos, propios = por_lugar.get(lugar, []), libres.get(lugar, [])
        puntajes = sorted(
            (
                (_parecido(a, b), -i, -j)
                for i, a in enumerate(viejos)
                for j, b in enumerate(propios)
            ),
            reverse=True,
        )
        usados_a: set[int] = set()
        usados_b: set[int] = set()
        for puntaje, i, j in puntajes:
            if puntaje >= 2 and -i not in usados_a and -j not in usados_b:
                pares.append(Cambio(viejos[-i], propios[-j]))
                usados_a.add(-i)
                usados_b.add(-j)
        pares += [Cambio(a, None) for i, a in enumerate(viejos) if i not in usados_a]
        pares += [Cambio(None, b) for j, b in enumerate(propios) if j not in usados_b]
    return pares


def _parecido(a: Resultado, b: Resultado) -> int:
    return sum(
        peso
        for campo, peso in _PESOS.items()
        if a.valores.get(campo) and _plano(a.valores[campo]) == _plano(b.valores.get(campo, ""))
    )


def comparar(
    antes: Path, despues: Path, etapa: str, codigos: Collection[str] | None = None
) -> Comparacion:
    """Una etapa en las dos corridas, en las unidades que tiene la segunda."""
    with closing(sqlite3.connect(f"{despues.resolve().as_uri()}?mode=ro", uri=True)) as con:
        textos: dict[tuple[str, int | None], str] = {
            (c, u): t for c, u, t in con.execute("SELECT codigo, unit_idx, frase FROM frases")
        }
        for codigo, crudo in con.execute("SELECT codigo, input FROM discursos").fetchall():
            entrada = _json(crudo) or {}
            textos[codigo, None] = str(entrada.get("titulo") or entrada.get("contenido") or codigo)
    if codigos is not None:
        textos = {k: t for k, t in textos.items() if k[0] in set(codigos)}
    uno, otro = (
        [r for r in leer(ruta, etapa) if (r.codigo, r.unidad) in textos]
        for ruta in (antes, despues)
    )
    return Comparacion(tuple(emparejar(uno, otro, etapa)), textos)


# ══════════════════════════════════════════════════════════════════════════════
#  Contra las correcciones hechas a mano
# ══════════════════════════════════════════════════════════════════════════════


def contra_correcciones(
    comparacion: Comparacion,
    correcciones: Iterable[tuple[str, int, int, Mapping[str, Any]]],
    borradas: Collection[tuple[str, int, int]] = (),
) -> tuple[int, int]:
    """Cuántas correcciones de una persona resuelve sola la versión nueva, y de cuántas."""
    nuevos = {p.antes.clave: p.despues for p in comparacion.pares if p.antes is not None}
    resueltas = total = 0
    for codigo, frase, emocion, campos in correcciones:
        clave = (codigo, frase, emocion)
        if clave not in nuevos:
            continue
        caracterizacion = campos.get("caracterizacion")
        planos = {
            {
                "experienciador_canonico": "experienciador",
                "fuente_canonico": "fuente_inferencia",
            }.get(c, c): v
            for c, v in {
                **campos,
                **(caracterizacion if isinstance(caracterizacion, Mapping) else {}),
            }.items()
        }
        for campo, valor in planos.items():
            previo = next(p.antes for p in comparacion.pares if p.antes and p.antes.clave == clave)
            if campo not in previo.valores:
                continue
            total += 1
            ahora = nuevos[clave]
            resueltas += bool(
                ahora and _plano(ahora.valores.get(campo, "")) == _plano(_texto(valor))
            )
    for clave in borradas:
        if clave in nuevos:
            total += 1
            resueltas += nuevos[clave] is None
    return resueltas, total
