# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.informes
#
#  Informes escritos con reglas, sin modelos.
#
#  Una plantilla es una lista de oraciones con su condición; los números salen
#  de los hechos que calcula `analysis.hechos`. Cada cifra lleva consigo las
#  unidades que la sostienen, así que cualquiera se puede comprobar. Las
#  plantillas viven en `knowledge/informes.json` y se pueden reescribir sin
#  tocar código. No usa Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
import json
import operator
import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pandas as pd

#: Una unidad: texto e índice de la frase, el párrafo o el post.
Lugar = tuple[str, int]

_COMPARACIONES = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "=": operator.eq,
}
_CONDICION = re.compile(r"^(>=|<=|>|<|=)\s*(.+)$")
_HUECO = re.compile(r"\{([a-z0-9_]+)(?:\|([^|}]*)\|([^|}]*))?\}")


class PlantillaError(ValueError):
    """La plantilla nombra un hecho que no existe o está mal escrita."""


# ══════════════════════════════════════════════════════════════════════════════
#  Hechos
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Parte:
    """Un pedazo de oración. Si es una cifra comprobable, trae sus unidades."""

    texto: str
    lugares: tuple[Lugar, ...] = ()


@dataclass(frozen=True)
class Hecho:
    """Algo calculado: un valor, para las condiciones, y cómo se escribe."""

    valor: float
    partes: tuple[Parte, ...]


#: Un hecho, o una lista de grupos de hechos para las oraciones que se repiten.
Hechos = Mapping[str, "Hecho | list[dict[str, Hecho]]"]


def unicos(lugares: Iterable[Lugar]) -> tuple[Lugar, ...]:
    return tuple(dict.fromkeys((str(c), int(u)) for c, u in lugares))


def numero(valor: float) -> str:
    """Con coma decimal y punto de miles."""
    texto = f"{valor:,.0f}" if float(valor).is_integer() else f"{valor:,.1f}"
    return texto.translate(str.maketrans(",.", ".,"))


def cuenta(valor: int, lugares: Iterable[Lugar] = ()) -> Hecho:
    return Hecho(valor, (Parte(numero(valor), unicos(lugares)),))


def porcentaje(parte: int, total: int, lugares: Iterable[Lugar] = ()) -> Hecho:
    valor = 100 * parte / total if total else 0.0
    return Hecho(valor, (Parte(f"{valor:.0f} %", unicos(lugares)),))


def nombre(texto: str) -> Hecho:
    """Palabras. Vale 1 si hay algo escrito, para poder preguntarlo en una condición."""
    return Hecho(float(bool(texto)), (Parte(texto),))


def enumerar(elementos: Sequence[tuple[str, int, Iterable[Lugar]]]) -> Hecho:
    """«ira (12), miedo (8) y asco (3)». Vale la cantidad de elementos."""
    partes: list[Parte] = []
    for i, (texto, cantidad, lugares) in enumerate(elementos):
        union = "" if i == 0 else (_y(texto) if i == len(elementos) - 1 else ", ")
        partes += [Parte(f"{union}{texto} ("), Parte(numero(cantidad), unicos(lugares)), Parte(")")]
    return Hecho(len(elementos), tuple(partes))


def nombres(textos: Sequence[str]) -> str:
    """«a, b y c»."""
    if len(textos) < 2:
        return "".join(textos)
    return ", ".join(textos[:-1]) + _y(textos[-1]) + textos[-1]


def _y(siguiente: str) -> str:
    """La conjunción, que cambia ante el sonido «i»: «miedo e ira», pero «agua y hielo»."""
    palabra = siguiente.lstrip("«¿¡\"'").lower()
    return " e " if re.match(r"h?[ií](?![aeoáéó])", palabra) else " y "


# ══════════════════════════════════════════════════════════════════════════════
#  Plantillas
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Oracion:
    """Texto con huecos, cuándo se escribe y si se repite para cada elemento."""

    texto: str
    si: Mapping[str, str] = field(default_factory=dict)
    cada: str = ""
    vineta: bool = False


