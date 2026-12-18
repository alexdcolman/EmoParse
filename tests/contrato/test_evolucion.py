"""Contratos de la evolución: orden, alturas, polos, picos y tabla exportada."""

from __future__ import annotations

import pandas as pd
import pytest

from emoparse.analysis import evolucion

UNIDADES = {
    "b": [(0, "b cero"), (1, "b uno")],
    "a": [(0, "a cero"), (1, "a uno"), (2, "a dos")],
}


def _emociones(*filas: tuple[str, int, int, str, str | None]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "codigo": codigo,
                "frase_idx": unidad,
                "emocion_idx": i,
                "tipo_emocion": foria,
                "foria": foria,
                "intensidad": intensidad,
                "experienciador_efectivo": "x",
                "fuente_efectiva": "y",
            }
            for codigo, unidad, i, foria, intensidad in filas
        ]
    )


CASOS = _emociones(
    ("a", 0, 0, "euforico", "alta"),
    ("a", 0, 1, "ambiforico", "baja"),
    ("a", 2, 0, "disforico", "neutra_ambivalente"),
    ("b", 1, 0, "aforico", "alta"),
)


def test_los_textos_van_por_fecha_y_los_que_no_tienen_al_final() -> None:
    momentos = {"b": "2026-07-01T09:00:00Z", "a": "2026-07-01T10:00:00Z"}
    assert evolucion.ordenar(["sin", "a", "b"], momentos) == ["b", "a", "sin"]


def test_cada_polo_suma_por_separado() -> None:
    tabla = evolucion.armar({"s": ["a"]}, UNIDADES, CASOS, {}, ventana=1).unidades

    assert tabla["euforia"].tolist() == [3, 0, 0]
    assert tabla["disforia"].tolist() == [1, 0, 1]
    assert tabla["n_emociones"].tolist() == [2, 0, 1]
    assert tabla["inclinacion"].tolist() == [2.0, 0.0, -1.0]


def test_la_aforia_no_mueve_la_linea_y_la_intensidad_dudosa_se_senala() -> None:
    secuencia = evolucion.armar({"s": ["a", "b"]}, UNIDADES, CASOS, {})

    aforica = secuencia.emociones[secuencia.emociones["foria"] == "aforico"].iloc[0]
    assert (aforica["sube"], aforica["baja"], aforica["orden"]) == (0, 0, 5)
    dudosa = secuencia.emociones[secuencia.emociones["foria"] == "disforico"].iloc[0]
    assert dudosa["altura"] == 1 and not dudosa["intensidad_clara"]


def test_en_una_serie_corta_el_tramo_se_achica() -> None:
    unidades = {"corto": [(i, "x") for i in range(4)], "largo": [(i, "x") for i in range(40)]}
    tabla = evolucion.armar({"c": ["corto"], "l": ["largo"]}, unidades, CASOS, {}, 7).unidades
    assert tabla.groupby("serie")["tramo"].first().to_dict() == {"c": 1, "l": 7}


def test_la_linea_no_mezcla_series() -> None:
    secuencia = evolucion.armar({"uno": ["a"], "dos": ["b"]}, UNIDADES, CASOS, {}, ventana=7)
    por_serie = secuencia.unidades.groupby("serie")["inclinacion"].unique()
    assert por_serie["dos"].tolist() == [0.0]


@pytest.mark.parametrize("emociones", [CASOS, CASOS.head(0)])
def test_la_tabla_trae_todas_las_unidades_y_las_mismas_emociones(emociones: pd.DataFrame) -> None:
    secuencia = evolucion.armar({"s": ["a", "b"]}, UNIDADES, emociones, {})
    tabla = evolucion.tabla_completa(secuencia)

    assert tabla.drop_duplicates("orden")["texto"].tolist() == [
        "a cero",
        "a uno",
        "a dos",
        "b cero",
        "b uno",
    ]
    assert tabla["tipo_emocion"].notna().sum() == len(emociones)
    assert tabla["altura_euforica"].sum() == secuencia.unidades["euforia"].sum()
    assert tabla["altura_disforica"].sum() == secuencia.unidades["disforia"].sum()


def test_los_picos_no_se_superponen_y_distinguen_el_polo() -> None:
    unidades = {"t": [(i, f"u{i}") for i in range(30)]}
    filas = [("t", i, 0, "euforico", "alta") for i in range(4, 8)]
    filas += [("t", i, 0, "disforico", "alta") for i in range(20, 24)]
    secuencia = evolucion.armar({"s": ["t"]}, unidades, _emociones(*filas), {})

    picos = evolucion.picos(secuencia.unidades)

    assert picos["polo"].iloc[0] == "euforico" and picos["polo"].iloc[-1] == "disforico"
    assert (picos["desde"].iloc[1:].to_numpy() > picos["hasta"].iloc[:-1].to_numpy()).all()
    assert evolucion.picos(secuencia.unidades.assign(inclinacion=0.0)).empty


def test_el_grafico_dibuja_lo_mismo_que_la_tabla() -> None:
    pytest.importorskip("plotly")
    from emoparse.viz.evolucion import barras_por_polo

    secuencia = evolucion.armar({"uno": ["a"], "dos": ["b"]}, UNIDADES, CASOS, {})
    for relativa in (False, True):
        figura = barras_por_polo(secuencia, relativa=relativa)
        alturas = [y for traza in figura.data if traza.type == "bar" for y in traza.y]
        assert sum(y for y in alturas if y > 0) == secuencia.unidades["euforia"].sum()
        assert -sum(y for y in alturas if y < 0) == secuencia.unidades["disforia"].sum()
