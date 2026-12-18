# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.servidor
#
#  Inicia y cierra un llama-server propio. Nunca toca uno ajeno: si el puerto
#  está ocupado, falla.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import os
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import httpx

from emoparse.config import load_config
from emoparse.core.backend.server_launch import build_llama_server_launch_profile

CONFIG = Path(__file__).with_name("servidor.yaml")
ALIAS = "gemma4-31b-valoracion"
ESPERA = 240.0


def _ocupado(host: str, puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conexion:
        conexion.settimeout(1)
        return conexion.connect_ex((host, puerto)) == 0


def _listo(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def _cerrar(proceso: subprocess.Popen[bytes]) -> None:
    for senal in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proceso.pid, senal)
        with contextlib.suppress(subprocess.TimeoutExpired):
            proceso.wait(timeout=15)
            return


@contextlib.contextmanager
def propio(
    binario: Path, registro: Path, *, config: Path = CONFIG, alias: str = ALIAS
) -> Iterator[str]:
    """URL de un servidor iniciado para esta ejecución, que se cierra al salir."""
    perfil = build_llama_server_launch_profile(
        load_config(config), alias, binary_override=str(binario)
    )
    if not Path(perfil.model_path).is_file():
        raise FileNotFoundError(f"No existe el modelo {perfil.model_path}")
    if _ocupado(perfil.host, perfil.port):
        raise RuntimeError(f"El puerto {perfil.port} ya está en uso por otro servidor")
    with registro.open("ab") as salida:
        proceso = subprocess.Popen(
            perfil.command(), stdout=salida, stderr=subprocess.STDOUT, start_new_session=True
        )
        try:
            limite = time.monotonic() + ESPERA
            while not _listo(perfil.base_url):
                if proceso.poll() is not None:
                    raise RuntimeError(f"llama-server terminó al iniciar. Ver {registro}")
                if time.monotonic() > limite:
                    raise TimeoutError(f"llama-server no respondió. Ver {registro}")
                time.sleep(1)
            yield perfil.base_url
        finally:
            _cerrar(proceso)
