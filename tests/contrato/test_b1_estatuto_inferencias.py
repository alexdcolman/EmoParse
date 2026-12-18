"""Contrato B1: un solo schema para pases 1/2 y tuits, sin hipótesis duplicada."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from emoparse.agents.emotions import EmotionsAgent
from emoparse.agents.emotions_pass2 import EmotionsAgentPass2
from emoparse.core.schemas import CaracterizacionEmocionSchema, EmocionSchema
from emoparse.domain.validators.rules import DISCURSO_VALIDATORS, ROW_VALIDATORS
from emoparse.genres.schema_factory import emociones_batch_schema_for
from emoparse.pipeline.contracts import EmocionExplodedContract

ROOT = Path(__file__).parents[2]


def _emo(est: str = "realizada") -> dict[str, str | int]:
    return {
        "exp": "un actor",
        "expm": "él",
        "emo": "alegría",
        "fuem": "el encuentro",
        "fue": "el encuentro",
        "est": est,
        "conf": 1,
    }


@pytest.mark.parametrize("value", ["realizada", "no_realizada", "disposicional", "indeterminada"])
def test_all_realization_labels_valid(value: str) -> None:
    assert EmocionSchema.model_validate(_emo(value)).estatuto_realizacion == value


def test_rejects_old_modes_and_noncanonical_values() -> None:
    for label in ("potencial", "virtual", "actual", "inducida_proyectada", "posible"):
        with pytest.raises(ValidationError):
            EmocionSchema.model_validate(_emo(label))
    old = _emo()
    old.pop("est")
    old["modo"] = "realizada"
    with pytest.raises(ValidationError):
        EmocionSchema.model_validate(old)


def test_first_and_second_pass_share_the_same_output_contract() -> None:
    assert EmotionsAgent.SCHEMA is EmotionsAgentPass2.SCHEMA
    assert "est" in EmocionSchema.model_json_schema(by_alias=True)["properties"]
    assert "hipotetica" not in EmocionSchema.model_fields
    # El subtipo dinámico del género solo acota cardinalidad, no reinterpreta campos.
    dynamic = emociones_batch_schema_for("tuit", 3)
    assert dynamic is not None
    assert "emociones" in str(dynamic.model_json_schema())


def test_characterizer_owns_hypothesis_field() -> None:
    field = CaracterizacionEmocionSchema.model_fields["hipotetica"]
    assert field.annotation is bool
    assert field.is_required()
    for tag in (
        "emotions_system",
        "emotions_system_tuit",
        "emotions_pass2_system",
        "emotions_pass2_system_tuit",
    ):
        content = (ROOT / "src/emoparse/core/prompts/templates" / f"{tag}.jinja2").read_text()
        assert "estatuto" in content.lower()
        assert "hipotetica" not in content.lower()


def test_retired_validators_not_active() -> None:
    enabled = {x.VALIDATOR_ID for x in [*ROW_VALIDATORS, *DISCURSO_VALIDATORS]}
    assert {"V-01", "V-08", "V-10"}.isdisjoint(enabled)


def test_ontology_has_only_operational_realization_labels() -> None:
    import json

    obj = json.loads((ROOT / "knowledge/emociones.json").read_text())
    assert "estatutos_realizacion" in obj
    values = obj["estatutos_realizacion"]
    assert {r["nombre"] for r in values.values()} == {
        "realizada",
        "no_realizada",
        "disposicional",
        "indeterminada",
    }


def test_pandera_optional_estatuto_in_historic_and_new_frames() -> None:
    """El nuevo campo es opcional en DF antiguos y anulable en los nuevos."""
    column = EmocionExplodedContract.to_schema().columns["estatuto_realizacion"]
    assert column.required is False
    assert column.nullable is True
    historical = pd.DataFrame(
        [
            {
                "codigo": "d1",
                "frase_idx": 0,
                "emocion_idx": 0,
                "experienciador": "orador",
                "tipo_emocion": "esperanza",
                "fuente_marca": "x",
                "fuente_inferencia": "x",
                "modo_existencia": "potencial",
                "tipo_configuracion": "x",
            }
        ]
    )
    EmocionExplodedContract.validate(historical)
    modern = historical.assign(estatuto_realizacion="realizada")
    EmocionExplodedContract.validate(modern)
