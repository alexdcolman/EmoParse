# Referencia de comandos

Generado desde el parser del CLI con `scripts/gen_cli_reference.py`.
No editar a mano: los cambios se hacen en el módulo del subcomando.

## Opciones globales

Válidas para cualquier subcomando, escritas antes de él.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `-v, --verbose` |  |  | Logging en DEBUG (más detalle). |
| `-q, --quiet` |  |  | Logging en WARNING (menos ruido). |
| `--log-dir` | DIR |  | Directorio donde escribir el log de la corrida. Default: la variable EMOPARSE_LOG_DIR, o `logs/`. |
| `--no-log-file` |  |  | No escribir el log a archivo; solo consola. |

## `emoparse run`

Carga la config, ingesta los discursos del input, y ejecuta todas las stages habilitadas. Si la DB ya existe (mismo run-id), reanuda desde donde quedó.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--config, -c` | CONFIG | requerido | Path al YAML de config. |
| `--input, -i` | INPUT | requerido | Path al CSV/JSON de discursos. |
| `--run-id` | RUN_ID | requerido | Identificador único del run. |
| `--db` | DB |  | Path al .sqlite del run. Default: <runs_dir>/<run_id>.sqlite. |
| `--stages` | STAGES |  | Lista comma-separated de stages a correr. Válidas: technoparse,emoji_affect,hashtag_semiotics,tecno_usage,vision_describe,summarizer,metadata,enunciation,actors,emotions,emotions_pass2,explode_emotions,deixis,modalidad,normalize_emotions,characterizer,reframing,actants,judge,semas,valoraciones. Si se omite, se usan las stages por default; el género puede sumar etapas propias. Un --stages explícito se respeta tal como fue escrito y debe incluir las dependencias duras. |
| `--prepare-only` |  |  | Crea o amplía la DB con la ingesta y la segmentación del corpus, sin ejecutar stages ni cargar modelos. Se puede combinar con --resume mientras la base siga siendo de preparación. |
| `--genre` | GENRE |  | ID del género de discurso a aplicar. Default: 'discurso_presidencial'. Los géneros disponibles dependen de los entry-points 'emoparse.genres' instalados. El género determina los roles enunciativos válidos, la unidad de chunking (frase/parrafo/documento), y opcionalmente overrides de modelos y batch_sizes. |
| `--select` | ARCHIVO.YAML |  | Archivo YAML que acota qué unidades se analizan. Admite campos del input y payloads de stages previas con notación punto, por ejemplo metadata.tipo_discurso o enunciation.enunciador. Los filtros de payload empiezan a regir después de que su stage productora queda completa. Ver data/ejemplos/seleccion.yaml y seleccion_payload_v070.yaml. |
| `--con-version` | NOMBRE |  | Usa los prompts, heurísticas y ontologías de una versión guardada en versiones/. Se crean en el tablero, Taller, Edición. |
| `--mapping` | ARCHIVO.YAML |  | Mapping YAML para adaptar un CSV tabular de terceros sin reescribirlo. Define encoding, delimitador, fila de encabezado y columnas de origen. Puede generarse con `emoparse ingest-map`. |
| `--enunciador` |  |  | Acota la detección de emociones (ambos pases) a las del enunciador. Combinable con --enunciatarios y --actores (se unen). Si no se pasa ninguna de las tres, se analizan todos los experienciadores. |
| `--enunciatarios` |  |  | Acota la detección de emociones (ambos pases) a las de los enunciatarios. |
| `--actores` |  |  | Acota la detección de emociones (ambos pases) a las de otros actores (distintos del enunciador y los enunciatarios). |
| `--embed` |  |  | Inyecta como contexto la información adjunta de cada post (título/descripción/sitio de links del campo embed, alt de imágenes) en emotions, emotions_pass2, enunciation y metadata. Las descripciones de vision_describe ya se inyectan solas si esa stage corrió antes. |
| `--budget-tokens` | N |  | Techo acumulado de tokens reales para esta DB/run. Al alcanzarlo no se inicia otra llamada LLM; el run queda pausado y puede reanudarse con --resume y un techo mayor. Requiere pipeline.cache_enabled=true. |
| `--overwrite-db` |  |  | Si la DB del run ya existe, la elimina y empieza de cero sin preguntar. Sin esta flag (ni --resume), una DB existente dispara una pregunta interactiva (o un error si no hay TTY). |
| `--resume` |  |  | Si la DB del run ya existe, reanuda sin preguntar (el comportamiento clásico de re-correr el mismo run-id). |

## `emoparse server`

Prepara o lanza llama-server en foreground a partir de un alias backend=llama_server. --dry-run muestra el comando sin ejecutarlo; --check consulta /health y /slots de un server ya iniciado.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--config` | YAML | config.yaml | Config de EmoParse (default: config.yaml). |
| `--model` | ALIAS | requerido | Alias de models con backend=llama_server. |
| `--dry-run` |  |  | Mostrar perfil y comando efectivo sin iniciar el proceso. |
| `--check` |  |  | Comprobar disponibilidad y slots de un server ya iniciado. |
| `--binary` | RUTA |  | Sobrescribir el ejecutable llama-server sólo para este lanzamiento. |

