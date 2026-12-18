"""Preagrupación conservadora de objetos C7: sin fusionar referentes por LLM."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any


def clave_superficie(objeto: str) -> str:
    """Equivalencia ortográfica (NFKC, espacios y caja), no semántica."""
    normalized = unicodedata.normalize("NFKC", objeto).casefold().strip()
    return re.sub(r"\s+", " ", normalized)


def candidatos_normalizacion(
    posiciones: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Genera IDs reproducibles; los canónicos quedan pendientes de revisión."""
    counts = Counter(str(row["objeto_raw"]) for row in posiciones)
    groups: dict[str, list[str]] = {}
    for raw in counts:
        groups.setdefault(clave_superficie(raw), []).append(raw)
    output: list[dict[str, Any]] = []
    for norm, variants in sorted(groups.items()):
        key = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
        output.append(
            {
                "id_provisorio": f"superficie:{key}",
                "clave_superficie": norm,
                "variantes": " | ".join(sorted(variants)),
                "ocurrencias": sum(counts[var] for var in variants),
                "referente_canonico": "",
                "relacion_referente": "",
                "estado": "pendiente_revision",
                "regla": "solo_equivalencia_ortografica",
            }
        )
    return output
