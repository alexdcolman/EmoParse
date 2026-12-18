# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.paginas
#
#  Mapa del tablero: secciones, páginas y la pregunta que responde cada una.
#
#  Es la única declaración de qué vistas existen. La portada, el menú y las
#  direcciones salen de acá. Cada página nombra las funciones que la dibujan y
#  se importan recién al abrirla. Una página en preparación explica qué va a
#  mostrar y cómo resolverlo mientras tanto; nunca muestra datos inventados.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path


@dataclass(frozen=True)
class Parte:
    """Una función que dibuja contenido y los datos de contexto que recibe."""

    destino: str
    etiqueta: str = ""
    datos: tuple[str, ...] = ("vista",)

    def cargar(self) -> Callable[..., None]:
        modulo, funcion = self.destino.split(":")
        return getattr(import_module(f"emoparse.app.components.{modulo}"), funcion)


@dataclass(frozen=True)
class Pagina:
    """Una vista del tablero.

    `recorte` indica si usa los textos elegidos; si es falso, trabaja sobre la
    corrida completa. `encabezado` reemplaza al título fuera del menú cuando el
    título solo no se entiende. `requiere` limita la página a corridas con ese material.
    `va_a_mostrar` y `mientras_tanto` sólo corresponden a las que están en
    preparación, que no tienen partes.
    """

    id: str
    seccion: str
    titulo: str
    lectura: str
    partes: tuple[Parte, ...] = ()
    pregunta: str = ""
    recorte: bool = True
    motivo_completo: str = ""
    requiere: str = ""
    foria: bool = False
    encabezado: str = ""
    va_a_mostrar: str = ""
    mientras_tanto: str = ""
    #: Etapas del análisis que producen lo que muestra, para llegar a sus prompts.
    etapas: tuple[str, ...] = ()

    @property
    def nombre(self) -> str:
        """Título completo, para cuando no se ve la sección a la que pertenece."""
        return self.encabezado or self.titulo

    @property
    def lista(self) -> bool:
        return bool(self.partes)


@dataclass(frozen=True)
class Contexto:
    """Corrida abierta: la original y la copia con los textos elegidos."""

    corridas: Path
    original: Path
    vista: Path
    posts: bool
    articulos: bool

    def admite(self, pagina: Pagina) -> bool:
        return not pagina.requiere or bool(getattr(self, pagina.requiere))


EMOCIONES = "Emociones"
POSICIONES = "Posicionamientos"
REDES = "Redes y circulación"
LEER = "Leer y buscar"
REVISAR = "Revisar"
INFORMES = "Informes"
TALLER = "Taller"
CORRIDA = "La corrida"

_ORIGINAL = ("original",)
#: La original sólo para nombrarla en una orden de terminal.
_CON_ORIGINAL = ("vista", "original")
_REVISION_COMPLETA = "Las correcciones se guardan sobre la corrida completa."

