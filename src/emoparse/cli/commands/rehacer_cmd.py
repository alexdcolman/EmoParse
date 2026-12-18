# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.cli.commands.rehacer_cmd
#
#  Subcomando `rehacer`: una etapa, en algunos textos, en una corrida aparte.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
from pathlib import Path

from loguru import logger


def handle(args: argparse.Namespace) -> int:
    """Crea la corrida nueva y ejecuta la etapa. Si se corta, la misma orden la retoma."""
    from emoparse.app import etapas, recortes, rehacer
    from emoparse.config.loader import ConfigError, load_config
    from emoparse.core.versiones import VersionError

    try:
        if args.pedido:
            pedido = rehacer.leer_pedido(Path(args.pedido).expanduser())
        elif not args.db or not args.etapa:
            logger.error("Hacen falta --db y --etapa, o un --pedido armado desde el tablero.")
            return 1
        else:
            origen = Path(args.db).expanduser().resolve()
            textos = tuple(args.textos or ())
            if args.recorte:
                guardados = recortes.guardados(origen)
                if args.recorte not in guardados:
                    raise rehacer.RehacerError(
                        f"No existe el recorte «{args.recorte}». Hay: {', '.join(guardados)}"
                    )
                textos = recortes.resolver(recortes.indexar(origen), guardados[args.recorte])
            pedido = rehacer.Pedido(
                origen,
                args.etapa,
                args.con_version or "",
                textos,
                siguientes=args.siguientes,
                nombre=args.nombre or "",
            )
        config = load_config(args.config) if args.config else None
        datos, config = rehacer.revisar(pedido, config)
        destino, cuales = rehacer.preparar(pedido)
    except (rehacer.RehacerError, VersionError, ConfigError, OSError, ValueError) as error:
        logger.error(str(error))
        return 1
    if not datos.con_opciones and config is not None:
        logger.warning(
            "La corrida de origen no anotó si usó --enunciador, --enunciatarios, --actores o "
            "--embed: se supone que no."
        )
    print(f"Corrida nueva: {destino}")
    print("Se ejecuta:    " + ", ".join(etapas.nombre(e) for e in cuales if e in etapas.ETAPAS))
    print(f"Con:           {pedido.version or 'los mismos textos, sin cambios'}")
    if args.solo_preparar:
        return 0
    try:
        hechas = rehacer.ejecutar(destino, cuales, datos, config)
    except KeyboardInterrupt:
        print("\nCortado. La misma orden sigue donde quedó.")
        return 130
    except Exception as error:  # servidor caído, modelo que no carga, recurso mal escrito
        logger.error(f"No se completó: {error}")
        print("Lo hecho queda guardado. La misma orden sigue donde quedó.")
        return 2
    errores = rehacer.fallidas(destino)
    for etapa, n in hechas.items():
        if etapa in etapas.ETAPAS:
            mal = f", {errores[etapa]} con error" if etapa in errores else ""
            print(f"  {etapas.nombre(etapa)}: {n}{mal}")
    if errores:
        print("Repetir la misma orden vuelve a probar sólo lo que falló.")
    print(
        "Para ver qué cambió: en el tablero, abrí la corrida nueva y entrá a Taller, Antes y después."
    )
    return 0


def register(subparsers: argparse._SubParsersAction) -> None:
    """Registra `rehacer` como subcomando en el CLI principal."""
    p = subparsers.add_parser(
        "rehacer",
        help="Rehace una etapa en algunos textos, en una corrida aparte.",
        description=(
            "Copia los textos elegidos de una corrida, borra lo que dejó una etapa y la vuelve a "
            "ejecutar con otra versión de sus prompts, heurísticas u ontologías. La corrida de "
            "origen no se modifica. El modelo y la configuración son los que guardó esa corrida."
        ),
    )
    p.add_argument("--pedido", metavar="ARCHIVO", help="Pedido armado en Taller, Edición.")
    p.add_argument("--db", help="Path al .sqlite de la corrida de origen.")
    p.add_argument("--etapa", help="Etapa que se rehace, por ejemplo emotions o characterizer.")
    p.add_argument(
        "--con-version",
        metavar="NOMBRE",
        help="Versión guardada en versiones/. Sin esto, se rehace sin cambios: sirve para ver "
        "cuánto varía el modelo por su cuenta.",
    )
    p.add_argument("--textos", nargs="+", metavar="CODIGO", help="Textos. Default: todos.")
    p.add_argument("--recorte", metavar="NOMBRE", help="Recorte guardado en el tablero.")
    p.add_argument(
        "--siguientes",
        action="store_true",
        help="Rehace también las etapas que dependen de ésta y que la corrida tenía.",
    )
    p.add_argument("--nombre", help="Nombre de la corrida nueva.")
    p.add_argument("--config", help="Otra configuración. Default: la que guardó la corrida.")
    p.add_argument(
        "--solo-preparar", action="store_true", help="Crea la corrida sin ejecutar nada."
    )
    p.set_defaults(handler=handle)
