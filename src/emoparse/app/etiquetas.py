# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.etiquetas
#
#  Nombre visible, definición y ejemplo de las etiquetas que usa el análisis de
#  posts. Las definiciones resumen las que recibe el modelo en cada etapa; los
#  ejemplos son inventados.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import NamedTuple


class Etiqueta(NamedTuple):
    nombre: str
    definicion: str
    ejemplo: str


#: Qué hace un post con lo que cita o repostea (etapa `reframing`).
REENCUADRE: dict[str, Etiqueta] = {
    "adhesion": Etiqueta(
        "Adhesión",
        "Suscribe, celebra o amplifica lo citado y lo hace propio.",
        "«Tal cual. No hay más que agregar», sobre un reclamo salarial.",
    ),
    "ironia_distancia": Etiqueta(
        "Ironía o distancia",
        "Lo retoma con burla o sarcasmo: el comentario invierte lo citado.",
        "«Ah, pero qué bien que estamos», sobre un anuncio de crecimiento.",
    ),
    "denuncia": Etiqueta(
        "Denuncia",
        "Lo exhibe para condenarlo o desmentirlo de manera explícita.",
        "«Miren lo que dijo. Es gravísimo», sobre una declaración.",
    ),
    "neutra_informativa": Etiqueta(
        "Difusión neutra",
        "Lo difunde sin que se note una posición.",
        "«El comunicado completo, vía @agencia».",
    ),
    "ambigua": Etiqueta(
        "Ambigua",
        "No alcanza la evidencia para decidir, o falta el post citado.",
        "«Mmm», sobre un post que ya no está disponible.",
    ),
}

#: Qué hace quien cita con las emociones de lo citado.
AFECTO_CITADO: dict[str, Etiqueta] = {
    "asumidas": Etiqueta(
        "Las asume",
        "Hace propias las emociones de lo citado.",
        "Cita un festejo y agrega «¡Vamos, carajo!».",
    ),
    "semiotizadas": Etiqueta(
        "Las pone en escena",
        "Las muestra o las comenta sin sentirlas.",
        "Cita un festejo y agrega «Festejan con el país fundido».",
    ),
    "no_retomadas": Etiqueta(
        "No las retoma",
        "No dice ni muestra nada sobre ellas.",
        "Cita un festejo y sólo agrega la fecha del acto.",
    ),
}

#: Función de un hashtag en un post (etapa `hashtag_semiotics`).
HASHTAG: dict[str, Etiqueta] = {
    "topico": Etiqueta("Tema", "Indica de qué se habla, sin evaluarlo.", "#elecciones2027"),
    "afiliacion_consigna": Etiqueta(
        "Consigna", "Usarlo es sumarse a una causa o a un colectivo.", "#NiUnaMenos"
    ),
    "evaluativo": Etiqueta(
        "Evaluativo", "Nombra y valora a la vez.", "#tarifazo: dice que hubo aumentos y los condena"
    ),
    "ironico": Etiqueta(
        "Irónico", "Dice lo contrario de lo que parece.", "#GraciasPorTanto, en un reclamo"
    ),
    "campania": Etiqueta(
        "Campaña", "Lo impulsa una organización, un partido o una marca.", "#VotáAFulano"
    ),
    "mixto": Etiqueta(
        "Mixto",
        "Ninguna función reúne la mitad de los usos.",
        "Un hashtag que es consigna para unos y burla para otros.",
    ),
}

_OTRO = Etiqueta("Otro", "Ningún uso de la lista le corresponde.", "")

