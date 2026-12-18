# Changelog

Los cambios públicos relevantes de EmoParse se registran en este archivo. El mantenimiento formal
del changelog comenzó durante la migración de v0.6.5 a v0.7.0; no se reconstruye de manera
retroactiva el detalle completo de versiones anteriores.

El formato sigue los principios de Keep a Changelog y el proyecto usa versionado semántico.

## [v0.8.0] — 2026-12-18

Versión con dos novedades principales: el análisis de posicionamientos y un tablero rehecho.

### Agregado

#### Posicionamientos

- Etapa optativa `valoraciones` y comando `emoparse valorar`: quién valora qué, a favor o en contra,
  por qué y en qué palabras. Las citas son siempre fragmentos literales del texto.
- Módulo autónomo `python -m emoparse.valoracion`, con el mismo resultado y sin escribir en ninguna
  base. `--importar` suma esos resultados a una corrida.
- Ejemplo analizado en `data/ejemplos/posicionamientos/`, que se abre en el tablero sin modelos ni
  placa de video.
- Evaluación en 36 unidades nuevas de tres géneros: 63 de 74 valoraciones encontradas y 2 errores en
  78 posiciones, con revisión asistida.

#### Tablero

- Navegación por secciones y portada con preguntas. Un mismo recorte del corpus rige todas las
  páginas y se puede guardar con nombre.
- **Evolución**: polos e intensidad a lo largo de un texto, o por fecha, hashtag, hilo o cuenta, con los
  tramos más cargados y sus textos.
- Filtros por quién siente, quién lo atribuye, modo de aparición, realización, dominio emocional,
  foria, momento y dominancia.
- **Qué se valora**, **Coincidencias y conflictos** y **Emoción y posición**, con revisión de
  posiciones sobre el texto y agrupación de objetos que nombran lo mismo.
- Redes por interacción, contenido, historia emocional o posiciones, calculadas al abrir la página;
  tono de las respuestas; qué hace cada cita con lo citado; comparación con un corpus citado.
- **Voces citadas** para artículos, y revisión de una muestra por dos personas con cálculo de acuerdo.
- **Adquirir corpus**: plan de adquisición por cuentas, temas y fechas, y seguimiento de cuentas por
  períodos, con `scripts/adquirir_corpus.py` y `scripts/seguir_cuentas.py`.

#### Informes

- Informes escritos con reglas, sin modelo: panorama emocional, posicionamientos, circulación y
  comparación de dos grupos. Cada cifra lleva a los textos que la sostienen.
- Gráficos con tres explicaciones: cómo se leen, qué muestran y qué no permiten concluir.
- Descarga como página interactiva, Word, imágenes, Markdown y CSV, y comando `emoparse informe`. El
  extra `informes` agrega Word e imágenes.
- Lectura optativa con un modelo externo, con tope de gasto a la vista. `emoparse precios` actualiza
  los precios.

#### Edición de prompts y corridas rehechas

- Cada corrida guarda el texto exacto de los prompts, heurísticas y ontologías que usó.
- **De dónde sale** lleva de un resultado a la etapa y los textos que lo produjeron. **Edición**
  guarda versiones modificadas sin tocar los originales.
- `emoparse rehacer` prueba una versión en algunos textos, en una corrida aparte. **Antes y después**
  muestra qué cambió, unidad por unidad. `emoparse run --con-version` la usa en una corrida completa.

#### Ejecución y corpus

- Backends optativos `openai` y `anthropic`, con salida estructurada y costo estimado. Las credenciales
  se leen del entorno y no se guardan en la corrida. Cubiertos por contratos; no se probaron todavía
  contra los proveedores reales.
- `emoparse server` muestra, inicia y comprueba un `llama-server` definido en la configuración, con
  opciones para trasladar expertos MoE a CPU.
