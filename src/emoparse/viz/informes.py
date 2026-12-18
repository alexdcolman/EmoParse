# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.viz.informes
#
#  Figuras propias de los informes. Se imprimen, así que todo lo que hace falta
#  para leerlas está escrito y no sólo en el detalle del cursor.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
import textwrap

import pandas as pd
import plotly.graph_objects as go

from emoparse.viz import foria
from emoparse.viz.theme import ACCENT, BG, BORDER, CATEGORIAS, DIM, FONT, TEXT, base_layout

#: Colores de los dos grupos de una comparación.
GRUPOS = CATEGORIAS[:2]


def _corto(nombre: object, ancho: int = 26, tope: int = 60) -> str:
    """En varios renglones y con un tope: los nombres largos no achican el dibujo."""
    texto = textwrap.shorten(str(nombre), tope, placeholder="…")
    return "<br>".join(html.escape(r) for r in textwrap.wrap(texto, ancho)) or "—"


def cruce(tabla: pd.DataFrame) -> go.Figure:
    """Cantidad de emociones por fila y columna, con el número escrito."""
    valores = tabla.to_numpy()
    tope = max(1, int(valores.max()))
    filas, columnas = range(len(tabla)), range(len(tabla.columns))
    fig = go.Figure(
        go.Heatmap(
            z=valores,
            x=list(columnas),
            y=list(filas),
            customdata=[
                [[html.escape(str(i)), html.escape(str(c))] for c in tabla.columns]
                for i in tabla.index
            ],
            colorscale=[[0.0, BG], [0.001, "#e6eaeb"], [1.0, ACCENT]],
            zmin=0,
            zmax=tope,
            showscale=False,
            xgap=3,
            ygap=3,
            hovertemplate="%{customdata[0]}, %{customdata[1]}: %{z}<extra></extra>",
        )
    )
    for i in filas:
        for j in columnas:
            if n := int(valores[i][j]):
                fig.add_annotation(
                    x=j,
                    y=i,
                    text=str(n),
                    showarrow=False,
                    font=dict(size=13, color="#ffffff" if n > tope * 0.5 else TEXT),
                )
    fig.update_layout(
        **base_layout(
            height=96 + 42 * len(tabla),
            margin=dict(l=10, r=10, t=70, b=10),
            xaxis=dict(
                side="top",
                showgrid=False,
                zeroline=False,
                tickvals=list(columnas),
                ticktext=[_corto(c, 12, 30) for c in tabla.columns],
                tickangle=0,
                tickfont=dict(size=12, color=TEXT),
            ),
            yaxis=dict(
                autorange="reversed",
                showgrid=False,
                zeroline=False,
                tickvals=list(filas),
                ticktext=[_corto(i) for i in tabla.index],
                tickfont=dict(size=13, color=TEXT),
                automargin=True,
            ),
        )
    )
    return fig


