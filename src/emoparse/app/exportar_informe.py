# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.exportar_informe
#
#  Un informe como página, como documento de Word y como imágenes sueltas. Sin
#  Streamlit.
#
#  Word necesita python-docx y las imágenes, kaleido y un navegador Chrome o
#  Chromium: vienen con el extra `informes`. La página no necesita nada.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import io
import re
import unicodedata
import zipfile
from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd

from emoparse.analysis import informes

INSTALAR = 'pip install "python-docx>=1.1,<2" "kaleido>=1,<2"'
NAVEGADOR = "kaleido_get_chrome"
#: Ancho con que se dibuja cada imagen y cuántos puntos por píxel: 2.880 de ancho.
#: Más ancho, la letra quedaría demasiado chica en la hoja.
_ANCHO = 720
_ESCALA = 4
#: Ancho útil de una hoja A4 con los márgenes de abajo.
_CM = 16.0


class FaltaComponente(RuntimeError):
    """Falta algo para exportar. `comando` lo instala."""

    def __init__(self, mensaje: str, comando: str) -> None:
        super().__init__(mensaje)
        self.comando = comando


def a_pagina(informe: informes.Informe, unidades: pd.DataFrame) -> str:
    """El HTML completo, con plotly.js adentro para que se abra sin conexión."""
    from plotly.offline import get_plotlyjs

    return informes.a_html(informe, unidades, get_plotlyjs() if informe.graficos else "")


# ══════════════════════════════════════════════════════════════════════════════
#  Imágenes
# ══════════════════════════════════════════════════════════════════════════════


def a_imagenes(graficos: Sequence[informes.Grafico]) -> dict[str, bytes]:
    """Un PNG por gráfico, por identificador."""
    if not graficos:
        return {}
    try:
        import kaleido
        from choreographer.browsers.chromium import ChromeNotFoundError
    except ImportError as error:
        raise FaltaComponente("Falta el componente que hace las imágenes.", INSTALAR) from error

    async def dibujar() -> dict[str, bytes]:
        # MathJax se bajaría de internet y los informes no llevan fórmulas.
        async with kaleido.Kaleido(n=1, mathjax=False) as dibujante:
            return {
                g.id: await dibujante.calc_fig(
                    _para_papel(g.figura),
                    opts={
                        "format": "png",
                        "width": _ANCHO,
                        "height": int(g.figura.layout.height or 450),
                        "scale": _ESCALA,
                    },
                )
                for g in graficos
            }

    try:
        return asyncio.run(dibujar())
    except ChromeNotFoundError as error:
        raise FaltaComponente(
            "Para hacer las imágenes hace falta Chrome o Chromium.", NAVEGADOR
        ) from error
    except Exception as error:  # el navegador puede no arrancar de muchas maneras
        raise FaltaComponente(
            f"El navegador no pudo hacer las imágenes ({type(error).__name__}).", NAVEGADOR
        ) from error


def _para_papel(figura: Any) -> dict[str, Any]:
    """Fondo blanco, como la hoja."""
    import plotly.graph_objects as go

    copia = go.Figure(figura)
    copia.update_layout(paper_bgcolor="#ffffff", plot_bgcolor="#ffffff")
    return copia.to_dict()


def a_zip(informe: informes.Informe, imagenes: Mapping[str, bytes]) -> bytes:
    """Las imágenes numeradas como en el informe, con sus explicaciones en un texto."""
    salida = io.BytesIO()
    epigrafes = []
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_STORED) as z:
        for g in informe.graficos:
            z.writestr(f"{g.numero:02d}_{_para_archivo(g.titulo)}.png", imagenes[g.id])
            muestra = " ".join(r.texto for r in g.muestra)
            epigrafes.append(
                "\n".join(filter(None, [g.encabezado, g.como_se_lee, muestra, g.no_dice]))
            )
        z.writestr("explicaciones.txt", "\n\n".join(epigrafes) + "\n")
    return salida.getvalue()


def _para_archivo(titulo: str) -> str:
    plano = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", plano).strip("_")[:50]


# ══════════════════════════════════════════════════════════════════════════════
#  Word
# ══════════════════════════════════════════════════════════════════════════════


