# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.viz.evolucion
#
#  Gráfico de evolución: un panel por serie, lo eufórico hacia arriba y lo
#  disfórico hacia abajo, con una línea que resume cada tramo.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
import textwrap
from collections import defaultdict

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from emoparse.analysis.evolucion import Secuencia
from emoparse.viz import foria
from emoparse.viz.charts import _empty_figure
from emoparse.viz.theme import BG, BORDER, DIM, FONT, TEXT, TEXT_DIM, base_layout

_LEYENDA = {
    "euforico": "eufórica",
    "disforico": "disfórica",
    "ambiforico": "ambifórica: ocupa los dos lados",
    "aforico": "afórica: queda sobre el eje",
    "indeterminado": "sin foria clara",
}
_ALTO_PANEL = 190

#: Con más textos, las separaciones taparían las barras.
_MAX_SEPARADORES = 60

#: Un texto de dos o tres unidades no llena todo el ancho con barras enormes.
_MIN_EJE = 12


def barras_por_polo(
    secuencia: Secuencia,
    *,
    relativa: bool = False,
    picos: dict[str, pd.DataFrame] | None = None,
    titulos: dict[str, str] | None = None,
) -> go.Figure:
    """Una barra por emoción, apilada en su unidad, y la inclinación de cada tramo.

    `relativa` lleva todas las series al mismo largo. `titulos` nombra cada texto
    en el detalle de una barra cuando la serie reúne varios.
    """
    unidades, emociones = secuencia.unidades, secuencia.emociones
    if unidades.empty:
        return _empty_figure("Sin unidades")
    series = list(dict.fromkeys(unidades["serie"]))
    alto = 34 + _ALTO_PANEL * len(series)
    fig = make_subplots(
        rows=len(series),
        cols=1,
        shared_xaxes=True,
        subplot_titles=[html.escape(textwrap.shorten(s, 90, placeholder="…")) for s in series],
        vertical_spacing=min(0.12, 46 / alto) if len(series) > 1 else 0,
    )
    en_leyenda: set[str] = set()
    for fila, serie in enumerate(series, start=1):
        propias = unidades[unidades["serie"] == serie]
        total = len(propias)
        escala = 100 / total if relativa else None
        textos = dict(zip(propias["orden"], propias["texto"], strict=True))
        _barras(
            fig, fila, emociones[emociones["serie"] == serie], textos, escala, en_leyenda, titulos
        )
        _separaciones(fig, fila, propias, escala)
        _linea(fig, fila, propias, escala, mostrar=fila == 1)
        if picos and serie in picos:
            _marcas(fig, fila, picos[serie], escala)

    tope = max(2.0, float(unidades["euforia"].max()), float(unidades["disforia"].max())) * 1.18
    fig.update_yaxes(
        range=[-tope, tope],
        tickvals=[-tope / 2, tope / 2],
        ticktext=["disfórico", "eufórico"],
        showgrid=False,
        zeroline=False,
        tickfont=dict(size=12, color=TEXT_DIM),
        fixedrange=True,
    )
    ultima = int(unidades["orden"].max())
    largo = 100 if relativa else max(_MIN_EJE, ultima)
    fig.update_xaxes(
        showgrid=False,
        zeroline=False,
        range=[0, 100] if relativa else [0.4, largo + 0.6],
        tickvals=list(range(1, ultima + 1)) if largo <= 20 else None,
        ticksuffix=" %" if relativa else "",
    )
    fig.add_hline(y=0, line=dict(color=DIM, width=1))
    fig.update_xaxes(
        title_text="Posición en el texto, del comienzo (0 %) al final (100 %)"
        if relativa
        else "Unidad, en el orden del texto",
        row=len(series),
        col=1,
    )
    fig.update_layout(
        **base_layout(
            height=alto + 76,
            margin=dict(l=10, r=10, t=76, b=10),
            barmode="overlay",
            bargap=0,
            legend=dict(
                orientation="h",
                x=0,
                y=1 + 44 / alto,
                yanchor="bottom",
                borderwidth=0,
                font=dict(size=13, family=FONT, color=TEXT_DIM),
                itemclick=False,
                itemdoubleclick=False,
            ),
        )
    )
    for titulo in fig.layout.annotations[: len(series)]:
        titulo.update(x=0, xanchor="left", font=dict(size=15, color=TEXT, family=FONT))
    return fig


def _detalle(fila: object, texto: str, titulo: str) -> str:
    """Texto que aparece al pasar el cursor sobre una barra."""
    partes = [f"<b>{html.escape(str(fila.tipo_emocion))}</b>, {foria.etiqueta(fila.foria)}"]
    quien, fuente = fila.experienciador_efectivo, fila.fuente_efectiva
    if quien:
        partes.append(f"Siente: {html.escape(str(quien))}")
    if fuente:
        partes.append(f"Ante: {html.escape(str(fuente))}")
    if not fila.intensidad_clara:
        partes.append("Sin intensidad clara")
    if titulo:
        partes.append(html.escape(titulo))
    renglones = textwrap.wrap(textwrap.shorten(texto, 280, placeholder="…"), 70)
    partes.append("<i>" + "<br>".join(html.escape(r) for r in renglones) + "</i>")
    return "<br>".join(partes)