@dataclass(frozen=True)
class Explicacion:
    """Lo que acompaña a un gráfico: cómo se lee, qué muestra acá y qué no permite concluir."""

    id: str
    titulo: str
    como_se_lee: tuple[Oracion, ...]
    muestra: tuple[Oracion, ...]
    no_dice: str


@dataclass(frozen=True)
class Seccion:
    titulo: str
    oraciones: tuple[Oracion, ...]
    graficos: tuple[Explicacion, ...] = ()


@dataclass(frozen=True)
class Plantilla:
    id: str
    nombre: str
    descripcion: str
    secciones: tuple[Seccion, ...]
    #: Qué tiene que haber: `posts`, `valoraciones`, `dos_grupos` o nada.
    requiere: str = ""

    @property
    def graficos(self) -> dict[str, Explicacion]:
        return {g.id: g for s in self.secciones for g in s.graficos}

    def sin(self, secciones: Collection[str], graficos: Collection[str]) -> Plantilla:
        """La misma, sin esas secciones (por título) ni esos gráficos."""
        return replace(
            self,
            secciones=tuple(
                replace(s, graficos=tuple(g for g in s.graficos if g.id not in graficos))
                for s in self.secciones
                if s.titulo not in secciones
            ),
        )


def _oraciones(escritas: Iterable[Mapping[str, Any]]) -> tuple[Oracion, ...]:
    return tuple(
        Oracion(o["texto"], o.get("si", {}), o.get("cada", ""), bool(o.get("cada")))
        for o in escritas
    )


