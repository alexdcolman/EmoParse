# Diccionario de conceptos

*Categorías de análisis del discurso en el pipeline de EmoParse*

---

Este diccionario reúne las categorías semiótico-discursivas que organizan el funcionamiento de *EmoParse*. No es un glosario técnico del *software* ni una exposición del marco teórico, sino una pieza pensada para que quien lea una salida del sistema —identificación de un experienciador, una foria, un tipo de configuración— pueda recuperar de dónde viene esa categoría, qué nombra y bajo qué forma la volví computable.

Cada entrada tiene tres componentes: **procedencia** (la tradición de la que retomo el concepto), **sentido** (qué designa dentro del enfoque de *EmoParse*) y **operacionalización** (cómo esa noción se convierte en un campo, un valor de un conjunto cerrado o una etapa del *pipeline*). Las secciones siguen el recorrido de un discurso por el sistema: las nociones que fundan el enfoque, la escena enunciativa, los actores y sus marcas, la detección de la emoción, su caracterización, su configuración actancial y relacional, las categorías del discurso nativo digital y el posicionamiento.

Cuando una entrada dice que un campo toma "uno de estos valores", se trata de una restricción que el sistema impone durante la generación del modelo de lenguaje, no de una recomendación. El conjunto de valores válidos está declarado de antemano y el modelo no puede devolver nada fuera de él. Así, la grilla categorial con la que el sistema lee permanece explícita, versionada y discutible, en lugar de quedar sedimentada de manera implícita, como en un clasificador entrenado.

---

## 1. Núcleo conceptual

### Emoción discursiva

La unidad de trabajo de todo el proyecto, y el concepto del que dependen los demás. Se distingue de la *emoción psíquica* —el estado corporal, afectivo o neurobiológico de un individuo—, cuya materialidad *EmoParse* no aborda ni pretende alcanzar. La emoción discursiva no nombra esa interioridad ni una expresión que la traduciría: nombra el *efecto* que se produce cuando una configuración de marcas, realizada en un discurso, es reconocida —por un sistema receptor situado en posición de observación— como portadora de una cierta cualificación afectiva. Si en un texto leo "el Papa está enojado", asigno una emoción ("enojo") a un actor ("el Papa"); esa asignación es una traducción metadiscursiva que opera sobre marcas observables. Cuando un modelo de lenguaje identifica una emoción en un texto, hace exactamente eso, y su salida es, en sentido estricto, una emoción discursiva, no un hallazgo sobre el estado mental de nadie. Toda la arquitectura del sistema se sostiene en esta distinción: lo que *EmoParse* produce son hipótesis de reconocimiento sobre configuraciones de formas, nunca mediciones de estados internos.

### Efecto de sentido

Procede de la semiótica de Eliseo Verón (2013) y, en específico, de la articulación entre la lingüística de Antoine Culioli y la filosofía de la individuación de Gilbert Simondon que desarrollé en otro lado (Colman, 2023, 2024a). El sentido de una forma no es un contenido que ella transporte, sino el conjunto de transformaciones que esa forma produce al ser reconocida por estructuras de recepción dentro de un sistema psicosocial. Dicho de otro modo: una configuración de marcas no *tiene* un sentido, sino que *produce efectos* cuando alguien —una mente, un colectivo, un dispositivo— la reconoce, y el sentido son esos efectos. Para *EmoParse* esto tiene una consecuencia directa: la emoción discursiva es un efecto de sentido de tipo afectivo, y por eso su análisis no puede reducirse al rastreo de palabras aisladas, sino que exige reconstruir en qué condiciones y ante qué sistema de recepción una configuración puede sostener un reconocimiento afectivo.

### Forma, marca, configuración

El triple andamiaje material sobre el que se apoya todo lo demás, retomado de Culioli (2010) y de la tradición de la teoría de las operaciones enunciativas. Una *forma* es una cualificación discernible: algo susceptible de ser reconocido como tal en un instante dado (Franckel y Lebaud, 2006). Una *marca* es una señal observable —léxica, morfosintáctica, prosódica, tecnográfica— inscripta siempre en un soporte material. Una *configuración* es el modo en que esas marcas aparecen organizadas. El principio operativo que de acá se desprende, y que atraviesa el diseño del sistema, es que lo único a lo que un sistema receptor accede son formas, nunca procesos psíquicos: todo lo que se diga sobre esos procesos es una hipótesis construida a partir de las formas reconocidas. En el sistema, esta noción se materializa en el modelo de datos: cada emoción, cada actor y cada atribución viene acompañada de la *marca* literal del texto que la habilita.

### Localizador

Un término que uso para nombrar la relación entre una marca y la emoción discursiva que sostiene, sin confundir una con otra. Las marcas que el análisis identifica —léxico afectivo, construcciones modales, patrones sintácticos, categorías con carga axiológica— no *son* la emoción: la *localizan*, en la medida en que, al ser reconocidas por un receptor, dan lugar a un efecto de sentido afectivamente cualificado. La distinción importa porque fija qué puede aspirar a *detectar* un sistema automatizado (marcas, configuraciones) y qué solo puede *reconstruir* de modo metadiscursivo a partir de ellas (la emoción). Operativamente, cada emoción detectada guarda el sintagma o el ítem léxico que la localiza, de manera que la hipótesis del sistema queda siempre anclada a una evidencia textual verificable.

### Cualificación afectiva

El criterio de contenido mínimo que vuelve "afectiva" una cualificación, y no otra cosa. Una cualificación es afectiva cuando se articula alrededor de la atribución, a un actor, de un proceso de valoración y de modulación de su relación con un entorno, aun cuando el objeto de esa valoración quede implícito. No se postula ese proceso como sustancia interna del actor: se lo trata como un *referente* que el reconocimiento atribuye y que, en esa misma operación, pasa a integrar el efecto de sentido. Esta definición es deliberadamente económica —cubre tensiones, valoraciones y disposiciones sin comprometerse con ninguna teoría psicológica particular de la emoción— porque el sistema necesita un umbral claro para decidir cuándo una configuración de marcas cuenta como emocional y cuándo no.

### Medio

