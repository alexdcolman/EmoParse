# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.viz.network_charts
#
#  Figuras de Redes y circulación: la red, la foria de cada comunidad, el tono
#  de las respuestas y los usos de las marcas. Funciones puras, sin Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import pandas as pd
import plotly.graph_objects as go

from emoparse.viz import foria
from emoparse.viz.theme import BG, BORDER, CATEGORIAS, DIM, FONT, TEXT, base_layout

#: Más puntos no se distinguen; para eso está la exportación a Gephi.
MAX_PUNTOS = 400
#: Puntos con el nombre escrito, por importancia.
_CON_NOMBRE = 14


def red(
    vinculos: pd.DataFrame,
    medidas: pd.DataFrame,
    *,
    detalle: Mapping[str, str],
    nombres: bool,
    comunidades: Mapping[int, str],
) -> go.Figure:
    """Puntos unidos, con un color por comunidad.

    `detalle` es lo que aparece al pasar el cursor y `comunidades`, el nombre de
    cada una. Las ocho mayores tienen color propio; las demás van en gris.
    """
    import networkx as nx

    visibles = medidas.sort_values("pagerank", ascending=False, kind="stable").head(MAX_PUNTOS)
    presentes = set(visibles["nodo"])
    grafo = nx.Graph()
    grafo.add_nodes_from(visibles["nodo"])
    for uno, otro, peso in vinculos.itertuples(index=False):
        if uno in presentes and otro in presentes:
            previo = grafo.get_edge_data(uno, otro, {"weight": 0.0})["weight"]
            grafo.add_edge(uno, otro, weight=previo + float(peso))
    lugares = _ubicar(grafo)
    fig = go.Figure()
    x, y = [], []
    for uno, otro in grafo.edges():
        x += [lugares[uno][0], lugares[otro][0], None]
        y += [lugares[uno][1], lugares[otro][1], None]
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y,
            mode="lines",
            line=dict(width=0.9, color="#c3c6bd"),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    con_nombre = set(visibles["nodo"].head(_CON_NOMBRE)) if nombres else set()
    for comunidad, grupo in visibles.groupby("comunidad", sort=True):
        numero = int(comunidad)
        con_color = numero <= len(CATEGORIAS)
        fig.add_trace(
            go.Scatter(
                x=[lugares[n][0] for n in grupo["nodo"]],
                y=[lugares[n][1] for n in grupo["nodo"]],
                mode="markers+text",
                marker=dict(
                    size=[9 + 52 * math.sqrt(p) for p in grupo["pagerank"]],
                    color=CATEGORIAS[numero - 1] if con_color else "#b4b7ad",
                    line=dict(width=1.2, color=BG),
                ),
                text=[n if n in con_nombre else "" for n in grupo["nodo"]],
                textposition="top center",
                textfont=dict(size=12, color=TEXT, family=FONT),
                hovertext=[detalle.get(n, n) for n in grupo["nodo"]],
                hoverinfo="text",
                name=comunidades.get(numero, str(numero)),
                showlegend=con_color,
                cliponaxis=False,
            )
        )
    fig.update_layout(
        **base_layout(
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            margin=dict(l=60, r=60, t=20, b=10),
            height=600,
            legend=dict(
                orientation="h",
                y=-0.02,
                yanchor="top",
                font=dict(size=12),
                borderwidth=0,
                itemsizing="constant",
            ),
        )
    )
    return fig


