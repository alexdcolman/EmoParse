# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.core.schemas
#
#  Schemas Pydantic v2 de salida del LLM.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, RootModel, field_validator, model_validator

# ══════════════════════════════════════════════════════════════════════════════
#  Convención: todos los schemas tienen extra="forbid"
#  Se define una base común para no repetir el ConfigDict.
# ══════════════════════════════════════════════════════════════════════════════


class StrictBase(BaseModel):
    """Base para todos los schemas de salida LLM.

    ConfigDict:
    - extra="forbid": rechaza campos no declarados.
    - populate_by_name=True: acepta nombre y alias.
    - str_strip_whitespace=True: trim automático de strings.
    """

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        str_strip_whitespace=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Metadatos
# ══════════════════════════════════════════════════════════════════════════════


class MetadatosSchema(StrictBase):
    """Tipo de discurso + lugar geográfico."""

    tipo_discurso: str = Field(
        description="Tipo de discurso identificado (ej. asunción, anuncio de medida, "
        "discurso de campaña, etc.)",
    )
    tipo_discurso_justificacion: str = Field(
        description="Justificación breve del tipo identificado, basada en el texto",
    )
    ciudad: str = Field(
        description="Ciudad desde donde se emite el discurso, SOLO si el "
        "texto la menciona o declara. Si no: 'no identificado'",
    )
    provincia: str = Field(
        description="Provincia o estado, SOLO si el texto lo menciona o "
        "declara. Si no: 'no identificado'",
    )
    pais: str = Field(
        description="País, SOLO si el texto lo menciona o declara. NO "
        "inferirlo del idioma ni del tema. Si no: 'no identificado'",
    )
    lugar_justificacion: str = Field(
        description="Justificación breve del lugar identificado",
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Enunciación
# ══════════════════════════════════════════════════════════════════════════════

#: Roles enunciativos consolidados de los géneros del proyecto. Es el universo
#: base (fallback sin género); cada género restringe `EnunciatarioSchema.tipo`
#: a su propio subconjunto vía `schema_factory`. La destinación se cruza por
#: tipo de discurso: la tríada veroniana (político), las figuras de Charaudeau
#: (periodístico e institucional) y las de la bibliografía de audiencias en
#: redes, más dos posiciones transversales del dispositivo.
TipoEnunciatario = Literal[
    # Transversales del dispositivo
    "destinatario_mencionado",
    "audiencia_ambiente",
    # Político (Verón)
    "prodestinatario",
    "paradestinatario",
    "contradestinatario",
    # Periodístico informativo (Charaudeau + redes)
    "lector_ciudadano",
    "instancia_blanco",
    "fuente_referente",
    # Institucional
    "ciudadano_usuario",
    "comunidad_interna",
    "rendicion_cuentas",
    # Humor / meme
    "comunidad_sentido",
    "no_iniciado",
    "blanco_burla",
    # Personal / cotidiano
    "circulo_afectivo",
    "autodestinatario",
    "testigo_indeseado",
    # Promocional
    "enunciatario_target",
    "comunidad_marca",
    "prescriptor_amplificador",
]


#: Cotas de longitud de los campos de texto libre de la estructura enunciativa.
#: No son un criterio de estilo: la gramática las traduce a repeticiones
#: acotadas, de modo que un string siempre termina. Sin ellas, un string podía
#: crecer sin límite y el sampler agotaba el contexto con relleno. Los valores
#: dan margen sobre lo que piden los prompts (justificación de una oración,
#: denominaciones breves).
_MAX_JUSTIFICACION = 300
_MAX_ACTOR = 160
_MAX_CLASE = 80

#: Tope de entradas por lista de la estructura enunciativa. Mismo criterio: la
#: gramática acota la repetición y garantiza cierre del array. Holgado respecto
#: de lo que devuelve un discurso real.
_MAX_ENTRADAS_ENUNCIACION = 12


#: Las etiquetas metalingüísticas no son referentes concretos. Se prohíben
#: únicamente en los campos categoriales (`actor`, `nombre`, `clase`), pero se
#: permiten en las justificaciones analíticas, donde son terminología válida.
_META_REFERENTE_RE = re.compile(
    r"\b(?:enunciador(?:a|es|as)?|enunciatari[oa]s?|auditorio|"
    r"prodestinatari[oa]s?|paradestinatari[oa]s?|contradestinatari[oa]s?)\b",
    re.IGNORECASE,
)
_ROLES_GENERICOS = frozenset(
    {
        "autor",
        "autora",
        "el autor",
        "la autora",
        "orador",
        "oradora",
        "el orador",
        "la oradora",
        "destinatario",
        "destinataria",
        "el destinatario",
        "la destinataria",
    }
)


def _referente_concreto(value: str, *, campo: str) -> str:
    """Valida que un campo categorial nombre un referente concreto."""
    normalized = " ".join(value.lower().split())
    if _META_REFERENTE_RE.search(value) or normalized in _ROLES_GENERICOS:
        raise ValueError(
            f"{campo} debe nombrar un referente concreto; no admite etiquetas "
            "metalingüísticas ni roles de análisis"
        )
    return value


class EnunciadorSchema(StrictBase):
    """Quién emite el discurso. Persona, institución o colectivo."""

    actor: str = Field(
        max_length=_MAX_ACTOR,
        description="Nombre o denominación del enunciador. "
        "Si es implícito, inferir del contexto. "
        "Si es totalmente indeterminable: 'no identificado'.",
    )
    justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve de la identificación, citando elementos del texto.",
    )

    @field_validator("actor")
    @classmethod
    def reject_role_instead_of_referent(cls, value: str) -> str:
        """Exige un referente concreto, nunca una etiqueta de análisis."""
        return _referente_concreto(value, campo="actor")


class EnunciatarioSchema(StrictBase):
    """Destinatario del discurso.

    Campo `tipo` restringido vía Literal a roles válidos.
    """

    actor: str = Field(
        max_length=_MAX_ACTOR,
        description="Actor o grupo destinatario. Si es genérico: "
        "'audiencia general', 'simpatizantes', etc.",
    )
    tipo: TipoEnunciatario = Field(
        description="Rol enunciativo según el género del discurso.",
    )
    justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve, citando elementos del texto.",
    )

    @field_validator("actor")
    @classmethod
    def reject_role_instead_of_referent(cls, value: str) -> str:
        """El actor debe nombrar al destinatario, no la categoría analítica."""
        return _referente_concreto(value, campo="actor")


class AuditorioSchema(StrictBase):
    """Auditorio: destinatario DIRECTO del discurso (quien lo escucha o lee).

    Se distingue de los enunciatarios (pro/para/contradestinatario), que son
    posiciones de destinación construidas por el discurso. El auditorio es el
    público concreto presente en la situación de enunciación.
    """

    actor: str = Field(
        max_length=_MAX_ACTOR,
        description="Auditorio directo del discurso (p. ej. 'los presentes en "
        "el Foro de Davos', 'la cadena nacional'). Si es "
        "indeterminable: 'no identificado'.",
    )
    justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve, citando elementos del texto o de la "
        "situación de enunciación.",
    )

    @field_validator("actor")
    @classmethod
    def reject_role_instead_of_referent(cls, value: str) -> str:
        """El actor debe nombrar al público concreto, no la categoría."""
        return _referente_concreto(value, campo="actor")


class ColectivoIdentificacionSchema(StrictBase):
    """Colectivo con el que el enunciador se identifica o al que se adscribe.

    La `clase` se valida contra la ontología de colectivos del género (no es un
    Literal cerrado en el schema para no multiplicar variantes por tipo de
    discurso). Las clases inválidas se descartan al persistir.
    """

    clase: str = Field(
        max_length=_MAX_CLASE,
        description="Clase del colectivo según la ontología provista para el "
        "tipo de discurso (p. ej. institucional, partidario, "
        "ideológico). Usar EXACTAMENTE uno de los identificadores "
        "listados.",
    )
    nombre: str = Field(
        max_length=_MAX_ACTOR,
        description="Denominación concreta del colectivo (p. ej. 'gobierno de "
        "Milei', 'La Libertad Avanza', 'libertarismo').",
    )
    justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve, citando elementos del texto.",
    )

    @field_validator("clase", "nombre")
    @classmethod
    def reject_metalinguistic_category(cls, value: str) -> str:
        """Las categorías deben ser ontológicas o referenciales, no roles."""
        return _referente_concreto(value, campo="categoría")


