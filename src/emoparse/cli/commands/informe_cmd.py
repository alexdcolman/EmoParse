# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.cli.commands.informe_cmd
#
#  Subcomando `informe`: escribe el informe de una corrida, sin modelos.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
from pathlib import Path

from loguru import logger


def handle(args: argparse.Namespace) -> int:
    """Escribe un informe en la carpeta elegida, en los formatos pedidos."""
    from emoparse.analysis import informes
    from emoparse.app import exportar_informe, informe

    ruta = Path(args.db).expanduser().resolve()
    if not ruta.is_file():
        logger.error(f"No existe la corrida {ruta}")
        return 1
    try:
        plantillas = informe.plantillas()
        if args.plantilla not in plantillas:
            logger.error(f"No existe la plantilla {args.plantilla}. Hay: {', '.join(plantillas)}")
            return 1
        plantilla = plantillas[args.plantilla]
        conocidas = {s.titulo for s in plantilla.secciones} | set(plantilla.graficos)
        if ajenas := [s for s in args.sin or () if s not in conocidas]:
            logger.error(f"No existe {', '.join(ajenas)}. Hay: {', '.join(sorted(conocidas))}")
            return 1
        plantilla = plantilla.sin(args.sin or (), args.sin or ())
        if falta := informe.falta(ruta, plantilla):
            logger.error(falta)
            return 1
        comparar = None
        if plantilla.requiere == "dos_grupos":
            comparar = informe.elegir_grupos(ruta, args.agrupar or "", args.comparar or ())
        escrito, unidades = informe.armar(
            ruta,
            plantilla,
            comparar=comparar,
            agrupar=args.agrupar or "",
            subtitulo=ruta.stem,
            con_graficos=not args.sin_graficos,
        )
    except ValueError as error:
        logger.error(str(error))
        return 1
    carpeta = Path(args.out).expanduser() if args.out else Path.cwd()
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta / f"{ruta.stem}_{plantilla.id}"
    base.with_suffix(".html").write_text(exportar_informe.a_pagina(escrito, unidades), "utf-8")
    base.with_suffix(".md").write_text(informes.a_markdown(escrito), "utf-8")
    informes.evidencias(escrito, unidades).to_csv(
        base.with_suffix(".csv"), index=False, encoding="utf-8-sig"
    )
    print(f"Informe: {base.with_suffix('.html')}")
    print(f"Texto:   {base.with_suffix('.md')}")
    print(f"Sostén de cada cifra: {base.with_suffix('.csv')}")
    for titulo, motivo in escrito.faltan:
        print(f"Sin gráfico: «{titulo}», {motivo}.")
    if not args.word and not args.imagenes:
        return 0
    try:
        imagenes = exportar_informe.a_imagenes(escrito.graficos)
        if args.word:
            base.with_suffix(".docx").write_bytes(exportar_informe.a_docx(escrito, imagenes))
            print(f"Word:    {base.with_suffix('.docx')}")
    except exportar_informe.FaltaComponente as error:
        logger.error(f"{error} Se resuelve con: {error.comando}")
        return 1
    if args.imagenes and imagenes:
        zip_ = base.with_name(f"{base.name}_graficos.zip")
        zip_.write_bytes(exportar_informe.a_zip(escrito, imagenes))
        print(f"Imágenes: {zip_}")
    return 0


def register(subparsers: argparse._SubParsersAction) -> None:
    """Registra `informe` como subcomando en el CLI principal."""
    p = subparsers.add_parser(
        "informe",
        help="Escribe un informe de una corrida con reglas, sin usar modelos.",
        description=(
            "Deja un HTML con gráficos explicados, donde cada cifra abre los textos que la "
            "sostienen, el mismo texto en Markdown y un CSV con las unidades de cada cifra. Las plantillas están en "
            "knowledge/informes.json."
        ),
    )
    p.add_argument("--db", required=True, help="Path al .sqlite de la corrida.")
    p.add_argument(
        "--plantilla",
        default="panorama",
        help="panorama (default), posicionamientos, circulacion, comparacion o una propia.",
    )
    p.add_argument("--out", metavar="CARPETA", help="Dónde dejarlo. Default: la carpeta actual.")
    p.add_argument(
        "--agrupar",
        metavar="POR",
        help="Con qué se arman los grupos: cuentas, seccion, autoria, hashtags, hilos, documentos.",
    )
    p.add_argument(
        "--comparar",
        nargs=2,
        metavar=("UNO", "OTRO"),
        help="Con --plantilla comparacion: los dos grupos. Default: los dos con más textos.",
    )
    p.add_argument(
        "--word",
        action="store_true",
        help="Además, un documento de Word con los gráficos. Necesita python-docx y kaleido.",
    )
    p.add_argument(
        "--imagenes",
        action="store_true",
        help="Además, un ZIP con cada gráfico como imagen. Necesita python-docx y kaleido.",
    )
    p.add_argument("--sin-graficos", action="store_true", help="Sólo el texto.")
    p.add_argument(
        "--sin",
        nargs="+",
        metavar="PARTE",
        help="Secciones, por su título, o gráficos, por su identificador, que no van.",
    )
    p.set_defaults(handler=handle)
