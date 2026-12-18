# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.viz.valoraciones
#
#  Gráficos de posiciones. Usan colores propios y no los de foria: la
#  orientación de una valoración y el signo de una emoción son cosas distintas.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
import textwrap

import pandas as pd
import plotly.graph_objects as go

from emoparse.analysis.valoraciones import ORIENTACIONES
from emoparse.viz.theme import ACCENT, BG, DIM, FONT, SURFACE, TEXT, base_layout

COLORES = {
    "favorable": "#2f6690",
    "desfavorable": "#c0712b",
    "ambivalente": "#8d7fa3",
    "indeterminada": "#b9bcb5",
}


def barras_orientacion(recuento: pd.DataFrame) -> go.Figure:
    """En contra hacia la izquierda; a favor hacia la derecha; el resto, a continuación."""
    nombres = [_corto(str(n)) for n in recuento.index]
    filas = list(range(len(nombres)))
    fig = go.Figure()
    a_favor = recuento["favorable"]
    bases = {
        "desfavorable": -recuento["desfavorable"],
        "favorable": a_favor * 0,
        "ambivalente": a_favor,
        "indeterminada": a_favor + recuento["ambivalente"],
    }
    for orientacion, base in bases.items():
        cantidad = recuento[orientacion]
        if not cantidad.sum():
            continue
        fig.add_trace(
            go.Bar(
                y=filas,
                x=cantidad,
                base=base,
                orientation="h",
                name=ORIENTACIONES[orientacion],
                marker=dict(color=COLORES[orientacion], line=dict(color=BG, width=1)),
                text=[str(v) if v else "" for v in cantidad],
                textposition="inside",
                insidetextanchor="middle",
                textfont=dict(color="#ffffff" if orientacion != "indeterminada" else TEXT, size=12),
                customdata=[str(n) for n in recuento.index],
                hovertemplate=f"%{{customdata}}<br>{ORIENTACIONES[orientacion]}: %{{x}}<extra></extra>",
            )
        )
    izquierda = int(recuento["desfavorable"].max())
    derecha = int((recuento["total"] - recuento["desfavorable"]).max())
    fig.add_vline(x=0, line=dict(color=DIM, width=1))
    fig.update_layout(
        **base_layout(
            height=90 + 34 * len(filas),
            margin=dict(l=10, r=10, t=44, b=10),
            barmode="overlay",
            bargap=0.28,
            legend=dict(orientation="h", x=0, y=1, yanchor="bottom", font=dict(size=13)),
            xaxis=dict(visible=False, range=[-max(izquierda, 1) * 1.05, max(derecha, 1) * 1.05]),
            yaxis=dict(
                tickvals=filas,
                ticktext=nombres,
                autorange="reversed",
                showgrid=False,
                tickfont=dict(size=13, color=TEXT, family=FONT),
            ),
        )
    )
    return fig


def _corto(nombre: str) -> str:
    return "<br>".join(textwrap.wrap(textwrap.shorten(nombre, 84, placeholder="…"), 44)) or "—"


def matriz(tabla: pd.DataFrame) -> go.Figure:
    """Emociones por orientación; más oscuro, más frases."""
    fig = go.Figure(
        go.Heatmap(
            z=tabla.to_numpy(),
            x=[ORIENTACIONES[c] for c in tabla.columns],
            y=[str(i) for i in tabla.index],
            text=tabla.astype(str).to_numpy(),
            texttemplate="%{text}",
            colorscale=[[0.0, SURFACE], [0.4, "#c9d3d8"], [1.0, ACCENT]],
            zmin=0,
            showscale=False,
            xgap=2,
            ygap=2,
            hovertemplate="%{y}, %{x}: %{z} frases<extra></extra>",
        )
    )
    fig.update_layout(
        **base_layout(
            height=90 + 34 * len(tabla),
            margin=dict(l=10, r=10, t=40, b=10),
            xaxis=dict(side="top", showgrid=False, tickfont=dict(size=13, color=TEXT)),
            yaxis=dict(autorange="reversed", showgrid=False, tickfont=dict(size=13, color=TEXT)),
        )
    )
    return fig


# ══════════════════════════════════════════════════════════════════════════════
#  Coincidencias y conflictos
# ══════════════════════════════════════════════════════════════════════════════