class EnunciacionSchema(StrictBase):
    """Estructura enunciativa completa: enunciador + enunciatarios."""

    enunciador: EnunciadorSchema = Field(
        description="El enunciador del discurso.",
    )
    enunciatarios: list[EnunciatarioSchema] = Field(
        max_length=_MAX_ENTRADAS_ENUNCIACION,
        description="Lista de enunciatarios identificados. Puede haber 1 o "
        "varios. Si solo se identifica uno, devolver una lista "
        "con un solo elemento.",
    )
    auditorio: list[AuditorioSchema] = Field(
        max_length=_MAX_ENTRADAS_ENUNCIACION,
        description="Auditorio directo (quienes escuchan o leen el discurso). "
        "Puede haber varios. Devolvé lista vacía SOLO si es "
        "realmente indeterminable; si el discurso da pistas del "
        "público presente, identificalo.",
    )
    colectivos: list[ColectivoIdentificacionSchema] = Field(
        max_length=_MAX_ENTRADAS_ENUNCIACION,
        description="Colectivos de identificación del enunciador, según la "
        "ontología provista. Pueden ser varios. Devolvé lista vacía "
        "solo si no hay evidencia en el discurso.",
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Actores
# ══════════════════════════════════════════════════════════════════════════════

TipoActor = Literal["humano_individual", "colectivo", "institucional"]
ModoActor = Literal["explicito", "inferido"]


class ActorSchema(StrictBase):
    """Actor mencionado o inferido en una unidad textual."""

    marca: str = Field(
        description="Marca discursiva: la expresión LITERAL de la unidad que "
        "habilita al actor (la mención de superficie tal cual: "
        "'Javier Milei', 'ellos', 'la Casa Rosada', 'represión', "
        "'tomamos'). Si es un sujeto tácito, transcribí el verbo o "
        "construcción que lo porta (ej. 'ordenaron').",
    )
    actor: str = Field(
        description="Referente inferido de la marca: a quién refiere. Si la "
        "marca ya nombra al actor explícitamente, repetilo; si es "
        "inferido (deíctico, tácito, metonimia), poné el referente "
        "deducido del contexto.",
    )
    tipo: TipoActor = Field(
        description="Tipo de actor según naturaleza ontológica.",
    )
    modo: ModoActor = Field(
        description="Modo de aparición: 'explicito' si se nombra "
        "literalmente, 'inferido' si se deduce del contexto.",
    )
    justificacion: str = Field(
        description="Justificación breve de la identificación, citando elementos del texto.",
    )


class ActoresBatchItemSchema(StrictBase):
    """Ítem del batch de actores: unit_idx + actores de la unidad."""

    unit_idx: int = Field(
        description="Índice 0-based de la unidad en el batch. DEBE coincidir "
        "con el número entre corchetes del prompt: UNIDAD [N].",
    )
    actores: list[ActorSchema] = Field(
        description="Actores identificados en esa unidad. Lista vacía si "
        "no hay actores identificables.",
    )


class ListaActoresBatchSchema(RootModel[list[ActoresBatchItemSchema]]):
    """Batch response: lista de items, uno por unidad del batch."""


# ══════════════════════════════════════════════════════════════════════════════
#  Emociones
# ══════════════════════════════════════════════════════════════════════════════

EstatutoRealizacion = Literal["realizada", "no_realizada", "disposicional", "indeterminada"]

# Valores históricos: solo lectura/revisión de corridas previas.
ModoExistenciaEmocion = Literal[
    "realizada",
    "potencial",
    "actual",
    "virtual",
    "inducida_proyectada",
]


#: Ocho tipos de configuraciones de simulacro emocional.
#: Ver: https://github.com/alexdcolman/cartografia-afectiva/blob/main/diccionario_variables.md
TipoConfiguracion = Literal[
    "sostenido_en_sustantivos",
    "sostenido_en_adjetivos",
    "ordenado_alrededor_de_verbos_psicologicos",
    "cualificacion_por_indicadores_cognitivos",
    "cualificacion_por_indicadores_comportamiento",
    "cualificacion_por_indicadores_axiologicos",
    "cualificacion_por_componentes_descriptivo_narrativos",
    "transposicion_situacion_reconocimiento_potencial",
]


#: Id numérico de cada configuración, en el orden de `TipoConfiguracion`.
#: La detección devuelve el id y no el identificador largo: el nombre canónico
#: cuesta unos quince tokens por emoción y el id uno, sin perder restricción
#: (el sampler elige de un vocabulario igual de cerrado). El agente resuelve
#: id → nombre antes de persistir, así que lo almacenado no cambia.
TipoConfiguracionId = Literal[1, 2, 3, 4, 5, 6, 7, 8]

CONFIGURACION_POR_ID: dict[int, str] = {
    i: nombre for i, nombre in enumerate(get_args(TipoConfiguracion), start=1)
}


#: Derivación determinista: tipo_configuracion → (modo_semiotizacion,
#: modo_identificacion). Reemplaza la inferencia LLM de esas dos variables, que
#: están atadas a la configuración. Se pierde la identificación "mixta".
SEMIOSIS_POR_CONFIGURACION: dict[str, tuple[str, str]] = {
    "sostenido_en_sustantivos": ("dicha", "directa"),
    "sostenido_en_adjetivos": ("dicha", "directa"),
    "ordenado_alrededor_de_verbos_psicologicos": ("dicha", "directa"),
    "cualificacion_por_indicadores_cognitivos": ("mostrada", "por_senales_salida"),
    "cualificacion_por_indicadores_comportamiento": ("mostrada", "por_senales_salida"),
    "cualificacion_por_indicadores_axiologicos": ("mostrada", "por_senales_salida"),
    "cualificacion_por_componentes_descriptivo_narrativos": ("sostenida", "por_senales_entrada"),
    "transposicion_situacion_reconocimiento_potencial": ("sostenida", "por_senales_entrada"),
}


def semiosis_from_config(tipo_configuracion: str | None) -> tuple[str, str]:
    """Deriva (modo_semiotizacion, modo_identificacion) de la configuración.

    Devuelve ("", "") si la configuración es desconocida o nula.
    """
    return SEMIOSIS_POR_CONFIGURACION.get(tipo_configuracion or "", ("", ""))


class EmocionSchema(StrictBase):
    """Una emoción detectada en una unidad textual."""

    experienciador: str = Field(
        alias="exp",
        description="Referente del experienciador: actor que experimenta la "
        "emoción (enunciador, enunciatario o actor mencionado). Es "
        "la INFERENCIA del referente, no la marca de superficie. "
        "Exactamente UNA entidad: nunca una conjunción ni una "
        "etiqueta que fusione nombres distintos ('macri_milei'). "
        "Si más de un actor experimenta la emoción, devolver una "
        "emoción por experienciador.",
    )
    experienciador_marca: str = Field(
        alias="expm",
        description="Marca discursiva del experienciador: la expresión LITERAL "
        "de la unidad que lo porta ('nosotros', 'el presidente', "
        "sujeto tácito como 'tienen miedo'). Transcribila tal cual.",
    )
    tipo_emocion: str = Field(
        alias="emo",
        description="Nombre de la emoción (ej. miedo, alegría, indignación). "
        "Usar nombres concretos, no categorías abstractas.",
    )
    fuente_marca: str = Field(
        alias="fuem",
        description="Marca discursiva de la FUENTE de la emoción: la expresión "
        "LITERAL que la porta ('la barbarie invasora', 'el "
        "capitalismo de libre empresa'). Si la fuente no es "
        'identificable en la unidad, poné "no identificado".',
    )
    fuente_inferencia: str = Field(
        alias="fue",
        description="Quién o qué desencadena la emoción. Exactamente UNA "
        "entidad: nunca una conjunción ni una etiqueta que fusione "
        "nombres distintos ('macri_milei'); si hay varias fuentes, "
        "devolver una emoción por fuente. Si no se puede "
        "determinar, escribir literalmente 'no identificado'. "
        "NO dejar vacío.",
    )
    estatuto_realizacion: EstatutoRealizacion = Field(
        alias="est",
        description="Realización REPRESENTADA en el texto, no psicológica ni temporal: "
        "realizada (presentada como experimentada), no_realizada "
        "(no se afirma experimentada), disposicional (rasgo o competencia), "
        "indeterminada (sin evidencia suficiente).",
    )
    tipo_configuracion: TipoConfiguracionId = Field(
        alias="conf",
        description="Id de la configuración del simulacro emocional "
        "(TIPO_CONF), del 1 al 8 según la lista provista. "
        "Identifica cómo la emoción es portada en la unidad. "
        "Las configuraciones sostenidas en sustantivos, adjetivos "
        "o verbos psicológicos aplican cuando la marca nombra o realiza "
        "directamente un estado afectivo ('amor', 'amaba', 'amado', "
        "'estoy cansadísimo' como hartazgo); una palabra no emocional "
        "('inclaudicable') no cuenta como tal. DEBE elegirse "
        "exactamente una; si ninguna marca léxica lo determina "
        "con claridad, usar la 8 (transposición situacional).",
    )


class EmocionesBatchItemSchema(StrictBase):
    """Un ítem del batch de emociones."""

    unit_idx: int = Field(
        description="Índice 0-based de la unidad en el batch.",
    )
    emociones: list[EmocionSchema] = Field(
        max_length=10,
        description="Emociones identificadas en esa unidad. Lista vacía "
        "si no hay emociones detectables.",
    )


class ListaEmocionesBatchSchema(
    RootModel[Annotated[list[EmocionesBatchItemSchema], Field(min_length=1)]]
):
    """Batch response de detección de emociones."""


# ══════════════════════════════════════════════════════════════════════════════
#  Caracterización de emociones
# ══════════════════════════════════════════════════════════════════════════════

TipoDuracion = Literal["instantanea", "durable", "permanente"]

TipoModoSemiotizacion = Literal["dicha", "mostrada", "sostenida"]

TipoModoIdentificacion = Literal[
    "directa",
    "por_senales_salida",
    "por_senales_entrada",
    "mixta",
]

TipoAtribucion = Literal[
    "auto_atribucion",
    "hetero_atribucion",
    "sin_atribucion",
]

Foria = Literal[
    "euforico",
    "disforico",
    "aforico",
    "ambiforico",
    "indeterminado",
]

Dominancia = Literal["corporal", "cognoscitiva", "mixta"]

Intensidad = Literal["alta", "baja", "neutra_ambivalente"]

#: Temporalidad histórica de la emoción respecto de la situación de enunciación.
#: Se piensa en términos estrictos/históricos: la emoción *futura* de un auditorio
#: que escucha o lee el discurso es contemporánea (no `futuro_historico`).
Temporalidad = Literal[
    "contemporanea",
    "pasado_historico",
    "futuro_historico",
    "atemporal",
    "indeterminada",
]

#: Aspecto gramatical de la predicación emocional (lista cerrada).
Aspecto = Literal[
    "perfectivo",
    "imperfectivo",
    "ingresivo",
    "terminativo",
    "iterativo",
    "no_marcado",
]


_RAZONAMIENTO_INTERNO_RE = re.compile(
    r"(?:\bel prompt\b|\bme pide\b|\bdebo\b|"
    r"\bvoy a (?:poner|elegir|usar|inferir|releer|corregir|clasificar|"
    r"responder|devolver|marcar|decidir)\b|\breleer\b|"
    r"\b(?:corregir|corrijo|corregiré) (?:la|mi) (?:respuesta|decisi[oó]n)\b|"
    r"\bpero espera\b|\bsi yo debo\b|"
    r"\besto es la emoci[oó]n a caracterizar\b)",
    re.IGNORECASE,
)
_CITA_TEXTUAL_RE = re.compile(
    r'(?:"[^"\n]*"|“[^”]*”|\'[^\'\n]*\'|‘[^’]*’)',
)
_CARACTERIZACION_JUSTIFICACIONES = (
    "foria_justificacion",
    "dominancia_justificacion",
    "intensidad_justificacion",
    "duracion_justificacion",
    "tipo_atribucion_justificacion",
    "temporalidad_justificacion",
    "aspecto_justificacion",
)


class CaracterizacionEmocionSchema(StrictBase):
    """Caracterización completa de una emoción detectada."""

    foria: Foria = Field(
        description="Tonalidad afectiva: eufórico (positivo), disfórico "
        "(negativo), afórico (neutro), ambifórico (mezcla "
        "positivo+negativo), indeterminado.",
    )
    foria_justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve de la foria, citando elementos.",
    )
    dominancia: Dominancia = Field(
        description="Tipo de dominancia: corporal (somática, vísceral), "
        "cognoscitiva (mental, evaluativa), mixta.",
    )
    dominancia_justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve de la dominancia.",
    )
    intensidad: Intensidad = Field(
        description="Intensidad: alta, baja, o neutra/ambivalente.",
    )
    intensidad_justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve de la intensidad.",
    )
    duracion: TipoDuracion = Field(
        description="Duración de la emoción en el texto: "
        "'instantanea' (punto, evento único), "
        "'durable' (se extiende a lo largo del enunciado o discurso), "
        "'permanente' (rasgo estable del experienciador, sin límite temporal).",
    )
    duracion_justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve de la duración, citando marcadores "
        "temporales o de aspecto presentes en el texto.",
    )
    tipo_atribucion: TipoAtribucion = Field(
        description="Cómo se atribuye EXPLÍCITAMENTE la emoción: "
        "'auto_atribucion' (el experienciador se la atribuye a sí "
        "mismo de forma explícita, ej. 'yo amo a Laura'), "
        "'hetero_atribucion' (un actor, incluido el enunciador, "
        "atribuye explícitamente una emoción a otro actor, ej. "
        "'ella ama a Laura'), "
        "'sin_atribucion' (nadie la atribuye explícitamente; se "
        "infiere de la situación, la valoración o el comportamiento). "
        "Sin atribución textual directa, usar 'sin_atribucion'.",
    )
    tipo_atribucion_justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve del tipo de atribución, citando "
        "la construcción sintáctica o enunciativa relevante.",
    )
    hipotetica: bool = Field(
        description="True si LA EMOCIÓN está atribuida como conjetura o bajo una condición; "
        "no por el futuro del hecho ni por incertidumbre del analista.",
    )
    temporalidad: Temporalidad = Field(
        description="Locus temporal HISTÓRICO de la emoción respecto de la "
        "situación de enunciación: "
        "'contemporanea' (del presente de la enunciación; INCLUYE "
        "la emoción proyectada sobre el auditorio que escucha o lee "
        "el discurso), "
        "'pasado_historico' (situada en un pasado histórico, p. ej. "
        "el terror de víctimas de un genocidio), "
        "'futuro_historico' (situada en un futuro histórico, NO la "
        "del auditorio presente), "
        "'atemporal' (gnómica o rasgo sin anclaje temporal), "
        "'indeterminada' (no deducible).",
    )
    temporalidad_justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve, citando el marcador temporal o el "
        "anclaje histórico relevante del texto.",
    )
    aspecto: Aspecto = Field(
        description="Aspecto gramatical de la predicación emocional: "
        "'perfectivo' (completada, vista como un todo), "
        "'imperfectivo' (en curso o habitual), "
        "'ingresivo' (foco en el inicio/incoación), "
        "'terminativo' (foco en el cese), "
        "'iterativo' (repetida), "
        "'no_marcado' (sin marca aspectual clara).",
    )
    aspecto_justificacion: str = Field(
        max_length=_MAX_JUSTIFICACION,
        description="Justificación breve, citando la marca aspectual (tiempo/"
        "perífrasis verbal, adverbio) relevante del texto.",
    )

    @field_validator(*_CARACTERIZACION_JUSTIFICACIONES)
    @classmethod
    def reject_internal_reasoning(cls, value: str) -> str:
        """Rechaza deliberación propia, pero permite citas textuales del corpus."""
        sin_citas = _CITA_TEXTUAL_RE.sub("", value)
        if _RAZONAMIENTO_INTERNO_RE.search(sin_citas):
            raise ValueError(
                "la justificación debe contener solo la decisión y su evidencia; "
                "no admite deliberación sobre el prompt"
            )
        return value