- `emoparse run --budget-tokens` fija un techo de tokens y pausa la corrida al alcanzarlo.
- `emoparse run --prepare-only` crea la base sin ejecutar modelos.
- `emoparse doctor` e `ingest-map` diagnostican y mapean CSV de terceros.
- `emoparse cite-corpus` construye una base satélite con los posts citados y respondidos.
- `emoparse scrape` admite secciones y subtipos de Página/12, incluidos los live blogs.
- Comparación de modelos y reportes de evaluación guardados en la corrida.
- Imágenes de contenedor locales para CPU y CUDA.
- Muestras de anotación con diversidad controlada, congelado de planillas, segunda pasada ciega y
  resultados por género en `emoparse eval`.

### Cambiado

- Las pestañas del tablero anterior se reorganizaron en páginas. «Curva emocional» es ahora «Evolución,
  Emoción por emoción»; «Por actor», «Quién siente qué»; «Comparar discursos», «Perfiles».
- La detección de emociones trabaja con vocabulario abierto y los nombres canónicos se asignan
  después, en `normalize_emotions`. El catálogo de normalización no entra en los prompts.
- Cada emoción registra un estatuto de realización (realizada, no realizada, disposicional o
  indeterminada) en lugar de los modos de existencia. Las corridas anteriores se siguen abriendo.
- Los prompts de `emotions`, `emotions_pass2` y `characterizer` conservan sólo reglas generales; las
  propias de un género están en sus heurísticas.
- En posts, las marcas de quien siente y de la fuente tienen que estar en el post analizado: el hilo
  ayuda a identificar referentes y no aporta marcas.
- `metadata` usa `gemma4-31b` como modelo recomendado.

### Corregido

- «Ejecutar» propone el género de la corrida abierta y ofrece todos los géneros instalados.
- Los comandos documentados para artículos incluyen `--run-id`, que es obligatorio.
- `--resume` no reconstruye lo que no cambió, y un resultado vacío válido deja de figurar como
  pendiente.
- `modalidad` clasifica cada vínculo por separado y señala los que ninguna modalidad sostiene.
- El validador V-10 acepta enunciatarios guardados como JSON anidado.
- Una valoración se atribuye al experienciador sólo si pertenece a su punto de vista.

### Documentación

- Página e instructivo de posicionamientos, con casos reales, incluido uno donde se equivoca.
- Página del tablero, tutoriales y capturas rehechos. Las capturas usan textos y cuentas ficticios.
- Guía pública de solución de problemas y referencia técnica ampliada.

## [v0.7.0] — 2026-08-05

### Agregado

- `CHANGELOG.md` como registro público acumulativo.
- Guía interna de prueba piloto hacia v1.0.0.
- Estrategia documental y de pruebas para futuras versiones.
- Pruebas de regresión para transacciones SQLite, carga opcional del scraper y aliases de
  compatibilidad.
- Fuente `pagina12` para construir localmente corpus de artículos recientes desde el sitemap del
  medio, conservando metadata editorial.
- Género built-in `articulo_periodistico`, con chunking por párrafo, roles enunciativos propios y
  tipos periodísticos cerrados.
- Declaración y validación Pydantic de metadata de input específica por género.
- Bloques declarativos de contexto de género, con campos etiquetados y presupuesto aproximado por stage.
- Composición genérica de metadata de género en `summarizer`, `metadata`, `enunciation` y `emotions`.
- Interfaz común `ContextBlockProvider` para contexto dinámico de hilo, tecnolingüísticos, media,
  reframing y emociones materializadas, con alcance y presupuesto declarados.
- Guía pública de puntos de extensión para géneros y metadata propia.
- Snapshot de presentación del género persistido con cada run, independiente de la disponibilidad
  posterior del plugin.