## `emoparse doctor`

Inspecciona encoding, delimitador, encabezado, columnas, identificadores, contenido, fechas, HTML y granularidad antes de adaptar un corpus tabular. No escribe el input.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--input, -i` | INPUT | requerido | CSV a diagnosticar. |
| `--genre` | GENRE |  | Género con el que se evaluará la granularidad. Default: discurso_presidencial. |
| `--mapping` | ARCHIVO.YAML |  | Mapping ya editado que se quiere verificar en lugar de usar la propuesta automática. |

## `emoparse ingest-map`

Detecta el formato y propone correspondencias de columnas. Escribe un YAML revisable; nunca transforma ni reescribe el corpus de origen.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--input, -i` | INPUT | requerido | CSV de origen. |
| `--out` | OUT | requerido | YAML de mapping a escribir. |
| `--genre` | GENRE |  | Género para incluir, cuando corresponda, su metadata propia en la propuesta. |
| `--overwrite` |  |  | Permite reemplazar el archivo --out si ya existe. |

## `emoparse status`

Muestra el progreso del pipeline en una DB.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite. |

## `emoparse retry`

Modos: 1) --stage <n>: limpia todos los errors de esa stage. En el próximo `emoparse run` se reintentan. 2) --policy <file>: aplica un YAML de policies (target=failed/completed/all, filters declarativos sobre el payload JSON, override_model opcional). Si además se pasan --config + --input + --run-id, ejecuta el pipeline con el config overrideado por las policies.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite. |
| `--stage` | STAGE |  | Modo legacy: stage cuyos errors limpiar. Una de: summarizer, metadata, enunciation, actores, emociones, characterizer, actants. |
| `--policy` | POLICY |  | Modo policy: path al YAML de retry policies declarativas. Incompatible con --stage. |
| `--config` | CONFIG |  | (opcional, solo con --policy) Path al config.yaml. Si se pasa junto con --input y --run-id, después de aplicar las policies se ejecuta el pipeline con el config overrideado. |
| `--input` | INPUT |  | (opcional, solo con --policy) Path al CSV/JSON de discursos. |
| `--run-id` | RUN_ID |  | (opcional, solo con --policy) Identificador del run. |

## `emoparse inspect`

Imprime los datos asociados a un discurso en la DB.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite. |
| `--codigo` | CODIGO | requerido | Código del discurso a inspeccionar. |

## `emoparse stats`

Muestra estadísticas del cache LLM.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite. |

## `emoparse metrics`

Imprime la última métrica registrada de cada stage del run. Las métricas se persisten al final de cada stage durante `emoparse run`. Si una stage corrió varias veces, se muestra la más reciente.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite del run. |

## `emoparse judge`

Read-only: imprime el resumen de juicios persistidos en la tabla `judgments`. La ejecución del judge se hace incluyéndolo en `--stages` durante `emoparse run` (es opt-in).

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite del run. |
| `--codigo` | CODIGO |  | Mostrar solo este discurso. Default: todos. |
| `--coherentes` |  |  | Listar también las emociones juzgadas como coherentes. |

## `emoparse modalidad`