class CaracterizacionBatchItemSchema(StrictBase):
    """Ítem del batch de caracterizaciones.

    `unit_idx` indexa una emoción dentro del batch.
    """

    unit_idx: int = Field(
        description="Índice 0-based de la emoción en el batch.",
    )
    caracterizacion: CaracterizacionEmocionSchema = Field(
        description="Caracterización completa de la emoción.",
    )


class ListaCaracterizacionBatchSchema(RootModel[list[CaracterizacionBatchItemSchema]]):
    """Batch response de caracterizaciones de emociones."""


# ══════════════════════════════════════════════════════════════════════════════
#  LLM-as-judge: un LLM evalúa la coherencia del simulacro ya producido
#  por las etapas upstream.
# ══════════════════════════════════════════════════════════════════════════════

ConfianzaJuicio = Literal["alta", "media", "baja"]


#: Campos del simulacro que el juez puede proponer corregir. Cerrado y ACOTADO a
#: los elementos de mayor valor/menor ambigüedad: identidad de la emoción,
#: experienciador y fuente, temporalidad y los actantes. Se dejan FUERA las
#: dimensiones finas del characterizer (foria/dominancia/intensidad/duración/
#: atribución/aspecto): son las que más hacían dudar y "loopear" al juez.
CampoCorregible = Literal[
    "experienciador",
    "tipo_emocion",
    "fuente_inferencia",
    "modo_existencia",  # legado
    "estatuto_realizacion",
    "caracterizacion.temporalidad",
    "actantes.mediador.tipo",
    "actantes.verificador_normativo.tipo",
    "actantes.verificador_normativo.evaluacion",
    "actantes.verificador_observacional.tipo",
    "actantes.verificador_observacional.evaluacion",
    "actantes.operador_modificacion.funcion",
    "actantes.polaridad.tipo",
]