El conjunto de condiciones materiales, cognitivas y sociales que sostienen el funcionamiento de un discurso, es decir, los procesos por los que se produce y se reconoce. La noción viene de Simondon (2015): una forma solo produce un proceso de información —de adquisición de forma— cuando encuentra un medio en estado metaestable, capaz de ser reorganizado por su aparición. El medio no es un canal por el que un efecto se transmite, sino un componente de la producción de ese efecto; e incluye el sistema receptor que opera el reconocimiento. De ahí se sigue algo central para la evaluación del sistema: como el medio integra el efecto, la divergencia entre lecturas de un mismo texto no es ruido alrededor de un valor verdadero, sino un rasgo del fenómeno. Un mismo enunciado —"acaban de matar al presidente"— habilita un haz de cualificaciones afectivas cuya actualización depende del medio en que circula.

### Reconocimiento

Un dominio específico de los efectos del discurso, deudor de Verón (2013). Refiere a las operaciones —generalmente cognitivas— de puesta en relación entre marcas discursivas y producción de efectos de sentido, que se traducen en textos y comportamientos nuevos. La emoción discursiva vive del lado del reconocimiento: es el reconocimiento, por parte de un sistema receptor, de que cierta configuración de marcas porta una cualificación afectiva. Esto ubica al analista —y al modelo de lenguaje— no como observadores neutrales de una emoción presente en el texto, sino como sistemas de recepción que producen el efecto que dicen detectar. El sistema hace suya esta condición al tratar cada salida como una hipótesis de reconocimiento situada, y no como un dato sobre un objeto independiente del observador.

### Los tres niveles de los procesos discursivos

Una distinción analítica que uso para delimitar qué es accesible al análisis computacional y qué no. El **Nivel 1** son las operaciones de producción: los procesos cognitivos, sociales y culturales implicados en la génesis de un discurso, que un observador no ve directamente y solo puede inferir de modo parcial e hipotético. El **Nivel 2** son las configuraciones materiales: textos, enunciados, marcas observables; el ángulo desde el que las superficies discursivas quedan disponibles para el análisis. El **Nivel 3** son los efectos: las reorganizaciones cognitivas, afectivas, sociales y técnicas que esas configuraciones producen al ser reconocidas. Niveles 2 y 3 son dos cortes sobre un mismo movimiento, no dos momentos sucesivos. *EmoParse* opera sobre el Nivel 2 y, a partir de él, formula hipótesis sobre el Nivel 3; no accede al Nivel 1 ni a los estados psíquicos de los actores, y no postula ese acceso.

### Simulacro de emoción

La unidad analítica central del sistema, y la que le da su arquitectura. Articula el *simulacro pasional* de Greimas y Fontanille (1994) con el *enunciado de emoción* de Plantin (2014), en la elaboración que propuse en mi tesis doctoral (Colman, 2024a). No es una configuración presente en el texto, sino *la forma esquemática que adquiere la reconstrucción metadiscursiva de una emoción discursiva* cuando la efectúa un sistema receptor, humano o computacional. Tiene la forma de un esquema de posiciones articuladas: un experienciador, una categoría emocional ligada a un proceso afectivo, fuentes o desencadenantes, mediadores, verificadores, operadores de transformación y un repertorio de marcas que funcionan como sus localizadores. Su doble cara —reconstrucción de un efecto, por un lado; esquema de posiciones, por otro— es lo que lo vuelve preferible a una etiqueta categorial o a un par valencia/intensidad: respeta la asimetría entre forma y emoción, y, al mismo tiempo, ofrece una estructura interna que admite ser instrumentada como un conjunto de tareas diferenciadas. Cada posición del simulacro puede interrogarse por separado, con sus propias instrucciones, evidencias y criterios de validación; el *pipeline* es, precisamente, la traducción operativa de ese esquema.

### Modo de semiotización

Retomo el término de Raphaël Micheli (2013). "Semiotizar" una emoción no implica ni expresarla ni comunicar un estado interno: designa cualquier operación por la que un discurso pone en juego recursos para dar forma significativa a una emoción, sin presuponer que alguien la esté sintiendo. La noción permite mantener separado lo que se experimenta de lo que se significa, y por eso habilita el tratamiento, en un mismo marco, de diversos fenómenos emocionales en el discurso. En *EmoParse*, el modo de semiotización toma tres valores —**dicha**, **mostrada** y **sostenida**— siguiendo la distinción de Micheli entre emociones nombradas, expresadas por indicios y sostenidas por la descripción de una situación. Este campo no lo infiere el modelo de manera directa: se deriva de forma determinista del *tipo de configuración* (ver más abajo), lo que garantiza que la relación entre uno y otro sea siempre coherente y auditable.

---

## 2. La escena enunciativa

*(Etapa `enunciation`. Opera sobre el discurso completo y produce el contexto que las etapas posteriores usan para desambiguar a quién se atribuye cada emoción.)*

### Enunciador

Una posición actancial del eje de la comunicación: la posición identificable con el "yo" del discurso, correspondiente a quien enuncia. Su especificación figurativa depende del tipo y el género de discurso —en un discurso argumentativo oral puede figurar como "orador", en un cuento como "narrador"—. No se confunde con el autor empírico ni, en el caso del discurso nativo digital, con el identificador técnico de la cuenta. El sistema lo identifica, y, si es implícito pero deducible, lo infiere y lo declara como inferencia; cuando es del todo indeterminable, devuelve "no identificado" antes que forzar una atribución.

### Enunciatario(s)

La contraparte del enunciador: la posición identificable con el "tú", correspondiente a quien se dirige el enunciado. Puede haber varios. En el discurso político, retomo de Verón (1983) el fenómeno de **multidestinación**: un mismo discurso se dirige simultáneamente a destinatarios distintos con estatutos distintos. De ahí los tres roles del género `discurso_presidencial` —**prodestinatario** (aquel que comparte las creencias del enunciador, destinatario del refuerzo), **paradestinatario** (aquel indeciso al que se busca persuadir) y **contradestinatario** (el adversario, destinatario de la polémica)—. El rol es siempre un valor de la lista cerrada que declara el género; el sistema no puede devolver un rol que ese género no habilite. A cada enunciatario, además, se le asigna un actor concreto (una persona, un colectivo, una institución), nunca la etiqueta del rol.

