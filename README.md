# EmoParse v0.8.0

> Análisis de emociones en discursos con modelos de lenguaje locales.

EmoParse procesa corpus de discursos presidenciales, artículos periodísticos y posts y devuelve, para cada unidad de análisis, una caracterización semiótica de las emociones que la atraviesan: qué actor las experimenta, si el discurso las presenta como realizadas, con qué foria (la orientación entre lo agradable y lo desagradable), dominancia, intensidad, duración, temporalidad histórica y aspecto gramatical, y cuál es la fuente que la desencadena. Opcionalmente realiza un análisis actancial de cada emoción (mediador, verificadores normativo y observacional, operador de modificación y polaridad) y homogeneiza actores y emociones para habilitar el análisis agregado del corpus. También puede registrar **posicionamientos**: quién valora qué, a favor o en contra, y con qué palabras.

EmoParse incluye tres géneros. `discurso_presidencial` trabaja por frases; `articulo_periodistico` trabaja por párrafos y conserva el contexto editorial; `tuit` trata cada post como un enunciado compuesto por texto, hashtags, menciones, emojis, tecnografismos e imágenes, preserva la estructura conversacional y agrega análisis de redes. Ver [Artículo periodístico](#artículo-periodístico) y [Género tuit](#género-tuit-discurso-nativo-digital).

Está pensado para investigadores en lingüística, semiótica, ciencias del lenguaje y análisis del discurso que necesitan procesar corpus extensos sin renunciar a la trazabilidad ni al marco teórico.

- **Reproducible**: una base de resultados por corrida, versionado fino de prompts y ontologías, semilla fija.
- **Trazable**: cada emoción detectada lleva su justificación textual y queda enlazada a la unidad original.
- **Local-first**: el recorrido predeterminado usa modelos locales, dentro del proceso con llama.cpp, mediante `llama-server` o vía LM Studio. También puede usar OpenAI o Anthropic de forma explícita por stage; en ese caso los prompts de esas stages se envían al proveedor remoto.
- **Extensible**: el pipeline (la cadena de etapas del análisis) está organizado como un grafo declarativo; sumar géneros, fuentes de adquisición o agentes es código aislado. La arquitectura completa está en [`docs/arquitectura.md`](docs/arquitectura.md), el mapa de extensiones en [`docs/puntos_de_extension.md`](docs/puntos_de_extension.md) y los diagnósticos habituales en [`docs/solucion_de_problemas.md`](docs/solucion_de_problemas.md).

![Evolución emocional de tres discursos: barras eufóricas hacia arriba, disfóricas hacia abajo y una línea con la inclinación de cada tramo](docs/assets/img/evolucion.png)

*Evolución emocional de tres discursos. Salvo indicación, las capturas usan textos ficticios, escritos para la demostración.*

---

> 📖 **[Documentación completa (v0.8.0) →](https://alexdcolman.github.io/EmoParse/)**

---

## Requisitos

- Python 3.11+
- git
- GPU recomendada (la placa de video, que acelera mucho el análisis; NVIDIA con CUDA, AMD con ROCm). Sin ella el programa funciona, más lento.

---

## Instalación

```bash
git clone https://github.com/alexdcolman/EmoParse.git
cd EmoParse

python -m venv .venv
source .venv/bin/activate   # Linux/macOS
# .venv\Scripts\activate    # Windows

# Instalación con backend local + tablero + scraping
pip install -e ".[llamacpp,ui,scraping]"
```

Los extras disponibles son `llamacpp`, `lmstudio`, `ui`, `informes` (Word e imágenes), `nlp`, `scraping`, `scraping_selenium`, `bluesky` (adquisición de posts vía AT Protocol; Mastodon no requiere extra), `techno` (parsing de emojis con secuencias compuestas), `network` (análisis de redes), `embeddings` (agrupamiento semántico de textos), `analytics`, `agents`, `data`, `utils`, `dev` y `all`. Ver el detalle en la documentación.

La etapa `modalidad` usa spaCy (extra `nlp`) y un modelo en español; instalalo una vez con:

```bash
pip install -e ".[nlp]"
python -m spacy download es_core_news_md
```

El repositorio incluye dos perfiles de contenedor que se construyen localmente desde el código fuente: `emoparse:cpu`, preparado para el tablero y backends compatibles con OpenAI, y `emoparse:cuda`, que compila `llama-cpp-python` con soporte CUDA. No incorporan modelos, corpus, bases ni credenciales: esos recursos se montan desde afuera. Estos perfiles se construyen localmente desde fuente y no son imágenes oficiales publicadas. El perfil CUDA requiere NVIDIA Container Toolkit y se ejecuta con acceso explícito a la GPU (`docker run --gpus all ...`); el driver del host se inyecta en runtime y no forma parte de la imagen.

```bash
docker build -f docker/Dockerfile.cpu -t emoparse:cpu .
docker build -f docker/Dockerfile.cuda -t emoparse:cuda .

# Smokes sin modelo real
python scripts/container_smoke.py --profile cpu --image emoparse:cpu --no-build
python scripts/container_smoke.py --profile cuda --image emoparse:cuda --no-build
```

Si un alias usa `backend: llama_server` y declara el GGUF en `path`, EmoParse puede construir el
comando de lanzamiento, ejecutarlo en primer plano y comprobar después la configuración observable
del servidor. El backend del pipeline no cambia por usar este comando: cada stage sigue usando el
alias declarado en `pipeline.stages`. `llama-server` se obtiene desde llama.cpp; una compilación CUDA
mínima puede hacerse fuera del repositorio de EmoParse así:

```bash
git clone https://github.com/ggml-org/llama.cpp.git ~/tools/llama.cpp
cd ~/tools/llama.cpp
cmake -B build -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target llama-server -j "$(nproc)"
./build/bin/llama-server --version

cd /ruta/a/EmoParse
# Ver el perfil efectivo sin iniciar procesos
emoparse server --config config.yaml --model mi-modelo-server \
  --binary ~/tools/llama.cpp/build/bin/llama-server --dry-run

# Iniciar llama-server en primer plano
emoparse server --config config.yaml --model mi-modelo-server

# Desde otra terminal, comprobar salud, slots y contexto observable
emoparse server --config config.yaml --model mi-modelo-server --check
```

Para modelos MoE, los campos `cpu_moe: true` y `n_cpu_moe: N` se traducen a las opciones homónimas
del ejecutable `llama-server`; son mutuamente excluyentes y no se aplican al backend `llama_cpp`
in-process. `server_parallel` fija los slots del servidor y `pipeline.parallel` la concurrencia que
solicita EmoParse. `cache_reuse` es opcional: algunos contextos de llama.cpp no admiten el
desplazamiento necesario y lo desactivan al iniciar; en ese caso debe declararse `0`. La configuración
efectiva declarada y, cuando el server se usa, la observada se conservan dentro del snapshot del run.

OpenAI y Anthropic son backends remotos opt-in y usan el cliente HTTP incluido en la instalación base. Cada alias declara `model_id` y la variable de entorno que contiene la credencial; `precio_input` y `precio_output`, si se informan, se expresan en USD por millón de tokens y alimentan una estimación en `run_metrics`. Las claves no se guardan en el snapshot del run ni participan de la cache. No hay routing remoto por defecto.

```yaml
models:
  mi-openai:
    backend: openai
    model_id: gpt-model-id
    api_key_env: OPENAI_API_KEY

  mi-anthropic:
    backend: anthropic
    model_id: claude-model-id
    api_key_env: ANTHROPIC_API_KEY
```

Para usar uno de estos aliases, asignalo explícitamente a una stage en `pipeline.stages`. El cache de EmoParse sigue funcionando y `--budget-tokens` continúa imponiendo un techo de tokens nuevos; `emoparse metrics` muestra el costo estimado cuando el alias declara precios.

---

## Quickstart

```bash
# 1. Copiar el config de ejemplo y ajustarlo
cp config.example.yaml config.yaml

# 2. Bajar al menos un modelo GGUF a models/
#    (ver la documentación para recomendaciones)

# 3. Correr el pipeline sobre un CSV de discursos
emoparse run \
  --config config.yaml \
  --input data/discursos.csv \
  --genre discurso_presidencial \
  --run-id mi_run

# 4. Explorar resultados
emoparse app
```

Para ver el tablero sin modelos ni placa de video, el repositorio incluye un ejemplo ya analizado: ver [Posicionamientos](#posicionamientos).

El input mínimo es un CSV con columnas `codigo` (identificador único) y `contenido` (texto). Si un corpus tabular viene de otro sistema con nombres de columnas, delimitador, codificación o fila de encabezado diferentes, se puede diagnosticar con `emoparse doctor`, generar una propuesta editable con `emoparse ingest-map` y pasar ese YAML a `run --mapping`. El diagnóstico no modifica el corpus y las columnas que no se mapean se conservan como metadata del input.

EmoParse también incluye un scraper para Casa Rosada:

```bash
emoparse scrape --source casarosada \
  --output data/discursos.csv \
  --from 2024-01-01 --to 2024-12-31
```

Para iterar sin correr el corpus entero, `run` acepta `--select`. El mismo YAML puede filtrar campos del input y resultados de stages anteriores mediante notación punto, por ejemplo `metadata.tipo_discurso` o `enunciation.enunciador.nombre`. Los filtros del input se resuelven al ingerir; los de payload empiezan a regir después de que su stage productora queda completa y solo afectan a las stages posteriores. `emoparse status` separa lo pendiente, lo no aplicable y lo excluido por el selector.

```bash
emoparse run --config config.yaml --input data/discursos.csv \
  --run-id mi_run --select data/ejemplos/seleccion_payload_v070.yaml
```

Los ejemplos están en `data/ejemplos/seleccion.yaml` y `data/ejemplos/seleccion_payload_v070.yaml`. Una corrida posterior sin selector procesa lo que quedó fuera de alcance sin repetir los resultados ya persistidos.

Para corridas largas, `--budget-tokens N` fija un techo acumulado de tokens nuevos para esa DB. Cuando se alcanza, la corrida queda pausada de forma controlada y puede retomarse con `--resume` y un techo mayor. Las respuestas reutilizadas desde cache no consumen presupuesto nuevo.

---

## Comandos disponibles

```
emoparse app         Abre el tablero
emoparse run         Ejecuta el pipeline completo
emoparse valorar     Suma posicionamientos (quién valora qué) a una corrida existente
emoparse server      Prepara, comprueba o lanza llama-server desde el config
emoparse doctor      Diagnostica un CSV de terceros sin modificarlo
emoparse ingest-map  Propone un mapping YAML editable para un CSV de terceros
emoparse scrape      Adquiere discursos y artículos desde una fuente registrada
emoparse acquire     Adquiere posts (Bluesky, Mastodon, X API, dumps JSONL/CSV) a un corpus incremental
emoparse cite-corpus Construye una SQLite satélite desde relaciones estructurales entre posts
emoparse follows     Adquiere el grafo de seguimiento entre las cuentas del corpus
emoparse informe     Escribe un informe con reglas, donde cada cifra lleva a sus textos
emoparse precios     Lista o actualiza los precios de los modelos externos
emoparse network     Construye y analiza las redes de un run (interacción, similitud, semántica)
emoparse eval        Evaluación de validez: golden sets, acuerdo inter-anotador, controles
emoparse status      Resumen pending/failed/completed por stage
emoparse inspect     Estado completo de un discurso particular
emoparse rehacer     Rehace una etapa con otra versión de sus prompts, en una corrida aparte
emoparse retry       Limpia errores para reintentar
emoparse validate    Corre los validadores semióticos sobre las emociones
emoparse modalidad   Clasifica la modalidad referencial de los vínculos (sin LLM)
emoparse semas       Mantenimiento de semas de referentes canónicos
emoparse judge       Resumen de veredictos del segundo modelo
emoparse metrics     Métricas persistidas por stage
emoparse stats       Estadísticas del cache
emoparse export      Exporta las tablas a CSV
```

Todos aceptan `--help`. La referencia completa, con todas las opciones de cada comando, está en [`docs/comandos.md`](docs/comandos.md) y en la página **Comandos** del sitio; se genera desde el propio CLI con `python scripts/gen_cli_reference.py`.

`emoparse cite-corpus` parte de una SQLite de posts ya preparada y construye otra SQLite físicamente separada con los posts externos alcanzados por respuestas, raíz de hilo, citas y reposts. El satélite conserva vínculos tipados con el corpus origen, declara `marco = bola_de_nieve`, usa profundidad 1 por defecto y no ejecuta stages LLM.

`emoparse export` genera `discursos.csv`, `metadata_genero.csv`, `frases.csv` y `emociones.csv`. La metadata propia de cada género se conserva en `discursos.csv` con nombres estables y también se ofrece en formato largo, con etiquetas y presencia por campo, dentro de `metadata_genero.csv`.

Las flags globales `-v` / `-q` regulan el detalle en consola. Además, cada corrida escribe su propio log en `logs/`, siempre en nivel DEBUG, con rotación; `--log-dir` cambia el destino y `--no-log-file` lo desactiva.

---

## El tablero

`emoparse app` abre una aplicación en el navegador que lee las corridas. La portada propone preguntas y cada una lleva a la página que la responde. Un mismo **recorte** del corpus (período, cuenta, hilo, hashtag, medio, sección, tipo de discurso o textos elegidos) rige todas las páginas.

| Sección | Qué contiene |
|---|---|
| **Emociones** | Evolución, quién siente qué, perfiles, foria e intensidad, co-ocurrencias |
| **Posicionamientos** | Qué se valora, coincidencias y conflictos, emoción y posición, temas |
| **Redes y circulación** | Redes por interacción, contenido, historia emocional o posiciones; hilos y citas, hashtags, marcas del dispositivo |
| **Leer y buscar** | Búsqueda en contexto, simulacros, tabla con exportación |
| **Revisar** | Emociones, referentes, enunciación, deixis, posiciones, objetos, muestra para dos revisores |
| **Informes** | Resultados escritos con reglas, con gráficos explicados; descarga en HTML, Word, imágenes y CSV |
| **Taller** | Comparar modelos y corridas, ver y editar los prompts, comparar antes y después |
| **La corrida** | Estado por etapa, alertas, armado de comandos |

Las correcciones se guardan aparte de lo que produjo el modelo y se pueden revertir. El color codifica la foria en todas las páginas: verde petróleo eufórica, rojo ladrillo disfórica, ocre ambifórica, gris oliva afórica. El recorrido completo está en [El tablero](https://alexdcolman.github.io/EmoParse/tablero.html).

**Informes.** `emoparse informe --db runs/mi_run.sqlite --plantilla panorama` escribe un informe sin usar un modelo: el mismo recorte da siempre el mismo texto. Cada cifra lleva a los textos que la sostienen, y cada gráfico explica cómo se lee, qué muestra y qué no permite concluir. Word y las imágenes requieren el extra `informes`.

**Mejorar un resultado.** Desde la página donde se ve un error, «De dónde sale» lleva al prompt, la heurística o la ontología que lo produjo. El texto se modifica en una versión con nombre, se prueba en algunos textos con `emoparse rehacer` y se compara en «Antes y después». La corrida original no cambia. Una versión también puede usarse en una corrida entera con `emoparse run --con-version NOMBRE`.

---

## Posicionamientos

Para cada párrafo o post, registra quién valora qué, con qué orientación, por qué y en qué palabras. Por ejemplo, en «La devaluación es una propuesta cortoplacista» registra a quien enuncia, en contra de la devaluación.

El repositorio trae doce párrafos de discursos oficiales ya analizados. Para verlos en el tablero alcanza con el extra `ui`, sin modelos ni placa de video:

```bash
emoparse run --config config.example.yaml \
  --input data/ejemplos/posicionamientos/discursos.csv \
  --genre discurso_presidencial --run-id ejemplo --prepare-only

emoparse valorar --db runs/ejemplo.sqlite \
  --importar data/ejemplos/posicionamientos/resultados

emoparse app
```

![Qué se valora: objetos en contra hacia la izquierda y a favor hacia la derecha](docs/assets/img/que-se-valora.png)

*El ejemplo incluido. Doce discursos presidenciales de 2026, según Casa Rosada.*

Para un corpus propio hacen falta `llama-server`, Gemma 4 31B (`gemma-4-31B-it-Q4_K_M.gguf`, unos 19 GB) y una placa de 24 GB. Tarda cerca de un minuto por unidad y se puede interrumpir:

```bash
python -m emoparse.valoracion preparar     # una sola vez
emoparse valorar --db runs/mi_run.sqlite --binario ~/tools/llama.cpp/build/bin/llama-server
```

En 36 unidades nuevas encontró 63 de 74 valoraciones (85 %) y se equivocó en 2 de las 78 posiciones propuestas. La revisión fue asistida por un modelo y no equivale a una anotación humana independiente. El error típico es la voz: en una cita donde no se nombra a quien habla, la posición puede quedar atribuida a otro. El [instructivo](tutorial/tutorial_posicionamientos.md) recorre el proceso y muestra casos reales, incluidos los que salen mal.

---

## Foco de análisis, referentes y deixis

Por defecto `emoparse run` detecta emociones de todos los experienciadores. Para acotar el análisis a ciertos roles, `run` acepta `--enunciador`, `--enunciatarios` y `--actores` (combinables).

Las marcas discursivas de actores, experienciadores y fuentes se agrupan en una base de menciones y se vinculan a **referentes canónicos** (la unidad bajo la cual convergen las distintas expresiones que remiten a lo mismo: "el presidente", "Milei", "el jefe de Estado"). El agrupamiento es automático y conservador (correferencia léxica, inferencia dominante del modelo, deixis de 1ª persona y match contra una base de referentes conocidos), de modo que es preferible que queden casi-duplicados sin unir antes que fusionar dos referentes distintos. La revisión humana (agrupar, aceptar, reasignar, fusionar, asignar semas) está en **Revisar, Referentes**.

Una emoción nunca agrupa dos o más experienciadores: si más de un actor la experimenta, se desdobla en una emoción por experienciador, cada una con su propio estatuto de realización. La **fuente**, en cambio, puede combinar entidades sin multiplicar simulacros: "libertarios, radicales y macristas" desencadena una sola indignación con sus tres referentes resueltos juntos. Esa resolución vive en un único módulo que comparten el pipeline, el tablero y la exportación.

Para revisar a escala, esa página incluye **acciones masivas** (aceptar/rechazar en lote filtrando por estado, modalidad, función y referentes) y **fusiones sugeridas**: un detector de casi-duplicados por bloques y similitud léxica, opcionalmente semántica, que propone grupos para fusionar con revisión humana, sin pasar toda la base por un modelo de lenguaje.

![Revisar referentes, con el panel de fusiones sugeridas](docs/assets/img/revisar-referentes.png)

La etapa `enunciation` resuelve el enunciador antes del análisis principal: en géneros clásicos, un sub-paso con prompt mínimo devuelve su denominación normalizada ("el presidente Javier Milei" → "Javier Milei"); en el género `tuit` el enunciador es la cuenta autora del post, sin inferencia. Con el enunciador fijado, el prompt principal identifica enunciatarios, auditorio y colectivos de identificación, siempre como referentes concretos y nunca como etiquetas de rol. Una base persistida (`knowledge/enunciacion_kb.json`) acumula el repertorio conocido de cada enunciador y entra como contexto en corridas futuras, con libertad del modelo para proponer identificaciones nuevas.

La etapa opcional `deixis` resuelve las marcas de 1ª y 2ª persona ("yo", "nosotros", "veamos") a los referentes concretos identificados por `enunciation`, con asignación posiblemente múltiple. Sus sugerencias se revisan en **Revisar, Deixis**, que las inscribe en la marca sin decidir por sí sola: como una marca pertenece a toda la unidad, qué referente rige cada simulacro se decide por emoción y por rol.

La etapa opcional `modalidad` clasifica **cómo** se sostiene cada vínculo marca ↔ referente. Usa cuatro modalidades: `designacion` (nombra o categoriza directamente), `referencia_gramatical` (deixis o morfología), `predicacion` (la construcción verbal construye como referente un evento, proceso o estado) e `identificacion_inferencial` (identificación semántica o discursiva suficientemente sostenida). Un pre-pass con spaCy resuelve solo los casos seguros y el modelo interviene en los ambiguos. Si ninguna modalidad sostiene legítimamente una arista, queda señalada para revisión upstream en lugar de forzar una clasificación.

---

## Artículo periodístico

El género `articulo_periodistico` analiza cada nota por párrafos y conserva su contexto editorial: medio, sección, volanta, subtítulo, autoría, agencia, epígrafe e idioma. La firma extraída funciona como punto de partida para el enunciador, mientras que las voces citadas y los demás actores se reconstruyen a partir del texto.

```bash
# 1. Adquirir artículos públicos de Página/12
emoparse scrape --source pagina12 --max 24 \
  --output data/articulos.csv

# 2. Preparar la base y revisar la segmentación sin ejecutar modelos
emoparse run --config config.yaml \
  --input data/articulos.csv \
  --genre articulo_periodistico \
  --run-id articulos \
  --prepare-only

# 3. Ejecutar las etapas elegidas
emoparse run --config config.yaml \
  --input data/articulos.csv \
  --genre articulo_periodistico \
  --run-id articulos \
  --resume \
  --stages summarizer,metadata,enunciation,emotions,explode_emotions,normalize_emotions,characterizer
```

El tablero muestra los datos editoriales junto a cada unidad y `emoparse export` los conserva también en `metadata_genero.csv`. Ver la página [Artículos periodísticos](docs/periodistico.html) y el [tutorial completo](tutorial/tutorial_articulo_periodistico.md).

---

## Género tuit (discurso nativo digital)

El género `tuit` adapta el marco a posts de redes sociales, donde el texto es un **tecnodiscurso**: los hashtags, menciones, emojis, alargamientos y mayúsculas son materia enunciativa a analizar. El principio del subsistema es anotar sin borrar: el texto nunca se altera y cada elemento se extrae con sus offsets a una tabla aparte.

```bash
# 1. Adquirir un corpus (Bluesky, Mastodon o X API; también importa JSONL o CSV)
emoparse acquire --source bluesky --query "#tarifazo" --lang es \
    --max 500 --out data/tarifazo.jsonl

# 2. Analizarlo
emoparse run --config config.yaml --genre tuit \
    --input data/tarifazo.jsonl --run-id tarifazo01

# 3. Redes de interacción
emoparse network --db runs/tarifazo01.sqlite --export-dir exports/red
```

Qué agrega el género respecto del pipeline clásico:

- **`technoparse`** (determinista, sin modelo): extrae hashtags, @menciones, URLs, emojis y tecnografismos con offsets. Cada @handle siembra un referente canónico con vínculo aceptado, poblando la base de menciones antes de cualquier inferencia.
- **Contexto conversacional**: cada post se analiza junto al post que abrió la conversación y a los que responde, como contexto de desambiguación y no como fuente de emociones. Los hilos se reconstruyen en la ingesta.
- **`reframing`**: clasifica la operación de citas y reposts con comentario (adhesión / ironía-distancia / denuncia / difusión neutra) y qué hace el citador con el afecto que pone a circular (lo asume, lo semiotiza o no lo retoma), para no atribuirle a quien denuncia la euforia que exhibe. Lo clasificado es siempre una operación del citador, que sí está en el corpus, y no una propiedad del citado, que puede no estarlo. Cuando el citado ya fue analizado, recibe su inventario emocional en lugar de reinferirlo; cuando no está en el corpus, lee la copia que el propio citador trae en su payload. Cada clasificación registra sobre qué evidencia se hizo. Corre con una unidad por llamada al modelo, no en lotes.
- **`emoji_affect`**: un léxico curado resuelve los emojis inequívocos sin modelo; los ambiguos (😂 ¿risa o burla?) se desambiguan en contexto. La unidad es la racha, no la pulsación: 🤣🤣🤣 es un gesto intensificado y se resuelve una vez, mientras que dos apariciones separadas del mismo emoji son usos distintos y se resuelven por separado.
- **`hashtag_semiotics`**: analiza el funcionamiento de cada hashtag en cada post donde aparece (tópico / afiliación-consigna / evaluativo / irónico / campaña), con su acoplamiento y la foria de ese uso; la caracterización a nivel corpus se deriva por agregación.
- **`tecno_usage`**: caracteriza el uso pragmático de cada @mención (interpelar, confrontar, exponer, citar, agradecer, convocar, marcar afiliación), de cada tecnografismo (énfasis, grito, ironía, celebración, rótulo temático, reticencia) y de cada URL (fuente/prueba, autopromoción, convocatoria, enlace temático).
- **Enunciación anclada al dispositivo**: el enunciador es la cuenta autora y el auditorio se construye de forma determinista (seguidores, un auditorio por hashtag, un destinatario por mención). Los roles enunciativos dependen del tipo de discurso que resuelve `metadata`: pro/para/contradestinatario (Verón) en el político, lector-ciudadano / instancia-blanco / fuente-referente (Charaudeau) en el periodístico, y tríadas análogas en institucional, humor/meme, personal-cotidiano y promocional. A ellos se suman dos posiciones transversales del dispositivo: destinatario mencionado y audiencia ambiente.
- **`vision_describe`** (opcional): describe las imágenes adjuntas con un modelo de visión y esa descripción entra como contexto del análisis emocional.
- **Ontología ampliada**: emociones del discurso político en redes (burla, hartazgo, vergüenza ajena, diversión) restringidas por género sobre una base compartida.

![Hilos y citas: el árbol conversacional con la foria de cada post](docs/assets/img/hilos.png)

**Redes.** El tablero calcula al abrir la página las redes de interacción, de historia emocional y de posiciones, con sus comunidades. `emoparse network` sirve para lo demás: calcula métricas por nodo con semilla fija, perfiles fóricos por comunidad y matrices de transición padre→respuesta; con `--flujo`, el contagio por tipo de emoción; con `--semantico`, prepara el parecido de contenido, y con `--export-dir` exporta a GEXF para Gephi. El parecido entre simulacros y entre contenidos vale para cualquier género. `emoparse follows` adquiere aparte el grafo de seguimiento entre las cuentas del corpus.

![Red de interacción entre cuentas, con el color según la comunidad](docs/assets/img/redes.png)

La adquisición respeta los términos de cada plataforma e incluye seudonimización opcional (`--pseudonymize`) con alias estables que preservan la estructura de hilos y redes. Ver `src/emoparse/acquisition/README.md` para las consideraciones éticas.

---

## Evaluación de validez

`emoparse eval` implementa el circuito de validación: exportar una muestra estratificada para **anotación humana a ciegas** (`--make-sample`), calcular el **acuerdo inter-anotador** con alpha de Krippendorff (`--agreement`, implementación propia verificada contra los valores publicados), construir un **golden set** de regresión y comparar cada run contra él (`--golden`: precisión/recall/F1 de detección más accuracy por dimensión), y medir la **sobre-detección** sobre corpus de control sin carga emocional (`--control`). El manual de anotación vive en `evals/manual_anotacion.md`; el protocolo convierte cada cambio de prompt u ontología en un experimento medible.

---

## Desarrollo y pruebas

La suite ordinaria no requiere GPU, red ni un modelo real. Los contratos permanentes bloquean la
integración; el andamio se ejecuta y se informa sin bloquear cambios internos deliberados.

```bash
python -m pip install -e ".[dev,scraping,ui,informes,network]"

ruff check src tests scripts
ruff format --check src tests scripts
mypy

python -m pytest tests/contrato -q
python -m pytest tests/andamio -q
python -m pytest -m "not llm" -q
python scripts/gen_cli_reference.py --check
```

El alcance inicial de mypy está declarado en `tool.mypy.files` dentro de `pyproject.toml`. Se amplía
solo cuando los archivos incorporados quedan limpios en modo estricto.

GitHub Actions repite lint, tipado, contratos en Python 3.11 y 3.12, documentación generada y
construcción del wheel. Las integraciones con backends reales son opt-in y se documentan en
`tests/integracion_llm/README.md`.

---

## Estado del proyecto

EmoParse está en **beta**. La arquitectura es estable; las ontologías y heurísticas semióticas (en `knowledge/`) se siguen refinando. Reportes de issues y pull requests son bienvenidos.

---

## Licencia

[MIT](https://github.com/alexdcolman/EmoParse/blob/main/LICENSE).

Si lo usás en una publicación académica, una referencia al repositorio es bienvenida y ayuda a sostener el proyecto.

---

## Autoría

Este proyecto fue desarrollado en el marco de una investigación sobre análisis automático de emociones en discursos por:

- **[Alex Colman](https://independent.academia.edu/AlexColman1)**

Para dudas o colaboraciones, podés contactarme vía GitHub o correo: alexdcolman@gmail.com

---

## Agradecimientos

Agradezco especialmente a [Mathi Gatti](https://mathigatti.com/) y a [Martín Schuster](https://www.flacso.org.ar/docentes/schuster-martin-ivan/) por la orientación en el desarrollo del proyecto.

[Laura Bonilla](https://www.researchgate.net/profile/Laura-Bonilla-Neira) me está ayudando a desarrollar la adaptación de EmoParse para análisis de tuits (género `tuit`).

---

## ¿Querés colaborar?

Pull requests, issues o sugerencias son bienvenidas.
