# Valoraciones

Para cada unidad (un post, un párrafo) dice quién valora qué, con qué orientación, por qué y en qué palabras. Por ejemplo, en un párrafo de un discurso oficial sobre el tipo de cambio encontró:

| Responsable | Objeto | Orientación |
|---|---|---|
| enunciador | la devaluación | desfavorable |
| enunciador | la mejora de la competitividad mediante la reducción de impuestos, regulaciones y costos internos | favorable |

Es optativo: no se activa solo y no comparte prompts, caché ni configuración con las demás etapas. Se puede usar de dos maneras, con el mismo resultado:

- **Sobre una corrida**, para verlo en el tablero: `emoparse valorar`, o la etapa `valoraciones` de `emoparse run`.
- **Suelto**, con archivos propios y sin tocar ninguna base: `python -m emoparse.valoracion`.

## Uso

Desde la carpeta del repositorio. La primera orden se corre una sola vez: instala el analizador sintáctico (spaCy, en CPU) en un entorno aparte, `~/.local/share/emoparse/parser-es`.

### Sobre una corrida

```bash
.venv/bin/python -m emoparse.valoracion preparar
emoparse valorar --db runs/CORRIDA.sqlite --binario LLAMA_SERVER
```

`--maximo 10` analiza como mucho diez unidades de las que faltan. `--importar CARPETA` suma los resultados del módulo suelto sin volver a analizar. La traza queda en `runs/CORRIDA/valoraciones/`.

Dentro del pipeline: `emoparse run ... --stages ...,valoraciones`, con la variable `EMOPARSE_LLAMA_SERVER` apuntando al programa, o con un modelo `llama_server` ya iniciado asignado a `pipeline.stages.valoraciones`. Corre última, cuando ya se liberó la memoria de video.

### Suelto

```bash
.venv/bin/python -m emoparse.valoracion preparar
.venv/bin/python -m emoparse.valoracion analizar --base RUN.sqlite --salida CARPETA --binario LLAMA_SERVER
```

`--binario` inicia un servidor propio con Gemma 4 31B y lo cierra al terminar. Sin esa opción usa uno ya iniciado (`--url`). `--maximo 10` limita la corrida a las primeras diez unidades. Si se interrumpe, la misma orden continúa donde quedó.

En lugar de `--base` se puede usar `--jsonl`, con una unidad por línea: `codigo` y `texto` obligatorios; `indice`, `anterior`, `posterior`, `resumen`, `genero`, `fecha`, `fuente`, `titulo` y `autor_handle` optativos.

## Resultados

- `posiciones.csv`: una fila por posición, para leer en una planilla.
- `unidades.jsonl`: lo mismo con todo el detalle, incluidas las variantes agrupadas.
- `solicitudes.jsonl`: cada consulta a Gemma y su respuesta.

La columna `deteccion` indica cómo se encontró el acto: `localizada` por el camino principal, `directa` si sólo lo vio la lectura libre y hubo que rescatarlo. Los rescatados son los primeros que conviene revisar.

## Cómo funciona

1. Escribe una nota breve sobre la unidad.
2. Divide la unidad en ventanas de tres oraciones e identifica las voces: la propia y las citadas.
3. Busca valoraciones por dos caminos: uno lee el texto libremente; el otro elige entre fragmentos señalados por el análisis sintáctico.
4. Cruza ambos. Lo que encuentra uno solo se vuelve a ubicar en el texto antes de aceptarlo.
5. Para cada acto precisa el objeto, la orientación y la justificación, y agrupa las repeticiones.

Las respuestas están restringidas por gramáticas: las citas sólo pueden ser texto literal de la unidad.

## Qué se midió

En 36 unidades nuevas de tres géneros encontró 63 de 74 valoraciones (85 %), con 2 errores en 78 posiciones. La configuración se eligió entre dos después de esa medición, no antes: la cifra puede ser algo optimista.

Límites conocidos:

- La revisión fue asistida, no una anotación humana independiente.
- Si quien habla está elidido o no tiene nombre, la fuente puede quedar mal atribuida.
- Tarda cerca de 55 segundos por unidad, y más cuantas más valoraciones tenga.
- Se midió con unidades de hasta 1.300 caracteres. Los párrafos más largos de un discurso se dividen entre oraciones.
- Una unidad que no entra en el contexto figura como `no_analizada`, con el motivo. Nunca se recorta en silencio.

Instructivo paso a paso, con ejemplos: `tutorial/tutorial_posicionamientos.md`.
