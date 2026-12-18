# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.styles
#
#  Estilos CSS globales del dashboard Streamlit.
#
#  Expone `CSS` (inyectada desde `main.py` con `unsafe_allow_html=True`) y
#  `FORIA_LEGEND`, la leyenda de la paleta fórica.
#
#  Define paleta visual, tipografía y estilos comunes para sidebar, tabs,
#  tablas, badges, cards y componentes auxiliares de la UI. Los colores de
#  foria no se escriben acá: se derivan de `viz.foria`, de modo que el
#  marcado de la app y las figuras plotly comparten los mismos valores.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from emoparse.viz import foria

#: Paleta categorial: matices que distinguen categorías sin ordenarlas (roles
#: del simulacro, tipos de tecnolingüístico, modalidades referenciales). No es
#: la paleta fórica: acá el color identifica, no evalúa.
_HUES: dict[str, str] = {
    "azul": "#3a6a94",
    "verde": "#2f7a56",
    "violeta": "#6b4f7d",
    "oro": "#7d6220",
    "rosa": "#8c3b5e",
    "celeste": "#2f7680",
    "terra": "#9a5528",
    "rojo": "#8f3d3d",
}

#: Tokens semánticos → matiz. Que el experienciador y el hashtag compartan el
#: azul es una decisión de una sola línea, no una coincidencia repetida en
#: tres archivos como estaba antes.
_TOKENS: dict[str, str] = {
    # Roles del simulacro (tabs Simulacros, Búsqueda, Co-ocurrencia).
    "rol-experienciador": "azul",
    "rol-emocion": "violeta",
    "rol-fuente": "verde",
    "rol-mediador": "oro",
    "rol-verif-normativo": "rosa",
    "rol-verif-observacional": "celeste",
    "rol-opmod": "terra",
    # Tipos de tecnolingüístico (chips de la tab Revisión).
    "tecno-hashtag": "azul",
    "tecno-mencion": "verde",
    "tecno-emoji": "oro",
    "tecno-url": "celeste",
    "tecno-tecnografismo": "rosa",
    # Modalidades referenciales (tab Referentes).
    "mod-designacion": "verde",
    "mod-referencia_gramatical": "azul",
    "mod-identificacion_inferencial": "rojo",
}


def var(token: str) -> str:
    """Referencia CSS a un token de la paleta (`var(--rol-emocion)`)."""
    return f"var(--{token})"


def var_soft(token: str) -> str:
    """Versión translúcida de un token, para fondos y bordes de chip."""
    return f"var(--{token}-soft)"


#: Variables CSS de foria, generadas desde la paleta canónica (`--euforico`,
#: `--disforico`, ...) más su versión translúcida para fondos de chip.
_FORIA_VARS = "\n".join(
    f"    --{clave}: {color};\n    --{clave}-soft: {foria.rgba(color, 0.16)};"
    for clave, color in foria.FORIA_COLORS.items()
    if clave is not None
)

#: Matices categoriales y sus tokens semánticos, como variables CSS.
_HUE_VARS = (
    "\n".join(
        f"    --hue-{nombre}: {color};\n    --hue-{nombre}-soft: {foria.rgba(color, 0.15)};"
        for nombre, color in _HUES.items()
    )
    + "\n"
    + "\n".join(
        f"    --{token}: var(--hue-{hue});\n    --{token}-soft: var(--hue-{hue}-soft);"
        for token, hue in _TOKENS.items()
    )
)

#: Chips de la leyenda fija, en el orden de lectura de las forias.
_FORIA_CHIPS = "".join(
    f"<span class='ep-legend-item'>"
    f"<i style='background:{foria.FORIA_COLORS[clave]};'></i>"
    f"{foria.FORIA_LABELS[clave]}</span>"
    for clave in foria.FORIA_ORDEN
)

#: Leyenda de la paleta fórica: la muestran las vistas que colorean por foria.
FORIA_LEGEND = f"<div class='ep-legend'>{_FORIA_CHIPS}</div>"