class CorreccionExperienciadorSchema(StrictBase):
    campo: Literal["experienciador"]
    valor_sugerido: str = Field(min_length=1, max_length=60)


class CorreccionTipoEmocionSchema(StrictBase):
    campo: Literal["tipo_emocion"]
    valor_sugerido: str = Field(min_length=1, max_length=60)


class CorreccionFuenteSchema(StrictBase):
    campo: Literal["fuente_inferencia"]
    valor_sugerido: str = Field(min_length=1, max_length=60)


class CorreccionEstatutoRealizacionSchema(StrictBase):
    campo: Literal["estatuto_realizacion"]
    valor_sugerido: EstatutoRealizacion


class CorreccionModoExistenciaSchema(StrictBase):
    campo: Literal["modo_existencia"]
    valor_sugerido: ModoExistenciaEmocion


class CorreccionTemporalidadSchema(StrictBase):
    campo: Literal["caracterizacion.temporalidad"]
    valor_sugerido: Temporalidad


class CorreccionMediadorTipoSchema(StrictBase):
    campo: Literal["actantes.mediador.tipo"]
    valor_sugerido: TipoMediador


class CorreccionVerificadorNormativoTipoSchema(StrictBase):
    campo: Literal["actantes.verificador_normativo.tipo"]
    valor_sugerido: TipoVerificadorNormativo


class CorreccionVerificadorNormativoEvaluacionSchema(StrictBase):
    campo: Literal["actantes.verificador_normativo.evaluacion"]
    valor_sugerido: EvaluacionNormativa


class CorreccionVerificadorObservacionalTipoSchema(StrictBase):
    campo: Literal["actantes.verificador_observacional.tipo"]
    valor_sugerido: TipoVerificadorObservacional


class CorreccionVerificadorObservacionalEvaluacionSchema(StrictBase):
    campo: Literal["actantes.verificador_observacional.evaluacion"]
    valor_sugerido: EvaluacionObservacional


class CorreccionOperadorFuncionSchema(StrictBase):
    campo: Literal["actantes.operador_modificacion.funcion"]
    valor_sugerido: FuncionOpMod


class CorreccionPolaridadTipoSchema(StrictBase):
    campo: Literal["actantes.polaridad.tipo"]
    valor_sugerido: TipoPolaridad


CorreccionElementoSchema = (
    CorreccionExperienciadorSchema
    | CorreccionTipoEmocionSchema
    | CorreccionFuenteSchema
    | CorreccionModoExistenciaSchema
    | CorreccionEstatutoRealizacionSchema
    | CorreccionTemporalidadSchema
    | CorreccionMediadorTipoSchema
    | CorreccionVerificadorNormativoTipoSchema
    | CorreccionVerificadorNormativoEvaluacionSchema
    | CorreccionVerificadorObservacionalTipoSchema
    | CorreccionVerificadorObservacionalEvaluacionSchema
    | CorreccionOperadorFuncionSchema
    | CorreccionPolaridadTipoSchema
)


class JuicioLLMSchema(StrictBase):
    """Salida bruta de judge antes de normalización contra el upstream.

    Conserva exactamente los mismos tipos y valores admitidos que ``JuicioSchema``,
    pero no aplica todavía las invariantes que requieren conocer la fila original
    (por ejemplo, eliminar una sugerencia que es un no-op exacto antes de decidir
    si dos propuestas para el mismo campo son materialmente contradictorias).
    """

    coherente: bool = Field(
        description="True si el simulacro es CORRECTO en lo sustantivo (sin "
        "errores mayores). False solo cuando hay al menos un error "
        "sustantivo que amerite corrección.",
    )
    sugerencias: list[CorreccionElementoSchema] = Field(
        max_length=5,
        description="Correcciones propuestas, una por elemento a corregir. "
        "Lista VACÍA cuando coherente=True. Incluir SOLO errores "
        "sustantivos (fuente/experienciador mal atribuidos por "
        "retome o discurso ajeno, ironía, inversión de polaridad, "
        "etc.); NO correcciones menores ni de matices terminológicos.",
    )
    issues: str = Field(
        max_length=120,
        description="Si coherente=False, el problema mayor en UNA frase corta "
        "(máx. ~15 palabras), sin razonar. Si coherente=True, "
        "escribir literalmente 'no identificado'. NO dejar vacío.",
    )
    confianza: ConfianzaJuicio = Field(
        description="Cuán seguro está el juez de su veredicto: alta, media, baja.",
    )


class JuicioLLMBatchItemSchema(StrictBase):
    """Ítem bruto de judge, todavía no canonicalizado contra la fila upstream."""

    unit_idx: int = Field(description="Índice 0-based de la emoción en el batch.")
    juicio: JuicioLLMSchema = Field(
        description="Veredicto bruto del juez antes del control determinista por fila."
    )


class ListaJuiciosLLMBatchSchema(RootModel[list[JuicioLLMBatchItemSchema]]):
    """Batch bruto de judge usado exclusivamente como contrato de recepción LLM."""


class JuicioSchema(StrictBase):
    """Veredicto sobre la corrección de un simulacro emocional.

    Orden de campos: decisión, sugerencias de corrección, justificación global
    y confianza.
    """

    coherente: bool = Field(
        description="True si el simulacro es CORRECTO en lo sustantivo (sin "
        "errores mayores). False solo cuando hay al menos un error "
        "sustantivo que amerite corrección.",
    )
    sugerencias: list[CorreccionElementoSchema] = Field(
        max_length=5,
        description="Correcciones propuestas, una por elemento a corregir. "
        "Lista VACÍA cuando coherente=True. Incluir SOLO errores "
        "sustantivos (fuente/experienciador mal atribuidos por "
        "retome o discurso ajeno, ironía, inversión de polaridad, "
        "etc.); NO correcciones menores ni de matices terminológicos.",
    )
    issues: str = Field(
        max_length=120,
        description="Si coherente=False, el problema mayor en UNA frase corta "
        "(máx. ~15 palabras), sin razonar. Si coherente=True, "
        "escribir literalmente 'no identificado'. NO dejar vacío.",
    )
    confianza: ConfianzaJuicio = Field(
        description="Cuán seguro está el juez de su veredicto: alta, media, baja.",
    )

    @model_validator(mode="before")
    @classmethod
    def colapsar_sugerencias_identicas(cls, data: Any) -> Any:
        """Colapsa duplicados exactos; preserva contradicciones para rechazarlas después."""
        if not isinstance(data, dict):
            return data
        sugerencias = data.get("sugerencias")
        if not isinstance(sugerencias, list):
            return data

        vistos: dict[str, Any] = {}
        normalizadas: list[Any] = []
        cambio = False
        for sugerencia in sugerencias:
            if not isinstance(sugerencia, dict):
                normalizadas.append(sugerencia)
                continue
            campo = sugerencia.get("campo")
            valor = sugerencia.get("valor_sugerido")
            if isinstance(campo, str) and campo in vistos and vistos[campo] == valor:
                cambio = True
                continue
            if isinstance(campo, str) and campo not in vistos:
                vistos[campo] = valor
            normalizadas.append(sugerencia)

        if not cambio:
            return data
        salida = dict(data)
        salida["sugerencias"] = normalizadas
        return salida

    @model_validator(mode="after")
    def validar_coherencia_sugerencias(self) -> JuicioSchema:
        """Mantiene consistente el veredicto y evita correcciones duplicadas."""
        campos = [s.campo for s in self.sugerencias]
        if len(campos) != len(set(campos)):
            raise ValueError("sugerencias no admite el mismo campo más de una vez")
        if self.coherente and self.sugerencias:
            raise ValueError("coherente=true exige sugerencias=[]")
        if not self.coherente and not self.sugerencias:
            raise ValueError("coherente=false exige al menos una sugerencia")
        return self