Clasifica, con el pre-pass NLP (spaCy) y sin LLM, únicamente los vínculos cuya modalidad puede resolverse con alta confianza. Los casos ambiguos quedan pendientes; no se persiste un fallback tentativo. Idempotente y respetuoso de ediciones humanas. La variante con LLM se corre vía `emoparse run --stages ...,modalidad`.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite del run. |
| `--config, -c` | CONFIG | config.yaml | Path al YAML de config. Default: config.yaml. |
| `--nlp-model` | NLP_MODEL |  | Modelo spaCy a usar (ES). Default: es_core_news_md con fallback a sm/lg. Instalá el modelo con `python -m spacy download <modelo>`. |

## `emoparse semas`

Read-only por default (no ejecuta nada sin flags). Con --reset, borra todos los semas persistidos en `canonico_semas` (propuestos y editados a mano), sin distinguir origen. Para reasignarlos con el vocabulario vigente, correr después `emoparse run --stages ...,semas` sobre el mismo run.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite del run. |
| `--reset` |  |  | Borra todos los semas existentes (propuestos y humanos). No hay vuelta atrás. |

## `emoparse valorar`

Analiza qué se valora, a favor o en contra, quién lo hace y con qué palabras, y guarda el resultado en la corrida. Usa Gemma 4 31B mediante llama-server. Si se interrumpe, la misma orden continúa donde quedó. La primera vez hay que preparar el analizador sintáctico con `python -m emoparse.valoracion preparar`.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite de la corrida. |
| `--binario` | BINARIO |  | Ruta a llama-server; se inicia y se cierra solo. Default: EMOPARSE_LLAMA_SERVER. |
| `--url` | URL |  | Servidor ya iniciado, en lugar de --binario. |
| `--maximo` | N |  | Analizar como mucho N unidades pendientes. |
| `--genero` | GENERO |  | Género de la corrida, si es anterior a que se guardara en la base. |
| `--importar` | CARPETA |  | No analiza: suma los resultados que `python -m emoparse.valoracion analizar --base` dejó en esa carpeta para esta misma corrida. |

## `emoparse rehacer`

Copia los textos elegidos de una corrida, borra lo que dejó una etapa y la vuelve a ejecutar con otra versión de sus prompts, heurísticas u ontologías. La corrida de origen no se modifica. El modelo y la configuración son los que guardó esa corrida.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--pedido` | ARCHIVO |  | Pedido armado en Taller, Edición. |
| `--db` | DB |  | Path al .sqlite de la corrida de origen. |
| `--etapa` | ETAPA |  | Etapa que se rehace, por ejemplo emotions o characterizer. |
| `--con-version` | NOMBRE |  | Versión guardada en versiones/. Sin esto, se rehace sin cambios: sirve para ver cuánto varía el modelo por su cuenta. |
| `--textos` | CODIGO |  | Textos. Default: todos. |
| `--recorte` | NOMBRE |  | Recorte guardado en el tablero. |
| `--siguientes` |  |  | Rehace también las etapas que dependen de ésta y que la corrida tenía. |
| `--nombre` | NOMBRE |  | Nombre de la corrida nueva. |
| `--config` | CONFIG |  | Otra configuración. Default: la que guardó la corrida. |
| `--solo-preparar` |  |  | Crea la corrida sin ejecutar nada. |

## `emoparse export`

Genera cuatro CSVs en el directorio de salida: discursos.csv, metadata_genero.csv, frases.csv y emociones.csv. La metadata propia del género se exporta en formato largo, con etiquetas y presencia por campo. Los payloads de stages a nivel discurso se flatten a columnas; los de frases se preservan como JSON strings.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite del run. |
| `--output-dir` | OUTPUT_DIR | requerido | Directorio donde escribir los CSVs. Se crea si no existe. |

## `emoparse informe`

Deja un HTML con gráficos explicados, donde cada cifra abre los textos que la sostienen, el mismo texto en Markdown y un CSV con las unidades de cada cifra. Las plantillas están en knowledge/informes.json.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite de la corrida. |
| `--plantilla` | PLANTILLA | panorama | panorama (default), posicionamientos, circulacion, comparacion o una propia. |
| `--out` | CARPETA |  | Dónde dejarlo. Default: la carpeta actual. |
| `--agrupar` | POR |  | Con qué se arman los grupos: cuentas, seccion, autoria, hashtags, hilos, documentos. |
| `--comparar` | ('UNO', 'OTRO') |  | Con --plantilla comparacion: los dos grupos. Default: los dos con más textos. |
| `--word` |  |  | Además, un documento de Word con los gráficos. Necesita python-docx y kaleido. |
| `--imagenes` |  |  | Además, un ZIP con cada gráfico como imagen. Necesita python-docx y kaleido. |
| `--sin-graficos` |  |  | Sólo el texto. |
| `--sin` | PARTE |  | Secciones, por su título, o gráficos, por su identificador, que no van. |

## `emoparse precios`

Los usa la lectura opcional de informes para calcular cuánto puede costar. Sin opciones, sólo los muestra. La lista pública es de terceros (LiteLLM): conviene confirmar el precio en el sitio del proveedor.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--actualizar` |  |  | Baja la lista pública vigente. |
| `--modelo` | MODELO |  | Pone a mano el precio de un modelo. |
| `--proveedor` | openai \| anthropic |  | Con --modelo. |
| `--entrada` | USD |  | Por millón de tokens. |
| `--salida` | USD |  | Por millón de tokens. |

