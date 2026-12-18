# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.marcas
#
#  Resumen de las marcas del dispositivo: hashtags, menciones, enlaces, emojis
#  y recursos gráficos. Cuenta apariciones y las cruza con la foria del post
#  donde están. No usa Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

TIPOS: dict[str, str] = {
    "hashtag": "Hashtags",
    "mencion": "Menciones",
    "url": "Enlaces",
    "emoji": "Emojis",
    "tecnografismo": "Recursos gráficos",
}
SINGULAR: dict[str, str] = {
    "hashtag": "Hashtag",
    "mencion": "Cuenta",
    "url": "Sitio",
    "emoji": "Emoji",
    "tecnografismo": "Recurso",
}
MIXTO = "mixto"


def dominante(usos: pd.Series) -> str:
    """Uso que reúne al menos la mitad de los resueltos; `mixto` si ninguno llega."""
    cuenta = usos.dropna().value_counts()
    if cuenta.empty:
        return ""
    return str(cuenta.index[0]) if cuenta.iloc[0] * 2 >= cuenta.sum() else MIXTO


def resumen(marcas: pd.DataFrame, posts: int) -> pd.DataFrame:
    """Una fila por tipo de marca.

    `marcas` trae una fila por aparición con `tipo`, `visible`, `codigo` y `uso`;
    `posts` es el total de posts, con y sin marcas.
    """
    filas = []
    for tipo in TIPOS:
        propias = marcas[marcas["tipo"] == tipo]
        if propias.empty:
            continue
        resueltos = propias["uso"].dropna()
        frecuente = resueltos.value_counts()
        valores = propias["visible"].value_counts()
        filas.append(
            {
                "tipo": tipo,
                "apariciones": len(propias),
                "distintas": len(valores),
                "posts": propias["codigo"].nunique(),
                "parte": propias["codigo"].nunique() / posts if posts else 0.0,
                "principal": str(valores.index[0]),
                "veces": int(valores.iloc[0]),
                "uso": "" if frecuente.empty else str(frecuente.index[0]),
                "uso_parte": 0.0 if frecuente.empty else frecuente.iloc[0] / len(resueltos),
                "resueltos": len(resueltos),
            }
        )
    return pd.DataFrame(filas)


def por_uso(marcas: pd.DataFrame, forias: Mapping[str, str]) -> pd.DataFrame:
    """Apariciones por uso y foria del post, de más a menos frecuente."""
    resueltas = marcas[marcas["uso"].notna()]
    if resueltas.empty:
        return pd.DataFrame(columns=["uso", "foria", "n"])
    tabla = (
        resueltas.assign(foria=[forias.get(str(c), "") for c in resueltas["codigo"]])
        .groupby(["uso", "foria"], as_index=False)
        .size()
        .rename(columns={"size": "n"})
    )
    total = tabla.groupby("uso")["n"].transform("sum")
    return (
        tabla.assign(total=total)
        .sort_values(["total", "uso", "n"], ascending=[False, True, False], kind="stable")
        .drop(columns="total")
        .reset_index(drop=True)
    )


def valores(marcas: pd.DataFrame) -> pd.DataFrame:
    """Cada marca distinta con sus apariciones, posts y uso dominante."""
    if marcas.empty:
        return pd.DataFrame(columns=["visible", "apariciones", "posts", "uso", "usos"])
    filas = []
    for visible, grupo in marcas.groupby("visible", sort=False):
        cuenta = grupo["uso"].dropna().value_counts()
        filas.append(
            {
                "visible": visible,
                "apariciones": len(grupo),
                "posts": grupo["codigo"].nunique(),
                "uso": dominante(grupo["uso"]),
                "usos": dict(cuenta),
            }
        )
    return (
        pd.DataFrame(filas)
        .sort_values("apariciones", ascending=False, kind="stable")
        .reset_index(drop=True)
    )