class JuicioBatchItemSchema(StrictBase):
    """Ítem del batch de juicios.

    `unit_idx` indexa una emoción dentro del batch.
    """

    unit_idx: int = Field(
        description="Índice 0-based de la emoción en el batch.",
    )
    juicio: JuicioSchema = Field(
        description="Veredicto del juez sobre la caracterización de la emoción.",
    )


class ListaJuiciosBatchSchema(RootModel[list[JuicioBatchItemSchema]]):
    """Batch response de juicios sobre caracterizaciones."""


# ══════════════════════════════════════════════════════════════════════════════
#  Actantes del simulacro emocional
#
#  Configuración actancial extendida de la emoción. Cubre cuatro componentes
#  del dispositivo analítico: mediador (vehiculización de la emoción), dos
#  verificadores (normativo y observacional) y operador de modificación
#  (manipulación actancial de la emoción).
#
#  Granularidad: emoción individual. En una misma frase pueden coexistir
#  emociones con configuraciones actanciales distintas.
#
#  Cada sub-componente declara `presente: bool` y, si está presente, su
#  tipo y descripción. Esto fuerza una decisión binaria antes que un
#  juego de campos opcionales, lo que reduce variabilidad en la salida
#  del LLM.
# ══════════════════════════════════════════════════════════════════════════════

#: Tipos de mediadores. Las emociones pueden ser activadas o
#: transportadas por dispositivos, discursos, documentos, objetos,
#: espacios o acciones.
#: Sobre la noción, ver: Plantin (2014).
TipoMediador = Literal[
    "discurso_propio",
    "discurso_ajeno",
    "documento_o_registro",
    "objeto_o_artefacto",
    "espacio_o_escena",
    "accion_o_comportamiento",
    "ausente",
]

#: Tipos de verificadores normativos. Evalúan adecuación o validez
#: cultural de la emoción según una norma (sociocultural difusa,
#: moral, jurídica, ideológica o estética).
#: Nota: la voz "verificador" es tomada de Berrendonner (1982).
TipoVerificadorNormativo = Literal[
    "norma_sociocultural",
    "norma_moral_o_etica",
    "norma_juridica_o_institucional",
    "norma_ideologica_o_politica",
    "norma_estetica_o_de_gusto",
    "ausente",
]

#: Tipos de verificadores observacionales. Definen o cuestionan la
#: autenticidad de la emoción o la realidad de su desencadenante.
TipoVerificadorObservacional = Literal[
    "cuestionamiento_de_autenticidad",
    "reinterpretacion_del_desencadenante",
    "corroboracion_de_autenticidad",
    "corroboracion_del_desencadenante",
    "ausente",
]

#: Evaluación del verificador normativo: legitima o deslegitima la emoción.
EvaluacionNormativa = Literal["legitima", "deslegitima", "sin_evaluacion"]

#: Evaluación del verificador observacional: confirma o niega que la
#: emoción haya sido efectivamente sentida o que su desencadenante
#: coincida con el alegado.
EvaluacionObservacional = Literal["realizada", "no_realizada", "sin_evaluacion"]

#: Operaciones del operador de modificación. Articulan los modos en que
#: un discurso interfiere sobre la emoción de un experienciador:
#: argumentación, persuasión afectiva, activación o inhibición.
FuncionOpMod = Literal[
    "argumentacion_de_la_emocion",
    "persuasion_afectiva",
    "activacion_emocional",
    "inhibicion",
    "ausente",
]

#: Polaridad de la predicación emocional y, si está negada, la modalidad de la
#: negación. Es ortogonal al modo de existencia y al operador de modificación:
#: describe si la emoción se predica afirmada o negada, y bajo qué modalidad.
TipoPolaridad = Literal[
    "afirmada",  # se predica positivamente (caso por defecto)
    "negada_factual",  # se asevera que NO ocurre ("no se arrepienten")
    "negada_deontica",  # deber-ser / argumentada ("no se dejen robar la esperanza")
    "negada_volitiva",  # no deseada ("no quiero que sientan miedo")
    "negada_epistemica",  # negación de apariencia/creencia ("no es que esté triste")
]


# Justificación libre pero estructuralmente completa para ACTANTS. Se prohíben
# comillas dobles y saltos de línea porque, bajo constrained decoding JSON, una
# comilla interna mal escapada puede cerrar el string de forma prematura. El
# cierre en puntuación evita persistir fragmentos como ``"texto ("``. El patrón
# es JSON Schema estándar y el conversor GBNF local lo reconoce sólo para estos
# campos, sin alterar la gramática de ninguna otra stage.
ActantsJustification = Annotated[
    str,
    Field(
        min_length=8,
        max_length=240,
        pattern=r'^[^"\\\r\n]{7,239}[.!?]$',
    ),
]


class MediadorSchema(StrictBase):
    """Vehículo que media entre la fuente de la emoción y el experienciador."""

    presente: bool = Field(
        description="True si la emoción es activada o transportada por algún "
        "mediador. False si el vínculo entre fuente y "
        "experienciador es directo, sin mediación.",
    )
    descripcion: str | None = Field(
        default=None,
        description="Descripción breve del mediador identificado. NULL si presente=false.",
    )
    tipo: TipoMediador = Field(
        description="Categoría del mediador. Usar 'ausente' cuando presente=false.",
    )
    justificacion: ActantsJustification = Field(
        description="Justificación breve y completa, basada en elementos del texto.",
    )


class VerificadorNormativoSchema(StrictBase):
    """Operación que evalúa la emoción desde una norma sociocultural."""

    presente: bool = Field(
        description="True si el discurso evalúa la legitimidad o adecuación "
        "normativa de la emoción. False en caso contrario.",
    )
    descripcion: str | None = Field(
        default=None,
        description="Descripción breve del verificador. NULL si presente=false.",
    )
    tipo: TipoVerificadorNormativo = Field(
        description="Categoría de la norma invocada. Usar 'ausente' cuando presente=false.",
    )
    evaluacion: EvaluacionNormativa = Field(
        description="Sentido de la evaluación: 'legitima' valida la emoción, "
        "'deslegitima' la rechaza, 'sin_evaluacion' cuando "
        "presente=false o el discurso no toma posición.",
    )
    justificacion: ActantsJustification = Field(
        description="Justificación breve y completa, basada en elementos del texto.",
    )


class VerificadorObservacionalSchema(StrictBase):
    """Operación que evalúa la autenticidad de la emoción o de su desencadenante."""

    presente: bool = Field(
        description="True si el discurso cuestiona o corrobora la "
        "autenticidad de la emoción o de su desencadenante. "
        "False en caso contrario.",
    )
    descripcion: str | None = Field(
        default=None,
        description="Descripción breve del verificador. NULL si presente=false.",
    )
    tipo: TipoVerificadorObservacional = Field(
        description="Categoría de la operación observacional. Usar 'ausente' "
        "cuando presente=false.",
    )
    evaluacion: EvaluacionObservacional = Field(
        description="Resultado de la evaluación: 'realizada' confirma la "
        "emoción o su desencadenante, 'no_realizada' la niega, "
        "'sin_evaluacion' cuando presente=false o el discurso "
        "no toma posición.",
    )
    justificacion: ActantsJustification = Field(
        description="Justificación breve y completa, basada en elementos del texto.",
    )