def _ubicar(grafo: Any) -> dict[str, tuple[float, float]]:
    """Posición de cada punto. Los grupos sin vínculos entre sí van uno al lado del otro.

    Juntos, los resortes los alejarían tanto que cada grupo quedaría ilegible.
    """
    import networkx as nx

    grupos = sorted(nx.connected_components(grafo), key=lambda g: (-len(g), min(g)))
    radios = [max(1.0, len(g) ** 0.5) for g in grupos]
    # El gráfico es el doble de ancho que de alto.
    ancho = max(2.4 * radios[0], (2.0 * sum((2.3 * r) ** 2 for r in radios)) ** 0.5)
    lugares: dict[str, tuple[float, float]] = {}
    x = y = alto = 0.0
    for grupo, radio in zip(grupos, radios, strict=True):
        if x and x + 2.3 * radio > ancho:
            x, y, alto = 0.0, y - alto, 0.0
        alto = max(alto, 2.3 * radio)
        propio = grafo.subgraph(sorted(grupo))
        ubicados = nx.spring_layout(
            propio, seed=42, weight="weight", k=1.8 / len(grupo) ** 0.5, iterations=80
        )
        for nodo, (a, b) in ubicados.items():
            lugares[nodo] = (x + radio * (1.15 + a), y - radio * (1.15 - b))
        x += 2.3 * radio
    return lugares


def composicion(tabla: pd.DataFrame, categoria: str, unidad: str) -> go.Figure:
    """Barras apiladas por foria: una por valor de `categoria`.

    `tabla` trae `categoria`, `foria` y `n`, en el orden en que se muestran.
    """
    orden = list(dict.fromkeys(tabla[categoria]))
    fig = go.Figure()
    for valor in (*foria.FORIA_ORDEN, ""):
        propias = tabla[tabla["foria"].fillna("") == valor]
        if propias.empty:
            continue
        cuentas = propias.groupby(categoria)["n"].sum()
        etiqueta = foria.etiqueta(valor) if valor else "sin emociones"
        fig.add_trace(
            go.Bar(
                x=[int(cuentas.get(c, 0)) for c in orden],
                y=orden,
                name=etiqueta,
                orientation="h",
                marker=dict(
                    color=foria.FORIA_COLORS[valor] if valor else BORDER,
                    line=dict(color=BG, width=1.5),
                ),
                hovertemplate=f"%{{y}}<br>{etiqueta}: %{{x}} {unidad}<extra></extra>",
            )
        )
    fig.update_layout(
        **base_layout(
            barmode="stack",
            bargap=0.35,
            margin=dict(l=10, r=10, t=36, b=10),
            height=110 + 34 * len(orden),
            xaxis=dict(title=unidad, gridcolor=BORDER, rangemode="tozero"),
            yaxis=dict(autorange="reversed", automargin=True, tickfont=dict(size=13, color=TEXT)),
            legend=dict(
                orientation="h", y=1, yanchor="bottom", x=0, borderwidth=0, traceorder="normal"
            ),
        )
    )
    return fig


def tonos(tabla: pd.DataFrame) -> go.Figure:
    """Con qué foria se contesta a cada foria. Filas: a qué; columnas: con qué."""
    orden = [f for f in foria.FORIA_ORDEN if f in tabla.index or f in tabla.columns]
    tabla = tabla.reindex(index=orden, columns=orden, fill_value=0)
    nombres = [foria.etiqueta(f) for f in orden]
    tope = max(1, int(tabla.to_numpy().max()))
    fig = go.Figure(
        go.Heatmap(
            z=tabla.to_numpy(),
            x=nombres,
            y=nombres,
            colorscale=[[0.0, BG], [1.0, "#2e4551"]],
            zmin=0,
            zmax=tope,
            showscale=False,
            xgap=3,
            ygap=3,
            hovertemplate="A algo %{y}, con algo %{x}: %{z}<extra></extra>",
        )
    )
    for i, fila in enumerate(tabla.to_numpy()):
        for j, n in enumerate(fila):
            fig.add_annotation(
                x=nombres[j],
                y=nombres[i],
                text=str(int(n)),
                showarrow=False,
                font=dict(size=14, color="#ffffff" if n > tope * 0.5 else TEXT if n else DIM),
            )
    fig.update_layout(
        **base_layout(
            margin=dict(l=10, r=10, t=60, b=10),
            height=120 + 46 * len(orden),
            xaxis=dict(
                title="foria de quien responde, cita o repostea", side="top", showgrid=False
            ),
            yaxis=dict(
                title="foria del otro post", autorange="reversed", showgrid=False, automargin=True
            ),
        )
    )
    return fig
