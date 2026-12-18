# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.modelo
#
#  Consulta a llama-server con gramática obligatoria, presupuesto de contexto
#  comprobado antes de cada llamada y traza completa.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from emoparse.valoracion.contratos import Contrato
from emoparse.valoracion.gramatica import maximo_bytes

CONTEXTO = 4096
MARGEN = 256

#: Muestreo con el que se acreditó la combinación.
MUESTREO: dict[str, Any] = {
    "temperature": 1.0,
    "top_p": 0.95,
    "top_k": 64,
    "min_p": 0.0,
    "repeat_penalty": 1.0,
    "seed": 42,
}


class FalloTecnico(RuntimeError):
    """La consulta no dio una respuesta completa y válida."""


class NoCabe(FalloTecnico):
    """La consulta no entra en el contexto: no se recorta nada."""


class Consulta(Protocol):
    def __call__(
        self, fase: str, sistema: str, usuario: str, contrato: Contrato, tokens: int
    ) -> dict[str, Any]: ...


def identificadora(fase: str) -> bool:
    """Fases cuya respuesta son sólo identificadores, con tamaño máximo conocido."""
    return fase.startswith(("O_", "L_"))


def presupuesto(fase: str, entrada: int, gramatica: str, tokens: int) -> int:
    """Tokens de salida permitidos. Falla si la respuesta completa podría no caber."""
    libre = CONTEXTO - MARGEN - entrada
    if identificadora(fase):
        # Salida ASCII y finita: nunca hay más tokens que bytes.
        necesario = maximo_bytes(gramatica) + 16
        permitido = min(tokens, necesario, libre)
        if permitido < necesario:
            raise NoCabe(f"{fase}: entrada de {entrada} tokens y hasta {necesario} de salida")
        return permitido
    if tokens > libre:
        raise NoCabe(f"{fase}: entrada de {entrada} tokens y {tokens} de salida")
    return tokens


class Servidor:
    """Cliente de un llama-server ya iniciado."""

    def __init__(
        self,
        url: str = "http://127.0.0.1:8080",
        *,
        registrar: Callable[[dict[str, Any]], None] | None = None,
        espera: float = 180.0,
        muestreo: dict[str, Any] | None = None,
        transporte: httpx.BaseTransport | None = None,
    ) -> None:
        self.registrar = registrar or (lambda _: None)
        self.muestreo = MUESTREO if muestreo is None else muestreo
        self._http = httpx.Client(base_url=url, timeout=espera, transport=transporte)

    def __enter__(self) -> Servidor:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def disponible(self) -> bool:
        try:
            return self._http.get("/health").status_code == 200
        except httpx.HTTPError:
            return False

    def contexto(self) -> int | None:
        """Tokens que admite cada consulta, o None si el servidor no lo informa."""
        try:
            propiedades = self._http.get("/props").json()
            return int(propiedades["default_generation_settings"]["n_ctx"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return None

    def contar(self, sistema: str, usuario: str) -> int:
        respuesta = self._http.post(
            "/tokenize", json={"content": f"{sistema}\n{usuario}", "add_special": True}
        )
        respuesta.raise_for_status()
        return len(respuesta.json()["tokens"])

    def __call__(
        self, fase: str, sistema: str, usuario: str, contrato: Contrato, tokens: int
    ) -> dict[str, Any]:
        schema, gramatica = contrato
        traza: dict[str, Any] = {"fase": fase, "sistema": sistema, "usuario": usuario}
        inicio = time.perf_counter()
        try:
            entrada = self.contar(sistema, usuario)
            salida = presupuesto(fase, entrada, gramatica, tokens)
            traza |= {"tokens_entrada": entrada, "max_tokens": salida}
            respuesta = self._http.post(
                "/v1/chat/completions",
                json={
                    "messages": [
                        {"role": "system", "content": sistema},
                        {"role": "user", "content": usuario},
                    ],
                    "max_tokens": salida,
                    **self.muestreo,
                    "grammar": gramatica,
                },
            )
            respuesta.raise_for_status()
            cuerpo = respuesta.json()
            opcion = cuerpo["choices"][0]
            texto = str(opcion["message"].get("content") or "")
            traza["tokens_salida"] = (cuerpo.get("usage") or {}).get("completion_tokens", 0)
            traza |= {"respuesta": texto, "final": opcion.get("finish_reason")}
            if opcion.get("finish_reason") != "stop":
                raise FalloTecnico(f"{fase}: respuesta incompleta")
            return schema.model_validate_json(texto).model_dump()
        except FalloTecnico as error:
            traza["error"] = str(error)
            raise
        except (httpx.HTTPError, ValidationError, KeyError, IndexError, ValueError) as error:
            traza["error"] = f"{type(error).__name__}: {error}"
            raise FalloTecnico(f"{fase}: {traza['error']}") from error
        finally:
            traza["ms"] = round((time.perf_counter() - inicio) * 1000)
            self.registrar(traza)