class OperadorModificacionSchema(StrictBase):
    """Operación dirigida a modificar la emoción de un experienciador."""

    presente: bool = Field(
        description="True si el discurso despliega una operación de "
        "argumentación, persuasión, activación o inhibición "
        "sobre la emoción. False en caso contrario.",
    )
    descripcion: str | None = Field(
        default=None,
        description="Descripción breve de la operación. NULL si presente=false.",
    )
    funcion: FuncionOpMod = Field(
        description="Función actancial sobre la emoción. Usar 'ausente' cuando presente=false.",
    )
    justificacion: ActantsJustification = Field(
        description="Justificación breve y completa, basada en elementos del texto.",
    )


class PolaridadSchema(StrictBase):
    """Polaridad de la predicación emocional y modalidad de la negación.

    A diferencia del operador de modificación (una operación DIRIGIDA a la
    emoción de un experienciador) y del verificador observacional (autenticidad
    de la emoción o de su desencadenante), la polaridad describe si la emoción
    se predica AFIRMADA o NEGADA en el texto, y bajo qué modalidad se la niega.
    """

    negada: bool = Field(
        description="True si la emoción se predica NEGADA en el texto (no "
        "ocurre, no debe ocurrir, no se desea, no aparenta). "
        "False si se afirma positivamente.",
    )
    tipo: TipoPolaridad = Field(
        description="'afirmada' cuando negada=false. Cuando negada=true: "
        "'negada_factual' (se asevera que no ocurre: 'no se "
        "arrepienten'), 'negada_deontica' (deber-ser / argumentada: "
        "'no se dejen robar la esperanza'), 'negada_volitiva' (no "
        "deseada: 'no quiero que sientan miedo'), 'negada_epistemica' "
        "(negación de apariencia o creencia: 'no es que esté triste').",
    )
    justificacion: ActantsJustification = Field(
        description="Justificación breve y completa; cuando haya negación, "
        "mencionar la marca textual pertinente.",
    )


class ActantesEmocionSchema(StrictBase):
    """Configuración actancial completa de una emoción.

    Incluye:
        - mediador (vehiculización)
        - verificador normativo
        - verificador observacional
        - operador de modificación (manipulación actancial)
        - polaridad (afirmación / negación de la emoción y su modalidad).

    Cuando alguno de los componentes está deshabilitado por
    configuración del run, el agente persiste un placeholder
    determinístico con `presente=false`; el schema sigue exigiendo el
    sub-objeto completo para que downstream pueda asumir una forma
    estable.
    """

    mediador: MediadorSchema = Field(
        description="Vehiculización de la emoción.",
    )
    verificador_normativo: VerificadorNormativoSchema = Field(
        description="Verificación normativa de la emoción.",
    )
    verificador_observacional: VerificadorObservacionalSchema = Field(
        description="Verificación observacional de la emoción.",
    )
    operador_modificacion: OperadorModificacionSchema = Field(
        description="Operador de modificación emocional.",
    )
    polaridad: PolaridadSchema = Field(
        description="Polaridad de la predicación emocional (afirmada/negada) "
        "y modalidad de la negación.",
    )


class ActantesBatchItemSchema(StrictBase):
    """Ítem del batch de actantes.

    `unit_idx` indexa una emoción dentro del batch.
    """

    unit_idx: int = Field(
        description="Índice 0-based de la emoción en el batch.",
    )
    actantes: ActantesEmocionSchema = Field(
        description="Configuración actancial completa de la emoción.",
    )


class ListaActantesBatchSchema(RootModel[list[ActantesBatchItemSchema]]):
    """Batch response de configuraciones actanciales."""


# ══════════════════════════════════════════════════════════════════════════════
#  Semas intrínsecos de referentes canónicos
# ══════════════════════════════════════════════════════════════════════════════

ClaseReferente = Literal["actor", "circunstante", "cualidad"]

NaturalezaActor = Literal[
    "humano",
    "animal",
    "institucional",
    "sobrenatural",
    "objeto",
    "concepto",
    "experiencia",
    "proceso",
    "otro",
]
IndividuacionSema = Literal["individual", "colectivo", "no_aplica"]
TemporalidadSema = Literal[
    "pasado_historico",
    "futuro_historico",
    "contemporaneidad",
    "atemporal",
    "indefinido",
]
NaturalezaCircunstante = Literal[
    "temporal",
    "espacial",
    "espaciotemporal",
    "acontecimiento",
    "proceso",
    "situacion",
]
NaturalezaCualidad = Literal["estado", "atributo", "valor", "otro"]

# Semas opcionales intrínsecos del referente. Las dimensiones relacionales o
# contextuales (rol enunciativo, rol narrativo, tipo de fuente y modo
# actancial) se excluyen deliberadamente de esta stage: no son propiedades
# globales del canónico.
SemaOpcionalIntrinseco = Literal[
    "animado",
    "inanimado",
    "figurativo",
    "no_figurativo",
    "generico",
    "particular",
    "abstracto",
    "concreto",
]

SEMA_OPCIONAL_INTRINSECO_DIMENSION = {
    "animado": "animacion",
    "inanimado": "animacion",
    "figurativo": "figuratividad",
    "no_figurativo": "figuratividad",
    "generico": "especificidad",
    "particular": "especificidad",
    "abstracto": "concrecion",
    "concreto": "concrecion",
}


class SemasIntrinsecosBase(StrictBase):
    """Invariantes comunes de los rasgos intrínsecos opcionales."""

    opcionales: list[SemaOpcionalIntrinseco] = Field(
        max_length=4,
        description="Rasgos intrínsecos opcionales con evidencia clara, como máximo uno por dimensión.",
    )

    @field_validator("opcionales")
    @classmethod
    def validar_opcionales_por_dimension(
        cls, valores: list[SemaOpcionalIntrinseco]
    ) -> list[SemaOpcionalIntrinseco]:
        dims: set[str] = set()
        for valor in valores:
            dim = SEMA_OPCIONAL_INTRINSECO_DIMENSION[valor]
            if dim in dims:
                raise ValueError(f"opcionales admite como máximo un valor para {dim}")
            dims.add(dim)
        return valores


class SemasActorBatchItemSchema(SemasIntrinsecosBase):
    """Clasificación intrínseca de un referente que funciona como actor."""

    unit_idx: int = Field(
        description="Índice 0-based del referente en el batch. DEBE coincidir "
        "con el número entre corchetes del prompt: REFERENTE [N].",
    )
    clase: Literal["actor"]
    naturaleza_actor: NaturalezaActor = Field(
        description="Naturaleza ontológica del actor.",
    )
    individuacion: IndividuacionSema = Field(
        description="Individual/colectivo cuando la oposición es pertinente; "
        "no_aplica cuando la oposición no es pertinente para objetos, conceptos, "
        "experiencias, procesos u otros referentes no razonablemente individuables.",
    )
    temporalidad: TemporalidadSema = Field(
        description="Locus histórico del referente: pasado, futuro, contemporáneo, "
        "atemporal o indefinido.",
    )

    @model_validator(mode="after")
    def validar_individuacion(self) -> SemasActorBatchItemSchema:
        if self.individuacion == "no_aplica" and self.naturaleza_actor not in {
            "objeto",
            "concepto",
            "experiencia",
            "proceso",
            "otro",
        }:
            raise ValueError(
                "individuacion=no_aplica sólo se admite cuando individual/colectivo "
                "no es pertinente para objeto, concepto, experiencia, proceso u otro"
            )
        return self


class SemasCircunstanteBatchItemSchema(SemasIntrinsecosBase):
    """Clasificación intrínseca de un referente que funciona como circunstante."""

    unit_idx: int = Field(
        description="Índice 0-based del referente en el batch. DEBE coincidir "
        "con el número entre corchetes del prompt: REFERENTE [N].",
    )
    clase: Literal["circunstante"]
    naturaleza_circunstante: NaturalezaCircunstante = Field(
        description="Tipo de circunstante.",
    )


class SemasCualidadBatchItemSchema(SemasIntrinsecosBase):
    """Clasificación intrínseca de un referente que funciona como cualidad."""

    unit_idx: int = Field(
        description="Índice 0-based del referente en el batch. DEBE coincidir "
        "con el número entre corchetes del prompt: REFERENTE [N].",
    )
    clase: Literal["cualidad"]
    naturaleza_cualidad: NaturalezaCualidad = Field(
        description="Tipo de cualidad.",
    )


SemasBatchItemSchema = (
    SemasActorBatchItemSchema | SemasCircunstanteBatchItemSchema | SemasCualidadBatchItemSchema
)


