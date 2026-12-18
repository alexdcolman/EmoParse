# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.contratos
#
#  Contrato de cada consulta al modelo: schema de la respuesta y gramática que
#  la restringe al texto analizado.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Iterable
from functools import cache, reduce
from operator import or_
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator

from emoparse.core.grammar import GrammarError
from emoparse.valoracion import gramatica as g

Contrato = tuple[type[BaseModel], str]

MAX_FRAGMENTO = 2300
MAX_MARCA = 400
MAX_OBJETO = 500
MAX_JUSTIFICACION = 360
MAXIMO = 4  # voces, posiciones u objetos por consulta

SIGNOS = ("favorable", "desfavorable", "ambivalente", "indeterminada")
SIN_DESIGNACION = ("enunciador", "indeterminado", "no_resuelto")

Orientacion = Literal["favorable", "desfavorable", "ambivalente", "indeterminada"]
Fragmento = Annotated[str, Field(min_length=1, max_length=MAX_FRAGMENTO)]
Procedencia = Literal["unidad", "contexto"]
Relacion = Literal["reproduccion", "adhesion", "distanciamiento", "indeterminada"]


#: Los modelos de una consulta dependen del texto: se crean con tipos dinámicos.
_crear: Any = create_model


class Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def _uno_de(*valores: str) -> Any:
    return Literal[valores]


def _lista(tipo: Any, maximo: int) -> Any:
    return (list[tipo], Field(max_length=maximo))


def ocurrencias_de(texto: str, tramo: str) -> list[list[int]]:
    """Posiciones literales de un tramo, de izquierda a derecha."""
    return [[i, i + len(tramo)] for i in range(len(texto)) if tramo and texto.startswith(tramo, i)]


def _recortado(tramo: str, superficies: Iterable[str]) -> bool:
    return tramo == tramo.strip() and any(tramo in s for s in superficies)


def _repetible(elemento: str, veces: int) -> str:
    """Hasta ``veces`` elementos separados por comas."""
    cuerpo = elemento
    for _ in range(veces - 1):
        cuerpo = f'{elemento} (ws "," ws {cuerpo})?'
    return f'"[" ws ({cuerpo})? ws "]"'


def _objeto(*campos: tuple[str, str]) -> str:
    return (
        '"{" ws ' + ' ws "," ws '.join(f'{g.valor(k)} ws ":" ws {v}' for k, v in campos) + ' ws "}"'
    )


# ── Voces ────────────────────────────────────────────────────────────────────


class Fuente(Estricto):
    texto: Annotated[str, Field(min_length=1, max_length=g.MAX_NOMBRE)]
    procedencia: Procedencia


class Marca(Estricto):
    texto: Annotated[str, Field(min_length=1, max_length=MAX_MARCA)]
    procedencia: Procedencia


class Propia(Estricto):
    tipo_voz: Literal["enunciador"]
    fragmento: Fragmento


class Ajena(Estricto):
    tipo_voz: Literal["voz_citada", "otro_actor"]
    fragmento: Fragmento
    fuente: Fuente
    marca: Marca
    relacion_enunciador: Relacion


class IndeterminadaConMarca(Estricto):
    tipo_voz: Literal["indeterminada"]
    fragmento: Fragmento
    marca: Marca
    relacion_enunciador: Relacion


class IndeterminadaSinMarca(Estricto):
    tipo_voz: Literal["indeterminada"]
    fragmento: Fragmento
    relacion_enunciador: Relacion


class _Voces(Estricto):
    voces: list[Propia | Ajena | IndeterminadaConMarca | IndeterminadaSinMarca] = Field(
        max_length=MAXIMO
    )


AJENAS = (Ajena, IndeterminadaConMarca, IndeterminadaSinMarca)
_INTERNAS = ("lex-", "aparicion-s", "z", "v")


def _compactar_voces(reglas: g.Reglas) -> g.Reglas:
    visibles = [n for n in reglas if not n.startswith(_INTERNAS)]
    return g.compactar(reglas, conservar=visibles, prefijo="v")


