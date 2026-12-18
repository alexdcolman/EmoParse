# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.filtros
#
#  Filtros básicos de emociones: qué inferencias se ven dentro de los textos.
#
#  Agrega a la tabla de emociones las columnas que el modelo no emite pero que
#  se deducen de lo que ya está guardado: el lugar enunciativo de quien siente,
#  cómo aparece la emoción en el texto y su dominio. No usa Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from emoparse.app._knowledge import _knowledge_dir
from emoparse.core.schemas import semiosis_from_config

#: Valor visible de una emoción sin ese dato.
SIN_DATO = "sin dato"


@dataclass(frozen=True)
class FiltroBasico:
    """Un filtro: su columna, su pregunta y el nombre visible de cada valor."""

    columna: str
    etiqueta: str
    valores: Mapping[str, str]
    ayuda: str = ""
    #: Ofrece todos sus valores, para que se vea que existen aunque no haya casos.
    completo: bool = False


#: En el orden en que se muestran. Los dominios se completan con el archivo.
BASICOS: tuple[FiltroBasico, ...] = (
    FiltroBasico(
        "rol_experienciador",
        "Quién siente",
        {
            "enunciador": "El enunciador",
            "colectivo": "Colectivos que incluyen al enunciador",
            "enunciatario": "Enunciatarios y auditorio",
            "otro": "Otros actores",
        },
        "Se compara a quien siente con la enunciación de su texto. «Nosotros» y los grupos con "
        "los que se identifica quien enuncia van en «Colectivos», según lo que resolvió deixis.",
        completo=True,
    ),
    FiltroBasico(
        "tipo_atribucion",
        "Quién lo atribuye",
        {
            "auto_atribucion": "Se lo atribuye a sí",
            "hetero_atribucion": "Se lo atribuye a otro",
            "sin_atribucion": "Sin atribución (inferida)",
        },
    ),
    FiltroBasico(
        "modo_semiotizacion",
        "Cómo aparece",
        {"dicha": "Dicha", "mostrada": "Mostrada", "sostenida": "Sostenida"},
        "Dicha: la nombra. Mostrada: se ve en indicios. Sostenida: la sugiere la situación.",
    ),
    FiltroBasico(
        "estatuto_realizacion",
        "Realización",
        {
            "realizada": "Realizada",
            "no_realizada": "No realizada",
            "disposicional": "Disposicional",
            "indeterminada": "Indeterminada",
        },
    ),
    FiltroBasico("dominio", "Dominio emocional", {}, "Grupos de emociones cercanas."),
    FiltroBasico(
        "foria",
        "Foria",
        {
            "euforico": "Eufórica",
            "disforico": "Disfórica",
            "ambiforico": "Ambifórica",
            "aforico": "Afórica",
            "indeterminado": "Indeterminada",
        },
    ),
    FiltroBasico(
        "temporalidad",
        "Cuándo",
        {
            "contemporanea": "Contemporánea",
            "pasado_historico": "Pasada",
            "futuro_historico": "Futura",
            "atemporal": "Atemporal",
            "indeterminada": "Indeterminada",
        },
        "Respecto del momento en que se enuncia.",
    ),
    FiltroBasico(
        "dominancia",
        "Dominancia",
        {"corporal": "Corporal", "cognoscitiva": "Cognoscitiva", "mixta": "Mixta"},
    ),
)

COLUMNAS_BASICAS = frozenset(f.columna for f in BASICOS)


def plegar(valor: object) -> str:
    """Minúsculas, sin tildes, guiones bajos ni arroba inicial, para comparar nombres."""
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.lower().replace("_", " ").removeprefix("@").split())


# ══════════════════════════════════════════════════════════════════════════════
#  Dominios emocionales
# ══════════════════════════════════════════════════════════════════════════════