class ListaSemasBatchSchema(RootModel[list[SemasBatchItemSchema]]):
    """Batch response: un objeto por referente, discriminado por `clase`."""


# ══════════════════════════════════════════════════════════════════════════════
#  Deixis: resolución de marcas deícticas a referentes concretos
# ══════════════════════════════════════════════════════════════════════════════

#: Categorías esquemáticas de referente deíctico. Conjunto cerrado: ninguna
#: marca puede asignarse a un tipo fuera de esta lista.
TipoReferenteDeixis = Literal[
    "enunciador",
    "auditorio",
    "colectivo_identificacion",
]


class ReferenteDeixisSchema(StrictBase):
    """Un referente concreto al que apunta una marca deíctica.

    `tipo_referente_deixis` es la categoría esquemática (cerrada);
    `referente_deixis` es el nombre CONCRETO elegido entre los referentes del
    discurso (enunciador, auditorio o colectivo), nunca el tipo.
    """

    tipo_referente_deixis: TipoReferenteDeixis = Field(
        description="Categoría esquemática del referente.",
    )
    referente_deixis: str = Field(
        description="Nombre concreto del referente (p. ej. 'Javier Milei', "
        "'los presentes en el Foro de Davos', 'La Libertad "
        "Avanza'). Debe elegirse de los referentes provistos del "
        "discurso, no inventarse.",
    )


class MarcaDeixisSchema(StrictBase):
    """Resolución deíctica de una marca: puede apuntar a varios referentes."""

    marca: str = Field(
        description="La marca deíctica tal como aparece en el discurso "
        "(p. ej. 'tenemos', 'nuestro equipo', 'veamos').",
    )
    referentes: list[ReferenteDeixisSchema] = Field(
        description="Uno o varios referentes a los que apunta la marca. "
        "'nuestro equipo' puede apuntar al enunciador Y a su "
        "colectivo de identificación a la vez.",
    )