## `emoparse validate`

Lee las emociones ya caracterizadas de la DB y aplica los domain validators. Las issues encontradas se persisten en 'validation_issues' y se muestran en consola. Siempre informativo (warnings), no bloquea.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path al .sqlite. |
| `--codigo` | CODIGO |  | Validar solo este discurso (por código). Default: todos. |
| `--verbose-issues` |  |  | Mostrar detalle de cada issue aunque sean muchas. |
| `--knowledge-dir` | KNOWLEDGE_DIR |  | Directorio de knowledge files. Permite cargar restricciones de caracterización para activar V11_DesviacionOntologica. |
| `--constraints-file` | CONSTRAINTS_FILE | restricciones_caracterizacion_emociones.json | Nombre del archivo de restricciones de caracterización dentro de --knowledge-dir. Default: restricciones_caracterizacion_emociones.json. |

## `emoparse scrape`

Scrapea discursos de una fuente registrada. Modo append incremental: se puede interrumpir y reanudar (dedupe por URL).

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--source` | casarosada \| pagina12 | requerido | Fuente registrada a scrapear. |
| `--output` | OUTPUT | requerido | CSV de salida. Se crea si no existe; append si ya existe. |
| `--max` | MAX |  | Máximo de discursos efectivamente extraídos y escritos en esta corrida. Las URLs fallidas, omitidas o ya presentes no consumen el tope. |
| `--from` | YYYY-MM-DD |  | Solo discursos con fecha >= esta. Best-effort si la fuente no expone fechas en el listado. |
| `--to` | YYYY-MM-DD |  | Solo discursos con fecha <= esta. |
| `--section` | SECCION |  | Página/12: limitar el descubrimiento a una o varias secciones RSS. Puede repetirse o recibir valores separados por coma, por ejemplo --section economia --section deportes. |
| `--subtype` | SUBTIPO |  | Página/12: limitar la salida a subtipos de artículo. Valores públicos: static y lbp_article. Puede repetirse o recibir valores separados por coma. Si se omite, se aceptan ambos. |
| `--mode` | auto \| http \| selenium | auto | Cómo descargar páginas. auto = HTTP con fallback Selenium. |
| `--timeout` | TIMEOUT | 20.0 | Timeout HTTP por request (segundos). |

## `emoparse acquire`

Adquiere posts (tuits y afines) de una fuente registrada. Modo append incremental: se puede interrumpir y reanudar (dedupe por id). El JSONL resultante se analiza con `emoparse run --genre tuit --input <archivo>.jsonl`.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--source` | bluesky \| csv \| jsonl \| mastodon \| x_api | requerido | Fuente de posts (ej. bluesky, jsonl, csv). |
| `--out` | OUT | requerido | JSONL de salida. Se crea si no existe; append si ya existe. |
| `--query` | QUERY |  | Búsqueda (texto libre, hashtag, operadores de la fuente). |
| `--user` | USER |  | Handle de una cuenta cuyos posts adquirir. |
| `--thread` | THREAD |  | Id del post raíz de una conversación a adquirir completa. |
| `--max` | MAX |  | Máximo de posts a extraer en esta corrida. None = sin tope. |
| `--min-conv-posts` | N |  | Solo con --query: adquiere únicamente conversaciones con al menos N posts. Por cada resultado de búsqueda se expande su hilo completo (una llamada por conversación candidata, deduplicadas); las conversaciones más cortas se descartan. Agnóstico de la fuente: usa el fetch_thread del adapter. |
| `--max-convs` | M |  | Con --min-conv-posts: corta tras adquirir M conversaciones que pasaron el filtro (economía de adquisición). |
| `--from` | YYYY-MM-DD |  | Solo posts con fecha >= esta. Best-effort si la fuente no filtra por fecha. |
| `--to` | YYYY-MM-DD |  | Solo posts con fecha <= esta. |
| `--lang` | LANG |  | Filtro de idioma (código ISO, ej. 'es') si la fuente lo soporta. |
| `--input` | PATH |  | Archivo de entrada para fuentes de importación (jsonl, csv). |
| `--mapping` | MAPPING |  | JSON {campo_normalizado: columna} para la fuente csv. |
| `--with-media` |  |  | Descarga las imágenes adjuntas a <out>_media/ y registra path_local en cada post (solo imágenes, con tope de tamaño). |
| `--with-author-profile` |  |  | Completa autor_bio/autor_seguidores/autor_siguiendo/autor_verificado con una llamada extra por autor (cache en memoria). Solo si la fuente lo soporta; se ignora con un warning si no. |
| `--pseudonymize` |  |  | Seudonimiza handles al escribir (sal persistida en <out>.salt). Ver emoparse/acquisition/README.md. |
| `--timeout` | TIMEOUT | 20.0 | Timeout HTTP por request (segundos), si la fuente lo usa. |

