# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.cli.commands.precios_cmd
#
#  Subcomando `precios`: lista y actualiza los precios de modelos externos.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse

from loguru import logger


def handle(args: argparse.Namespace) -> int:
    """Muestra la lista; antes la actualiza o corrige un precio, si se pidió."""
    import httpx

    from emoparse.app import precios

    a_mano = (args.modelo, args.proveedor, args.entrada, args.salida)
    if any(v is not None for v in a_mano) and None in a_mano:
        logger.error(
            "Para poner un precio hacen falta --modelo, --proveedor, --entrada y --salida."
        )
        return 1
    try:
        if args.actualizar:
            lista = precios.actualizar()
        elif args.modelo:
            lista = precios.poner(*a_mano)
        else:
            lista = precios.leer()
    except (OSError, ValueError, httpx.HTTPError) as error:
        logger.error(f"No se pudo: {error}")
        return 1
    if lista is None:
        print("Todavía no hay precios. Se bajan con `emoparse precios --actualizar`.")
        return 0
    print(f"Precios del {lista.actualizado}, en dólares por millón de tokens\n")
    print(f"{'modelo':32}{'proveedor':12}{'entrada':>9}{'salida':>9}")
    for modelo, p in sorted(
        lista.modelos.items(), key=lambda par: (par[1].proveedor, par[1].salida)
    ):
        print(
            f"{modelo:32}{p.proveedor:12}{p.entrada:9.2f}{p.salida:9.2f}"
            f"{'  a mano' if p.a_mano else ''}"
        )
    return 0


def _precio(texto: str) -> float:
    valor = float(texto)
    if valor <= 0:
        raise argparse.ArgumentTypeError("tiene que ser mayor que cero")
    return valor


def register(subparsers: argparse._SubParsersAction) -> None:
    """Registra `precios` como subcomando en el CLI principal."""
    p = subparsers.add_parser(
        "precios",
        help="Lista o actualiza los precios de los modelos externos.",
        description=(
            "Los usa la lectura opcional de informes para calcular cuánto puede costar. Sin "
            "opciones, sólo los muestra. La lista pública es de terceros (LiteLLM): conviene "
            "confirmar el precio en el sitio del proveedor."
        ),
    )
    p.add_argument("--actualizar", action="store_true", help="Baja la lista pública vigente.")
    p.add_argument("--modelo", help="Pone a mano el precio de un modelo.")
    p.add_argument("--proveedor", choices=("openai", "anthropic"), help="Con --modelo.")
    p.add_argument("--entrada", type=_precio, metavar="USD", help="Por millón de tokens.")
    p.add_argument("--salida", type=_precio, metavar="USD", help="Por millón de tokens.")
    p.set_defaults(handler=handle)