PAGINAS: tuple[Pagina, ...] = (
    # ── Emociones ────────────────────────────────────────────────────────────
    Pagina(
        "evolucion",
        EMOCIONES,
        "Evolución",
        "Lo eufórico sube y lo disfórico baja; cuanto más alta la barra, más intensidad. La línea "
        "muestra hacia dónde se inclina cada tramo.",
        (
            Parte("tab_evolucion:render", "Polos e intensidad"),
            Parte("tab_curva:render", "Emoción por emoción"),
            Parte("tab_investigacion:render_cuentas", "Por cuenta y semana"),
        ),
        "¿Cómo cambian las emociones a lo largo de un texto o del tiempo?",
        etapas=(
            "emotions",
            "characterizer",
        ),
    ),
    Pagina(
        "quien-siente-que",
        EMOCIONES,
        "Quién siente qué",
        "Cada fila es un actor y cada columna una emoción. Cuanto más oscura la celda, más "
        "peso tiene esa emoción en ese actor.",
        (
            Parte("tab_actores:render", "Actores y emociones"),
            Parte("tab_investigacion:render_referentes", "Quién siente y quién provoca"),
        ),
        "¿Quién siente qué, y quién se lo atribuye?",
        etapas=(
            "emotions",
            "characterizer",
            "normalize_emotions",
        ),
    ),
    Pagina(
        "perfiles",
        EMOCIONES,
        "Perfiles",
        "Compara la composición emocional de varios textos y cómo se distribuye en cada uno.",
        (Parte("tab_comparacion:render"),),
        "¿En qué se diferencian estos discursos, cuentas o secciones?",
        foria=True,
        etapas=(
            "emotions",
            "characterizer",
            "normalize_emotions",
        ),
    ),
    Pagina(
        "foria-intensidad",
        EMOCIONES,
        "Foria e intensidad",
        "Ubica a cada actor según si sus emociones son agradables o desagradables y qué tan "
        "intensas son.",
        (Parte("tab_actores:render_foria"),),
        etapas=("characterizer",),
    ),
    Pagina(
        "co-ocurrencias",
        EMOCIONES,
        "Co-ocurrencias",
        "Muestra qué emociones comparten una misma frase, post, hilo o hashtag.",
        (Parte("tab_correlacion:render"),),
        "¿Qué emociones aparecen juntas?",
        etapas=(
            "emotions",
            "normalize_emotions",
        ),
    ),
    # ── Posicionamientos ─────────────────────────────────────────────────────
    Pagina(
        "que-se-valora",
        POSICIONES,
        "Qué se valora",
        "Reúne qué se valora, a favor o en contra, quién lo hace y con qué palabras.",
        (Parte("tab_valoraciones:render", datos=_CON_ORIGINAL),),
        "¿Qué se valora, a favor o en contra, y quién lo hace?",
    ),
    Pagina(
        "objetos-definidos",
        POSICIONES,
        "Objetos definidos",
        "Orientación respecto de objetos que se fijaron antes de analizar. Lee una carpeta de "
        "resultados y permite revisarlos.",
        (Parte("tab_posicionamientos:render", datos=()),),
        recorte=False,
        motivo_completo="Los resultados se leen de una carpeta aparte.",
    ),
    Pagina(
        "coincidencias",
        POSICIONES,
        "Coincidencias y conflictos",
        "Relaciona a los actores que valoran los mismos objetos.",
        (Parte("tab_valoraciones:render_coincidencias", datos=_CON_ORIGINAL),),
        "¿Quiénes coinciden y quiénes se enfrentan?",
    ),
    Pagina(
        "emocion-posicion",
        POSICIONES,
        "Emoción y posición",
        "Cruza las emociones de cada unidad con lo que se valora en ella.",
        (Parte("tab_valoraciones:render_emocion", datos=_CON_ORIGINAL),),
        "¿Qué emociones acompañan a cada posición?",
    ),
    Pagina(
        "temas",
        POSICIONES,
        "Temas",
        "Temas que definís con palabras o frases, cruzados con las emociones.",
        (Parte("tab_investigacion:render_temas"),),
        "¿Qué temas están en juego?",
    ),
    # ── Redes y circulación ──────────────────────────────────────────────────
    Pagina(
        "redes",
        REDES,
        "Redes",
        "Cada punto es una cuenta, un post o una emoción, y cada línea, lo que los une. El color "
        "indica la comunidad.",
        (Parte("tab_red:render", datos=_CON_ORIGINAL),),
        "¿Quién se vincula con quién y qué comunidades se forman?",
    ),
    Pagina(
        "interacciones",
        REDES,
        "Interacciones",
        "Respuestas, citas y reposteos, con las emociones de los dos posts.",
        (Parte("tab_redes_interaccion:render"),),
        requiere="posts",
        etapas=(
            "emotions",
            "characterizer",
        ),
    ),
    Pagina(
        "hilos-citas",
        REDES,
        "Hilos y citas",
        "Cada conversación y cada cita. La barra de color indica la foria de cada post.",
        (
            Parte("tab_hilos:render", "Conversaciones"),
            Parte("tab_hilos:render_citas", "Citas y reposteos"),
            Parte("tab_corpus_citado:render", "Corpus citado", _CON_ORIGINAL),
        ),
        "¿Cómo circula un post y cómo lo reencuadra quien lo cita?",
        requiere="posts",
        foria=True,
        etapas=(
            "reframing",
            "emotions",
            "characterizer",
        ),
    ),
    Pagina(
        "hashtags",
        REDES,
        "Hashtags",
        "Cuánto se usa cada hashtag, con qué función y en qué entorno emocional.",
        (Parte("tab_hashtags:render"),),
        requiere="posts",
        foria=True,
        etapas=("hashtag_semiotics",),
    ),
    Pagina(
        "marcas-dispositivo",
        REDES,
        "Marcas del dispositivo",
        "Hashtags, menciones, enlaces, emojis y recursos gráficos, con el uso de cada uno.",
        (Parte("tab_tecno:render"),),
        "¿Qué hacen los hashtags, los emojis y los enlaces?",
        requiere="posts",
        etapas=(
            "hashtag_semiotics",
            "tecno_usage",
            "emoji_affect",
        ),
    ),
    Pagina(
        "texto-imagen",
        REDES,
        "Texto e imagen",
        "Analiza cada post junto con sus imágenes.",
        pregunta="¿Qué agregan las imágenes?",
        requiere="posts",
        va_a_mostrar="La imagen, su descripción, el texto con sus marcas y qué emociones cambian "
        "al considerar la imagen.",
        mientras_tanto="Si la corrida incluyó `vision_describe`, las descripciones se ven debajo "
        "de cada post en «Hilos y citas».",
    ),
    # ── Leer y buscar ────────────────────────────────────────────────────────
    Pagina(
        "buscar",
        LEER,
        "Buscar",
        "Encuentra una palabra, una frase, una emoción o un actor, con el texto alrededor.",
        (Parte("tab_busqueda:render"),),
        "¿Dónde aparece esta palabra, emoción o actor?",
    ),
    Pagina(
        "simulacros",
        LEER,
        "Simulacros",
        "Cada emoción reconstruida por completo: quién, ante qué, con qué mediación y evaluación.",
        (Parte("tab_simulacros:render"),),
        etapas=(
            "emotions",
            "characterizer",
            "actants",
        ),
    ),
    Pagina(
        "tabla",
        LEER,
        "Tabla",
        "Todos los datos, con filtros y exportación.",
        (
            Parte("tab_tabla:render", "Textos, unidades y emociones"),
            Parte("tab_investigacion:render_relaciones", "Relaciones emocionales"),
        ),
    ),
    Pagina(
        "concordancias",
        LEER,
        "Concordancias",
        "Todas las apariciones de una expresión, alineadas para comparar su entorno.",
        va_a_mostrar="Una línea por aparición, ordenable por las palabras de alrededor, y el "
        "vocabulario característico de cada grupo de textos.",
        mientras_tanto="«Buscar» muestra cada aparición con su contexto, sin alinearla.",
    ),
    # ── Revisar ──────────────────────────────────────────────────────────────
    Pagina(
        "revisar-emociones",
        REVISAR,
        "Emociones",
        "Los textos unidad por unidad, con sus emociones al lado para aceptar o corregir.",
        (
            Parte("tab_revision:render", "Revisar", _ORIGINAL),
            Parte("tab_estado:render_experienciadores", "Aplicar correcciones", _ORIGINAL),
        ),
        "¿Está bien lo que detectó el modelo?",
        recorte=False,
        motivo_completo=_REVISION_COMPLETA,
        encabezado="Revisar emociones",
        etapas=(
            "emotions",
            "characterizer",
            "actants",
            "judge",
        ),
    ),
    Pagina(
        "revisar-referentes",
        REVISAR,
        "Referentes",
        "Qué expresiones nombran a la misma persona, grupo o cosa.",
        (Parte("tab_referentes:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo=_REVISION_COMPLETA,
        encabezado="Revisar referentes",
        etapas=(
            "actors",
            "emotions",
            "modalidad",
            "semas",
        ),
    ),
    Pagina(
        "revisar-enunciacion",
        REVISAR,
        "Enunciación",
        "Quién habla en cada texto, a quién se dirige y con qué grupos se identifica.",
        (Parte("tab_enunciacion:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo=_REVISION_COMPLETA,
        encabezado="Revisar enunciación",
        etapas=(
            "enunciation",
            "metadata",
        ),
    ),
    Pagina(
        "revisar-deixis",
        REVISAR,
        "Deixis",
        "A quién refieren «yo», «nosotros» y «ustedes» en cada texto.",
        (Parte("tab_deixis:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo=_REVISION_COMPLETA,
        encabezado="Revisar deixis",
        etapas=(
            "deixis",
            "enunciation",
        ),
    ),
    Pagina(
        "revisar-posicionamientos",
        REVISAR,
        "Posicionamientos",
        "El texto con cada valoración marcada, para aceptar, corregir o rechazar.",
        (Parte("tab_revisar_posiciones:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo=_REVISION_COMPLETA,
        encabezado="Revisar posicionamientos",
    ),
    Pagina(
        "revisar-objetos",
        REVISAR,
        "Objetos",
        "Junta los objetos que nombran lo mismo con otras palabras y fija quiénes intervienen.",
        (Parte("tab_objetos:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo=_REVISION_COMPLETA,
        encabezado="Revisar objetos",
    ),
    Pagina(
        "revisar-voces",
        REVISAR,
        "Voces citadas",
        "Citas de artículos periodísticos y a quién corresponde cada una.",
        (Parte("tab_voces_periodismo:render"),),
        requiere="articulos",
    ),
    Pagina(
        "revisar-muestra",
        REVISAR,
        "Revisión de una muestra",
        "Sortea unidades, con y sin emociones, para que una o dos personas las revisen y comparen.",
        (Parte("tab_revision_transversal:render"),),
    ),
    # ── Informes ─────────────────────────────────────────────────────────────
    Pagina(
        "informes",
        INFORMES,
        "Informes",
        "Los resultados por escrito, con reglas y sin modelos. Cada cifra subrayada abre los textos "
        "que la sostienen.",
        (Parte("tab_informes:render", datos=_CON_ORIGINAL),),
        "¿Cómo cuento los resultados por escrito?",
    ),
    # ── Taller ───────────────────────────────────────────────────────────────
    Pagina(
        "comparar-modelos",
        TALLER,
        "Comparar modelos",
        "Dos o más corridas del mismo corpus: qué modelo usó cada una y en qué coinciden.",
        (Parte("tab_modelos:render", datos=("corridas", "original")),),
        "¿Qué modelo, prompt o versión conviene?",
        recorte=False,
        motivo_completo="La comparación usa corridas completas.",
    ),
    Pagina(
        "comparar-corridas",
        TALLER,
        "Comparar corridas",
        "Corridas de corpus o períodos distintos, con sus unidades y totales a la vista.",
        (Parte("tab_comparar_corridas:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo="La comparación usa corridas completas.",
    ),
    Pagina(
        "prompts-versiones",
        TALLER,
        "Prompts y versiones",
        "El texto exacto que usó cada etapa y qué cambió entre dos versiones.",
        (Parte("tab_prompts:render", datos=("original", "corridas")),),
        recorte=False,
        motivo_completo="Los prompts son los de la corrida entera.",
    ),
    Pagina(
        "edicion",
        TALLER,
        "Edición",
        "Cambia prompts, heurísticas u ontologías en una versión nueva y arma la orden para probarla "
        "en algunos textos. Nunca modifica una corrida hecha.",
        (Parte("tab_edicion:render", datos=_CON_ORIGINAL),),
        "¿Cómo mejoro lo que el modelo hace mal?",
    ),
    Pagina(
        "antes-despues",
        TALLER,
        "Antes y después",
        "Qué cambió al rehacer una etapa, unidad por unidad, para decidir si la versión nueva "
        "conviene.",
        (Parte("tab_cambios:render", datos=("original", "corridas")),),
        recorte=False,
        motivo_completo="Compara todos los textos que se rehicieron.",
    ),
    # ── La corrida ───────────────────────────────────────────────────────────
    Pagina(
        "estado",
        CORRIDA,
        "Estado",
        "Qué etapas se completaron, cuáles fallaron y con qué versiones.",
        (Parte("tab_estado:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo="El estado es el de la corrida entera.",
    ),
    Pagina(
        "cobertura",
        CORRIDA,
        "Cobertura y alertas",
        "Cuántas unidades tienen emociones y cuáles objetó el juez automático. Una alerta es "
        "un aviso para revisar, no un error confirmado.",
        (Parte("tab_investigacion:render_cobertura"),),
        etapas=(
            "emotions",
            "judge",
        ),
    ),
    Pagina(
        "ejecutar",
        CORRIDA,
        "Ejecutar",
        "Arma el comando para correr o retomar un análisis.",
        (Parte("tab_ejecutar:render", datos=_ORIGINAL),),
        recorte=False,
        motivo_completo="Los comandos actúan sobre la corrida entera.",
    ),
    Pagina(
        "adquirir",
        CORRIDA,
        "Adquirir corpus",
        "Define qué posts o artículos reunir para un corpus nuevo.",
        (Parte("tab_adquirir:render", datos=()),),
        recorte=False,
        motivo_completo="No usa la corrida abierta.",
    ),
)

SECCIONES: tuple[str, ...] = tuple(dict.fromkeys(p.seccion for p in PAGINAS))

#: Grupos de la portada: reúne secciones afines bajo un mismo título.
PORTADA: tuple[tuple[str, tuple[str, ...]], ...] = (
    (EMOCIONES, (EMOCIONES,)),
    (POSICIONES, (POSICIONES,)),
    (REDES, (REDES,)),
    ("Textos y trabajo", (LEER, REVISAR, INFORMES, TALLER, CORRIDA)),
)


def de_seccion(seccion: str) -> tuple[Pagina, ...]:
    return tuple(p for p in PAGINAS if p.seccion == seccion)


def de_portada(secciones: tuple[str, ...]) -> tuple[Pagina, ...]:
    """Páginas que responden una pregunta de la portada."""
    return tuple(p for p in PAGINAS if p.seccion in secciones and p.pregunta)