class ContratosVoces:
    """Contratos de polifonía de una unidad, sobre una base literal común."""

    def __init__(self, unidad: str, vecindad: str) -> None:
        if not unidad.strip() or len(unidad) > MAX_FRAGMENTO:
            raise ValueError(f"La unidad debe tener entre 1 y {MAX_FRAGMENTO} caracteres")
        self.unidad, self.vecindad = unidad, vecindad
        self._base = self._literales()
        self.localizada = cache(self._localizada)
        self.ocurrencia = cache(self._ocurrencia)
        self.fuente = cache(self._fuente)

    def _literales(self) -> g.Reglas:
        reglas = g.desde_schema(_Voces)
        conservar = set(reglas)
        constructores: dict[str, g.Tramos] = {}

        @cache
        def regla(texto: str, maximo: int) -> str | None:
            if texto not in constructores:
                constructores[texto] = g.Tramos(texto, f"g{len(constructores)}-")
            raiz = constructores[texto].hasta(maximo)
            if raiz is None:
                return None
            nombre = f"gtramo-{len(reglas)}"
            reglas[nombre] = f'"\\"" {raiz} "\\""'
            return nombre

        fragmento = f"string-max-1-{MAX_FRAGMENTO}"
        reglas[fragmento] = regla(self.unidad, MAX_FRAGMENTO) or ""
        superficies = {"unidad": [self.unidad], "contexto": self.vecindad.split("\n")}
        for nombre, maximo in (("Fuente", g.MAX_NOMBRE), ("Marca", MAX_MARCA)):
            opciones = []
            for procedencia, textos in superficies.items():
                halladas = dict.fromkeys(n for t in textos if (n := regla(t, maximo)))
                if halladas:
                    texto = " | ".join(halladas)
                    texto = f"({texto})" if len(halladas) > 1 else texto
                    opciones.append(
                        _objeto(("texto", texto), ("procedencia", g.valor(procedencia)))
                    )
            reglas[nombre] = " | ".join(opciones)
        for constructor in constructores.values():
            reglas.update(constructor.reglas)
        return g.compactar(
            reglas, raices=("root", "Fuente", "Marca", fragmento), conservar=conservar
        )

    def propia(self) -> Contrato:
        """Cero o una intervención del enunciador."""
        schema = _crear("MarcoPropio", __base__=Estricto, voces=_lista(Propia, 1))
        return schema, g.emitir({**self._base, "Voces": '"[" ws (Propia)? ws "]"'})

    def _localizada(self, fijada: tuple[str, str] | None = None) -> Contrato:
        """Cero o una voz ajena con el ordinal de su aparición, o la aparición fijada."""
        reglas = {
            **self._base,
            "Voces": f'"[" ws ({" | ".join(x.__name__ for x in AJENAS)})? ws "]"',
        }
        reglas |= g.apariciones(self.unidad, "aparicion")
        for rama in AJENAS:
            anterior = f"string-max-1-{MAX_FRAGMENTO}"
            if anterior not in reglas[rama.__name__]:
                raise GrammarError("Contrato de fragmento cambiado")
            reglas[rama.__name__] = reglas[rama.__name__].replace(anterior, "aparicion", 1)
        reglas = _compactar_voces(reglas)
        if fijada:
            texto, ordinal = fijada
            reglas["aparicion"] = (
                g.valor(texto) + ' ws "," ws ' + g.literal('"ocurrencia"')
                + ' ws ":" ws ' + g.valor(ordinal)
            )  # fmt: skip
            reglas = _compactar_voces(reglas)
        ramas = [self._con_ordinal(rama, rama.__name__, fijada) for rama in AJENAS]
        schema = _crear(
            "VocesLocalizadas",
            __base__=Estricto,
            voces=_lista(reduce(or_, ramas), 1),
        )
        return schema, g.emitir(reglas)

    def _con_ordinal(
        self, rama: type[BaseModel], nombre: str, fijada: tuple[str, str] | None
    ) -> type[BaseModel]:
        unidad = self.unidad

        @model_validator(mode="after")
        def ordinal(self: Any) -> Any:
            posibles = ordinales(unidad, self.fragmento)
            if not _recortado(self.fragmento, [unidad]) or self.ocurrencia not in posibles:
                raise ValueError("Ordinal incompatible con el tramo")
            if fijada and (self.fragmento, self.ocurrencia) != fijada:
                raise ValueError("Aparición distinta de la examinada")
            return self

        modelo: type[BaseModel] = _crear(
            nombre + "Localizada",
            __base__=rama,
            __validators__={"ordinal": ordinal},
            ocurrencia=(str, Field(min_length=1)),
        )
        return modelo

    def _ocurrencia(self, fijada: tuple[str, str] | None = None) -> Contrato:
        """Misma ocurrencia, sin decidir todavía quién es la fuente."""
        reglas = g.leer(self.localizada(fijada)[1])
        ramas = []
        for rama in (IndeterminadaConMarca, IndeterminadaSinMarca):
            nombre = rama.__name__
            reglas[nombre] = reglas[nombre].replace(
                g.valor("indeterminada"), g.valor("ocurrencia"), 1
            )
            base = _crear(nombre, __base__=rama, tipo_voz=(Literal["ocurrencia"], ...))
            ramas.append(self._con_ordinal(base, nombre, fijada))
        reglas["Voces"] = '"[" ws (IndeterminadaConMarca | IndeterminadaSinMarca)? ws "]"'
        schema = _crear(
            "OcurrenciasSinFuente",
            __base__=Estricto,
            voces=_lista(reduce(or_, ramas), 1),
        )
        texto = g.emitir(_compactar_voces(reglas))
        g.exigir_finita(texto)
        return schema, texto

    def _fuente(self, con_marca: bool) -> Contrato:
        """Fuente de una ocurrencia ya fijada, o la constancia de que no se identifica."""
        tipo = (g.valor("voz_citada"), g.valor("otro_actor"))
        conocida = [("tipo_voz", f"({' | '.join(tipo)})"), ("fuente", "Fuente")]
        campos: dict[str, Any] = {
            "tipo_voz": (Literal["voz_citada", "otro_actor"], ...),
            "fuente": (Fuente, ...),
        }
        if not con_marca:
            conocida.append(("marca", "Marca"))
            campos["marca"] = (Marca, ...)
        reglas = {
            **self._base,
            "root": _objeto(("resolucion_fuente", "(FuenteIdentificada | FuenteNoResuelta)")),
            "FuenteNoResuelta": _objeto(("tipo_voz", g.valor("indeterminada"))),
            "FuenteIdentificada": _objeto(*conocida),
        }
        opciones = []
        for origen, textos in (
            ("unidad", [self.unidad]),
            ("contexto", self.vecindad.splitlines()),
        ):
            nombre = f"designacion-{origen}"
            extra = g.designaciones(textos, nombre, f"lex-{origen}")
            if nombre in extra:
                reglas |= extra
                opciones.append(_objeto(("texto", nombre), ("procedencia", g.valor(origen))))
        item: Any = _crear(
            "FuenteNoResuelta", __base__=Estricto, tipo_voz=(Literal["indeterminada"], ...)
        )
        if opciones:
            reglas["Fuente"] = " | ".join(opciones)
            item = _crear("FuenteIdentificada", __base__=Estricto, **campos) | item
        else:
            reglas["root"] = _objeto(("resolucion_fuente", "FuenteNoResuelta"))
        schema = _crear("ResolucionFuente", __base__=Estricto, resolucion_fuente=(item, ...))
        texto = g.emitir(_compactar_voces(reglas))
        g.exigir_finita(texto)
        return schema, texto