def a_docx(informe: informes.Informe, imagenes: Mapping[str, bytes]) -> bytes:
    """El informe para seguir escribiéndolo, con títulos y epígrafes de Word."""
    try:
        import docx
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm, Pt, RGBColor
    except ImportError as error:
        raise FaltaComponente("Falta el componente que escribe en Word.", INSTALAR) from error

    tinta, suave = RGBColor(0x19, 0x1A, 0x18), RGBColor(0x55, 0x58, 0x4F)
    documento = docx.Document()
    hoja = documento.sections[0]
    hoja.page_width, hoja.page_height = Cm(21), Cm(29.7)
    hoja.left_margin = hoja.right_margin = Cm((21 - _CM) / 2)
    hoja.top_margin = hoja.bottom_margin = Cm(2.5)
    for nombre, cuerpo, antes, despues in (
        ("Normal", 11, 0, 8),
        ("Title", 22, 0, 4),
        ("Heading 1", 15, 18, 6),
        ("Caption", 10, 14, 4),
        ("List Bullet", 11, 0, 4),
    ):
        estilo = documento.styles[nombre]
        _fuente(estilo, "Georgia" if nombre in ("Title", "Heading 1") else "Calibri")
        estilo.font.size = Pt(cuerpo)
        estilo.font.color.rgb = tinta
        estilo.paragraph_format.space_before = Pt(antes)
        estilo.paragraph_format.space_after = Pt(despues)
    _idioma(documento.styles["Normal"])
    for borde in documento.styles["Title"].element.xpath("./w:pPr/w:pBdr"):
        borde.getparent().remove(borde)

    def escribir(parrafo: Any, renglones: Sequence[informes.Renglon]) -> None:
        texto = " ".join("".join(p.texto for p in r.partes) for r in renglones)
        for i, tramo in enumerate(_limpio(texto).split("**")):
            if tramo:
                parrafo.add_run(tramo).bold = i % 2 == 1

    documento.core_properties.title = informe.titulo
    documento.core_properties.author = ""
    documento.add_paragraph(informe.titulo, style="Title")
    if informe.subtitulo:
        documento.add_paragraph().add_run(_limpio(informe.subtitulo)).font.color.rgb = suave
    for seccion in informe.secciones:
        documento.add_heading(_limpio(seccion.titulo), level=1)
        for grupo in informes.parrafos(seccion.renglones):
            estilo = "List Bullet" if grupo[0].vineta else "Normal"
            escribir(documento.add_paragraph(style=estilo), grupo)
        for g in seccion.graficos:
            titulo = documento.add_paragraph(style="Caption")
            _numerado(titulo, g)
            titulo.paragraph_format.keep_with_next = True
            lee = documento.add_paragraph(g.como_se_lee)
            lee.paragraph_format.keep_with_next = True
            lugar = documento.add_paragraph()
            lugar.alignment = WD_ALIGN_PARAGRAPH.CENTER
            lugar.paragraph_format.keep_with_next = True
            alto = _CM * (g.figura.layout.height or 450) / _ANCHO
            # Que la figura entre en una hoja junto con su título y su explicación.
            medida = {"width": Cm(_CM)} if alto <= 15 else {"height": Cm(15)}
            imagen = lugar.add_run().add_picture(io.BytesIO(imagenes[g.id]), **medida)
            descripcion = " ".join([g.titulo + ".", *(r.texto for r in g.muestra)])
            imagen._inline.docPr.set("descr", _limpio(descripcion))
            if g.muestra:
                escribir(documento.add_paragraph(), g.muestra)
            documento.add_paragraph(g.no_dice)
    salida = io.BytesIO()
    documento.save(salida)
    return salida.getvalue()


def _limpio(texto: str) -> str:
    """Sin los caracteres de control que Word no admite y con los porcentajes sin cortar."""
    limpio = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", texto)
    return re.sub(r"(\d) %", "\\1\u00a0%", limpio)


def _fuente(estilo: Any, familia: str) -> None:
    """La tipografía del estilo, sin la del tema, que en los títulos tiene prioridad."""
    from docx.oxml.ns import qn

    estilo.font.name = familia
    fuentes = estilo.element.get_or_add_rPr().get_or_add_rFonts()
    for atributo in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fuentes.attrib.pop(qn(f"w:{atributo}"), None)


def _idioma(estilo: Any) -> None:
    """Español de Argentina, para que Word no subraye todo el documento."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    idioma = OxmlElement("w:lang")
    idioma.set(qn("w:val"), "es-AR")
    estilo.element.get_or_add_rPr().append(idioma)


def _numerado(parrafo: Any, grafico: informes.Grafico) -> None:
    """Epígrafe con número de Word: se actualiza al agregar o quitar gráficos."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    parrafo.add_run("Gráfico ")
    campo = OxmlElement("w:fldSimple")
    campo.set(qn("w:instr"), " SEQ Gráfico \\* ARABIC ")
    numero = parrafo.add_run(str(grafico.numero))._r
    campo.append(numero)
    parrafo._p.append(campo)
    parrafo.add_run(f". {_limpio(grafico.titulo)}")
