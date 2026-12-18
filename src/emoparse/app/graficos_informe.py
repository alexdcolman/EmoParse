# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.graficos_informe
#
#  De los datos de una corrida a las figuras de un informe. Cada figura trae los
#  hechos con que se la explica. Sin Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pandas as pd

from emoparse.analysis import evolucion, graficos, relaciones
from emoparse.analysis.graficos import NoAlcanza
from emoparse.network.metrics import NetworkUnavailableError
from emoparse.viz import informes as figuras
from emoparse.viz import network_charts, valoraciones
from emoparse.viz.evolucion import barras_por_polo

Figura = tuple[Any, dict[str, Any]]


@dataclass(frozen=True)
class Datos:
    """Lo que ya se leyó de la corrida, con las emociones filtradas."""

    unidades: pd.DataFrame
    emociones: pd.DataFrame
    momentos: Mapping[str, str]
    posiciones: pd.DataFrame
    posts: Mapping[str, Mapping[str, Any]]
    comparar: tuple[tuple[str, Sequence[str]], tuple[str, Sequence[str]]] | None = None

    @property
    def grupos(self) -> tuple[tuple[str, Sequence[str]], tuple[str, Sequence[str]]]:
        if self.comparar is None:
            raise NoAlcanza("hay que elegir dos grupos")
        return self.comparar


def _evolucion(d: Datos) -> Figura:
    secuencia, hechos = graficos.de_evolucion(d.unidades, d.emociones, d.momentos)
    if isinstance(secuencia, pd.DataFrame):
        return figuras.por_bloques(secuencia), hechos
    fig = barras_por_polo(secuencia, picos={"todo": evolucion.picos(secuencia.unidades, 1)})
    fig.layout.annotations[0].text = ""
    fig.update_layout(height=380)
    if d.unidades["codigo"].nunique() > 1:
        fig.update_xaxes(title_text="Unidad, con los textos en orden de fecha")
    return fig, hechos


def _emociones(d: Datos) -> Figura:
    tabla, hechos = graficos.de_frecuencias(d.emociones)
    return network_charts.composicion(tabla, "emocion", "emociones"), hechos


def _quien_que(d: Datos) -> Figura:
    tabla, hechos = graficos.de_quien_que(d.emociones)
    return figuras.cruce(tabla), hechos


def _objetos(d: Datos) -> Figura:
    tabla, hechos = graficos.de_objetos(d.posiciones)
    return valoraciones.barras_orientacion(tabla), hechos


def _acuerdos(d: Datos) -> Figura:
    pares, hechos = graficos.de_acuerdos(d.posiciones)
    return valoraciones.red_posturas(pares), hechos


def _tonos(d: Datos) -> Figura:
    tabla, hechos = graficos.de_tonos(relaciones.internas(d.posts))
    return network_charts.tonos(tabla), hechos


def _cuentas(d: Datos) -> Figura:
    red, hechos = graficos.de_cuentas(relaciones.internas(d.posts))
    tamanos = red.medidas["comunidad"].astype(int).value_counts()
    nombres = {
        int(c): f"Comunidad {c} ({n} {'cuenta' if n == 1 else 'cuentas'})"
        for c, n in tamanos.items()
    }
    fig = network_charts.red(
        red.vinculos,
        red.medidas.nlargest(graficos.MAXIMO_CUENTAS, "pagerank"),
        detalle={},
        nombres=True,
        comunidades=nombres,
    )
    return fig, hechos


def _forias_frente(d: Datos) -> Figura:
    tabla, hechos = graficos.de_forias_frente(*d.grupos, d.emociones)
    return figuras.forias_frente(tabla), hechos


def _emociones_frente(d: Datos) -> Figura:
    uno, otro = d.grupos
    tabla, hechos = graficos.de_emociones_frente(uno, otro, d.emociones)
    return figuras.emociones_frente(tabla, (uno[0], otro[0])), hechos


#: Los gráficos que una plantilla puede pedir, por su identificador.
GRAFICOS: dict[str, Callable[[Datos], Figura]] = {
    "evolucion": _evolucion,
    "emociones": _emociones,
    "quien_que": _quien_que,
    "objetos": _objetos,
    "acuerdos": _acuerdos,
    "tonos": _tonos,
    "cuentas": _cuentas,
    "forias_frente": _forias_frente,
    "emociones_frente": _emociones_frente,
}


def dibujar(
    pedidos: Collection[str], datos: Datos
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Las figuras que se pueden hacer, sus hechos y por qué faltan las demás."""
    listas: dict[str, Any] = {}
    hechos: dict[str, Any] = {}
    faltan: dict[str, str] = {}
    for cual in pedidos:
        if cual not in GRAFICOS:
            faltan[cual] = f"no existe; hay {', '.join(GRAFICOS)}"
            continue
        try:
            figura, propios = GRAFICOS[cual](datos)
            # En el tablero los márgenes los ajusta Streamlit; acá, la figura.
            figura.update_xaxes(automargin=True)
            figura.update_yaxes(automargin=True)
            figura.update_layout(legend_borderwidth=0, legend_bgcolor="rgba(0,0,0,0)")
            listas[cual] = figura
            hechos |= propios
        except NoAlcanza as motivo:
            faltan[cual] = str(motivo)
        except (ImportError, NetworkUnavailableError):
            faltan[cual] = 'falta el componente de redes: pip install -e ".[network]"'
    return listas, hechos, faltan
