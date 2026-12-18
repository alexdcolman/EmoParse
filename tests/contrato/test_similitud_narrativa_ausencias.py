"""Regresiones de similitud: falta de evidencia no equivale a coincidencia."""

import pandas as pd

from emoparse.network.simulacro_similarity import (
    build_features,
    perfil_grupos,
    similarity_pairs,
)


def test_ausencias_textuales_no_generan_pares() -> None:
    df = pd.DataFrame(
        [
            {"mediador": "ausente", "fuente_inferencia": "no se identifica"},
            {"mediador": "ausente", "fuente_inferencia": "no se identifica"},
        ]
    )
    features = build_features(df, ("mediador", "fuente"))
    assert features == [
        {"mediador": frozenset(), "fuente": frozenset()},
        {"mediador": frozenset(), "fuente": frozenset()},
    ]
    assert similarity_pairs(features, umbral=0.5).empty


def test_resolucion_canonica_se_reemplaza_por_crudo_solo_si_falta() -> None:
    df = pd.DataFrame(
        [
            {
                "experienciador_canonicos": "",
                "experienciador": "la autora",
                "tipo_emocion_canonico": None,
                "tipo_emocion": "desasosiego",
                "fuente_canonicos": "no identificado",
                "fuente_inferencia": "decisión gubernamental",
            },
            {
                "experienciador_canonicos": "la autora",
                "experienciador": "otra persona",
                "tipo_emocion_canonico": "ansiedad",
                "tipo_emocion": "desasosiego",
                "fuente_canonicos": "el discurso",
                "fuente_inferencia": "decisión gubernamental",
            },
        ]
    )
    features = build_features(df, ("experienciador", "tipo_emocion", "fuente"))
    assert features[0] == {
        "experienciador": frozenset({"experienciador=la autora"}),
        "tipo_emocion": frozenset({"tipo_emocion=desasosiego"}),
        "fuente": frozenset({"fuente=decisión gubernamental"}),
    }
    assert features[1]["tipo_emocion"] == {"tipo_emocion=ansiedad"}
    assert features[1]["fuente"] == {"fuente=el discurso"}


def test_perfil_grupo_no_premia_ausencias_ni_pierde_fallback() -> None:
    df = pd.DataFrame(
        [
            {"fuente_canonicos": "ausente", "fuente_inferencia": "la medida"},
            {"fuente_canonicos": "el ministro", "fuente_inferencia": "no identificado"},
        ]
    )
    perfil = perfil_grupos(df, {0: 1, 1: 1}, ("fuente",))
    assert perfil.iloc[0]["fuente"] == "la medida (1), el ministro (1)"


def test_sin_informacion_no_invalida_forias_reales() -> None:
    df = pd.DataFrame(
        [
            {"foria": "afórica", "mediador": "sin información"},
            {"foria": "afórica", "mediador": "ausente"},
        ]
    )
    features = build_features(df, ("foria", "mediador"))
    assert features[0]["foria"] == {"foria=afórica"}
    assert similarity_pairs(features, umbral=0.5).shape[0] == 1