## `emoparse cite-corpus`

Parte de una SQLite de posts ya preparada, resuelve padres, raíz, citas y reposts fuera del corpus y publica una SQLite satélite independiente. No ejecuta LLM.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | SQLite origen ya preparada. |
| `--source` | SOURCE |  | Fuente capaz de resolver ids concretos. Default: plataforma única del corpus. |
| `--out` | OUT |  | SQLite satélite. Default: <db>.satellite.sqlite. |
| `--profundidad` | N | 1 | Generaciones de contexto saliente a resolver. Default: 1. |
| `--max` | N |  | Máximo de posts externos que puede incorporar el satélite. |
| `--timeout` | TIMEOUT | 20.0 | Timeout de la fuente si su adapter lo admite. |

## `emoparse network`

Construye grafos de interacción (reply, mention, rt, qt, hashtag_co) desde los posts del run, calcula métricas y comunidades, las persiste en la DB y reporta el acoplamiento con el análisis emocional. Requiere el extra [network].

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path a la DB SQLite del run. |
| `--graphs` | LISTA | reply,mention,rt,qt,hashtag_co | Grafos a construir, separados por coma. Válidos: reply, mention, rt, qt, hashtag_co. El grafo 'follow' se adquiere aparte con `emoparse follows` y se mide agregándolo acá. |
| `--cliques` |  |  | Reporta las cliques de vínculos recíprocos de cada grafo de cuentas (todos se vinculan con todos, a diferencia de la comunidad, que solo es una zona densa). |
| `--min-clique` | N | 3 | Tamaño mínimo de clique a reportar (default 3). |
| `--flujo` |  |  | Circulación de la emoción: contagio por tipo de emoción y transición fórica partida en intra e inter comunidad. |
| `--similitud` |  |  | Agrupamiento narrativo: agrupa los simulacros emocionales por parecido entre sus componentes. |
| `--similitud-componentes` | LISTA | experienciador,tipo_emocion,fuente,mediador,verificador_normativo,verificador_observacional,operador_modificacion,foria | Componentes del simulacro que inciden en el parecido, separados por coma. Disponibles: experienciador, tipo_emocion, fuente, semas_experienciador, semas_fuente, mediador, verificador_normativo, verificador_observacional, operador_modificacion, polaridad, foria, intensidad, dominancia, tipo_configuracion. |
| `--similitud-umbral` | X | 0.5 | Parecido mínimo para ligar dos simulacros (default 0.5). |
| `--semantico` |  |  | Agrupa los posts por contenido semántico (requiere el extra [embeddings]). |
| `--modelo-embeddings` | NOMBRE |  | Modelo de sentence-transformers para --semantico. |
| `--seed` | SEED | 42 | Seed para la detección de comunidades (reproducibilidad). |
| `--profile-graph` | reply \| mention \| rt \| qt \| follow |  | Grafo cuyas comunidades se usan para el perfil emocional. Por defecto, el primer grafo de autores con comunidades. |
| `--export-dir` | EXPORT_DIR |  | Directorio para exportar GEXF + CSVs por grafo (Gephi) y el perfil por comunidad. |
| `--top` | TOP | 10 | Cantidad de nodos (y de tipos de emoción por comunidad) a mostrar en los resúmenes. |