def _lista(escrito: str | list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Un texto suelto es una oración sin condiciones."""
    return [{"texto": escrito}] if isinstance(escrito, str) else escrito


def leer_plantillas(ruta: Path) -> dict[str, Plantilla]:
    """Plantillas del archivo, por identificador. `PlantillaError` si no se entienden."""
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
        explicaciones = {
            clave: Explicacion(
                clave,
                g["titulo"],
                _oraciones(_lista(g["como_se_lee"])),
                _oraciones(g["muestra"]),
                g["no_dice"],
            )
            for clave, g in contenido.get("graficos", {}).items()
        }
        salida = {}
        for clave, p in contenido["plantillas"].items():
            secciones = tuple(
                Seccion(
                    s["titulo"],
                    _oraciones(s["oraciones"]),
                    tuple(explicaciones[g] for g in s.get("graficos", ())),
                )
                for s in p["secciones"]
            )
            salida[clave] = Plantilla(
                clave, p["nombre"], p["descripcion"], secciones, p.get("requiere", "")
            )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
        raise PlantillaError(f"No se puede leer {ruta}: {error!r}") from error
    return salida


def _cumple(condiciones: Mapping[str, str], hechos: Mapping[str, Any]) -> bool:
    for clave, condicion in condiciones.items():
        hecho = _buscar(clave, hechos)
        forma = _CONDICION.match(str(condicion))
        if forma is None:
            raise PlantillaError(f"Condición que no se entiende: «{clave}»: «{condicion}»")
        limite = forma[2].strip()
        try:
            contra = float(limite)
        except ValueError:
            contra = _valor(_buscar(limite, hechos))
        if not _COMPARACIONES[forma[1]](_valor(hecho), contra):
            return False
    return True


def _buscar(clave: str, hechos: Mapping[str, Any]) -> Hecho | list[dict[str, Hecho]]:
    if clave not in hechos:
        raise PlantillaError(f"No existe el hecho «{clave}». Hay: {', '.join(sorted(hechos))}")
    return hechos[clave]


def _valor(hecho: Hecho | list[dict[str, Hecho]]) -> float:
    return float(len(hecho)) if isinstance(hecho, list) else hecho.valor


def _escribir(texto: str, hechos: Mapping[str, Any]) -> tuple[Parte, ...]:
    """Reemplaza `{hecho}` y `{hecho|singular|plural}`."""
    partes: list[Parte] = []
    desde = 0
    for hueco in _HUECO.finditer(texto):
        if hueco.start() > desde:
            partes.append(Parte(texto[desde : hueco.start()]))
        hecho = _buscar(hueco[1], hechos)
        if isinstance(hecho, list):
            raise PlantillaError(f"«{hueco[1]}» es una lista: va en «cada», no en el texto")
        partes += hecho.partes
        if hueco[2] is not None:
            partes.append(Parte(f" {hueco[2] if hecho.valor == 1 else hueco[3]}"))
        desde = hueco.end()
    if desde < len(texto):
        partes.append(Parte(texto[desde:]))
    return tuple(partes)


# ══════════════════════════════════════════════════════════════════════════════
#  Informe
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Renglon:
    partes: tuple[Parte, ...]
    vineta: bool = False

    @property
    def texto(self) -> str:
        """Sin las marcas de negrita."""
        return "".join(p.texto for p in self.partes).replace("**", "")


@dataclass(frozen=True)
class Grafico:
    """Una figura con su explicación ya escrita. `figura` es de Plotly."""

    id: str
    numero: int
    titulo: str
    como_se_lee: str
    muestra: tuple[Renglon, ...]
    no_dice: str
    figura: Any = field(compare=False, repr=False)

    @property
    def encabezado(self) -> str:
        return f"Gráfico {self.numero}. {self.titulo}"


@dataclass(frozen=True)
class Escrita:
    """Una sección terminada: primero el texto y después sus gráficos."""

    titulo: str
    renglones: tuple[Renglon, ...]
    graficos: tuple[Grafico, ...] = ()

    def en_orden(self) -> Iterator[Renglon]:
        """Todas las oraciones con cifras, en el orden en que se numeran."""
        yield from self.renglones
        for grafico in self.graficos:
            yield from grafico.muestra


@dataclass(frozen=True)
class Informe:
    """Un informe ya escrito. Una sección sin oraciones ni gráficos no aparece."""

    titulo: str
    subtitulo: str
    secciones: tuple[Escrita, ...]
    #: Gráficos de la plantilla que no se pudieron hacer, con el motivo.
    faltan: tuple[tuple[str, str], ...] = ()

    @property
    def graficos(self) -> list[Grafico]:
        return [g for s in self.secciones for g in s.graficos]

    def cifras(self) -> list[tuple[int, str, Renglon, Parte]]:
        """Cifras comprobables, numeradas en el orden en que aparecen."""
        salida = []
        for seccion in self.secciones:
            for renglon in seccion.en_orden():
                for parte in renglon.partes:
                    if parte.lugares:
                        salida.append((len(salida) + 1, seccion.titulo, renglon, parte))
        return salida


def redactar(
    plantilla: Plantilla,
    hechos: Hechos,
    subtitulo: str = "",
    figuras: Mapping[str, Any] | None = None,
    faltan: Mapping[str, str] | None = None,
) -> Informe:
    """Escribe las oraciones cuyas condiciones se cumplen.

    Un gráfico de la plantilla aparece sólo si está en `figuras`. `faltan` dice
    por qué no están los demás.
    """
    figuras = figuras or {}
    secciones = []
    numero = 0
    for seccion in plantilla.secciones:
        renglones = _renglones(seccion.oraciones, hechos)
        graficos = []
        for explicacion in seccion.graficos:
            if explicacion.id not in figuras:
                continue
            numero += 1
            graficos.append(
                Grafico(
                    explicacion.id,
                    numero,
                    explicacion.titulo,
                    " ".join(r.texto for r in _renglones(explicacion.como_se_lee, hechos)),
                    _renglones(explicacion.muestra, hechos),
                    explicacion.no_dice,
                    figuras[explicacion.id],
                )
            )
        if renglones or graficos:
            secciones.append(Escrita(seccion.titulo, renglones, tuple(graficos)))
    motivos = tuple((plantilla.graficos[g].titulo, m) for g, m in (faltan or {}).items())
    return Informe(plantilla.nombre, subtitulo, tuple(secciones), motivos)


def _renglones(oraciones: Iterable[Oracion], hechos: Hechos) -> tuple[Renglon, ...]:
    renglones: list[Renglon] = []
    for oracion in oraciones:
        grupos: list[dict[str, Hecho]] = [{}]
        if oracion.cada:
            elementos = _buscar(oracion.cada, hechos)
            if not isinstance(elementos, list):
                raise PlantillaError(f"«{oracion.cada}» no es una lista")
            grupos = elementos
        for grupo in grupos:
            contexto = {**hechos, **grupo}
            if _cumple(oracion.si, contexto):
                renglones.append(Renglon(_escribir(oracion.texto, contexto), oracion.vineta))
    return tuple(renglones)


# ══════════════════════════════════════════════════════════════════════════════
#  Salidas
# ══════════════════════════════════════════════════════════════════════════════


def parrafos(renglones: Sequence[Renglon]) -> list[list[Renglon]]:
    """Junta en un párrafo las oraciones seguidas que no son viñetas."""
    grupos: list[list[Renglon]] = []
    for renglon in renglones:
        if renglon.vineta or not grupos or grupos[-1][-1].vineta:
            grupos.append([renglon])
        else:
            grupos[-1].append(renglon)
    return grupos


def a_markdown(informe: Informe, *, referencias: bool = True) -> str:
    """Texto para pegar en un documento. Cada cifra lleva su número entre corchetes.

    De los gráficos va la explicación; la imagen se exporta aparte.
    """
    numeros = iter(range(1, len(informe.cifras()) + 1))

    def escribir(renglones: Sequence[Renglon]) -> str:
        texto = ""
        for i, renglon in enumerate(renglones):
            texto += " " if i else ""
            for parte in renglon.partes:
                texto += parte.texto
                if parte.lugares:
                    n = next(numeros)
                    texto += f" [{n}]" if referencias else ""
        return texto

    bloques = [f"# {informe.titulo}"]
    if informe.subtitulo:
        bloques.append(informe.subtitulo)
    for seccion in informe.secciones:
        bloques.append(f"## {seccion.titulo}")
        lista: list[str] = []
        for grupo in parrafos(seccion.renglones):
            if grupo[0].vineta:
                lista.append(f"- {escribir(grupo)}")
                continue
            if lista:
                bloques.append("\n".join(lista))
                lista = []
            bloques.append(escribir(grupo))
        if lista:
            bloques.append("\n".join(lista))
        for g in seccion.graficos:
            bloques.append(f"**{g.encabezado}**")
            partes = [g.como_se_lee, escribir(g.muestra), g.no_dice]
            bloques.append(" ".join(filter(None, partes)))
    return "\n\n".join(bloques) + "\n"


def evidencias(informe: Informe, unidades: pd.DataFrame) -> pd.DataFrame:
    """Una fila por cifra y unidad, con el número que tiene en el texto."""
    por_lugar = _por_lugar(unidades)
    filas = []
    for n, seccion, renglon, parte in informe.cifras():
        for lugar in parte.lugares:
            u = por_lugar.get(lugar, {})
            filas.append(
                {
                    "cifra": n,
                    "valor": parte.texto,
                    "seccion": seccion,
                    "oracion": renglon.texto,
                    "codigo": lugar[0],
                    "unidad": lugar[1],
                    "quien": u.get("quien", ""),
                    "fecha": u.get("fecha", ""),
                    "texto": u.get("texto", ""),
                }
            )
    columnas = ["cifra", "valor", "seccion", "oracion", "codigo", "unidad", "quien", "fecha"]
    return pd.DataFrame(filas, columns=[*columnas, "texto"])


def _por_lugar(unidades: pd.DataFrame) -> dict[Lugar, dict[str, Any]]:
    return {(str(f["codigo"]), int(f["unidad"])): f for f in unidades.to_dict(orient="records")}


def a_html(informe: Informe, unidades: pd.DataFrame, graficador: str = "") -> str:
    """Documento que se abre solo: al tocar una cifra aparecen sus textos.

    Los textos del corpus viajan como datos y se insertan como texto, nunca como
    HTML, para que nada de lo que digan se ejecute. `graficador` es el código de
    plotly.js, que viaja adentro para que los gráficos funcionen sin conexión.
    """
    por_lugar = _por_lugar(unidades)
    indices: dict[Lugar, int] = {}
    textos: list[list[str]] = []
    #: Por cifra: si cuenta más cosas que textos, y los textos.
    cifras: list[list[int]] = []

    def ubicar(lugar: Lugar) -> int:
        if lugar not in indices:
            u = por_lugar.get(lugar, {})
            donde = (str(u.get("quien") or ""), str(u.get("fecha") or "")[:10])
            indices[lugar] = len(textos)
            textos.append([" · ".join(filter(None, donde)), str(u.get("texto") or lugar[0])])
        return indices[lugar]

    def escribir(renglones: Sequence[Renglon]) -> str:
        oraciones = []
        for renglon in renglones:
            tramo = ""
            for parte in renglon.partes:
                visible = html.escape(parte.texto)
                if parte.lugares:
                    propios = [ubicar(lugar) for lugar in parte.lugares]
                    cifras.append([int(_supera(parte.texto, len(propios))), *propios])
                    visible = f"<a href='#' role='button' data-n='{len(cifras)}'>{visible}</a>"
                tramo += visible
            oraciones.append(tramo)
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", " ".join(oraciones))

    cuerpo = []
    figuras = []
    for seccion in informe.secciones:
        cuerpo.append(f"<h2>{html.escape(seccion.titulo)}</h2>")
        abierta = False
        for grupo in parrafos(seccion.renglones):
            vineta = grupo[0].vineta
            if vineta != abierta:
                cuerpo.append("<ul>" if vineta else "</ul>")
                abierta = vineta
            etiqueta = "li" if vineta else "p"
            cuerpo.append(f"<{etiqueta}>{escribir(grupo)}</{etiqueta}>")
        if abierta:
            cuerpo.append("</ul>")
        for g in seccion.graficos:
            figuras.append(json.loads(g.figura.to_json()))
            muestra = escribir(g.muestra)
            cuerpo.append(
                f"<figure><figcaption>{html.escape(g.encabezado)}</figcaption>"
                f"<p class='lee'>{html.escape(g.como_se_lee)}</p>"
                f"<div class='grafico' data-g='{len(figuras) - 1}' role='img' "
                f"aria-label='{html.escape(g.titulo, quote=True)}'></div>"
                + (f"<p>{muestra}</p>" if muestra else "")
                + f"<p class='lee'>{html.escape(g.no_dice)}</p></figure>"
            )
    datos = json.dumps(
        {"textos": textos, "cifras": cifras, "graficos": figuras}, ensure_ascii=False
    )
    # Un texto del corpus podría traer «</script>» o separadores de línea de JS.
    for peligroso, seguro in (("<", "\\u003c"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")):
        datos = datos.replace(peligroso, seguro)
    valores = {
        "TITULO": html.escape(informe.titulo),
        "SUBTITULO": html.escape(informe.subtitulo),
        "CUERPO": "\n".join(cuerpo),
        "GRAFICADOR": f"<script>{graficador}</script>" if figuras and graficador else "",
        "DATOS": datos,
    }
    return re.sub(r"__([A-Z]+)__", lambda m: valores.get(m[1], m[0]), _PAGINA)


def _supera(texto: str, unidades: int) -> bool:
    """Si la cifra cuenta más cosas que unidades hay: una frase puede tener dos emociones."""
    entero = texto.replace(".", "")
    return entero.isdigit() and int(entero) > unidades


_PAGINA = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITULO__</title>
<style>
* { box-sizing: border-box; }
body { margin: 0; background: #fcfcfa; color: #191a18; font: 17px/1.6 "IBM Plex Sans Condensed", "Helvetica Neue", Arial, sans-serif; }
main { display: grid; grid-template-columns: minmax(0, 42rem) minmax(16rem, 26rem); gap: 3rem; max-width: 74rem; padding: 1.5rem; }
h1, h2 { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; line-height: 1.2; }
h1 { font-size: 2rem; margin: 0; }
h2 { font-size: 1.3rem; margin: 2rem 0 .5rem; }
p { margin: 0 0 .8rem; }
ul { margin: 0 0 .8rem; padding-left: 1.2rem; }
li { margin-bottom: .3rem; }
.sub { color: #55584f; margin-top: .4rem; }
figure { margin: 1.6rem 0; padding: 1rem 0 .2rem; border-top: 2px solid #191a18; }
figcaption { font-weight: 600; margin-bottom: .2rem; }
.lee { color: #55584f; font-size: .95rem; }
.grafico { margin: .6rem 0; min-height: 8rem; }
article a { color: inherit; white-space: nowrap; text-decoration: underline; text-decoration-color: #2e4551; text-decoration-thickness: 2px; text-underline-offset: 3px; }
article a:hover, a[aria-pressed=true] { background: #e9e6d6; }
article a:focus-visible { outline: 2px solid #2e4551; outline-offset: 2px; }
aside { position: sticky; top: 1rem; align-self: start; max-height: calc(100vh - 2rem); overflow: auto; border-left: 1px solid #dcded8; padding-left: 1.2rem; font-size: .95rem; }
aside h3 { margin: 0 0 .5rem; font-size: 1rem; }
aside div { padding: .5rem 0; border-top: 1px solid #dcded8; white-space: pre-wrap; overflow-wrap: anywhere; }
aside small { display: block; color: #666a60; }
@media (max-width: 52rem) { main { grid-template-columns: 1fr; gap: 1rem; } aside { position: static; max-height: none; border: 0; padding: 0; } }
@media print { aside { display: none; } main { display: block; padding: 0; } article a { text-decoration: none; } figure { break-inside: avoid; } h2 { break-after: avoid; } body { font-size: 11pt; } }
</style></head><body><main>
<article><h1>__TITULO__</h1><p class="sub">__SUBTITULO__</p>
__CUERPO__</article>
<aside aria-live="polite"><p class="sub">Tocá una cifra subrayada para leer los textos que la sostienen.</p></aside>
</main>
<script type="application/json" id="datos">__DATOS__</script>
__GRAFICADOR__
<script>
const datos = JSON.parse(document.getElementById("datos").textContent);
const panel = document.querySelector("aside");
const TOPE = 200;
document.querySelector("article").addEventListener("click", (e) => {
  const boton = e.target.closest("a[data-n]");
  if (!boton) return;
  e.preventDefault();
  document.querySelectorAll("a[aria-pressed]").forEach((b) => b.removeAttribute("aria-pressed"));
  boton.setAttribute("aria-pressed", "true");
  const [varias, ...propios] = datos.cifras[Number(boton.dataset.n) - 1];
  const titulo = document.createElement("h3");
  titulo.textContent = "Textos: " + propios.length + (propios.length > TOPE ? ", se ven " + TOPE : "");
  const nota = document.createElement("small");
  nota.textContent = varias ? "Son menos que la cifra porque alguno cuenta más de una vez." : "";
  panel.replaceChildren(titulo, nota, ...propios.slice(0, TOPE).map((i) => {
    const caja = document.createElement("div");
    const donde = document.createElement("small");
    donde.textContent = datos.textos[i][0];
    caja.append(donde, datos.textos[i][1]);
    return caja;
  }));
  panel.scrollTop = 0;
});
const graficos = [...document.querySelectorAll(".grafico")];
const opciones = { responsive: true, displaylogo: false, modeBarButtonsToRemove: ["select2d", "lasso2d"] };
graficos.forEach((caja) => {
  if (!window.Plotly) { caja.textContent = "Este gráfico no se puede dibujar acá."; return; }
  const { data, layout } = datos.graficos[Number(caja.dataset.g)];
  caja.style.height = layout.height + "px";
  Plotly.newPlot(caja, data, { ...layout, autosize: true }, {
    ...opciones,
    toImageButtonOptions: { format: "png", scale: 3, filename: "grafico_" + (Number(caja.dataset.g) + 1) },
  });
});
// Al imprimir, el ancho de la hoja es otro que el de la pantalla.
window.addEventListener("beforeprint", () => graficos.forEach((g) => window.Plotly && Plotly.relayout(g, { width: 680 })));
window.addEventListener("afterprint", () => graficos.forEach((g) => window.Plotly && Plotly.relayout(g, { width: null, autosize: true })));
</script></body></html>
"""