def ordinales(texto: str, tramo: str) -> list[str]:
    veces = len(ocurrencias_de(texto, tramo))
    return [str(i + 1) for i in range(veces)] + (["sin_resolver"] if veces > 1 else [])


# ── Detección directa ────────────────────────────────────────────────────────


def deteccion_directa(unidad: str, vecindad: str, maximo: int = MAXIMO) -> Contrato:
    """Posiciones leídas sobre el texto, con responsable, ancla y evidencia literales."""

    def texto(limite: int) -> Any:
        return (Annotated[str, Field(min_length=1, max_length=limite)], ...)

    @model_validator(mode="after")
    def anclada(self: Any) -> Any:
        if not all(_recortado(x, [unidad]) for x in (self.evidencia, self.ancla_objeto)):
            raise ValueError("Tramo no literal")
        return self

    posicion = _crear(
        "Posicion",
        __base__=Estricto,
        __validators__={"anclada": anclada},
        objeto_raw=texto(MAX_OBJETO),
        ancla_objeto=texto(MAX_OBJETO),
        evidencia=texto(MAX_FRAGMENTO),
        justificacion=texto(MAX_JUSTIFICACION),
        orientacion=(Orientacion, ...),
    )
    provisional = _crear("Posiciones", __base__=Estricto, posiciones=_lista(posicion, MAXIMO))
    reglas = g.desde_schema(provisional)
    for campo, limite in (("ancla_objeto", MAX_OBJETO), ("evidencia", MAX_FRAGMENTO)):
        reglas |= g.tramos(unidad, f"tramo-{campo[:5]}", limite)
        g.ligar(reglas, "Posicion", campo, limite, f"tramo-{campo[:5]}")
    cierre = ' ws "}"'
    plantilla = reglas.pop("Posicion").removesuffix(cierre)

    def rama(*campos: tuple[str, str]) -> str:
        return plantilla + "".join(
            f' ws "," ws {g.valor(k)} ws ":" ws {v}' for k, v in campos
        ) + cierre  # fmt: skip

    modelos: list[Any] = []
    nombres = []
    for tipo in ("enunciador", "indeterminado"):
        nombre = "Responsable" + tipo.capitalize()
        reglas[nombre] = rama(("tipo_responsable", g.valor(tipo)))
        modelos.append(_crear(nombre, __base__=posicion, tipo_responsable=(_uno_de(tipo), ...)))
        nombres.append(nombre)
    for origen, textos in (("unidad", [unidad]), ("contexto", vecindad.splitlines())):
        destino = f"designacion-{origen}"
        extra = g.designaciones(textos, destino, f"lex-{origen}")
        if destino not in extra:
            continue
        reglas |= g.compactar(extra, raices=(destino,), prefijo=f"lx{origen[0]}")
        nombre = "Responsable" + origen.capitalize()
        reglas[nombre] = rama(
            ("tipo_responsable", g.valor("otro_actor")),
            ("procedencia", g.valor(origen)),
            ("fuente", destino),
        )
        modelos.append(
            _crear(
                nombre,
                __base__=posicion,
                __validators__={"fuente_anclada": _fuente_en(textos)},
                tipo_responsable=(Literal["otro_actor"], ...),
                procedencia=(_uno_de(origen), ...),
                fuente=(str, Field(min_length=1, max_length=g.MAX_NOMBRE)),
            )
        )
        nombres.append(nombre)
    reglas["Posiciones"] = _repetible(f"({' | '.join(nombres)})", maximo)
    schema = _crear(
        "DeteccionDirecta",
        __base__=Estricto,
        posiciones=_lista(reduce(or_, modelos), maximo),
    )
    salida = g.emitir(reglas)
    for destino in ("tramo-ancla", "tramo-evide", *(n for n in reglas if "designacion-" in n)):
        g.exigir_finita(salida, destino)
    return schema, salida


