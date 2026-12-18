"""C7-P3: distinción entre evidencia literal, voz y marca de atribución.

Estas pruebas son contractuales/deterministas. No fijan respuestas de un LLM.
"""

from __future__ import annotations

from emoparse.analysis.posicionamientos import (
    SISTEMA,
    VERSION_CONTRATO,
    VERSION_PROMPT,
    Posicion,
    RespuestaPosiciones,
    _verificar_entrada,
)


def _posicion(tipo_voz: str, voz: str, evidencia: str, marca: str) -> Posicion:
    return Posicion.model_validate(
        {
            "orientacion": "desfavorable",
            "tipo_voz": tipo_voz,
            "voz": voz,
            "evidencia": evidencia,
            "marca_voz": marca,
            "justificacion": "El fragmento expresa rechazo hacia el objeto.",
        }
    )


def test_c7_p3_instrucciones_diferencian_los_tres_campos() -> None:
    assert VERSION_CONTRATO == "C7-1"
    assert VERSION_PROMPT == "C7-P3"
    assert "evidencia es un fragmento literal" in SISTEMA
    assert "voz identifica a quien sostiene la postura" in SISTEMA
    assert "marca_voz es SOLO un fragmento literal" in SISTEMA
    assert 'marca_voz=""' in SISTEMA
    assert "No copies la evidencia como marca" in SISTEMA
    assert "No atribuyas al enunciador una posición" in SISTEMA
    assert "Si no hay marca identificable, no propongas esa atribución" in SISTEMA
    assert "expresión explícita de primera persona" in SISTEMA
    assert '"Lo recibo"' in SISTEMA
    assert '"celebro"' in SISTEMA
    assert "hasta 300 caracteres" in SISTEMA
    assert "completa y terminada con punto" in SISTEMA


def test_enunciador_sin_marca_explicita_aceptado() -> None:
    texto = "Rechazo la reforma de la escuela."
    posicion = _posicion("enunciador", "enunciador", "Rechazo la reforma", "")
    assert _verificar_entrada(texto, posicion) is None


def test_denominacion_generica_no_literal_sigue_rechazada() -> None:
    texto = "Rechazo la reforma de la escuela."
    for marca in ("enunciador", "autor", "Enunciador (Presidente)"):
        posicion = _posicion("enunciador", "enunciador", "Rechazo la reforma", marca)
        assert _verificar_entrada(texto, posicion) == "marca_voz_ausente_del_texto"


def test_voz_citada_aceptada_con_marca_literal() -> None:
    texto = "La senadora sostuvo: 'Rechazo la reforma'."
    posicion = _posicion("voz_citada", "la senadora", "Rechazo la reforma", "La senadora")
    assert _verificar_entrada(texto, posicion) is None


def test_actor_representado_y_ausencia_de_marca() -> None:
    texto = "El sindicato rechaza la reforma."
    posicion = _posicion("otro_actor", "el sindicato", "rechaza la reforma", "El sindicato")
    assert _verificar_entrada(texto, posicion) is None
    sin_marca = _posicion("otro_actor", "el sindicato", "rechaza la reforma", "")
    assert _verificar_entrada(texto, sin_marca) == "voz_ajena_sin_marca"


def test_abstencion_conserva_esquema_existente() -> None:
    assert RespuestaPosiciones.model_validate_json('{"posiciones":[]}').posiciones == []