_BASE = """
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans+Condensed:wght@400;500;600&family=Spectral:ital,wght@0,400;0,500;0,600;1,400&display=swap');

/* ── Variables ── */
:root {
    --bg:        #fcfcfa;
    --bg-deep:   #f4f4f0;
    --surface:   #fcfcfa;
    --surface-2: #f4f4f0;
    --border:    #c9ccc5;
    --border-2:  #b3b7ae;
    --accent:    #2e4551;
    --accent2:   #3a6a94;
    --dim:       #666a60;
    --text:      #191a18;
    --text-dim:  #55584f;
    --danger:    #a6412c;
    --ok:        #2c6e63;
    --warn:      #7d6220;
    --font-sans: 'IBM Plex Sans Condensed', 'Helvetica Neue', sans-serif;
    --font-serif:'Spectral', Georgia, 'Times New Roman', serif;
    --font-mono: 'IBM Plex Mono', Consolas, monospace;
    /* Operaciones de reframing: eje adhesión → distancia → denuncia. No es
       una foria, es otra dimensión, y por eso tiene paleta propia. */
    --op-adhesion:            #3a6a94;
    --op-neutra_informativa:  #4f6b67;
    --op-ironia_distancia:    #6b4f7d;
    --op-denuncia:            #8c3b5e;
    --op-ambigua:             #666a60;
    --surface-sunken: #f0f1ec;
    --border-soft:    #dcded8;
    --text-soft:      #3a3c37;
    --accent-bright:  #191a18;
    --accent-dark:    #f3ecd9;
__FORIA_VARS__
__HUE_VARS__
}

/* ── Base ── */
html, body, .stApp, .stMarkdown, button, input, textarea, select,
[data-testid="stWidgetLabel"], [data-testid="stMetric"] {
    font-family: var(--font-sans);
}
.stApp { background: var(--bg); color: var(--text); }
header[data-testid="stHeader"] { display: none; }
section[data-testid="stSidebar"] {
    background: var(--bg); border-right: 1px solid var(--border);
}
[data-testid="stSidebarHeader"] { display: none; }
[data-testid="stSidebarUserContent"] { padding-top: 1.3rem; }
.block-container { padding: 1.2rem 2.5rem 5rem; max-width: 1280px; }
::selection { background: rgba(46,69,81,0.2); }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

/* ── Tipografía ── */
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5 {
    font-family: var(--font-serif) !important; color: var(--text); letter-spacing: 0;
}
h1 { font-size: 2.4rem !important; font-weight: 500 !important; line-height: 1.1; padding: 0.2rem 0 0 !important; }
h2 { font-size: 1.5rem; font-weight: 600; line-height: 1.25; }
h3 { font-size: 1.3rem; font-weight: 600; }
h4 { font-size: 1.2rem; font-weight: 600; }
h5, h6 { font-family: var(--font-sans); font-size: 1rem; font-weight: 600; color: var(--text); }
p, li { font-size: 1rem; line-height: 1.55; color: var(--text); }
code, pre { font-family: var(--font-mono); font-size: 0.9rem; }
[data-testid="stCaptionContainer"] { color: var(--text-dim) !important; opacity: 1 !important; }
[data-testid="stCaptionContainer"] p { font-size: 0.92rem; color: inherit; line-height: 1.5; }
.ep-lectura {
    font-family: var(--font-serif); font-size: 1.12rem; line-height: 1.5;
    color: var(--text-dim); max-width: 68ch; margin: 0.2rem 0 1.1rem;
}
/* Cifras alineadas en columna: las tablas y métricas dejan de bailar. */
.stat-val, [data-testid="stMetricValue"], code { font-variant-numeric: tabular-nums; }

/* ── Marca, encabezado y menú ── */
.ep-marca { font-family: var(--font-serif); font-size: 1.55rem; font-weight: 600; color: var(--text); line-height: 1.1; }
.ep-marca-version { font-size: 0.85rem; color: var(--dim); margin: 0.1rem 0 0.6rem; }
.ep-contexto { font-size: 0.98rem; color: var(--text-dim); padding-top: 0.45rem; }
.ep-contexto b { color: var(--text); font-weight: 600; }
.stApp hr.ep-regla { border: none; border-top: 2px solid var(--text); margin: 0; }
[data-testid="stPageLink"] a { padding: 0.3rem 0; background: none !important; border-radius: 0; }
[data-testid="stPageLink"] a p { font-size: 1.02rem; color: var(--text-dim); }
[data-testid="stPageLink"] a:hover p { color: var(--text); text-decoration: underline; }
[data-testid="stPageLink"] a[aria-current="page"] p { color: var(--text); font-weight: 600; }
.st-key-ep_menu { gap: 0; }
.st-key-ep_menu [class*="st-key-ep_sub_"] { gap: 0; padding-left: 0.9rem; }
.st-key-ep_menu [class*="st-key-ep_activa_"] a p { color: var(--text); font-weight: 600; }

/* ── Portada ── */
.ep-grupo {
    font-family: var(--font-serif); font-size: 1.5rem; font-weight: 600;
    padding: 1.1rem 0 0.5rem; border-bottom: 1px solid var(--text);
}
[class*="st-key-ep_pregunta_"] { gap: 0; padding: 0.55rem 0 0.65rem; border-bottom: 1px solid var(--border-soft); }
[class*="st-key-ep_pregunta_"] [data-testid="stPageLink"] a { padding: 0; }
[class*="st-key-ep_pregunta_"] [data-testid="stPageLink"] a p {
    font-family: var(--font-serif); font-size: 1.12rem; line-height: 1.35; color: var(--text); white-space: normal;
}
.ep-destino { font-size: 0.95rem; color: var(--accent); }
.ep-destino-falta { font-size: 0.95rem; color: var(--dim); }
.ep-franja { background: var(--surface-sunken); padding: 0.95rem 1.2rem; margin: 1.6rem 0 0.6rem; }
.ep-franja b { font-weight: 600; }

/* ── Tarjetas y etiquetas ── */
.ep-card { background: var(--surface-2); border: 1px solid var(--border-soft); border-radius: 2px; padding: 1rem 1.2rem; margin-bottom: 1rem; }
.ep-card-accent { border-color: var(--border); }
.badge {
    display: inline-block; padding: 0.12rem 0.5rem; border-radius: 2px;
    font-size: 0.85rem; font-weight: 500; border: 1px solid;
}
.badge-ok   { background: rgba(44,110,99,0.1);  color: var(--ok);     border-color: rgba(44,110,99,0.35); }
.badge-warn { background: rgba(154,122,46,0.12); color: var(--warn);   border-color: rgba(154,122,46,0.4); }
.badge-err  { background: rgba(166,65,44,0.1);  color: var(--danger); border-color: rgba(166,65,44,0.35); }
.badge-dim  { background: var(--surface-2);     color: var(--text-dim); border-color: var(--border); }
.ep-progress { height: 4px; background: var(--border-soft); overflow: hidden; margin: 0.5rem 0; }
.ep-progress-bar { height: 100%; background: var(--accent); transition: width 0.4s ease; }
.stat-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px,1fr)); gap: 0.8rem; }
.stat-box { background: var(--surface-2); border: 1px solid var(--border-soft); border-radius: 2px; padding: 0.8rem 1rem; }
.stat-val { font-size: 1.7rem; color: var(--text); font-weight: 500; }
.stat-lbl { font-size: 0.92rem; color: var(--text-dim); }
div[data-testid="stDataFrame"] { border: 1px solid var(--border); }
.emo-chip {
    display: inline-block; padding: 0.1rem 0.45rem; border-radius: 2px;
    font-size: 0.9rem; margin: 0.12rem; border: 1px solid;
}

/* ── Pestañas internas ── */
div[data-testid="stTabs"] div[role="tablist"] { flex-wrap: wrap; gap: 0.2rem 1.2rem; border-bottom: 1px solid var(--border); }
div[data-testid="stTabs"] button[role="tab"] p { font-size: 1rem; }
div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] p { font-weight: 600; }

/* ── Controles ── */
.ep-divider { border: none; border-top: 1px solid var(--border-soft); margin: 1.2rem 0; }
[data-testid="stExpander"] details { border: 1px solid var(--border-soft); border-radius: 2px; background: var(--surface); }
[data-testid="stExpander"] summary p { font-size: 0.98rem; color: var(--text-dim); }
.stButton button, .stDownloadButton button, [data-testid="stPopover"] button { border-radius: 2px; }
button[data-testid^="stBaseButton-primary"], button[data-testid^="stBaseButton-primary"] p, button[data-testid^="stBaseButton-primary"] span { color: var(--surface) !important; }
[data-testid="stAlert"] > div { border-radius: 2px; }

/* ── Posiciones valorativas ── */
/* Colores propios: la orientación no es la foria. */
.ep-favorable { color: #2f6690; } .ep-desfavorable { color: #9c5516; }
.ep-ambivalente { color: #6d5e86; } .ep-indeterminada { color: var(--dim); }
.ep-ficha { border-top: 1px solid var(--border); padding: 0.9rem 0 1rem; }
.ep-ficha-cabeza { font-size: 1.08rem; color: var(--text); }
.ep-ficha-cabeza b { margin-right: 0.4rem; }
.ep-ficha-datos { font-size: 0.92rem; color: var(--text-dim); margin-top: 0.2rem; }
.ep-ficha-texto { margin: 0.5rem 0; padding-left: 0.9rem; border-left: 2px solid var(--border); line-height: 1.65; }
.ep-ficha-texto mark, .ep-marcas mark { background: #e9e6d6; color: inherit; padding: 0.05rem 0; }
.ep-ficha-texto u, .ep-marcas u { text-decoration-thickness: 2px; text-underline-offset: 3px; }

.ep-llamada { color: var(--accent); font-weight: 600; font-size: 0.72rem; padding: 0 0.12rem; }
.ep-rechazada { text-decoration: line-through; color: var(--dim); }

/* ── Cambios entre dos textos ── */
.ep-dif { border: 1px solid var(--border); padding: 0.5rem 0; font-size: 0.92rem; line-height: 1.5; }
.ep-dif > div { padding: 0.05rem 0.8rem; white-space: pre-wrap; }
.ep-dif-igual { color: var(--text-dim); }
.ep-dif-menos { background: #f6e7e2; text-decoration: line-through; }
.ep-dif-mas { background: #e4eee9; }
.ep-dif-corte + div { border-top: 1px dashed var(--border); margin-top: 0.4rem; padding-top: 0.4rem; }
.ep-dif-corte { display: none; }

.ep-cambio-texto { font-size: 1.05rem; line-height: 1.55; margin: 0 0 0.6rem; }
.ep-cambio { margin: 0 0 0.8rem; }
.ep-cambio table { border-collapse: collapse; width: 100%; margin-top: 0.2rem; font-size: 0.95rem; }
.ep-cambio th, .ep-cambio td { text-align: left; vertical-align: top; padding: 0.2rem 0.8rem 0.2rem 0; border: 0; border-top: 1px solid var(--border-soft); width: 37%; }
.ep-cambio th:first-child, .ep-cambio td:first-child { width: 26%; color: var(--text-dim); }
.ep-cambio th { font-weight: 400; color: var(--text-dim); border-top: 0; }
.ep-cambio-motivo { font-size: 0.92rem; color: var(--text-dim); margin: 0.2rem 0 0; }

/* ── Unidad de un tramo (Evolución) ── */
.ep-unidad { display: grid; grid-template-columns: 2.6rem 1fr; padding: 0.35rem 0; line-height: 1.55; }
.ep-unidad + .ep-unidad { border-top: 1px solid var(--border-soft); }
.ep-unidad > span { color: var(--dim); }
.ep-unidad-emociones { font-size: 0.92rem; color: var(--text-dim); }

/* ══ Post conversacional (Hilos y citas) ══════════════════════════════════ */
/* La barra izquierda es el indicador de foria: su color lo fija cada post. */
.ep-post {
    border-left: 6px solid var(--indeterminado); background: var(--surface-2);
    padding: 0.55rem 0.9rem; margin-bottom: 0.5rem; font-size: 1rem; line-height: 1.55;
}
.ep-post:hover { background: var(--surface-sunken); }
.ep-post-head {
    display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap;
    font-size: 0.9rem; color: var(--text-dim); margin-bottom: 0.25rem;
}
.ep-post-handle { color: var(--accent2); }
.ep-post-texto { color: var(--text); white-space: pre-wrap; }
/* Bloque citado embebido: se lee como discurso ajeno, no como del citador. */
.ep-quote {
    border: 1px solid var(--border); background: var(--surface);
    padding: 0.4rem 0.7rem; margin-top: 0.45rem; font-size: 0.95rem; color: var(--text-dim);
}
.ep-quote-head { font-size: 0.88rem; color: var(--dim); }
.ep-quote-texto { color: var(--text-soft); }
/* Chip de foria del post: acompaña a la barra con el nombre escrito. */
.ep-foria {
    display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.06rem 0.45rem;
    border-radius: 2px; font-size: 0.88rem; border: 1px solid;
}
/* Chip de operación de reframing. */
.ep-op { display: inline-block; padding: 0.06rem 0.5rem; border-radius: 2px; font-size: 0.88rem; font-weight: 500; border: 1px solid; }
.ep-op-adhesion           { color: var(--op-adhesion);           border-color: var(--op-adhesion);           background: rgba(58,106,148,0.08); }
.ep-op-neutra_informativa { color: var(--op-neutra_informativa); border-color: var(--op-neutra_informativa); background: rgba(79,107,103,0.08); }
.ep-op-ironia_distancia   { color: var(--op-ironia_distancia);   border-color: var(--op-ironia_distancia);   background: rgba(107,79,125,0.08); }
.ep-op-denuncia           { color: var(--op-denuncia);           border-color: var(--op-denuncia);           background: rgba(140,59,94,0.08); }
.ep-op-ambigua            { color: var(--op-ambigua);            border-color: var(--op-ambigua);            background: rgba(102,106,96,0.08); }
.ep-media { font-size: 0.92rem; color: var(--text-dim); border-left: 1px dotted var(--border-2); padding-left: 0.6rem; margin-top: 0.35rem; }
.ep-definiciones { width: 100%; border-collapse: collapse; font-size: 0.97rem; line-height: 1.5; margin: 0.3rem 0 0.6rem; }
.ep-definiciones th, .ep-definiciones td { text-align: left; vertical-align: top; padding: 0.4rem 0.9rem 0.4rem 0; border: 0; border-bottom: 1px solid var(--border-soft); }
.ep-definiciones th { font-weight: 600; white-space: nowrap; }
.ep-definiciones .ep-cuenta { text-align: right; color: var(--text); font-variant-numeric: tabular-nums; }
.ep-definiciones .ep-ejemplo { color: var(--text-dim); }
.ep-aparte { opacity: 0.45; }
.ep-justif { font-size: 0.92rem; color: var(--dim); font-style: italic; margin-top: 0.25rem; }

/* ══ Leyenda de foria ═════════════════════════════════════════════════════ */
.ep-legend { margin-bottom: 0.7rem; display: flex; align-items: center; gap: 0.35rem 1rem; flex-wrap: wrap; font-size: 0.95rem; color: var(--text-dim); }
.ep-legend-item { display: inline-flex; align-items: center; gap: 0.4rem; }
.ep-legend-item i { width: 12px; height: 12px; display: inline-block; }

/* ══ Barra lateral siempre a la vista ═════════════════════════════════════ */
[data-testid="stSidebarCollapseButton"], [data-testid="stSidebarCollapsedControl"] { display: none !important; }
section[data-testid="stSidebar"] {
    transform: none !important; visibility: visible !important;
    width: 16.5rem !important; min-width: 14rem !important;
}
"""

CSS = (
    "<style>"
    + _BASE.replace("__FORIA_VARS__", _FORIA_VARS).replace("__HUE_VARS__", _HUE_VARS)
    + "</style>"
)
