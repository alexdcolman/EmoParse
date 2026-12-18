"""Gramática de generación exclusiva de C7, sin modificar el conversor compartido."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

from emoparse.core.backend.llama_server import LlamaServerBackend
from emoparse.core.grammar import schema_to_gbnf

VERSION_GBNF_C7 = "C7-GBNF-3"
_STRING_FIELDS = ("evidencia", "justificacion", "marca_voz", "voz")


def _bounded_rule(name: str, max_length: int, min_length: int) -> str:
    """Acota los caracteres decodificados, permitiendo solo blancos aislados."""
    prefix = f"c7-bounded-{name.replace('_', '-')} ::= "
    if min_length == 0:
        body = "(strchar" + (f" c7-tail-{max_length - 1}" if max_length > 1 else "") + ")?"
    else:
        body = "strchar" + (f" c7-tail-{max_length - 1}" if max_length > 1 else "")
    return prefix + r'"\"" ' + body + r' "\""'


def _tail_rules(max_remaining: int) -> list[str]:
    """Autómata acíclico: un espacio también consume un lugar del presupuesto."""
    rules: list[str] = []
    for remaining in range(1, max_remaining + 1):
        if remaining == 1:
            rhs = "(strchar)?"
        elif remaining == 2:
            rhs = "(strchar c7-tail-1 | strsep strchar)?"
        else:
            rhs = f"(strchar c7-tail-{remaining - 1} | strsep strchar c7-tail-{remaining - 2})?"
        rules.append(f"c7-tail-{remaining} ::= {rhs}")
    return rules


def gramatica_c7(schema: type[BaseModel]) -> str:
    """Conserva el JSON Schema C7; corrige solo sus strings GBNF acotados.

    El conversor general usa grupos de longitud variable y limita a la mitad
    la cantidad de caracteres visibles. Este autómata cuenta cada carácter
    y separador por separado, sin aceptar blancos consecutivos ni al final.
    """
    json_schema = schema.model_json_schema()
    position = json_schema.get("$defs", {}).get("Posicion", {})
    properties = position.get("properties", {})
    if not all(key in properties for key in _STRING_FIELDS):
        raise ValueError("C7 requiere los cuatro campos textuales de Posicion")

    original = schema_to_gbnf(schema)
    lines = original.splitlines()
    index = next((i for i, line in enumerate(lines) if line.startswith("Posicion ::=")), -1)
    if index < 0:
        raise ValueError("No se halló la regla Posicion en la gramática C7")
    position_rule = lines[index]
    bounded: list[str] = []
    largest = 1
    for field in _STRING_FIELDS:
        definition = properties[field]
        max_length = definition.get("maxLength")
        min_length = definition.get("minLength", 0 if field == "marca_voz" else 1)
        if (
            definition.get("type") != "string"
            or not isinstance(max_length, int)
            or not isinstance(min_length, int)
            or min_length not in (0, 1)
            or max_length < 1
        ):
            raise ValueError(f"Restricciones C7 no previstas en {field}")
        old_name = f"string-max-{max(1, min_length)}-{max_length}"
        key_literal = f'"\\"{field}\\""'
        pattern = r"(" + re.escape(key_literal) + r'\s+ws ":" ws\s+)' + re.escape(old_name)
        position_rule, count = re.subn(
            pattern,
            lambda match, field=field: match.group(1) + f"c7-bounded-{field.replace('_', '-')}",
            position_rule,
        )
        if count != 1:
            raise ValueError(f"El campo {field} no coincide con el schema C7 generado")
        bounded.append(_bounded_rule(field, max_length, min_length))
        largest = max(largest, max_length)
    lines[index] = position_rule
    return "\n".join([*lines, *bounded, *_tail_rules(largest - 1)]) + "\n"


class LlamaServerC7(LlamaServerBackend):
    """Backend exclusivo del módulo C7: las demás stages conservan su GBNF."""

    _last_c7_request: dict[str, object] | None = None
    _last_c7_response: dict[str, object] | None = None

    def _post_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Registra el cuerpo HTTP efectivo sin headers ni credenciales."""
        self._last_c7_request = {
            "endpoint": self._base_url + "/v1/chat/completions",
            "payload": payload,
            "headers": "omitidos_por_seguridad",
        }
        self._last_c7_response = None
        response = super()._post_chat(payload)
        self._last_c7_response = response
        return response

    def take_last_request(self) -> dict[str, object] | None:
        request, self._last_c7_request = self._last_c7_request, None
        return request

    def take_last_response(self) -> dict[str, object] | None:
        response, self._last_c7_response = self._last_c7_response, None
        return response

    def _get_grammar(self, schema: type[BaseModel], max_items: int | None = None) -> str:
        if (
            self._cfg.get("c7_grammar_bounded", False)
            and schema.__name__ in {"RespuestaPolifoniaC7P6", "RespuestaPosicionesAbiertas"}
            and max_items is None
        ):
            from emoparse.analysis.gramatica_c7_compacta import gramatica_compacta_c7

            key = f"C7-GBNF-COMPACTA-1|{schema.__module__}.{schema.__qualname__}"
            if key not in self._grammar_cache:
                self._grammar_cache[key] = gramatica_compacta_c7(schema)
            return self._grammar_cache[key]
        if schema.__name__ != "RespuestaPosiciones" or max_items is not None:
            return super()._get_grammar(schema, max_items)
        key = f"{VERSION_GBNF_C7}|{schema.__module__}.{schema.__qualname__}"
        if key not in self._grammar_cache:
            self._grammar_cache[key] = gramatica_c7(schema)
        return self._grammar_cache[key]