def por_bloques(tabla: pd.DataFrame) -> go.Figure:
    """Qué parte de cada bloque tiene algo de cada lado, y la diferencia."""
    fig = go.Figure()
    for columna, valor, signo in (("euforicas", "euforico", 1), ("disforicas", "disforico", -1)):
        fig.add_trace(
            go.Bar(
                x=list(range(len(tabla))),
                y=signo * tabla[columna],
                name=foria.etiqueta(valor),
                marker=dict(color=foria.color(valor), line=dict(color=BG, width=1)),
                customdata=tabla[[columna, "desde", "hasta", "fecha"]],
                hovertemplate="Unidades %{customdata[1]} a %{customdata[2]}, "
                f"desde %{{customdata[3]}}<br>{foria.etiqueta(valor)}: "
                "%{customdata[0]:.0f} % de las unidades<extra></extra>",
            )
        )
    fig.add_trace(
        go.Scatter(
            x=list(range(len(tabla))),
            y=tabla["saldo"],
            mode="lines",
            name="diferencia",
            line=dict(color=TEXT, width=2.5),
            hovertemplate="Diferencia: %{y:.0f}<extra></extra>",
        )
    )
    tope = float(tabla[["euforicas", "disforicas"]].to_numpy().max()) * 1.1 or 1.0
    paso = max(1, round(tope / 2 / 5)) * 5
    marcas = [m * paso for m in (-2, -1, 0, 1, 2) if abs(m * paso) <= tope]
    cada = max(1, len(tabla) // 5)
    visibles = list(range(0, len(tabla), cada))
    con_fecha = bool(tabla["fecha"].iloc[0])
    rotulos = [
        "/".join(str(int(p)) for p in reversed(f.split("-"))) if len(f) == 10 else str(d)
        for f, d in zip(tabla["fecha"].iloc[visibles], tabla["desde"].iloc[visibles], strict=True)
    ]
    fig.update_layout(
        **base_layout(
            barmode="relative",
            bargap=0.08,
            height=380,
            margin=dict(l=10, r=10, t=40, b=10),
            xaxis=dict(
                title="Textos en orden de fecha" if con_fecha else "Unidad",
                tickvals=visibles,
                ticktext=rotulos,
                showgrid=False,
            ),
            yaxis=dict(
                title="% de las unidades",
                range=[-tope, tope],
                tickvals=marcas,
                ticktext=[str(abs(m)) for m in marcas],
                gridcolor=BORDER,
                zerolinecolor=DIM,
            ),
            legend=dict(orientation="h", x=0, y=1, yanchor="bottom", borderwidth=0),
        )
    )
    return fig


def forias_frente(tabla: pd.DataFrame) -> go.Figure:
    """Una barra por grupo, del mismo largo, repartida por foria."""
    grupos = list(dict.fromkeys(tabla["grupo"]))
    fig = go.Figure()
    for valor in (*foria.FORIA_ORDEN, ""):
        propias = tabla[tabla["foria"] == valor]
        if not propias["n"].sum():
            continue
        etiqueta = foria.etiqueta(valor)
        fig.add_trace(
            go.Bar(
                x=propias["parte"],
                y=list(range(len(grupos))),
                orientation="h",
                name=etiqueta,
                marker=dict(color=foria.color(valor), line=dict(color=BG, width=1.5)),
                text=[f"{p:.0f} %" if p >= 4 else "" for p in propias["parte"]],
                textposition="inside",
                insidetextanchor="middle",
                textfont=dict(size=13, color="#ffffff"),
                customdata=propias["n"],
                hovertemplate=f"{etiqueta}: %{{x:.0f}} %, %{{customdata}} emociones<extra></extra>",
            )
        )
    fig.update_layout(
        **base_layout(
            barmode="stack",
            bargap=0.3,
            height=200,
            margin=dict(l=10, r=10, t=40, b=10),
            xaxis=dict(visible=False, range=[0, 100]),
            yaxis=dict(
                autorange="reversed",
                showgrid=False,
                tickvals=list(range(len(grupos))),
                ticktext=[_corto(g) for g in grupos],
                tickfont=dict(size=13, color=TEXT),
                automargin=True,
            ),
            legend=dict(
                orientation="h", x=0, y=1, yanchor="bottom", borderwidth=0, traceorder="normal"
            ),
        )
    )
    return fig


def emociones_frente(tabla: pd.DataFrame, nombres: tuple[str, str]) -> go.Figure:
    """Dos puntos por emoción, uno por grupo, unidos por la distancia que los separa."""
    filas = list(range(len(tabla)))
    x: list[float | None] = []
    y: list[float | None] = []
    for fila, (a, b) in enumerate(zip(tabla["a"], tabla["b"], strict=True)):
        x += [a, b, None]
        y += [fila, fila, None]
    fig = go.Figure(
        go.Scatter(
            x=x,
            y=y,
            mode="lines",
            line=dict(color="#c3c6bd", width=3),
            hoverinfo="skip",
            showlegend=False,
        )
    )
    for columna, otra, titulo, color, simbolo in (
        ("a", "b", nombres[0], GRUPOS[0], "circle"),
        ("b", "a", nombres[1], GRUPOS[1], "diamond"),
    ):
        # Cada número va del lado de afuera, para que no se pisen.
        a_la_izquierda = [
            v < w or (v == w and columna == "a")
            for v, w in zip(tabla[columna], tabla[otra], strict=True)
        ]
        fig.add_trace(
            go.Scatter(
                x=tabla[columna],
                y=filas,
                mode="markers+text",
                marker=dict(size=13, color=color, symbol=simbolo, line=dict(color=BG, width=1)),
                text=[f"{v:.0f}" for v in tabla[columna]],
                textposition=["middle left" if i else "middle right" for i in a_la_izquierda],
                textfont=dict(size=12, color=TEXT, family=FONT),
                name=_corto(titulo, 60),
                hovertemplate="%{x:.1f} %<extra></extra>",
                cliponaxis=False,
            )
        )
    tope = float(tabla[["a", "b"]].to_numpy().max())
    fig.update_layout(
        **base_layout(
            height=110 + 36 * len(tabla),
            margin=dict(l=10, r=20, t=44, b=10),
            xaxis=dict(
                title="% de las emociones de cada grupo",
                range=[-0.07 * tope, 1.08 * tope],
                gridcolor=BORDER,
                zeroline=False,
                tickvals=[0, round(tope / 2), round(tope)],
                tickfont=dict(color=DIM),
            ),
            yaxis=dict(
                autorange="reversed",
                tickvals=filas,
                ticktext=[_corto(i) for i in tabla.index],
                tickfont=dict(size=13, color=TEXT),
                gridcolor=BORDER,
                automargin=True,
            ),
            legend=dict(orientation="h", x=0, y=1, yanchor="bottom", borderwidth=0),
        )
    )
    return fig
