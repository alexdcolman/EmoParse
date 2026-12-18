# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.cli.commands.valorar_cmd
#
#  Subcomando `valorar`: suma valoraciones a una corrida que ya existe.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path

from loguru import logger


def handle(args: argparse.Namespace) -> int:
    """Analiza lo pendiente o importa una carpeta de resultados."""
    from emoparse.core.recursos import registrar
    from emoparse.pipeline.valoraciones import (
        NOMBRE,
        VARIABLE,
        Origen,
        ValoracionesStage,
        importar,
    )
    from emoparse.storage.db import Database
    from emoparse.storage.metrics import MetricsRepository
    from emoparse.storage.recursos import RecursosRepository
    from emoparse.storage.runs import RunsRepository

    ruta = Path(args.db).expanduser().resolve()
    if not ruta.is_file():
        logger.error(f"No existe la corrida {ruta}")
        return 1
    db = Database(ruta)
    corridas = RunsRepository(db)
    corrida = corridas.get_run()
    if corrida is None:
        logger.error(f"{ruta} no es una corrida de EmoParse")
        return 1
    corridas.ensure_migrations()
    try:
        if args.importar:
            with registrar() as usados:
                resultado = importar(db, ruta, Path(args.importar).expanduser(), args.genero)
            RecursosRepository(db).guardar(NOMBRE, usados.textos())
            print(
                f"{resultado['guardadas']} de {resultado['en_carpeta']} unidades sumadas a "
                f"{ruta.name}."
            )
            return 0
        binario = args.binario or (None if args.url else os.environ.get(VARIABLE))
        if not binario and not args.url:
            logger.error(f"Falta --binario con la ruta a llama-server (o definir {VARIABLE}).")
            return 1
        origen = Origen(url=args.url or "", binario=Path(binario).expanduser() if binario else None)
        origen.comprobar()
        etapa = ValoracionesStage(
            db, ruta, origen, genero=args.genero, maximo=args.maximo, informar=print
        )
        with registrar() as usados:
            try:
                etapa.run_pending()
            finally:
                RecursosRepository(db).guardar(NOMBRE, usados.textos())
                MetricsRepository(db).insert(
                    run_id=corrida.run_id, stage_name=NOMBRE, snapshot=etapa.metrics.snapshot()
                )
    except KeyboardInterrupt:
        print("Interrumpido. La misma orden continúa donde quedó.")
        return 130
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        logger.error(str(error))
        return 1
    total = db.execute(
        "SELECT (SELECT COUNT(*) FROM valoraciones) AS posiciones, "
        "(SELECT COUNT(*) FROM valoracion_unidades WHERE estado = 'analizada') AS hechas, "
        "(SELECT COUNT(*) FROM valoracion_unidades) AS unidades"
    ).fetchone()
    print(
        f"{ruta.name}: {total['posiciones']} posiciones en {total['hechas']} de "
        f"{total['unidades']} unidades."
    )
    return 0


def _positivo(valor: str) -> int:
    numero = int(valor)
    if numero < 1:
        raise argparse.ArgumentTypeError("debe ser mayor que cero")
    return numero


def register(subparsers: argparse._SubParsersAction) -> None:
    """Registra `valorar` como subcomando en el CLI principal."""
    p = subparsers.add_parser(
        "valorar",
        help="Suma valoraciones (quién valora qué) a una corrida existente.",
        description=(
            "Analiza qué se valora, a favor o en contra, quién lo hace y con qué "
            "palabras, y guarda el resultado en la corrida. Usa Gemma 4 31B mediante "
            "llama-server. Si se interrumpe, la misma orden continúa donde quedó. La "
            "primera vez hay que preparar el analizador sintáctico con "
            "`python -m emoparse.valoracion preparar`."
        ),
    )
    p.add_argument("--db", required=True, help="Path al .sqlite de la corrida.")
    p.add_argument(
        "--binario",
        help="Ruta a llama-server; se inicia y se cierra solo. Default: EMOPARSE_LLAMA_SERVER.",
    )
    p.add_argument("--url", help="Servidor ya iniciado, en lugar de --binario.")
    p.add_argument(
        "--maximo", type=_positivo, metavar="N", help="Analizar como mucho N unidades pendientes."
    )
    p.add_argument(
        "--genero", help="Género de la corrida, si es anterior a que se guardara en la base."
    )
    p.add_argument(
        "--importar",
        metavar="CARPETA",
        help=(
            "No analiza: suma los resultados que `python -m emoparse.valoracion analizar "
            "--base` dejó en esa carpeta para esta misma corrida."
        ),
    )
    p.set_defaults(handler=handle)