En el género digital, la tipología de destinatarios se afina según el *tipo de tuit* —político, periodístico-informativo, institucional, humorístico, personal-cotidiano o promocional—, cada uno con su propio conjunto cerrado de roles, fundado en la tradición que mejor da cuenta de esa clase de discurso: la multidestinación veroniana para el político, el contrato mediático y la instancia-blanco/instancia-público para el periodístico, la pluralidad de públicos para el institucional, y así con los demás. A esos roles específicos se suman dos categorías *transversales*, presentes en cualquier tuit por ser propiedades del dispositivo antes que del tipo discursivo: la **audiencia ambiente** (el público difuso e imaginado que el colapso de contextos vuelve inevitable, en la línea de la *audiencia en red* y la *afiliación ambiente*: Marwick y Boyd, 2011; Zappavigna, 2011) y el **destinatario mencionado** (el `@`-destinatario explícito). La fundamentación completa de cada tipología, con su anclaje teórico y su cruce entre género y tipo de discurso, está en [la tipología de destinatarios por tipo de tuit](https://github.com/alexdcolman/EmoParse/blob/main/docs/other/tipologia_destinatarios_tuits_fundamentacion.md).

### Auditorio

Retomo la categoría de la tradición retórica. Aquí, el auditorio se identifica con el destinatario *directo*: el público concreto presente en la situación de enunciación, quienes efectivamente escuchan o leen. Se distingue de los enunciatarios, que son posiciones de destinación y no público efectivo: el contradestinatario, por ejemplo, rara vez está en el auditorio, y un mismo auditorio puede reunir a varios tipos de enunciatario a la vez. La distinción importa porque, sin un auditorio identificado, un deíctico como "ustedes" no tiene a quién remitir. Por eso el auditorio es uno de los insumos de la resolución de la deixis.

### Colectivos de identificación

Tomo la noción del análisis del discurso político de Verón (1983). Un colectivo de identificación es la entidad colectiva con la que el enunciador se identifica o a la que adscribe —"nosotros los peronistas"—, y no aquella a la que se dirige. Un colectivo del que se *habla* ("el Estado argentino") o un tema etiquetado ("#Milei") no son colectivos de identificación, salvo que el enunciador se inscriba explícitamente en ellos. Como el auditorio, los colectivos son un insumo de la deixis: sin ellos, un "nosotros" no tiene referente concreto. A cada colectivo el sistema le asigna una *clase*, tomada del conjunto válido para el tipo de discurso.

### Deixis (resolución deíctica)

*(Etapa `deixis`, opcional.)* La deixis es el conjunto de marcas —pronombres, posesivos, morfología verbal de primera y segunda persona: "yo", "nosotros", "ustedes", "veamos"— que refieren a un referente sin nombrarlo, por lo que la correferencia léxica no puede resolverlas: un "nosotros" no comparte forma con "argentinos" ni con "Javier Milei". A partir del enunciador, el auditorio y los colectivos ya identificados, esta etapa asigna cada marca deíctica a uno o varios referentes concretos del discurso. La asignación puede ser múltiple —"nuestro equipo" puede remitir a la vez al enunciador y a su colectivo de identificación—.

---

## 3. Actores, marcas y referentes

*(Etapas `actors`, `explode_emotions`, la correferencia determinista, `modalidad` y `semas`.)*

### Actor discursivo

Un efecto de sentido, generalmente localizado en una unidad léxica nominal, que se presenta en el discurso como figura autónoma del universo semiótico (*cf.* Greimas y Courtés, 2006). Incluye personas ("el presidente"), colectivos ("los trabajadores") e instituciones ("la Corte Suprema"), pero también actores inferibles a partir de unidades que no los nombran de forma explícita, por ejemplo, una nominalización deverbal ("la represión" → "los represores") o un sintagma que permite deducirlos. Los actores válidos como posibles experienciadores de emoción se definen por sus rasgos semánticos en las ontologías, que son editables. Quien analice discursos de otro tipo —literatura fantástica, por ejemplo— puede habilitar actores con rasgos distintos ('animal', 'deidad', 'espacio') sin tocar el código.

### Marca / mención

Una *mención* es una marca en su lugar: una expresión situada en un discurso y una unidad ("Javier Milei", "ellos", "la casta", "tomamos"), registrada con independencia de la función que cumpla. Las funciones actanciales —actor, experienciador, fuente— viven aparte, de modo que una misma marca puede ser a la vez actor y experienciador sin duplicarse.

### Referente canónico y correferencia

El *referente canónico* es la unidad bajo la cual el sistema agrupa las distintas marcas que, en una lectura, se reconocen como remitiendo a lo mismo ("el presidente", "Milei", "el jefe de Estado"). Se trata de un objeto de discurso construido por el análisis. Su construcción es automática y determinista y se apoya en cuatro procedimientos: correferencia léxica conservadora, la inferencia dominante que el propio modelo produjo al detectar el actor, la resolución de la deixis de primera persona hacia el enunciador, y la coincidencia con una base de referentes ya conocidos. La regla de agrupamiento es deliberadamente cautelosa, ya que es preferible que el sistema deje casi-duplicados sin unir, para que un revisor los resuelva, antes que fusione dos referentes distintos y borre una distinción que el corpus sostenía.

### Modalidad referencial

*(Etapa `modalidad`, opcional.)* Clasifica *cómo* una marca sostiene cada vínculo con un referente; la unidad es la arista `marca ↔ referente`, no la marca aislada. Tiene cuatro valores. La **designación** nombra o categoriza directamente al referente. La **referencia gramatical** lo recupera por pronombre, posesivo, clítico, concordancia o flexión sin nombrarlo. La **predicación** corresponde cuando una construcción verbal finita o no finita construye como referente un evento, proceso o estado; no se aplica por ese solo hecho a sus agentes o participantes. La **identificación inferencial** identifica al referente por evidencia semántica o discursiva suficientemente sostenida, como una actitud, acción, rol o relación causal. Si ninguna modalidad sostiene legítimamente la arista, `modalidad` queda nula y el vínculo se marca para revisión upstream; esa revisión no constituye una quinta modalidad.

### Naturaleza del referente

Una dimensión semántica del referente canónico, resuelta por la etapa `semas` y no por `modalidad`. La columna histórica `naturaleza` puede seguir presente en bases anteriores por compatibilidad, pero el contrato nuevo de modalidad no la clasifica. En `semas`, la naturaleza se interpreta junto con las demás dimensiones que correspondan a la clase del referente.

### Sema

Un rasgo semántico distintivo, en el sentido de la semántica estructural de Greimas (1971). *(Etapa `semas`.)* La etapa clasifica un conjunto de rasgos semánticos que, en la implementación actual, se persisten a nivel de cada referente según un vocabulario curado y organizado en dimensiones. La primera decisión es la **clase** –*actor* (figura autónoma), *circunstante* (aquello que rodea a un actor sin ser autónomo) o *cualidad* (un predicado que califica otra cosa)–, y de ella dependen las dimensiones específicas: para los actores se clasifican naturaleza, individuación y temporalidad; para los circunstantes, su naturaleza circunstancial; para las cualidades, su tipo. Además pueden asignarse, cuando corresponde, animación, figuratividad, especificidad y concreción. La temporalidad de los actores es histórica y no gramatical: un referente puede estar narrado en pretérito y seguir vigente en la actualidad. Los roles enunciativos, narrativos, de fuente y actanciales quedan deliberadamente fuera de `semas` porque son contextuales y no propiedades globales del referente. Esta organización describe el modelo de datos vigente y no presupone que toda dimensión persistida aquí sea necesariamente intrínseca en sentido ontológico. En persistencia, cada rasgo conserva explícitamente `canonical_id`, `dimension` y `sema`, evitando confundir valores iguales que pertenezcan a dimensiones distintas. Como en todo el sistema, el vocabulario de semas vive en una ontología editable, lo que permite ajustar la grilla al corpus bajo estudio.

---

## 4. La emoción detectada

*(Etapa `emotions`. Es el punto donde el sistema realiza la operación central del proyecto: reconocer configuraciones de marcas como portadoras de una cualificación afectiva. La primera lectura se hace unidad por unidad —frase, párrafo o post según el género— para impedir que el modelo arrastre emociones desde una unidad anterior.)*

### Experienciador

El sujeto que vive o padece la emoción; la posición que ocupa el actor al que se atribuye el proceso afectivo. Retomo la categoría de Plantin (2014), donde el experienciador es una de las funciones del enunciado de emoción. En la salida del sistema se registran dos cosas distintas: el experienciador como referente concreto inferido (`exp`: "el presidente", "los manifestantes") y su *marca* literal en la unidad (`expm`: el sintagma o el verbo que lo identifica, "nosotros", "tienen miedo").

### Fuente / desencadenante

El actor, evento o circunstante que *origina* la emoción en el experienciador. Retomo también acá la función de Plantin (2014). La distingo con cuidado del mediador (que vehiculiza la emoción) y del operador (que interviene sobre ella): la fuente la *desencadena*. Como el experienciador, se registra en dos campos: la fuente como referente inferido (`fue`) y su marca literal, contigua y breve, copiada del texto (`fuem`). Cuando no es determinable, el sistema devuelve "no identificado" antes que fabricar un origen.

### Categoría emocional y normalización

El núcleo semiótico de la experiencia: el tipo de emoción, expresado como sustantivo ("tristeza", "indignación", "esperanza"). El sistema lo detecta con vocabulario abierto —no lo constriñe a una taxonomía cerrada de emociones básicas, decisión que separa a *EmoParse* de los enfoques categoriales clásicos— y luego, en una etapa aparte (`normalize_emotions`), le asigna un nombre *canónico* tomado de las ontologías, de modo que variantes equivalentes ("bronca", "enojo", "ira") puedan agruparse en el análisis agregado sin perder el registro de la forma original. La equivalencia entre variantes vive en un diccionario editable.

### Tipo de configuración

*(Campo `conf`.)* La categoría clasifica una emoción según el tipo de configuración discursiva que la sostiene. Son ocho, y responden a la pregunta de *cómo* la unidad porta la emoción:

1. emociones sostenidas en **sustantivos** ("la tristeza de Mara" → tristeza);
2. emociones sostenidas en **adjetivos** ("los testigos estaban nerviosos" → nervios);
3. emociones sostenidas en **verbos psicológicos** ("los manifestantes se enojaron" → enojo);
4. emociones sostenidas en **indicadores cognitivos** ("totalmente concentrado en resolver el problema" → preocupación);
5. emociones sostenidas en **indicadores de comportamiento** ("evitó el contacto visual" → miedo, vergüenza);
6. emociones sostenidas en **indicadores axiológicos** ("una medida injusta y arbitraria" → rechazo, indignación);
7. emociones sostenidas en **formateos descriptivo-narrativos** ("los policías irrumpieron a la madrugada en el edificio" → temor u otras, según el contexto narrativo);
8. emociones sostenidas en la **transposición de una situación de reconocimiento potencial** que induce una emoción al enunciatario ("resulta evidente la gravedad del contexto" → preocupación inducida).

Por un lado, esta categoría obliga al modelo a justificar la emoción por su sostén formal concreto, y no por una impresión global. Por otro, de ella se deriva de forma determinista el *modo de semiotización*: las configuraciones (1)–(3) dan una emoción **dicha**; las (4)–(6), una emoción **mostrada**; las (7) y (8), una emoción **sostenida**. Es el mecanismo que garantiza que forma de sostén y modo de semiotización nunca se contradigan.

### Estatuto de realización de la emoción

*(Campo `estatuto_realizacion`, producido por `emotions` y compartido por `emotions_pass2`.)* Clasificación **operativa**, no traducción literal de los modos de existencia semiótica de Fontanille y Zilberberg. Responde exclusivamente a cómo el discurso presenta la realización de la emoción, sin afirmar que un sujeto empírico la haya experimentado.

- **`realizada`**: el discurso la presenta como experimentada por alguien, por expresión directa o inferencia sustentada; también si la atribuye a terceros.
- **`no_realizada`**: el discurso no la presenta como experimentada; por ejemplo, la propone como efecto buscado o la niega expresamente. No significa «nunca ocurrirá».
- **`disposicional`**: se presenta como tendencia, disposición o competencia afectiva, no como un episodio concreto.
- **`indeterminada`**: el texto no permite decidir sin forzar la lectura.

Esta variable no representa el tiempo histórico de la emoción ni su carácter hipotético. La **temporalidad** y el **tipo de atribución** siguen en `characterizer`, que añade la marca booleana **`hipotetica`** cuando la realización de la emoción está planteada como conjetura o condición. Una emoción futura no es por eso hipotética; un deseo manifiestamente expresado puede tener un objeto futuro o incierto.

Los datos anteriores se conservan en la columna histórica `modo_existencia` y **no se convierten automáticamente** a las categorías nuevas. En análisis agregados no se deben sumar valores históricos y nuevos como si fueran equivalentes.

---

## 5. La caracterización de la emoción

*(Etapa `characterizer`. Descompone cada emoción ya detectada en un conjunto de dimensiones, cada una con su propia justificación textual. Cada dimensión traduce un componente del simulacro de emoción en una variable con su criterio de extracción.)*

### Foria

*(Campo `foria`.)* El término —sustituto del griego *thymós*— fue introducido en la semiótica greimasiana para articular la tensión entre los polos de euforia y disforia (Greimas y Fontanille, 1994). Designa la atracción o repulsión de base del sujeto respecto de los objetos de valor: la **euforia** es el movimiento de acercamiento (alegría, esperanza, orgullo); la **disforia**, el de alejamiento (miedo, tristeza, indignación). A los dos polos clásicos se suman dos valores que permiten capturar configuraciones de mayor complejidad: la **ambiforia** (coexistencia simultánea de atracción y repulsión, como en una nostalgia agridulce) y la **aforia** (ausencia o neutralización de la tensión fórica). Un quinto valor, **indeterminado**, cubre los casos en que la valencia no es deducible. La foria es una de las dimensiones de alto acuerdo del sistema —próxima a lo constatable—, y por eso conserva su valor como criterio de evaluación por comparación con una referencia.

### Dominancia

*(Campo `dominancia`.)* El registro principal en el que la emoción se manifiesta discursivamente. Toma tres valores: **corporal** (somática, visceral, sensorial), **cognoscitiva** (mental, evaluativa, racionalizada) y **mixta** (ambos registros activos en proporción comparable). No es una afirmación sobre la fisiología del experienciador, sino sobre el tipo de marcas por las que la emoción se hace reconocible en el texto.

### Intensidad

*(Campo `intensidad`.)* El nivel de energía o activación afectiva que la emoción presenta en la unidad. Toma los valores **alta** (manifiesta, dominante), **baja** (tenue, en segundo plano) y **neutra_ambivalente** (imposible de calificar entre una y otra).

### Duración

*(Campo `duracion`.)* La extensión temporal del estado emocional en el discurso, distinta tanto del aspecto como de la temporalidad histórica. Toma tres valores: **instantánea** (emoción puntual, que aparece y se disuelve en el fragmento: una exclamación, una reacción inmediata), **durable** (una pasión que se extiende a lo largo del enunciado sin estabilizarse) y **permanente** (un sentimiento-rasgo estable del experienciador, constitutivo de su identidad afectiva, sin límite temporal definido).

### Tipo de atribución

*(Campo `tipo_atribucion`.)* Retomo las categorías de Plantin (2014): define quién atribuye la emoción al experienciador y bajo qué condiciones. Toma tres valores, pero con un criterio estricto: la **auto_atribución** (el propio experienciador se atribuye la emoción en primera persona) y la **hetero_atribución** (otro actor se la atribuye a un tercero) exigen dos condiciones simultáneas —que la emoción esté explicitada mediante un término del campo léxico de la emoción, y que se atribuya sintácticamente a un actor—. Si falta cualquiera de las dos, el valor es **sin_atribución**, que es el caso por defecto: la emoción se infiere de la situación, de una valoración, de un adverbio modal o del comportamiento, pero nadie la enuncia como término emocional atribuido a alguien.

### Temporalidad histórica

*(Campo `temporalidad`.)* El locus temporal *histórico* de la emoción respecto de la situación de enunciación —pensado en términos estrictos, no de aspecto ni de duración—. Toma cinco valores: **contemporánea** (del presente de la enunciación; incluye la emoción proyectada sobre el auditorio que escucha el discurso, aunque sea futura para él), **pasado_histórico** (el terror de las víctimas de un genocidio ya ocurrido), **futuro_histórico** (situada en un porvenir histórico, distinta de la del auditorio presente), **atemporal** (gnómica, un rasgo sin anclaje temporal) e **indeterminada**. Los factores de temporalidad y aspecto se retoman de la propuesta de Fabbri (2001) sobre los simulacros pasionales.

### Aspecto

*(Campo `aspecto`.)* El aspecto gramatical de la predicación emocional: cómo se presenta el desarrollo interno del estado, no cuándo ocurre. Toma seis valores —**perfectivo** (completado, visto como un todo cerrado), **imperfectivo** (en curso o habitual, sin foco en los límites), **ingresivo** (foco en el inicio), **terminativo** (foco en el cese), **iterativo** (repetido) y **no_marcado**—. Como la temporalidad, procede de la caracterización de la pasión de Fabbri (2001), y capta la dimensión aspectual con la que una configuración semiótica organiza el devenir de un estado afectivo.

---

## 6. La configuración actancial

*(Etapa `actants`, opcional. Es el punto donde el sistema sale del registro de la sola detección para entrar en el de la caracterización relacional: ubicar cada emoción dentro del entramado de operaciones que la sostienen, la evalúan y eventualmente la modifican. El análisis se hace emoción por emoción, porque una misma frase puede sostener varias emociones con configuraciones relacionales distintas. Cada componente puede estar presente o ausente, y cada uno se configura de forma independiente.)*

### Mediador

Aquello que *vehiculiza* la emoción entre su origen (la fuente) y quien la siente (el experienciador). La noción retoma una posición del esquema actancial del simulacro y proviene, más específicamente, del enfoque de Plantin (2014) sobre el enunciado de emoción, y también de la propuesta teórica de Latour (2008), que adapté para pensar la mediación emocional de artefactos, textos y espacios (Colman, 2024a). El mediador puede ser el propio discurso del orador, una voz citada, un documento, un objeto, un espacio o una acción. Cuando la emoción se vincula con su origen sin intermediario, el mediador se marca como ausente. Se lo distingue de la fuente con cuidado: la fuente *origina*, el mediador *transporta*.

### Verificadores

Operaciones del discurso que *evalúan* la emoción. El término se toma de Berrendonner (1982). *EmoParse* distingue dos, porque el discurso produce sobre las emociones juicios de naturaleza diferente. El **verificador normativo** evalúa la adecuación de la emoción a una norma —sociocultural, moral, jurídica, ideológica o estética—, sea para legitimarla ("está bien indignarse por esto") o para rechazarla ("no deberías estar triste por eso"); su evaluación se registra como *legitima*, *deslegitima* o *sin evaluación*. El **verificador observacional** evalúa, en cambio, la autenticidad de la emoción o la veracidad de su desencadenante: pone en duda la sinceridad ("no parecías enojado") o reinterpreta el disparador ("lo que en realidad te molesta es otra cosa"); su evaluación se registra como *realizada* (confirma), *no realizada* (niega) o *sin evaluación*. Unos juicios remiten al orden de lo socialmente sancionable, los otros al de la atribución causal.

### Operador de modificación

Una operación del discurso dirigida a *intervenir* sobre la emoción de algún actor. Recupera, en el plano operativo, la dimensión retórico-argumentativa de la emoción: el hecho de que esta no solo se enuncia o se expresa, sino que también orienta juicios y conductas. Toma cuatro funciones: **argumentación de la emoción** (legitimarla, cuestionarla o problematizarla argumentativamente, en el sentido de Plantin, 2010), **persuasión afectiva** (proyectar un horizonte emocional deseable o anticipado: "si confiás en mí, vas a estar tranquilo"), **activación emocional** (buscar generar la emoción como efecto intencional: "¡tenés que indignarte!") e **inhibición** (bloquear, restringir o deslegitimar afectivamente la emoción). Se lo distingue de la fuente —que origina— y del verificador —que evalúa—: el operador *actúa sobre* la emoción con una finalidad.

### Polaridad

Si la emoción se predica afirmada o negada, y bajo qué modalidad. La distinción importa porque la negación de una emoción no equivale a su ausencia: enunciar que un actor "no siente miedo" o que "nadie debería alegrarse por esto" inscribe la emoción en el discurso, aunque sea para negarla, y esa inscripción tiene efectos distintos de los de una afirmación directa. Toma los valores **afirmada** y cuatro formas de negación: **negada_factual** ("no se arrepienten"), **negada_deóntica** ("no se dejen robar la esperanza"), **negada_volitiva** ("no quiero que sientan miedo") y **negada_epistémica** ("no es que esté triste"). Registrar la polaridad permite separar la emoción predicada positivamente de la que aparece bajo el alcance de una negación, un contraste que la sola detección de la categoría subsumiría.

---

## 7. Género, tipo de discurso y unidad de análisis

### Género discursivo

Trabajo con una acepción de raíz bajtiniana (Bajtín, 1997): tipos relativamente estables de enunciados, caracterizados por regularidades temáticas, estilísticas y composicionales, que conforman condiciones históricamente sedimentadas para la producción y la recepción de sentido. En *EmoParse*, el género se traduce en un *descriptor declarativo* que especifica cómo varía el *pipeline* para una clase de discurso: la unidad de análisis, el conjunto cerrado de roles enunciativos válidos y otros parámetros. El sistema incorpora tres géneros —`discurso_presidencial`, `articulo_periodistico` y `tuit`— y admite agregar otros sin modificar el núcleo. El artículo trabaja con párrafos y metadata editorial; el tuit, con el post y su materialidad de plataforma. Esta apertura traduce un principio del enfoque: ningún sistema receptor puede reconocer configuraciones de marcas como afectivamente cualificadas si no dispone antes de las distinciones que organizan la clase de discurso que observa. Analizar artículos o tuits con la grilla enunciativa de un discurso presidencial impondría condiciones de reconocimiento ajenas al material.

### Tipo de discurso

*(Etapa `metadata`.)* El reconocimiento del ámbito de producción verbal donde se inscribe convencionalmente un texto —discurso político, religioso, científico, literario—, en una de las acepciones que distingue Maingueneau (Charaudeau y Maingueneau, 2005). Dentro del discurso político, el sistema identifica además una subclase más fina (asunción, anuncio de medida, discurso de campaña, acto conmemorativo). El tipo de discurso, junto con el género, condiciona qué roles enunciativos y qué clases de colectivo son válidos, y forma parte del contexto que las etapas de detección usan para desambiguar.

### Unidad de *chunking*

El modo en que el discurso se segmenta condiciona qué configuraciones emocionales resultan visibles para el sistema. Elegir la frase, el párrafo o el documento entero como unidad de análisis define distintas condiciones del medio sobre el que se aplicarán las operaciones de reconocimiento. Cada género fija su unidad: el `discurso_presidencial` trabaja por frase; el `articulo_periodistico`, por párrafo; el `tuit`, por documento completo (y desactiva el resumen, por la brevedad del género). Emociones que solo se reconocen en la continuidad pueden perderse en una primera lectura aislada, y por eso los géneros de contexto discursivo admiten una segunda pasada opcional que reintroduce las unidades previas para la detección emocional.

---

## 8. El discurso nativo digital

*(Categorías propias del género `tuit` y de los posts de redes sociales, donde hashtags, emojis, tecnografismos y menciones funcionan como marcas discursivas y afectivas.)*

### Semiótica del hashtag

*(Etapa `hashtag_semiotics`.)* El hashtag es a la vez segmento del enunciado y operador de indexación: proyecta el post hacia un archivo buscable y puede construir comunión alrededor de valores, acoplando una evaluación o un afecto a un tema. Su funcionamiento varía post a post, y por eso el sistema lo caracteriza *en cada uso* y no en general. Registra tres cosas: la **función** —*tópico* (indexa un tema sin evaluarlo), *afiliación_consigna* (comunión alrededor de una causa, donde usar el hashtag es sumarse), *evaluativo* (porta una valoración sobre su objeto: "#tarifazo" nombra y condena a la vez), *irónico* o *campaña*—; el **acoplamiento**, es decir, qué evaluación o afecto queda ligado a qué objeto de discurso en ese post; y la **foria del entorno**, la tonalidad fórica del post en que aparece. La forma y la posición del hashtag operan como indicios: los sufijos aumentativos o despectivos ("-azo", "-gate") y la nominalización de un reproche tienden a lo evaluativo; la posición pospuesta en bloque final y la coocurrencia con la primera persona plural, a la afiliación; y un mismo hashtag que en la muestra admite posts de valoraciones opuestas es, por eso, tópico y no evaluativo.

### Emoji afectivo

*(Etapa `emoji_affect`.)* Un emoji no porta un afecto fijo: aporta uno distinto según el contexto en que aparece. El sistema parte de un prior léxico —los valores afectivos típicos del emoji— pero decide siempre por el contexto: 😂 sobre una desgracia ajena celebrada es burla disfórica, y sobre una anécdota propia, risa eufórica; la ironía invierte los valores (un ✨ en un reproche es disfórico); y un emoji meramente referencial (🎃 junto a una receta de calabaza) no aporta afecto. Por eso la etapa determina, para cada uso, el tipo de emoción que el emoji aporta —o `sin_afecto`, si su función es ilustrativa o decorativa— y su foria; la repetición (😡😡😡) intensifica, pero no cambia el tipo. La categoría trata el emoji como una marca afectiva plena, sujeta a las mismas operaciones de reconocimiento contextual que el léxico.

### Menciones, enlaces y tecnografismos

*(Etapa `tecno_usage`.)* Caracteriza el uso pragmático de las marcas propias del dispositivo —las menciones (`@cuenta`), los enlaces y los tecnografismos (mayúsculas sostenidas, alargamientos, risas, puntuación expresiva)— en el contexto de cada post. El principio es el mismo que rige el resto del sistema: ni el tipo de entidad ni la posición sintáctica deciden la función, sino el contenido del post y su contexto. Una misma mención puede *interpelar*, *confrontar*, *exponer* a la cuenta ante terceros (escracharla), *citarla*, *agradecerle*, *convocarla* o *marcar afiliación* con ella; unas mismas mayúsculas pueden ser grito de indignación, celebración, énfasis neutro o mero rótulo temático —la volanta del titular trasladada al post, que indexa el asunto sin expresar afecto—; y una misma risa puede ser complicidad o burla, según haya o no un blanco al que se ridiculiza. La etapa asigna a cada marca un único uso, tomado de un conjunto cerrado, y lo justifica citando el post. Trata, así, la mención y el tecnografismo como marcas discursivas de pleno derecho —localizadores de posiciones enunciativas y de afectos—, sujetas a las mismas operaciones de reconocimiento contextual que el léxico.

### Reencuadre (recontextualización)

*(Etapa `reframing`.)* Qué hace un post cuando cita o repostea otro. La operación se decide por el *comentario* del citador y su relación con lo citado, no por el contenido del post citado en sí. El sistema clasifica la **operación** dominante —*adhesión* (suscribe o amplifica lo citado haciéndolo propio), *ironía_distancia* (lo retoma con distancia burlona, invirtiéndolo), *denuncia* (lo exhibe para condenarlo), *neutra_informativa* (lo difunde sin toma de posición) o *ambigua*— y, de manera separada, el estatuto de las **emociones citadas** respecto del autor citador: *asumidas* (el citador las hace propias, típico de la adhesión), *semiotizadas* (las exhibe o comenta sin experimentarlas, típico de la ironía y la denuncia: quien denuncia la euforia ajena no está eufórico) o *ninguna*.

---

## 9. El posicionamiento

### Posición

La tradición de la *evaluación* o *valoración* (Martin y White, 2005) y la del *posicionamiento* como acto público de quien habla respecto de un objeto y de otros hablantes (Du Bois, 2007) ofrecen la noción de base. En *EmoParse* una posición es una valoración a favor, en contra o ambivalente, a cargo de una voz, sobre un objeto, sostenida por palabras del texto. No equivale a una emoción: «el aumento es injustificado» toma posición sin atribuir a nadie un estado afectivo, y una misma frase puede contener las dos cosas. *(Etapa `valoraciones`, opcional.)* Se registra con cinco campos: responsable, objeto, orientación, evidencia y justificación. La evidencia se restringe a fragmentos literales de la unidad.

### Voz responsable

La distinción entre quien produce un enunciado y las voces que ese enunciado pone en escena proviene de la teoría polifónica (Ducrot, 1984) y de la descripción de la heterogeneidad enunciativa (Authier-Revuz, 1984). El campo toma tres valores principales: el enunciador, otro actor, del que se guarda el nombre tal como aparece, o indeterminado. Transmitir un juicio ajeno no es adherir a él: cuando alguien cita una valoración, se registra a cargo de la voz citada, y sólo se agrega una posición propia si el texto la sostiene.

### Objeto

Aquello que se valora. No surge de una lista previa: puede ser una medida, una persona, un hecho o una idea, y se guarda junto con las palabras donde se apoya. Los actores que aparecen *dentro* del objeto se registran aparte, porque intervenir en él no es ser lo valorado: en «la gestión de la crisis que hizo el Gobierno», lo valorado es la gestión. Distintas maneras de nombrar el mismo objeto se agrupan en la revisión humana.

---

## 10. La verificación del simulacro

### Juez

*(Etapa `judge`, opcional.)* Un segundo modelo de lenguaje que corrobora el simulacro producido por el primero, y, solo ante un error sustantivo, propone corregir el o los elementos equivocados. Recibe un contexto acotado —título, enunciador, auditorio, resumen y una ventana de frases vecinas— y atiende sobre todo a que el experienciador y la fuente estén bien atribuidos. Su alcance de corrección está restringido, de forma deliberada, a los elementos de mayor valor y menor ambigüedad: experienciador, tipo de emoción, fuente, estatuto de realización, temporalidad y los actantes. No evalúa foria, dominancia, intensidad, duración ni atribución. La razón es teórica: para las dimensiones donde el campo de lecturas admisibles es muy amplio, pedirle a un segundo modelo que "corrija" al primero reproduce un sesgo de anclaje (*anchoring*) —sesgo por el cual un juicio se desplaza hacia un valor de referencia presentado de antemano (Schroeder, Roy y Kabbara, 2025)—, porque no dispone de un criterio más firme para dirimir entre lecturas igualmente admisibles. El juez interviene, así, solo donde tiene sentido exigir acierto y no mera admisibilidad: ante un retome de un discurso ajeno mal atribuido, una ironía no reconocida o una inversión de polaridad.

### Validadores semióticos

Reglas declarativas que codifican restricciones semióticas y que el sistema aplica a las caracterizaciones para detectar incoherencias, sin recurrir al modelo de lenguaje. Por ejemplo: una orientación afórica puede entrar en conflicto con una intensidad alta. No constituye incoherencia, por sí sola, que el enunciador sea el experienciador, ni que se atribuyan emociones no realizadas a terceros. Las incidencias que estas reglas detectan se registran para que un revisor decida si corresponden a un error del sistema o a un fenómeno discursivo complejo que la regla no preveía —en cuyo caso la regla, y no la salida, es lo que conviene reconsiderar—. Los validadores son el punto donde el aparato teórico del sistema se vuelve una condición explícita y falsable: un marco que no pueda producir ninguna lectura inadmisible sería un marco demasiado laxo, y esa laxitud es un defecto, no una virtud.

---

## Bibliografía

Las nociones reunidas acá provienen, centralmente, de las siguientes tradiciones y autores: la semiótica narrativa y de las pasiones (Greimas, 1971; Greimas y Courtés, 2006; Greimas y Fontanille, 1994; Fontanille, 2001); la semiótica tensiva (Fabbri, 2001; Fontanille y Zilberberg, 2016); la teoría de las operaciones enunciativas (Culioli, 2010; Franckel y Lebaud, 2006); la propuesta semiótica y comunicacional de Eliseo Verón (1983, 2013), la retórica y los estudios de la argumentación (Berrendonner, 1982; Plantin, 2010, 2014; Micheli, 2013); la teoría del actor-red (Latour, 2008); las propuestas sobre el género y el tipo de discurso (Bajtín, 1997; Charaudeau y Maingueneau, 2005); los estudios sobre audiencias en redes (Marwick y Boyd, 2011; Zappavigna, 2011); la filosofía de la individuación (Simondon, 2015); y, para el posicionamiento, la polifonía enunciativa (Ducrot, 1984; Authier-Revuz, 1984) y los estudios de la valoración (Martin y White, 2005; Du Bois, 2007). La articulación de conjunto y la noción de simulacro de emoción se desarrollan en Colman (2023, 2024a); la traducción de estas categorías a procedimientos computables, en Colman (2026).

Authier-Revuz, J. (1984). Hétérogénéité(s) énonciative(s). *Langages*, (73), 98-111.

Bajtín, M. (1997). *Estética de la creación verbal.* Siglo XXI.

Berrendonner, A. (1982). *Éléments de pragmatique linguistique.* Éditions de Minuit.

Charaudeau, P., y Maingueneau, D. (2005). *Diccionario de análisis del discurso*. Amorrortu.

Colman, A. (2023). La argumentación desde una perspectiva psico-socio-técnica. *Revista Eletrônica de Estudos Integrados em Discurso e Argumentação, 23*(1), 18-38.

Colman, A. (2024a). *Un "archivo de la represión" para la historia reciente: modos de existencia discursivos del archivo de la DIPPBA en artículos de investigación de historia (2003-2015)*. Tesis de Doctorado. FFyL-UBA.

Colman, A. (2026). *EmoParse: hacia la automatización del análisis de emociones discursivas con IA generativa*. Trabajo Final de Especialización. Especialización en Ciencias Sociales Computacionales, UNaB.

Culioli, A. (2010). *Escritos*. Santiago Arcos.

Du Bois, J. W. (2007). The stance triangle. En: R. Englebretson (Ed.), *Stancetaking in Discourse* (pp. 139-182). John Benjamins.

Ducrot, O. (1984). *Le dire et le dit.* Éditions de Minuit.

Fabbri, P. (2001). *El giro semiótico*. Gedisa.

Fontanille, J. (2001). *Semiótica del discurso.* Fondo de Cultura Económica.

Fontanille, J., y Zilberberg, C. (2016). *Tensión y significación.* Fondo Editorial de la Universidad de Lima.

Franckel, J. J., y Lebaud, D. (2006). Forme. En: D. Ducard y C. Normand (Eds.), *Antoine Culioli, un homme dans le langage* (pp. 332-357). Ophrys.

Greimas, A. J. (1971). *Semántica estructural*. Gredos.

Greimas, A. J., y Courtés, J. (2006). *Semiótica: Diccionario razonado de la teoría del lenguaje*. Gredos.

Greimas, A. J., y Fontanille, J. (1994). *Semiótica de las pasiones: de los estados de cosas a los estados de ánimo.* Siglo XXI.

Latour, B. (2008). *Reensamblar lo social: una introducción a la teoría del actor-red.* Manantial.

Martin, J. R., y White, P. R. R. (2005). *The Language of Evaluation: Appraisal in English.* Palgrave Macmillan.

Marwick, A. E., y Boyd, D. (2011). I tweet honestly, I tweet passionately: Twitter users, context collapse, and the imagined audience. *New Media & Society, 13*(1), 114-133.

Micheli, R. (2013). Esquisse d'une typologie des différents modes de sémiotisation verbale de l'émotion. *Semen. Revue de sémio-linguistique des textes et discours*, (35).

Plantin, C. (2010). As razões das emoções. En: E. Mendez e I. Machado (Orgs.), *As emoções no discurso. Vol. II* (pp. 57-80). Mercado de Letras.

Plantin, C. (2014). *Las buenas razones de las emociones.* Universidad Nacional de Moreno.

Schroeder, H., Roy, D., y Kabbara, J. (2025). Just Put a Human in the Loop? Investigating LLM-Assisted Annotation for Subjective Tasks. *Findings of the Association for Computational Linguistics: ACL 2025*, 25771-25795.

Simondon, G. (2015). *La individuación a la luz de las nociones de forma y de información.* Cactus.

Verón, E. (1983). La palabra adversativa. En: AA.VV., *El discurso político. Lenguajes y acontecimientos*. Hachette.

Verón, E. (2013). *La semiosis social 2: Ideas, momentos, interpretantes*. Paidós.

Zappavigna, M. (2011). Ambient affiliation: A linguistic perspective on Twitter. *New Media & Society, 13*(5), 788-806.

---

## Documentos relacionados

- [*EmoParse: hacia la automatización del análisis de emociones discursivas con IA generativa*](https://github.com/alexdcolman/EmoParse/blob/main/docs/other/EMOPARSE_HACIA_LA_AUTOMATIZACION_DEL_ANALISIS_DE_EMOCIONES_DISCURSIVAS_CON_IA_GENERATIVA.pdf) — Trabajo (PDF) donde se desarrollan en extenso el enfoque teórico-metodológico y la prueba del sistema.
- [Tipología de destinatarios por tipo de tuit: fundamentación teórica y propuesta](https://github.com/alexdcolman/EmoParse/blob/main/docs/other/tipologia_destinatarios_tuits_fundamentacion.md) — el cruce entre género y tipo de discurso en el dominio digital, y el anclaje teórico de las categorías de destinatario.