def _barras(
    fig: go.Figure,
    panel: int,
    emociones: pd.DataFrame,
    textos: dict[int, str],
    escala: float | None,
    en_leyenda: set[str],
    titulos: dict[str, str] | None,
) -> None:
    """Apila las emociones: las de un solo polo contra el eje y las ambifóricas afuera."""
    if emociones.empty:
        return
    datos = emociones.reindex(
        columns=[
            *("orden", "codigo", "tipo_emocion", "foria", "altura", "intensidad_clara"),
            *("experienciador_efectivo", "fuente_efectiva"),
        ]
    ).assign(clave=emociones["foria"].map(foria.normalizar).fillna("indeterminado"))
    datos["afuera"] = datos["clave"] == "ambiforico"
    arriba: dict[int, int] = defaultdict(int)
    abajo: dict[int, int] = defaultdict(int)
    grupos: dict[tuple[str, bool], list[tuple[float, float, float, str]]] = defaultdict(list)
    sobre_el_eje: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for fila in datos.sort_values(["orden", "afuera"], kind="stable").itertuples(index=False):
        x = _centro(fila.orden, escala)
        titulo = (titulos or {}).get(str(fila.codigo), "")
        detalle = _detalle(fila, textos.get(fila.orden, ""), titulo)
        lista = grupos[fila.clave, bool(fila.intensidad_clara)]
        if fila.clave in ("euforico", "ambiforico"):
            lista.append((x, arriba[fila.orden], fila.altura, detalle))
            arriba[fila.orden] += fila.altura
        if fila.clave in ("disforico", "ambiforico"):
            lista.append((x, -abajo[fila.orden], -fila.altura, detalle))
            abajo[fila.orden] += fila.altura
        if fila.clave in ("aforico", "indeterminado"):
            sobre_el_eje[fila.clave].append((x, detalle))

    ancho = (escala or 1.0) * (0.86 if len(textos) <= 160 else 1.0)
    borde = 1 if len(textos) <= 160 else 0
    for clave in _LEYENDA:
        for clara in (True, False):
            if not (lista := grupos.get((clave, clara))):
                continue
            color = foria.color(clave)
            fig.add_trace(
                go.Bar(
                    x=[v[0] for v in lista],
                    base=[v[1] for v in lista],
                    y=[v[2] for v in lista],
                    width=ancho,
                    name=_LEYENDA[clave] if clara else "con trama: sin intensidad clara",
                    legendgroup=clave if clara else "trama",
                    legendrank=1 if clara else 3,
                    showlegend=_una_vez(en_leyenda, clave if clara else "trama"),
                    marker=dict(
                        color=color,
                        line=dict(color=BG, width=borde),
                        pattern=dict(
                            shape="" if clara else "/",
                            fillmode="overlay",  # si no, la trama reemplaza al color
                            fgcolor=BG,
                            size=6,
                            solidity=0.3,
                        ),
                    ),
                    hovertext=[v[3] for v in lista],
                    hoverinfo="text",
                ),
                row=panel,
                col=1,
            )
        if puntos := sobre_el_eje.get(clave):
            fig.add_trace(
                go.Scatter(
                    x=[p[0] for p in puntos],
                    y=[0] * len(puntos),
                    mode="markers",
                    name=_LEYENDA[clave],
                    legendgroup=clave,
                    legendrank=2,
                    showlegend=_una_vez(en_leyenda, clave),
                    marker=dict(
                        symbol="square" if clave == "aforico" else "square-open",
                        size=8,
                        color=foria.color(clave),
                    ),
                    hovertext=[p[1] for p in puntos],
                    hoverinfo="text",
                ),
                row=panel,
                col=1,
            )


def _una_vez(vistas: set[str], clave: str) -> bool:
    if clave in vistas:
        return False
    vistas.add(clave)
    return True


def _centro(orden: float, escala: float | None) -> float:
    """Lugar de una unidad en el eje: su número o, si hay escala, su porcentaje."""
    return float(orden) if escala is None else (orden - 0.5) * escala


def _linea(
    fig: go.Figure, panel: int, unidades: pd.DataFrame, escala: float | None, *, mostrar: bool
) -> None:
    """Inclinación del tramo, con un borde claro para separarla de las barras."""
    x = [_centro(o, escala) for o in unidades["orden"]]
    for color, grosor in ((BG, 5), (TEXT, 2)):
        es_linea = color == TEXT
        fig.add_trace(
            go.Scatter(
                x=x,
                y=unidades["inclinacion"],
                mode="lines",
                line=dict(color=color, width=grosor),
                name="inclinación del tramo",
                legendrank=4,
                showlegend=mostrar and es_linea,
                hoverinfo="skip",
            ),
            row=panel,
            col=1,
        )


def _separaciones(fig: go.Figure, panel: int, unidades: pd.DataFrame, escala: float | None) -> None:
    """Línea vertical donde empieza cada texto, si alguno tiene varias unidades."""
    inicios = unidades.loc[unidades["abre_texto"], "orden"].iloc[1:]
    if inicios.empty or len(inicios) + 1 == len(unidades) or len(inicios) > _MAX_SEPARADORES:
        return
    for orden in inicios:
        fig.add_vline(
            x=_centro(orden - 0.5, escala),
            line=dict(color=BORDER, width=1, dash="dot"),
            layer="below",
            row=panel,
            col=1,
        )


def _marcas(fig: go.Figure, panel: int, picos: pd.DataFrame, escala: float | None) -> None:
    """Numera los picos sobre la línea, con los mismos números que su lista."""
    if picos.empty:
        return
    fig.add_trace(
        go.Scatter(
            x=[_centro(o, escala) for o in picos["centro"]],
            y=picos["inclinacion"],
            mode="markers+text",
            marker=dict(size=18, color=BG, line=dict(color=TEXT, width=1.5)),
            text=[str(i) for i in range(1, len(picos) + 1)],
            textfont=dict(size=12, color=TEXT, family=FONT),
            showlegend=False,
            hoverinfo="skip",
        ),
        row=panel,
        col=1,
    )