- Presentación genérica de metadata de input en las tabs Revisión y Tabla.
- `metadata_genero.csv` en formato largo, con presencia explícita por campo para medir cobertura.
- Suite estable separada en contratos permanentes, pruebas de andamio e integraciones LLM opt-in.
- `FakeBackend`, fábricas derivadas de schemas y fixtures aisladas para pruebas sin GPU ni red.
- Contratos automatizados para CLI, DAG, gramática estructurada, persistencia, exportaciones y
  documentación generada.
- Integración continua con Ruff, mypy, contratos en Python 3.11/3.12, documentación generada y
  construcción del wheel.
- Línea de base progresiva de lint y tipado: Ruff bloquea errores de sintaxis, imports y reglas
  seguras; mypy estricto cubre una frontera explícita de archivos ya limpios y se ampliará por módulos.
- `.git-blame-ignore-revs` para excluir del análisis de autoría el formateo mecánico inicial.
- Selectores dinámicos sobre payloads de stages anteriores mediante notación punto en el mismo YAML
  de `--select`.
- Persistencia del alcance por stage y categoría `fuera de alcance` en el estado del CLI y del
  dashboard.
- Traducción SQL compartida de filtros JSON entre selectores de corrida y políticas de reintento.
- Arnés reproducible `scripts/val01_smoke.py` para preparar y verificar el smoke test multigénero con un único modelo local.

### Corregido

- La detección de emociones queda cerrada al vocabulario efectivo de la ontología del género: aliases se canonizan antes de persistir y las etiquetas ajenas se descartan con advertencia.
- El prompt emocional distingue emoción negada o ausente, predicado emocional y objeto léxico; evita interpretar `carezco de esperanza` como esperanza y `colmar la paciencia` como paciencia.
- La autoatribución ya no puede asignarse a un experienciador distinto del emisor por la presencia de una matriz en primera persona como `creo que` o `siento que`.
- En respuestas de redes, la cuenta destinataria directa se obtiene de la relación del hilo y no se describe falsamente como una mención textual.
- `audiencia_ambiente` se documenta como audiencia pública secundaria compatible con una respuesta directa.
- Los roles de destinatario del discurso periodístico se unifican entre el género
  `articulo_periodistico`, el tipo `periodistico_informativo` de `tuit` y
  `knowledge/tipos_discurso.json`: `lector_ciudadano`, `instancia_blanco` y
  `fuente_referente`.
- La destinación del discurso político usa como fuente primaria las definiciones de
  `knowledge/tipos_discurso.json`: los vocativos y la presencia física describen el auditorio, no
  prueban por sí solos posiciones pro, para o contradestinatarias.
- Los géneros orales pueden declarar `auditorio_oral`; cuando hay marcas situacionales y el modelo
  omite el público presente, se materializa un auditorio mínimo determinista.
- Las justificaciones del caracterizador rechazan deliberación interna, relecturas y referencias al
  prompt; solo admiten la decisión final y su evidencia textual.
- La stage `semas` registra también los referentes procesados con resultado vacío, evitando que el
  estado los muestre como pendientes y que una reanudación vuelva a procesarlos.
- La campaña de validación asigna el alias elegido a todas las stages LLM declaradas en el config; la primera
  corrida del artículo reveló que `semas` seguía usando `gemma4-31b`.
- En artículos periodísticos, la autoría declarada fija de forma determinista a la persona o firma
  emisora; el nombre del medio deja de sustituirla cuando `autoria` está presente.
- Los campos categoriales de la estructura enunciativa (`actor`, `nombre`, `clase`) rechazan
  etiquetas metalingüísticas como `enunciador` o `enunciatario`; las justificaciones conservan esa
  terminología analítica cuando corresponde.
- El adapter de Página/12 reconoce explícitamente el marcado actual
  `.p12Author .author-name .name`, incluida la ruta `/autores/`.
- Los reexports públicos `get_emociones` y `get_emociones_enriched` de la capa del dashboard se declaran explícitamente para que Ruff no los elimine como imports sin uso.
- La configuración inicial de lint ya no trata sugerencias de simplificación como errores de CI.
- El gate inicial de mypy usa Python 3.12 y una frontera explícita de archivos ya limpios; la deuda
  detectada en schemas, validators y backends queda registrada para adopción gradual.
