"""GBNF compacta C7: límites de longitud generales, sin heurísticas léxicas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from emoparse.core.grammar import GrammarError, _GrammarBuilder

# Mismos límites experimentales ya verificados con el parser de llama.cpp.
LIMITES_C7 = {
    "fragmento": 2300,
    "evidencia": 2300,
    "marca_atribucion": 400,
    "voz": 240,
    "objeto_raw": 500,
    "ancla_objeto": 500,
    "justificacion": 360,
}


class _Compacta(_GrammarBuilder):
    """Evita repetidores gigantes: construye reglas recursivas logarítmicas."""

    def _exact_pairs(self, count: int) -> str:
        if count == 1:
            self._rules.setdefault("exp-exact-1", "strsep? strchar")
            return "exp-exact-1"
        if count & (count - 1):
            raise ValueError("Los bloques exactos deben ser potencias de dos")
        name = f"exp-exact-{count}"
        if name not in self._rules:
            half = self._exact_pairs(count // 2)
            self._rules[name] = f"{half} {half}"
        return name

    def _up_to_pairs(self, count: int) -> str:
        if count == 1:
            self._rules.setdefault("exp-upto-1", "exp-exact-1?")
            self._exact_pairs(1)
            return "exp-upto-1"
        name = f"exp-upto-{count}"
        if name not in self._rules:
            power = 1 << (count.bit_length() - 1)
            exact = self._exact_pairs(power)
            shorter = self._up_to_pairs(power - 1)
            remainder = self._up_to_pairs(count - power) if count > power else ""
            self._rules[name] = (
                f"{exact} {remainder} | {shorter}" if remainder else f"{exact} | {shorter}"
            )
        return name

    def _bounded_string_rule(self, *, min_len: int, max_len: int) -> str:
        lo, hi = max(0, int(min_len)), int(max_len)
        if hi < lo:
            raise GrammarError(f"maxLength ({hi}) < minLength ({lo})")
        name = f"string-max-{lo}-{hi}"
        if name in self._rules:
            return name
        if hi == 0:
            self._rules[name] = r'"\"" "\""'
            return name
        maximum = (hi - 1) // 2
        minimum = max(lo - 1, 0)
        if minimum > maximum:
            raise GrammarError("Límites incompatibles")
        required: list[str] = []
        remaining = minimum
        while remaining:
            power = 1 << (remaining.bit_length() - 1)
            required.append(self._exact_pairs(power))
            remaining -= power
        optional = self._up_to_pairs(maximum - minimum) if maximum > minimum else ""
        middle = " ".join(["strchar", *required, *([optional] if optional else [])])
        self._rules[name] = r'"\"" ' + middle + r' "\""'
        return name


def gramatica_compacta_c7(schema: type[BaseModel]) -> str:
    """Solo altera los maxLength de cadenas abiertas, no las decisiones semánticas."""
    js: dict[str, Any] = schema.model_json_schema()
    for node in [js, *js.get("$defs", {}).values()]:
        for name, field in node.get("properties", {}).items():
            if name in LIMITES_C7 and field.get("type") == "string":
                field["maxLength"] = LIMITES_C7[name]
    return _Compacta(js).build()
