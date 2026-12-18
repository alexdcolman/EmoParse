# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.relaciones
#
#  El vínculo entre dos posts como unidad de lectura: quién responde, cita o
#  repostea a quién, y con qué tono cada uno. Sirve dentro de una corrida y
#  entre una corrida y su corpus citado. No usa Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

#: Columna de `posts` que guarda la referencia y nombre del vínculo.
REFERENCIAS: dict[str, str] = {
    "en_respuesta_a": "respuesta",
    "cita_a": "cita",
    "reposteo_a": "reposteo",
}
#: Vínculos que registra `emoparse cite-corpus`.
DE_SATELITE: dict[str, str] = {
    "reply_parent": "respuesta",
    "reply_root": "raíz del hilo",
    "reply_ancestor": "respuesta anterior",
    "quote": "cita",
    "repost": "reposteo",
}
SIN_EMOCIONES = "sin emociones"
COLUMNAS = (
    "tipo",
    "origen",
    "quien",
    "fecha",
    "texto",
    "foria",
    "destino",
    "quien_destino",
    "fecha_destino",
    "texto_destino",
    "foria_destino",
    "estado",
)

#: Estado de un destino.
CAPTURADO, SIN_ANALIZAR, EMBEBIDO, FALTA = (
    "en el corpus",
    "sin analizar",
    "copia en la cita",
    "no capturado",
)


def _falta(valor: object) -> bool:
    return valor is None or (isinstance(valor, float) and pd.isna(valor)) or not str(valor).strip()


def _lado(post: Mapping[str, Any] | None, sufijo: str = "") -> dict[str, Any]:
    post = post or {}
    return {
        f"quien{sufijo}": str(post.get("autor_handle") or ""),
        f"fecha{sufijo}": str(post.get("fecha") or ""),
        f"texto{sufijo}": str(post.get("texto") or ""),
        f"foria{sufijo}": post.get("foria_dominante") or SIN_EMOCIONES,
    }


def internas(posts: Mapping[str, Mapping[str, Any]]) -> pd.DataFrame:
    """Respuestas, citas y reposteos que hacen los posts de una corrida."""
    filas = []
    for codigo, post in posts.items():
        for columna, tipo in REFERENCIAS.items():
            referencia = post.get(columna)
            if _falta(referencia) or str(referencia) == codigo:
                continue
            destino = posts.get(str(referencia))
            estado = CAPTURADO if destino else FALTA
            copia = post.get("cita_embebida")
            if destino is None and tipo != "respuesta" and isinstance(copia, dict):
                destino, estado = copia, EMBEBIDO
            filas.append(
                {"tipo": tipo, "origen": codigo, "destino": str(referencia), "estado": estado}
                | _lado(post)
                | _lado(destino, "_destino")
            )
    return pd.DataFrame(filas, columns=list(COLUMNAS))


def con_satelite(
    vinculos: list[dict[str, Any]],
    origen: Mapping[str, Mapping[str, Any]],
    satelite: Mapping[str, Mapping[str, Any]],
    analizado: bool,
) -> pd.DataFrame:
    """Vínculos entre los posts de una corrida y los de su corpus citado.

    Los que unen dos posts de la misma corrida quedan afuera: los da `internas`.
    `analizado` indica si el corpus citado ya pasó por el análisis de emociones.
    """
    lugares = {"origin": origen, "satellite": satelite}
    filas = []
    for v in vinculos:
        if v["source_location"] == v["target_location"] == "origin":
            continue
        desde = lugares.get(v["source_location"], {}).get(str(v["source_post_id"]))
        if desde is None:  # queda fuera de los textos elegidos
            continue
        hasta = lugares.get(v["target_location"], {}).get(str(v["target_post_id"]))
        estado = FALTA
        if hasta is not None:
            en_satelite = v["target_location"] == "satellite"
            estado = SIN_ANALIZAR if en_satelite and not analizado else CAPTURADO
        filas.append(
            {
                "tipo": DE_SATELITE.get(v["relation"], v["relation"]),
                "origen": str(v["source_post_id"]),
                "destino": str(v["target_post_id"]),
                "estado": estado,
            }
            | _lado(desde)
            | _lado(hasta, "_destino")
        )
    return pd.DataFrame(filas, columns=list(COLUMNAS))


def tonos(relaciones: pd.DataFrame) -> pd.DataFrame:
    """Vínculos por foria del destino (filas) y del origen (columnas).

    Sólo cuentan los que tienen emociones en las dos puntas.
    """
    utiles = relaciones[
        (relaciones["estado"] == CAPTURADO)
        & (relaciones["foria"] != SIN_EMOCIONES)
        & (relaciones["foria_destino"] != SIN_EMOCIONES)
    ]
    return pd.crosstab(utiles["foria_destino"], utiles["foria"])


def entre_cuentas(relaciones: pd.DataFrame) -> pd.DataFrame:
    """Cuántas veces cada cuenta se vincula con otra, y con qué foria lo hace."""
    conocidas = relaciones[relaciones["quien_destino"] != ""]
    filas = []
    for (quien, destino), grupo in conocidas.groupby(["quien", "quien_destino"], sort=True):
        filas.append(
            {
                "quien": quien,
                "quien_destino": destino,
                "vinculos": len(grupo),
                **{t: int((grupo["tipo"] == t).sum()) for t in relaciones["tipo"].unique()},
                "disfóricos": int((grupo["foria"] == "disforico").sum()),
                "eufóricos": int((grupo["foria"] == "euforico").sum()),
            }
        )
    tabla = pd.DataFrame(filas)
    if tabla.empty:
        return tabla
    return tabla.sort_values("vinculos", ascending=False, kind="stable").reset_index(drop=True)