class DeixisSchema(StrictBase):
    """Resolución deíctica de todas las marcas candidatas de un discurso."""

    resoluciones: list[MarcaDeixisSchema] = Field(
        description="Una entrada por marca deíctica resuelta. Marcas sin "
        "deixis de 1ª/2ª persona se omiten. Devolvé lista vacía "
        "solo si ninguna marca tiene deixis resoluble.",
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Modalidad referencial: cómo una marca refiere a su referente
# ══════════════════════════════════════════════════════════════════════════════

#: Cómo una subexpresión de la marca sostiene la arista marca→referente.
ModalidadReferencial = Literal[
    "designacion",
    "referencia_gramatical",
    "predicacion",
    "identificacion_inferencial",
]


class ModalidadItemSchema(StrictBase):
    """Clasificación estructurada de una arista marca→referente."""

    link_id: int = Field(
        ge=0,
        description="Identificador estable de la arista asignado por la stage.",
    )
    modalidad: ModalidadReferencial | None = Field(
        description=(
            "Modalidad que sostiene la arista. null únicamente cuando ninguna "
            "modalidad la sostiene y el vínculo requiere revisión upstream."
        ),
    )
    revisar_vinculo: bool = Field(
        description="true únicamente si la arista requiere revisión upstream.",
    )
    justificacion: str = Field(
        min_length=1,
        max_length=180,
        description="Justificación muy breve, en una sola frase.",
    )


class ModalidadSchema(StrictBase):
    """Clasificación tolerante de un lote de aristas para recuperación parcial."""

    clasificaciones: list[ModalidadItemSchema] = Field(
        min_length=1,
        max_length=6,
        description="Una entrada por link_id solicitado, sin repetir identificadores.",
    )


class ModalidadResolvedRecoveryItemSchema(StrictBase):
    """Resultado singleton resuelto por una de las cuatro modalidades."""

    link_id: int = Field(
        ge=0,
        description="Identificador estable de la arista asignado por la stage.",
    )
    modalidad: ModalidadReferencial = Field(
        description="Modalidad que sostiene la arista recuperada.",
    )
    revisar_vinculo: Literal[False] = Field(
        description="Debe ser false cuando una modalidad sostiene la arista.",
    )
    justificacion: str = Field(
        min_length=1,
        max_length=180,
        description="Justificación muy breve, en una sola frase.",
    )


class ModalidadReviewRecoveryItemSchema(StrictBase):
    """Resultado singleton que exige revisión del vínculo upstream."""

    link_id: int = Field(
        ge=0,
        description="Identificador estable de la arista asignado por la stage.",
    )
    modalidad: None = Field(
        description="Siempre null cuando ninguna modalidad sostiene la arista.",
    )
    revisar_vinculo: Literal[True] = Field(
        description="Debe ser true cuando el vínculo requiere revisión upstream.",
    )
    justificacion: str = Field(
        min_length=1,
        max_length=180,
        description="Justificación muy breve, en una sola frase.",
    )


ModalidadRecoveryItemSchema = (
    ModalidadResolvedRecoveryItemSchema | ModalidadReviewRecoveryItemSchema
)


class ModalidadRecoverySchema(StrictBase):
    """Contrato estricto para recuperar exactamente una arista no reconciliada."""

    clasificaciones: list[ModalidadRecoveryItemSchema] = Field(
        min_length=1,
        max_length=1,
        description="Exactamente una clasificación coherente para el único link_id solicitado.",
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Reframing (redocumentación: citas y reposts con comentario)
# ══════════════════════════════════════════════════════════════════════════════

OperacionReframing = Literal[
    "adhesion",
    "ironia_distancia",
    "denuncia",
    "neutra_informativa",
    "ambigua",
]

#: Qué hace el CITADOR con el afecto que pone a circular. Los tres valores
#: son participios de una operación suya, no descripciones del post citado:
#: el citador está en el corpus, el citado puede no estarlo, y afirmar que
#: "el texto citado no porta emociones" exigiría haberlo analizado.
EmocionesCitadasReframing = Literal[
    "asumidas",
    "semiotizadas",
    "no_retomadas",
]


class ReframingSchema(StrictBase):
    """Clasificación de la operación de recontextualización de un post citado."""

    operacion: OperacionReframing = Field(
        description="Operación dominante del post citador sobre el citado: "
        "adhesion (suscribe y amplifica), ironia_distancia "
        "(retoma con distancia burlona o sarcástica), denuncia "
        "(exhibe lo citado para condenarlo), neutra_informativa "
        "(difunde sin toma de posición discernible), ambigua "
        "(la posición no es determinable).",
    )
    emociones_citadas: EmocionesCitadasReframing = Field(
        description="Qué hace el CITADOR con el afecto de lo que cita: "
        "asumidas (lo habla como propio, lo experimenta), "
        "semiotizadas (lo exhibe o comenta como objeto, sin "
        "experimentarlo), no_retomadas (no lo toma de ninguna "
        "manera). Se clasifica la operación del citador, no el "
        "inventario emocional del citado.",
    )
    justificacion: str = Field(
        description="Justificación breve citando marcas concretas del post "
        "citador (léxico, emojis, tecnografismos, contraste "
        "entre comentario y cita).",
    )


class ReframingBatchItemSchema(StrictBase):
    """Un ítem del batch de reframing."""

    unit_idx: int = Field(
        description="Índice 0-based de la unidad en el batch.",
    )
    # Va antes de la clasificación a propósito: obliga al modelo a
    # comprometerse con la identidad de la unidad antes de escribir sobre
    # ella, y le permite al pipeline detectar que escribió sobre otra.
    ancla: str = Field(
        description="Handle del POST CITADOR de esta unidad, copiado literal "
        "del prompt (sin @). Debe corresponder a la unidad que "
        "indica unit_idx.",
    )
    reframing: ReframingSchema = Field(
        description="Clasificación de la operación de recontextualización.",
    )


class ListaReframingsBatchSchema(
    RootModel[Annotated[list[ReframingBatchItemSchema], Field(min_length=1)]]
):
    """Batch response de reframing."""


# ══════════════════════════════════════════════════════════════════════════════
#  Semiótica de hashtags (análisis por uso)
# ══════════════════════════════════════════════════════════════════════════════

#: Tipología sugerida de funciones de hashtag. El campo `funcion` del uso es
#: abierto: el agente puede proponer etiquetas nuevas (snake_case) cuando
#: ninguna función conocida se adecua; la caracterización a nivel corpus se
#: deriva por agregación de los usos.
FuncionHashtag = Literal[
    "topico",
    "afiliacion_consigna",
    "evaluativo",
    "ironico",
    "campania",
    "mixto",
]


class HashtagUsoSchema(StrictBase):
    """Funcionamiento de un hashtag en un post concreto."""

    funcion: str = Field(
        description="Función del hashtag EN ESTE POST: una de las funciones "
        "conocidas (topico, afiliacion_consigna, evaluativo, "
        "ironico, campania, o las ya identificadas para este "
        "hashtag) o una etiqueta nueva breve en snake_case si "
        "ninguna se adecua.",
    )
    acoplamiento: str = Field(
        description="Qué evaluación o afecto acopla a qué objeto de discurso "
        "EN ESTE POST, en una frase breve. 'sin acoplamiento "
        "discernible' si solo indexa.",
    )
    foria_entorno: Foria = Field(
        description="Tonalidad fórica del post en el que aparece el hashtag.",
    )
    justificacion: str = Field(
        description="Justificación breve citando el post.",
    )


class HashtagUsoBatchItemSchema(StrictBase):
    """Un uso del batch de usos de un hashtag."""

    unit_idx: int = Field(
        description="Índice 0-based del uso en el batch.",
    )
    analisis: HashtagUsoSchema = Field(
        description="Funcionamiento del hashtag en ese post.",
    )


class ListaHashtagUsosBatchSchema(
    RootModel[Annotated[list[HashtagUsoBatchItemSchema], Field(min_length=1)]]
):
    """Batch response del análisis por uso de un hashtag."""


class HashtagSemioticsSchema(StrictBase):
    """Caracterización semiótica de un hashtag a partir de una muestra de usos."""

    funcion: FuncionHashtag = Field(
        description="Función dominante en la muestra: topico (indexa un tema "
        "sin evaluarlo), afiliacion_consigna (comunión alrededor "
        "de una causa o colectivo), evaluativo (porta una "
        "valoración), ironico (uso predominantemente irónico), "
        "campania (etiqueta de campaña organizada), mixto "
        "(varias funciones sin dominante clara).",
    )
    acoplamiento: str = Field(
        description="Acoplamiento actitud-tema: qué evaluación o afecto "
        "acopla el hashtag a qué objeto de discurso, en una "
        "frase breve (ej. 'indignación acoplada al aumento de "
        "tarifas'). 'sin acoplamiento discernible' si no lo hay.",
    )
    foria_entorno: Foria = Field(
        description="Tonalidad fórica dominante de los posts que usan el hashtag en la muestra.",
    )
    justificacion: str = Field(
        description="Justificación breve citando usos concretos de la muestra.",
    )


class HashtagBatchItemSchema(StrictBase):
    """Un ítem del batch de hashtags."""

    unit_idx: int = Field(
        description="Índice 0-based del hashtag en el batch.",
    )
    analisis: HashtagSemioticsSchema = Field(
        description="Caracterización semiótica del hashtag.",
    )


class ListaHashtagsBatchSchema(
    RootModel[Annotated[list[HashtagBatchItemSchema], Field(min_length=1)]]
):
    """Batch response de semiótica de hashtags."""


# ══════════════════════════════════════════════════════════════════════════════
#  Uso pragmático de menciones y tecnografismos (en contexto)
# ══════════════════════════════════════════════════════════════════════════════

#: Usos pragmáticos de menciones (@cuenta), funciones de tecnografismos y
#: funciones de URLs (links externos). Un solo Literal compartido: el prompt
#: indica qué valores corresponden a cada tipo de entidad.
UsoTecno = Literal[
    # Menciones
    "interpelar",
    "confrontar",
    "exponer_escrachar",
    "citar_referir",
    "agradecer_reconocer",
    "convocar",
    "marcar_afiliacion",
    # Tecnografismos
    "enfasis",
    "grito_indignacion",
    "celebracion",
    "ironia_burla",
    "risa_complicidad",
    "saturacion_expresiva",
    "marca_identitaria",
    "etiqueta_tematica",
    "reticencia_sugerencia",
    "incredulidad_asombro",
    # URLs (links externos)
    "fuente_prueba",
    "autopromocion",
    "convocatoria_accion",
    "enlace_tematico",
    # Común
    "otro",
]


class TecnoUsoSchema(StrictBase):
    """Uso en contexto de una mención, un tecnografismo o una URL del post."""

    valor: str = Field(
        description="La entidad TAL COMO APARECE en la lista de entidades de "
        "la unidad (copiar exactamente, con @ o con la grafía "
        "original).",
    )
    uso: UsoTecno = Field(
        description="Uso pragmático en este post. Para menciones: "
        "interpelar, confrontar, exponer_escrachar, "
        "citar_referir, agradecer_reconocer, convocar, "
        "marcar_afiliacion. Para tecnografismos: enfasis, "
        "grito_indignacion, celebracion, ironia_burla, "
        "risa_complicidad, saturacion_expresiva, "
        "marca_identitaria, etiqueta_tematica, "
        "reticencia_sugerencia, incredulidad_asombro. Para "
        "URLs: fuente_prueba, "
        "autopromocion, convocatoria_accion, enlace_tematico. "
        "'otro' si ninguno se adecua.",
    )
    justificacion: str = Field(
        description="Justificación breve citando el post.",
    )


class TecnoUsoUnidadSchema(StrictBase):
    """Usos de las entidades de una unidad del batch."""

    unit_idx: int = Field(
        description="Índice 0-based de la unidad en el batch.",
    )
    usos: list[TecnoUsoSchema] = Field(
        description="Un uso por entidad listada en la unidad. No inventar entidades no listadas.",
    )


class ListaTecnoUsosBatchSchema(
    RootModel[Annotated[list[TecnoUsoUnidadSchema], Field(min_length=1)]]
):
    """Batch response del análisis de uso de menciones y tecnografismos."""


# ══════════════════════════════════════════════════════════════════════════════
#  Afecto de emojis (desambiguación en contexto)
# ══════════════════════════════════════════════════════════════════════════════


class EmojiAfectoSchema(StrictBase):
    """Contribución afectiva de un emoji en su contexto de uso."""

    candidato: str = Field(
        description="Tipo de emoción que el emoji aporta en ESTE contexto "
        "(nombre concreto, ej. burla, alegría, indignación), o "
        "'sin_afecto' si en este uso no porta emoción (función "
        "meramente ilustrativa o decorativa).",
    )
    foria: Foria = Field(
        description="Tonalidad fórica del emoji en este contexto de uso.",
    )
    justificacion: str = Field(
        description="Justificación en una frase: qué elemento del contexto "
        "desambigua el valor del emoji.",
    )


class EmojiAfectoBatchItemSchema(StrictBase):
    """Un ítem del batch de afecto de emojis."""

    unit_idx: int = Field(
        description="Índice 0-based del uso en el batch.",
    )
    afecto: EmojiAfectoSchema = Field(
        description="Contribución afectiva del emoji en su contexto.",
    )


class ListaEmojiAfectoBatchSchema(
    RootModel[Annotated[list[EmojiAfectoBatchItemSchema], Field(min_length=1)]]
):
    """Batch response de afecto de emojis."""


# ══════════════════════════════════════════════════════════════════════════════
#  Descripción multimodal de media adjunta (vision_describe)
# ══════════════════════════════════════════════════════════════════════════════

TipoImagen = Literal[
    "foto",
    "captura_de_pantalla",
    "meme",
    "afiche_flyer",
    "grafico_datos",
    "ilustracion",
    "otro",
]


class VisionSchema(StrictBase):
    """Descripción analítica de una imagen adjunta a un post."""

    descripcion: str = Field(
        description="Descripción densa y objetiva de la imagen: qué muestra, "
        "quiénes aparecen (sin identificar personas por nombre "
        "salvo texto visible), composición, registro visual.",
    )
    texto_en_imagen: str = Field(
        description="Transcripción LITERAL de todo texto legible en la "
        "imagen (sobreimpresos, carteles, capturas). Cadena "
        "vacía si no hay texto.",
    )
    tipo_imagen: TipoImagen = Field(
        description="Tipo dominante de la imagen.",
    )
    elementos_tecnograficos: str = Field(
        description="Elementos tecnográficos visuales si los hay: plantilla "
        "de meme reconocible, sobreimpresos expresivos, capturas "
        "de otros posts (indicando de qué), emojis dibujados. "
        "Cadena vacía si no hay.",
    )