def dominios(carpeta: Path | None = None) -> dict[str, tuple[str, ...]]:
    """Dominio → emociones canónicas, o vacío si el archivo no está."""
    ruta = (carpeta or _knowledge_dir()) / "dominios_emocionales.json"
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))["dominios"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return {}
    return {str(d): tuple(map(str, emociones)) for d, emociones in contenido.items()}


# ══════════════════════════════════════════════════════════════════════════════
#  Columnas deducidas
# ══════════════════════════════════════════════════════════════════════════════


#: Quien siente, dicho por su lugar en la escena y no por su nombre.
_HABLA = frozenset({"yo", "enunciador", "el enunciador", "la enunciadora"})
_ESCUCHA = frozenset({"vos", "tu", "usted"})
#: Encabezan grupos: «nosotros, los argentinos», «nuestro equipo».
_INCLUYEN = frozenset({"nosotros", "nosotras", "nuestro", "nuestra", "nuestros", "nuestras"})
_PLURAL_ESCUCHA = frozenset({"ustedes", "vosotros", "vosotras"})
_ENLACES = frozenset({"de", "del", "el", "la", "los", "las"})


def _nombra(visible: str, nombre: str) -> bool:
    """Si una denominación es el nombre completo o su apellido.

    «Milei» nombra a «Javier Milei», pero ni «presidente» ni «Nación» nombran a
    «presidente de la Nación»: podrían ser cualquier otro.
    """
    if not visible or not nombre:
        return False
    if visible == nombre:
        return True
    corto, largo = sorted((visible.split(), nombre.split()), key=len)
    antes = largo[: -len(corto)]
    return bool(antes) and largo[-len(corto) :] == corto and antes[-1] not in _ENLACES


@dataclass(frozen=True)
class _Escena:
    """Quiénes ocupan cada lugar de la enunciación de un texto."""

    enunciador: str = ""
    destinatarios: frozenset[str] = frozenset()
    colectivos: frozenset[str] = frozenset()


def _rol(nombres: Sequence[str], crudo: object, escena: _Escena, deixis: frozenset[str]) -> str:
    """Lugar enunciativo de quien siente.

    Primero decide el referente ya resuelto. Si la marca quedó sin resolver, por
    ejemplo porque «nosotros» remite a más de uno, decide `deixis`: los tipos de
    referente que se le asignaron. Sin eso, la persona gramatical.
    """
    etiqueta = plegar(crudo)
    resueltos = {plegar(n) for n in nombres if str(n).strip()}
    visibles = resueltos or {etiqueta}
    if any(_nombra(v, escena.enunciador) for v in visibles) or etiqueta in _HABLA - {"yo"}:
        return "enunciador"
    # Un grupo puede ser a la vez destinatario y colectivo propio: lo aclara la marca.
    propio = bool(visibles & escena.colectivos)
    if propio and "colectivo_identificacion" in deixis:
        return "colectivo"
    if visibles & escena.destinatarios:
        return "enunciatario"
    if propio:
        return "colectivo"
    if not resueltos:
        if deixis:
            return {
                frozenset({"enunciador"}): "enunciador",
                frozenset({"auditorio"}): "enunciatario",
            }.get(deixis, "colectivo")
        primera = etiqueta.replace(",", " ").split(" ")[0]
        if etiqueta in _HABLA:
            return "enunciador"
        if primera in _INCLUYEN:
            return "colectivo"
        if etiqueta in _ESCUCHA or primera in _PLURAL_ESCUCHA:
            return "enunciatario"
    if "enunciatari" in etiqueta or "auditorio" in etiqueta:
        return "enunciatario"
    return "otro" if any(visibles) else ""


def agregar_columnas(
    emociones: pd.DataFrame,
    enunciacion: Mapping[str, Mapping[str, Any]],
    por_dominio: Mapping[str, Sequence[str]] | None = None,
    deixis: Mapping[tuple[str, int, str], frozenset[str]] | None = None,
) -> pd.DataFrame:
    """Suma `rol_experienciador`, `modo_semiotizacion` y `dominio`.

    `enunciacion` da, por texto, `enunciador`, `destinatarios` y `colectivos`;
    `deixis`, los tipos de referente de cada marca por texto y unidad. No modifica
    la tabla recibida ni pisa un valor que ya venga en ella.
    """
    if emociones.empty:
        return emociones
    salida = emociones.copy()
    escenas = {
        codigo: _Escena(
            plegar(datos.get("enunciador")),
            frozenset(filter(None, map(plegar, datos.get("destinatarios", ())))),
            frozenset(filter(None, map(plegar, datos.get("colectivos", ())))),
        )
        for codigo, datos in enunciacion.items()
    }
    vacia = pd.Series([""] * len(salida))
    salida["rol_experienciador"] = [
        _rol(
            list(nombres or []),
            crudo,
            escenas.get(str(codigo), _Escena()),
            (deixis or {}).get(
                (str(codigo), unidad, str(marca or "").strip().lower()), frozenset()
            ),
        )
        for codigo, unidad, marca, nombres, crudo in zip(
            salida["codigo"],
            salida.get("frase_idx", vacia),
            salida.get("experienciador_marca", vacia),
            salida.get("experienciador_canonicos", pd.Series([[]] * len(salida))),
            salida["experienciador"],
            strict=True,
        )
    ]
    if "modo_semiotizacion" not in salida:
        configuracion = salida.get("tipo_configuracion", pd.Series([None] * len(salida)))
        salida["modo_semiotizacion"] = [
            semiosis_from_config(c if isinstance(c, str) else None)[0] for c in configuracion
        ]
    grupos = dominios() if por_dominio is None else por_dominio
    dominio_de = {plegar(e): d for d, lista in grupos.items() for e in lista}
    canonica = salida.get("tipo_emocion_canonico", salida["tipo_emocion"])
    salida["dominio"] = [
        dominio_de.get(plegar(c if isinstance(c, str) and c else cruda), "")
        for c, cruda in zip(canonica, salida["tipo_emocion"], strict=True)
    ]
    return salida


# ══════════════════════════════════════════════════════════════════════════════
#  Aplicación
# ══════════════════════════════════════════════════════════════════════════════


def _clave(valor: object) -> str:
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    return plegar(valor)


def opciones(emociones: pd.DataFrame, filtro: FiltroBasico) -> dict[str, str]:
    """Valores presentes en la tabla, con su nombre visible y en orden fijo."""
    if filtro.columna not in emociones:
        return {}
    presentes = {_clave(v): v for v in emociones[filtro.columna].unique()}
    conocidos = filtro.valores or {d: d for d in dominios()}
    salida = {
        v: nombre for v, nombre in conocidos.items() if filtro.completo or _clave(v) in presentes
    }
    declarados = {_clave(v) for v in conocidos}
    salida |= {str(v): str(v) for k, v in presentes.items() if k and k not in declarados}
    if "" in presentes and salida:
        salida[SIN_DATO] = SIN_DATO.capitalize()
    return salida


def aplicar(emociones: pd.DataFrame, elegidos: Mapping[str, Sequence[str]]) -> pd.DataFrame:
    """Deja las emociones que cumplen todos los filtros con algún valor elegido."""
    salida = emociones
    for columna, valores in elegidos.items():
        if not valores or columna not in salida:
            continue
        claves = {"" if v == SIN_DATO else _clave(v) for v in valores}
        salida = salida[salida[columna].map(_clave).isin(claves)]
    return salida
