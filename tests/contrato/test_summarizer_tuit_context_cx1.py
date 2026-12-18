"""C7-CX1: una publicación por resumen; contexto por camino, sin arrastre lateral."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

from emoparse.agents.summarizer import SummarizerAgent
from emoparse.genres.tuit import get_genre
from emoparse.pipeline.post_context import make_summarizer_hilo_context_provider


def test_summarizer_importa_en_proceso_limpio_antes_de_pipeline() -> None:
    """Detecta el ciclo visto en la primera ejecución LIVE de C7-CX1 R5."""
    root = Path(__file__).resolve().parents[2]
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            [str(root / "src"), str(root), os.environ.get("PYTHONPATH", "")]
        ),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(
        [sys.executable, "-c", "from emoparse.agents.summarizer import SummarizerAgent"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


class PostsFalsos:
    def __init__(self, posts: dict[str, dict[str, str]]) -> None:
        self.posts = posts
        self.consultas: list[str] = []

    def get_post(self, codigo: str) -> dict[str, str] | None:
        self.consultas.append(codigo)
        return self.posts.get(codigo)


def _post(
    code: str,
    *,
    parent: str = "",
    root: str = "",
    text: str = "",
) -> dict[str, str]:
    return {
        "post_id": code,
        "en_respuesta_a": parent,
        "conversacion_id": root,
        "cita_a": "",
        "autor_handle": code,
        "texto": text or f"Texto {code}",
    }


def test_ruta_profunda_con_raiz_y_sin_hermanos() -> None:
    posts = {
        "a": _post("a", root="a", text="Origen: presupuesto de escuelas."),
        "b": _post("b", parent="a", root="a", text="Defiendo invertir en escuelas."),
        "c": _post("c", parent="b", root="a", text="Estoy de acuerdo."),
        "d": _post("d", parent="c", root="a", text="Eso se debe discutir."),
        "e": _post("e", parent="d", root="a", text="Este es mi argumento."),
        "hermano": _post("hermano", parent="a", root="a", text="RESPUESTA AJENA NO RELACIONADA"),
    }
    repo = PostsFalsos(posts)
    provider = make_summarizer_hilo_context_provider(repo)
    context = provider("e")
    assert context is not None
    assert "Origen: presupuesto" in context
    assert "Defiendo invertir" not in context  # No fue parte de los dos padres inmediatos.
    assert "Estoy de acuerdo" in context
    assert "Eso se debe discutir" in context
    assert "Este es mi argumento" not in context  # La unidad queda separada.
    assert "RESPUESTA AJENA" not in context
    assert "hermano" not in repo.consultas
    assert len(context) <= 700


def test_miles_de_respuestas_no_inflan_el_contexto() -> None:
    posts = {"root": _post("root", root="root", text="Tema inicial " * 100)}
    for indice in range(1000):
        code = f"r{indice}"
        posts[code] = _post(
            code,
            parent="root" if indice == 0 else f"r{indice - 1}",
            root="root",
            text=f"Respuesta {indice} " * 70,
        )
    repo = PostsFalsos(posts)
    provider = make_summarizer_hilo_context_provider(repo)
    context = provider("r999")
    assert context is not None
    assert "[inicio]" in context
    assert "[responde_a]" in context
    assert "Respuesta 998" in context
    assert "Respuesta 997" in context
    assert len(context) <= 700
    assert len(repo.consultas) == 4  # Actual, padres x2, raíz: profundidad acotada.


class BackendFalso:
    def __init__(self) -> None:
        self.solicitudes: list[str] = []

    def generate(self, *, system: str, user: str):
        from types import SimpleNamespace

        self.solicitudes.append(user)
        return SimpleNamespace(raw="Resumen de esta publicación.")


def test_tuit_solo_una_llamada_aunque_tenga_chunks_precalculados() -> None:
    backend = BackendFalso()
    agent = SummarizerAgent(backend, genre=get_genre())
    df = pd.DataFrame(
        [
            {
                "codigo": "b",
                "contenido": "Acá se propone ampliar el presupuesto escolar.",
                "chunks": json.dumps(["Acá", "se propone", "ampliar presupuesto"]),
                "contexto_hilo": "[inicio] @a: ¿Qué hacemos con las escuelas?",
            }
        ]
    )
    result = agent.run(df)
    assert len(backend.solicitudes) == 1
    assert "Acá se propone ampliar" in backend.solicitudes[0]
    assert "¿Qué hacemos con las escuelas?" in backend.solicitudes[0]
    assert result.iloc[0]["resumen_global"] == "Resumen de esta publicación."
    assert json.loads(result.iloc[0]["resumen_fragmentos"]) == ["Resumen de esta publicación."]


def test_post_atipico_demasiado_largo_no_se_fragmenta_ocultamente() -> None:
    backend = BackendFalso()
    agent = SummarizerAgent(backend, genre=get_genre())
    result = agent.run(pd.DataFrame([{"codigo": "largo", "contenido": "x" * 3001}]))
    assert not backend.solicitudes
    assert result.iloc[0]["resumen_global"] is None