def matriz_posturas(tabla: pd.DataFrame) -> go.Figure:
    """Objetos por actor: a favor, en contra o dividido."""
    nombres = {1: "A favor", -1: "En contra", 0: "Dividido"}
    textos = tabla.map(lambda v: "" if pd.isna(v) else nombres[int(v)])
    fig = go.Figure(
        go.Heatmap(
            z=tabla.astype(float).to_numpy(),
            # Por posición: dos nombres largos pueden acortarse igual.
            x=list(range(len(tabla.columns))),
            y=list(range(len(tabla))),
            customdata=[[[str(c), str(i)] for c in tabla.columns] for i in tabla.index],
            text=textos.to_numpy(),
            texttemplate="%{text}" if len(tabla.columns) <= 8 else "",
            textfont=dict(color="#ffffff", size=12),
            colorscale=[
                [0.0, COLORES["desfavorable"]],
                [0.499, COLORES["desfavorable"]],
                [0.5, COLORES["ambivalente"]],
                [0.501, COLORES["favorable"]],
                [1.0, COLORES["favorable"]],
            ],
            zmin=-1,
            zmax=1,
            showscale=False,
            xgap=3,
            ygap=3,
            hoverongaps=False,
            hovertemplate="%{customdata[0]}<br>%{customdata[1]}<br>%{text}<extra></extra>",
        )
    )
    fig.update_layout(
        **base_layout(
            height=110 + 38 * len(tabla),
            margin=dict(l=10, r=10, t=60, b=10),
            xaxis=dict(
                side="top",
                showgrid=False,
                zeroline=False,
                tickvals=list(range(len(tabla.columns))),
                ticktext=[_corto(str(c)) for c in tabla.columns],
                tickfont=dict(size=13, color=TEXT),
                automargin=True,
            ),
            yaxis=dict(
                autorange="reversed",
                showgrid=False,
                zeroline=False,
                tickvals=list(range(len(tabla))),
                ticktext=[_corto(str(i)) for i in tabla.index],
                tickfont=dict(size=13, color=TEXT),
                automargin=True,
            ),
        )
    )
    return fig


def red_posturas(pares: pd.DataFrame) -> go.Figure:
    """Actores unidos por lo que valoran igual y enfrentados por lo que valoran al revés.

    La cercanía sale sólo de las coincidencias. Un par puede tener los dos vínculos.
    """
    import networkx as nx

    grafo = nx.Graph()
    for par in pares.itertuples(index=False):
        grafo.add_nodes_from([par.uno, par.otro])
        if par.coinciden:
            grafo.add_edge(par.uno, par.otro, weight=len(par.coinciden))
    lugares = nx.spring_layout(grafo, seed=7, k=1.6 / max(1, len(grafo)) ** 0.5)
    fig = go.Figure()
    for columna, nombre, color, trazo, corrimiento in (
        ("coinciden", "Coinciden", COLORES["favorable"], "solid", 0.07),
        ("se_enfrentan", "Se enfrentan", COLORES["desfavorable"], "dash", -0.07),
    ):
        en_leyenda = False
        for par in pares.itertuples(index=False):
            objetos = getattr(par, columna)
            if not objetos:
                continue
            (x0, y0), (x1, y1) = lugares[par.uno], lugares[par.otro]
            # Se curvan sólo si el par tiene los dos vínculos, para que no se tapen.
            curva = corrimiento if par.coinciden and par.se_enfrentan else 0
            dx, dy = -(y1 - y0) * curva, (x1 - x0) * curva
            lista = "<br>".join(textwrap.shorten(html.escape(o), 70) for o in objetos[:8])
            detalle = f"{html.escape(par.uno)} y {html.escape(par.otro)}<br>{nombre} en:<br>{lista}"
            fig.add_trace(
                go.Scatter(
                    x=[x0, (x0 + x1) / 2 + dx, x1],
                    y=[y0, (y0 + y1) / 2 + dy, y1],
                    mode="lines",
                    line=dict(
                        color=color,
                        width=min(1.5 + 1.5 * len(objetos), 9),
                        dash=trazo,
                        shape="spline",
                    ),
                    name=nombre,
                    legendgroup=columna,
                    showlegend=not en_leyenda,
                    hovertext=detalle,
                    hoverinfo="text",
                )
            )
            en_leyenda = True
    fig.add_trace(
        go.Scatter(
            x=[lugares[n][0] for n in grafo],
            y=[lugares[n][1] for n in grafo],
            mode="markers",
            marker=dict(size=16, color=ACCENT, line=dict(color=BG, width=2)),
            hoverinfo="skip",
            showlegend=False,
            cliponaxis=False,
        )
    )
    # Con fondo propio: sobre las líneas, los nombres no se leerían.
    for n in grafo:
        fig.add_annotation(
            x=lugares[n][0],
            y=lugares[n][1],
            text=html.escape(textwrap.shorten(str(n), 32, placeholder="…")),
            showarrow=False,
            yshift=20,
            bgcolor="rgba(252,252,250,0.82)",
            borderpad=1,
            font=dict(size=13, color=TEXT, family=FONT),
        )
    fig.update_layout(
        **base_layout(
            height=460,
            margin=dict(l=110, r=110, t=60, b=30),
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            legend=dict(orientation="h", x=0, y=1, yanchor="bottom", font=dict(size=13)),
        )
    )
    return fig