#: Uso de menciones, recursos gráficos y enlaces (etapa `tecno_usage`).
MENCION: dict[str, Etiqueta] = {
    "interpelar": Etiqueta(
        "Interpelar", "Se dirige a la cuenta para pedir o preguntar.", "«@ministerio ¿cuándo?»"
    ),
    "confrontar": Etiqueta(
        "Confrontar", "La ataca, la desafía o polemiza con ella.", "«@diputado, mentís de nuevo»"
    ),
    "exponer_escrachar": Etiqueta(
        "Exponer",
        "La señala ante los demás: habla de ella, no con ella.",
        "«Miren a @empresa despidiendo gente»",
    ),
    "citar_referir": Etiqueta(
        "Referir", "La nombra como fuente, autoridad o tema.", "«Según @indec, bajó»"
    ),
    "agradecer_reconocer": Etiqueta(
        "Agradecer", "Le agradece o la felicita.", "«Gracias @hospital por la atención»"
    ),
    "convocar": Etiqueta("Convocar", "La llama a sumarse.", "«@vecinos, nos vemos el jueves»"),
    "marcar_afiliacion": Etiqueta(
        "Mostrar pertenencia", "Exhibe que está de su lado.", "«Siempre con @club»"
    ),
    "otro": _OTRO,
}
GRAFICO: dict[str, Etiqueta] = {
    "enfasis": Etiqueta("Énfasis", "Refuerza una parte de lo dicho.", "«Es MUY tarde»"),
    "grito_indignacion": Etiqueta("Grito", "Enojo o protesta.", "«BASTA DE MENTIRAS»"),
    "celebracion": Etiqueta("Celebración", "Euforia o festejo.", "«¡¡¡GANAMOOOS!!!»"),
    "ironia_burla": Etiqueta("Burla", "Marca irónica o burlona.", "«Re PREOCUPADO está»"),
    "risa_complicidad": Etiqueta(
        "Risa cómplice", "Una risa que busca acuerdo.", "«jajaja no lo puedo creer»"
    ),
    "saturacion_expresiva": Etiqueta(
        "Saturación", "Desborde de expresión en todo el post.", "«NOOOO!!! QUÉ ES ESTOOO???»"
    ),
    "etiqueta_tematica": Etiqueta(
        "Rótulo", "Nombra el tema o la urgencia de lo que sigue.", "«URGENTE: corte en la ruta»"
    ),
    "reticencia_sugerencia": Etiqueta(
        "Reticencia", "Suspende la frase para insinuar.", "«Y después se sorprenden…»"
    ),
    "incredulidad_asombro": Etiqueta(
        "Asombro", "No puede creer lo que lee, sin atacar a nadie.", "«¿¿¿QUÉ???»"
    ),
    "marca_identitaria": Etiqueta(
        "Firma", "Una fórmula gráfica que la cuenta repite siempre.", "«▶︎ » al inicio de cada post"
    ),
    "otro": _OTRO,
}
ENLACE: dict[str, Etiqueta] = {
    "fuente_prueba": Etiqueta(
        "Prueba", "Respalda lo dicho con una nota, un dato o un documento.", "«Acá está el decreto»"
    ),
    "autopromocion": Etiqueta(
        "Contenido propio", "Lleva a algo de la misma cuenta.", "«Nuevo episodio en mi canal»"
    ),
    "convocatoria_accion": Etiqueta(
        "Llamado a la acción", "Pide firmar, donar, inscribirse o asistir.", "«Firmá acá»"
    ),
    "enlace_tematico": Etiqueta(
        "Ampliación", "Suma algo sobre el tema, sin otra función.", "«Para leer más»"
    ),
    "otro": _OTRO,
}

#: Etiquetas de cada tipo de marca. Los emojis no tienen: llevan una emoción.
POR_MARCA: dict[str, dict[str, Etiqueta]] = {
    "hashtag": HASHTAG,
    "mencion": MENCION,
    "tecnografismo": GRAFICO,
    "url": ENLACE,
}


def nombre(etiquetas: dict[str, Etiqueta], valor: object) -> str:
    """Nombre visible; si el modelo propuso una etiqueta nueva, la deja legible."""
    if valor in etiquetas:
        return etiquetas[str(valor)].nombre
    return str(valor or "").replace("_", " ").capitalize()