- La importación general del CLI ya no requiere `beautifulsoup4` ni `lxml` hasta que se utiliza el
  scraper de Casa Rosada.
- Los errores de apertura o commit de una transacción SQLite ya no pueden quedar ocultos por un
  error secundario de rollback; los cursores transaccionales se cierran explícitamente.
- `modalidad` vuelve a ser opt-in en el pipeline default, en acuerdo con su contrato documentado y
  con el carácter opcional del extra `nlp`.
- Las tablas de la referencia HTML del CLI aprovechan el margen derecho disponible y mantienen
  legibles las columnas de opción, valor y default.
- El adapter de Página/12 ya no termina silenciosamente con cero resultados cuando el sitemap no
  expone URLs de artículos: utiliza como respaldo los feeds RSS oficiales y admite las URLs
  históricas basadas en identificador numérico.
- El cuerpo de las notas de Página/12 se recupera desde `Fusion.globalContent` cuando Arc XP no lo
  renderiza como párrafos en el HTML inicial.

### Cambiado

- Reorganización de la documentación interna de continuidad bajo `.dev/`.
- Separación entre pendientes activos, implementaciones realizadas y documentación histórica.
- Adaptación de las instrucciones de desarrollo de `.assistant/` a EmoParse.
- `emoparse.core.backend.grammar` delega en la implementación canónica de
  `emoparse.core.grammar`.
- Los módulos históricos de `emoparse.scraping` delegan en `emoparse.acquisition` y conservan sus
  imports compatibles.
- El system prompt base de `metadata` es neutral respecto del campo discursivo y utiliza el
  vocabulario cerrado declarado por el género cuando corresponde.
- `tuit` compone `metadata` y `enunciation` sobre los templates base; las reglas específicas se
  aportan mediante heurísticas y propiedades declarativas del género, sin duplicar el system
  prompt completo.
- Los valores estructurados de metadata de input se serializan como JSON válido en
  `discursos.csv` y en las descargas de la tab Tabla.
- La reanudación de un run sincroniza únicamente la sección reservada `_emoparse` de su config y
  conserva el config original del usuario.
- Los filtros del input se resuelven durante la ingesta; los filtros de payload empiezan a regir
  únicamente después de que su stage productora queda completa y afectan a las stages posteriores.

### Documentación

- Sitio HTML sincronizado con v0.6.5: pipeline completo, etapas digitales, backends, selección
  parcial y fuentes de adquisición vigentes.
- Ayuda de `run --stages` derivada del DAG canónico y referencia de comandos actualizada.
- Nuevo diagrama de dependencias para las veinte stages actuales.
- Incorporación de la actualización de tutoriales como requisito de cada versión minor o major.
- Auditorías técnica, de estilo y documental de la línea de base v0.6.5.
- Clasificación de la suite histórica para recuperación selectiva, sin usar contratos retirados como
  compuerta de aceptación.
- Validación local del corpus piloto: 24 artículos de Página/12 extraídos e ingeridos sin fallos.
- Registro explícito de la auditoría futura de campos editoriales por sitio, incluida la cobertura
  nula de `volanta` en la muestra piloto, antes de generalizar el scraper periodístico.

## [v0.6.5] — línea de base

v0.6.5 es la primera versión tomada como línea de base por este changelog. Los cambios anteriores
se consultan en el historial de Git y la documentación histórica del proyecto.

### Contexto intradocumental de anotación

- Se incorporaron instantáneas reproducibles de metadata y unidades vecinas para artículos y
  discursos del golden v2.
- El servicio de anotación distingue contexto conversacional externo y contexto contenido en el
  mismo documento, sin usar resultados de modelos para orientar al anotador.