def _fuente_en(textos: list[str]) -> Any:
    @model_validator(mode="after")
    def fuente_anclada(self: Any) -> Any:
        if not _recortado(self.fuente, textos):
            raise ValueError("Fuente ausente de la superficie declarada")
        return self

    return fuente_anclada


# ── Detección localizada ─────────────────────────────────────────────────────


def deteccion_localizada(
    hipotesis: Iterable[str],
    anclas: Iterable[str],
    designaciones: Iterable[str],
    *,
    maximo: int = MAXIMO,
    discriminada: bool = True,
) -> Contrato:
    """Elección por identificadores: el modelo no escribe texto.

    Las claves se abrevian (p, a, r, o) para que la respuesta quepa completa.
    ``discriminada`` separa el tipo de responsable de su designación.
    """
    hipotesis, anclas, designaciones = tuple(hipotesis), tuple(anclas), tuple(designaciones)

    def opciones(valores: tuple[str, ...]) -> str:
        return " | ".join(map(g.valor, valores))

    def campo(tipo: Any, alias: str) -> Any:
        return (tipo, Field(alias=alias))

    reglas = {
        "root": f'"{{" {g.valor("ocurrencias")} ":" items "}}"',
        "ws": g.WS,
        "pred": opciones(hipotesis),
        "anchor": opciones(anclas),
        "sign": opciones(SIGNOS),
    }
    responsable: Any
    if discriminada:
        reglas["status"] = opciones(SIN_DESIGNACION)
        reglas["without"] = f'"{{" {g.valor("t")} ":" status "}}"'
        reglas["source"] = "without"
        responsable = _crear(
            "SinDesignacion", __base__=Estricto, tipo=campo(_uno_de(*SIN_DESIGNACION), "t")
        )
        if designaciones:
            reglas["name"] = opciones(designaciones)
            reglas["named"] = (
                f'"{{" {g.valor("t")} ":" {g.valor("otro_actor")} "," {g.valor("d")} ":" name "}}"'
            )
            reglas["source"] = "without | named"
            responsable = responsable | _crear(
                "ConDesignacion",
                __base__=Estricto,
                tipo=campo(Literal["otro_actor"], "t"),
                designacion=campo(_uno_de(*designaciones), "d"),
            )
    else:
        fuentes = (*SIN_DESIGNACION, *designaciones)
        reglas["source"] = opciones(fuentes)
        responsable = _uno_de(*fuentes)
    reglas["item"] = (
        f'"{{" {g.valor("p")} ":" pred "," {g.valor("a")} ":" anchor "," '
        f'{g.valor("r")} ":" source "," {g.valor("o")} ":" sign "}}"'
    )
    lista = "item"
    for _ in range(maximo - 1):
        lista = f'item (ws "," {lista})?'
    reglas["items"] = f'"[" ({lista})? "]"'
    item = _crear(
        "Ocurrencia",
        __base__=Estricto,
        predicacion=campo(_uno_de(*hipotesis), "p"),
        ancla=campo(_uno_de(*anclas), "a"),
        responsable=campo(responsable, "r"),
        orientacion=campo(_uno_de(*SIGNOS), "o"),
    )
    schema = _crear("Ocurrencias", __base__=Estricto, ocurrencias=_lista(item, maximo))
    salida = g.emitir(reglas)
    g.exigir_finita(salida)
    return schema, salida


