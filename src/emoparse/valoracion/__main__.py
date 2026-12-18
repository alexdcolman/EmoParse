# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion — línea de comandos
#
#    python -m emoparse.valoracion preparar
#    python -m emoparse.valoracion analizar --base run.sqlite --salida carpeta
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import contextlib
import itertools
import signal
import sys
from pathlib import Path

from emoparse.valoracion import parser as analizador
from emoparse.valoracion import servidor
from emoparse.valoracion.ejecucion import TABLA, ejecutar
from emoparse.valoracion.modelo import Servidor
from emoparse.valoracion.unidades import desde_base, desde_jsonl


def _argumentos() -> argparse.ArgumentParser:
    raiz = argparse.ArgumentParser(prog="python -m emoparse.valoracion", description=__doc__)
    ordenes = raiz.add_subparsers(dest="orden", required=True)
    ordenes.add_parser("preparar", help="instala el analizador sintáctico en un entorno aparte")
    orden = ordenes.add_parser("analizar", help="analiza un corpus; si se interrumpe, continúa")
    origen = orden.add_mutually_exclusive_group(required=True)
    origen.add_argument("--base", type=Path, help="SQLite de un run de EmoParse (sólo lectura)")
    origen.add_argument("--jsonl", type=Path, help="una unidad por línea: codigo, texto, ...")
    orden.add_argument("--salida", type=Path, required=True, help="carpeta de resultados")
    orden.add_argument("--genero", help="género del run, si la base no lo declara")
    orden.add_argument("--maximo", type=int, help="analizar sólo las primeras N unidades")
    orden.add_argument("--binario", type=Path, help="llama-server que se inicia y cierra solo")
    orden.add_argument("--config", type=Path, default=servidor.CONFIG, help="config del servidor")
    orden.add_argument("--modelo", default=servidor.ALIAS, help="alias del modelo en la config")
    orden.add_argument("--url", default="http://127.0.0.1:8080", help="servidor ya iniciado")
    return raiz


def main() -> int:
    args = _argumentos().parse_args()
    if args.orden == "preparar":
        analizador.preparar()
        print(f"Analizador listo en {analizador.ENTORNO}")
        return 0
    if args.base:
        unidades = desde_base(args.base, args.genero)
    else:
        unidades = desde_jsonl(args.jsonl)
    elegidas = list(itertools.islice(unidades, args.maximo))
    args.salida.mkdir(parents=True, exist_ok=True)
    contexto = (
        servidor.propio(
            args.binario, args.salida / "servidor.log", config=args.config, alias=args.modelo
        )
        if args.binario
        else contextlib.nullcontext(args.url)
    )
    with contexto as url, Servidor(url) as cliente:
        if not cliente.disponible():
            raise ConnectionError(f"No hay un llama-server en {url}; se puede usar --binario")
        resumen = ejecutar(elegidas, args.salida, cliente, analizador.analizar)
    print(
        f"{resumen['analizadas']} de {resumen['unidades']} unidades analizadas, "
        f"{resumen['posiciones']} posiciones en {args.salida / TABLA}"
    )
    return int(resumen["no_analizadas"] > 0)


if __name__ == "__main__":
    # Si se corta el proceso o se cierra la terminal, el servidor propio también se cierra.
    for senal in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(senal, lambda numero, _: sys.exit(128 + numero))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("Interrumpido. La misma orden continúa donde quedó.")
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(f"Error: {error}")
