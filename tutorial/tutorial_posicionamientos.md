# Instructivo de EmoParse: posicionamientos

*Para analistas del discurso y cientistas sociales. No hace falta experiencia en programación: cada
paso indica qué escribir. Qué es una posición, con ejemplos, está explicado en la
[página de posicionamientos](https://alexdcolman.github.io/EmoParse/posicionamientos.html).*

## Qué vas a lograr

Vas a tener, para un corpus ya cargado en EmoParse, una lista de posiciones: quién valora qué, a
favor o en contra, con qué palabras y por qué. Con eso podés responder preguntas como:

- ¿qué medidas, personas o ideas se defienden y cuáles se atacan?
- ¿lo dice quien escribe o una voz citada?
- ¿quiénes coinciden sobre un mismo objeto y quiénes se enfrentan?
- ¿qué emociones aparecen junto a cada posición?

El recorrido tiene dos partes. La primera usa un ejemplo ya resuelto y lleva diez minutos en
cualquier computadora. La segunda analiza tu corpus y necesita una placa de video.

## Parte 1 — Con el ejemplo incluido

### 1. Instalar

Necesitás Python 3.11 o superior y git.

```bash
git clone https://github.com/alexdcolman/EmoParse.git
cd EmoParse
python -m venv .venv
source .venv/bin/activate
pip install -e ".[ui]"
```

Si ya tenés EmoParse instalado, alcanza con abrir la terminal en su carpeta y activar el entorno.

### 2. Crear la corrida

El ejemplo son doce párrafos de discursos presidenciales de 2026, publicados por Casa Rosada. Este
comando los carga sin usar ningún modelo:

```bash
emoparse run --config config.example.yaml \
  --input data/ejemplos/posicionamientos/discursos.csv \
  --genre discurso_presidencial --run-id ejemplo --prepare-only
```

Al terminar informa 12 textos y 36 unidades. Las unidades son oraciones; las posiciones se analizan
por párrafo.

### 3. Sumar las posiciones

El análisis de esos párrafos ya está hecho. Se importa así:

```bash
emoparse valorar --db runs/ejemplo.sqlite \
  --importar data/ejemplos/posicionamientos/resultados
```

Tiene que responder `12 de 12 unidades sumadas a ejemplo.sqlite.`

### 4. Verlas en el tablero

```bash
emoparse app
```

Se abre en el navegador. A la izquierda, en **Corrida**, elegí `ejemplo`. Después entrá a
**Posicionamientos, Qué se valora**.

![Qué se valora](../docs/assets/img/que-se-valora.png)

Hay 30 posiciones. Cada fila es un objeto: lo que está en contra va hacia la izquierda y lo que está a
favor, hacia la derecha. Debajo del gráfico están los textos, con la evidencia resaltada y el objeto
subrayado.

### 5. Revisar tres casos

Entrá a **Revisar, Posicionamientos** y elegí el texto arriba a la derecha.

**Un acierto.** En el discurso de la Argentina Oil & Gas Expo (`discurso-05`) hay tres posiciones: dos en contra de la
devaluación y una a favor de bajar impuestos y regulaciones. Una de las dos primeras sale de una
ironía («si devaluar sirviera para ser competitivos…»). Tocá **Aceptar** en las tres.

**Un objeto demasiado amplio.** En el discurso de la Convención del IAEF (`discurso-11`), sobre «teníamos una de las
economías más cerradas del mundo», el objeto quedó como «Argentina». Lo valorado es la economía
cerrada. Abrí **Corregir**, cambiá el objeto por `la economía cerrada de la Argentina` y guardá.

**Una omisión.** El discurso por la visita del Papa (`discurso-07`) habla del tango, la música y el
teatro, pero sólo registra el mate. Si te
parece que falta una posición, abrí **Agregar una posición que falta** y copiá las palabras del texto
tal como están.

![Revisar posicionamientos](../docs/assets/img/revisar-posicionamientos.png)

Tus decisiones se guardan aparte de lo que propuso el modelo. **Deshacer** vuelve atrás cualquiera.

## Parte 2 — Con tu corpus

### 1. Conseguir el modelo y el programa que lo ejecuta

El análisis se evaluó con un solo modelo, Gemma 4 31B, y usa siempre ése. Hacen falta unos 19 GB de
disco y una placa de video de 24 GB. Se usa en Linux; no se probó en otros
sistemas.

1. Descargá `gemma-4-31B-it-Q4_K_M.gguf` y guardalo en la carpeta `models/` de EmoParse. Si guardás
   tus modelos en otra carpeta, indicala con `export EMOPARSE_MODELS_DIR=/ruta/a/la/carpeta`.
2. Compilá `llama-server`, el programa que ejecuta el modelo:

```bash
git clone https://github.com/ggml-org/llama.cpp.git ~/tools/llama.cpp
cd ~/tools/llama.cpp
cmake -B build -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target llama-server -j "$(nproc)"
```

3. Volvé a la carpeta de EmoParse e instalá el analizador sintáctico. Se hace una sola vez y queda en
   un entorno aparte:

```bash
python -m emoparse.valoracion preparar
```

### 2. Tener una corrida

Sirve cualquier corrida de EmoParse, tenga o no emociones analizadas. Si todavía no tenés ninguna,
creala con `--prepare-only`, como en la parte 1, con tu archivo y tu género:
`discurso_presidencial`, `articulo_periodistico` o `tuit`.

### 3. Probar con diez unidades

```bash
emoparse valorar --db runs/MI_CORRIDA.sqlite \
  --binario ~/tools/llama.cpp/build/bin/llama-server --maximo 10
```

El comando inicia el modelo, analiza y lo cierra. Tarda cerca de un minuto por unidad. Mientras corre,
informa cuánto falta.

Mirá esas diez en el tablero antes de seguir.

### 4. Analizar el resto

La misma orden, sin `--maximo`:

```bash
emoparse valorar --db runs/MI_CORRIDA.sqlite \
  --binario ~/tools/llama.cpp/build/bin/llama-server
```

Podés cortarla con Ctrl-C. Al repetirla sigue donde quedó. Cien posts llevan alrededor de una hora y
media.

### 5. Revisar en orden

1. **Revisar, Posicionamientos.** Empezá por las posiciones que sólo encontró uno de los dos caminos
   del análisis: en **Qué se valora**, se filtran con **Cómo se encontró**.
2. **Revisar, Objetos.** Juntá los que nombran lo mismo de distinta manera, por ejemplo «el ajuste» y
   «el plan de ajuste». El tablero propone algunos grupos y vos decidís.
3. **Posicionamientos, Coincidencias y conflictos.** Recién ahora tiene sentido leer quiénes coinciden
   y quiénes se enfrentan. Más abajo, **Leer un vínculo** muestra los textos que lo sostienen.

![Coincidencias y conflictos](../docs/assets/img/coincidencias.png)

### 6. Contarlo por escrito

En **Informes, Posicionamientos** está el resultado redactado, con sus gráficos. También desde la
terminal:

```bash
emoparse informe --db runs/MI_CORRIDA.sqlite --plantilla posicionamientos --out informes
```

## Dónde suele equivocarse

Medido en 36 unidades nuevas, el módulo encontró 63 de las 74 valoraciones que había y se equivocó en 2
de las 78 posiciones que propuso. Esa revisión fue asistida por un modelo: no reemplaza una anotación
humana.

| Qué mirar | Ejemplo real | Qué hacer |
|---|---|---|
| La voz, en citas donde no se nombra a quien habla | En «“El clima es muy difícil, riguroso”, confesó», atribuyó la valoración a quien escribe la nota | Corregir **Quién valora** |
| El objeto, cuando queda más amplio que lo valorado | «Argentina» en lugar de «la economía cerrada de la Argentina» | Corregir **Qué se valora** |
| Las omisiones, en enumeraciones | De un elogio al tango, la música, el teatro y el mate, registró el mate | **Agregar una posición que falta** |

Para afirmar que algo *no* se valora en el corpus hace falta leer los textos: lo que no aparece puede
ser una omisión.

## Si algo falla

**«Falta el analizador sintáctico».** Corré `python -m emoparse.valoracion preparar`.

**«No existe el modelo».** El archivo tiene que llamarse `gemma-4-31B-it-Q4_K_M.gguf` y estar en
`models/` o en la carpeta que indique `EMOPARSE_MODELS_DIR`.

**«El puerto 8080 ya está en uso».** Hay otro `llama-server` abierto. Cerralo o, si es el mismo modelo
con 4.096 tokens o más por consulta, usalo con `--url http://127.0.0.1:8080` en lugar de `--binario`.

**Una unidad figura como no analizada.** El texto no entró en lo que el modelo puede leer de una vez. El
tablero muestra el motivo. El programa nunca lo recorta sin avisar.

**La página «Qué se valora» está vacía.** Esa corrida todavía no tiene posiciones: la página muestra el
comando para sumarlas.

Más casos, en [Solución de problemas](../docs/solucion_de_problemas.md).