# ── Objeto, orientación y nota ───────────────────────────────────────────────


def objetos(unidad: str, vecindad: str) -> Contrato:
    """Objetos de una ocurrencia. El ancla es literal de la unidad o, si ésta no lo
    nombra, una expresión completa del contexto."""
    lineas = [x for x in vecindad.splitlines() if x.strip()]

    @model_validator(mode="after")
    def anclado(self: Any) -> Any:
        if not _recortado(self.ancla_objeto, [unidad, *lineas]):
            raise ValueError("Ancla no literal")
        return self

    item = _crear(
        "Objeto",
        __base__=Estricto,
        __validators__={"anclado": anclado},
        objeto_raw=(str, Field(min_length=1, max_length=MAX_OBJETO)),
        ancla_objeto=(str, Field(min_length=1, max_length=MAX_OBJETO)),
        justificacion=(str, Field(min_length=1, max_length=MAX_JUSTIFICACION)),
        orientacion=(Orientacion, ...),
    )
    schema = _crear("Objetos", __base__=Estricto, objetos=_lista(item, MAXIMO))
    reglas = g.desde_schema(schema)
    anclas = g.tramos(unidad, "ancla", MAX_OBJETO)
    destinos = [anclas.pop("ancla")]
    reglas |= anclas
    for i, linea in enumerate(lineas):
        nombre = f"ancla-contexto-{i}"
        extra = g.tramos(linea, nombre, g.MAX_NOMBRE, palabras=True)
        if extra:
            reglas |= extra
            destinos.append(nombre)
    reglas["ancla"] = " | ".join(destinos)
    g.ligar(reglas, "Objeto", "ancla_objeto", MAX_OBJETO, "ancla")
    g.cadena_exacta(reglas, "justificacion", MAX_JUSTIFICACION)
    salida = g.emitir(reglas)
    g.exigir_finita(salida, "ancla")
    return schema, salida


class Evaluacion(Estricto):
    estado: Literal[
        "sin_evaluacion", "evaluacion_indeterminada", "favorable", "desfavorable", "ambivalente"
    ]
    justificacion: Annotated[str, Field(min_length=1, max_length=MAX_JUSTIFICACION)]


@cache
def orientacion() -> Contrato:
    reglas = g.desde_schema(Evaluacion)
    g.cadena_exacta(reglas, "justificacion", MAX_JUSTIFICACION)
    return Evaluacion, g.emitir(reglas)


class Nota(Estricto):
    notas: list[Annotated[str, Field(min_length=1, max_length=240)]] = Field(max_length=1)


@cache
def nota() -> Contrato:
    return Nota, g.emitir(g.desde_schema(Nota))


__all__ = [
    "Contrato", "ContratosVoces", "deteccion_directa", "deteccion_localizada",
    "nota", "objetos", "ocurrencias_de", "ordinales", "orientacion",
]  # fmt: skip