## `emoparse follows`

Pide a la fuente a quién sigue cada cuenta del corpus y persiste como grafo 'follow' las aristas internas al corpus. Habilita el análisis de comunidades y cliques por seguimiento en `emoparse network` y en el tablero, Redes.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB | requerido | Path a la DB SQLite del run. |
| `--source` | bluesky \| csv \| jsonl \| mastodon \| x_api | requerido | Fuente desde la que consultar el seguimiento. |
| `--handles` | HANDLES |  | Archivo con un handle por línea. Necesario cuando el corpus está seudonimizado: la DB guarda alias, que no se pueden consultar en la plataforma. |
| `--pseudonymize` |  |  | Escribe las aristas con los alias de --salt, para que el grafo quede en los mismos términos que un corpus seudonimizado. |
| `--salt` | SALT |  | Archivo de sal de la seudonimización (el mismo que usó `acquire --pseudonymize`). |
| `--seed` | SEED | 42 | Seed para la detección de comunidades (reproducibilidad). |
| `--max-follows` | N | 5000 | Tope de seguidos consultados por cuenta (default 5000). |
| `--rehacer` |  |  | Descarta el grafo persistido y vuelve a consultar todas las cuentas. Sin esta flag, se reanuda: solo se consultan las que todavía no tienen aristas. |
| `--timeout` | TIMEOUT | 20.0 | Timeout HTTP por request (segundos), si la fuente lo usa. |

## `emoparse eval`

Evaluación humana y regresión semántica del análisis emocional.

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--db` | DB |  | DB del run. Puede repetirse con --golden --por-genero; los otros modos requieren una sola. |
| `--golden` | GOLDEN |  | Golden set (.jsonl o directorio de .jsonl). |
| `--por-genero` |  |  | Separa el reporte del golden por género y admite un --db por género. |
| `--persist-report` |  |  | Persiste el reporte estructurado en la tabla eval_reports de cada run. Disponible para --golden y --control. |
| `--golden-version` | GOLDEN_VERSION |  | Versión legible del golden persistido; se infiere de una ruta como golden/v2. |
| `--make-sample` |  |  | Exporta planilla de anotación a ciegas (--out). |
| `--make-retest` | MAKE_RETEST |  | Extrae una segunda pasada ciega desde una planilla completa (--out). |
| `--freeze-sample` | FREEZE_SAMPLE |  | Congela una planilla completa como golden JSONL v2 (--out). |
| `--n` | N | 200 | Tamaño de la muestra (200 por defecto). |
| `--seed` | SEED | 42 | Seed del muestreo reproducible. |
| `--min-textos` | MIN_TEXTOS | 1 | Cantidad mínima de textos distintos exigida al crear la muestra. |
| `--max-por-texto` | MAX_POR_TEXTO |  | Máximo de unidades tomadas de un mismo texto. |
| `--genero` | GENERO |  | Género explícito para runs antiguos o para congelar una planilla sin metadata. |
| `--anotador` | ANOTADOR |  | Sobrescribe `anotador` en todas las filas al congelar el golden. |
| `--pasada` | PASADA |  | Sobrescribe `pasada` en todas las filas al congelar el golden. |
| `--fecha` | FECHA |  | Sobrescribe `fecha_anotacion` (AAAA-MM-DD) al congelar el golden. |
| `--agreement` | AGREEMENT |  | CSV concatenado con `anotador`, `pasada`, `id_muestra` y columnas de anotación. |
| `--control` |  |  | Reporta la tasa de detección del run sobre un corpus de control. |
| `--out` | OUT |  | Archivo de salida (.md, .csv o .jsonl). |

## `emoparse app`

Inicia el tablero y lo abre en el navegador. Equivalente a: streamlit run src/emoparse/app/__main__.py

| Opción | Valor | Default | Qué hace |
|---|---|---|---|
| `--port` | PORT |  | Puerto en el que escucha Streamlit (default: 8501). |
| `--no-browser` |  |  | No abrir el navegador automáticamente al iniciar. |
