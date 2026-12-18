# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.knowledge.loader
#
#  Carga ontologías y heurísticas del proyecto.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loguru import logger

from emoparse.core import versiones
from emoparse.core.recursos import avisar
from emoparse.knowledge.genre_filter import filtrar_ontologia_por_genero


class KnowledgeError(ValueError):
    """Error al cargar archivos de knowledge."""


class KnowledgeLoader:
    """Carga ontologías, diccionarios y heurísticas desde filesystem."""

    def __init__(self, knowledge_dir: Path | str) -> None:
        self._dir = Path(knowledge_dir).expanduser().resolve()
        # Claves: Path para cargas sin variantes; (Path, genre_id) para
        # ontologías filtradas por género.
        self._cache: dict[Path | tuple[Path, str | None], str] = {}

    # ── API pública ──────────────────────────────────────────────────────────

    def load_ontology(self, filename: str, genre_id: str | None = None) -> str:
        """Carga una ontología semiótica JSON y la formatea como string.

        Args:
            filename: Nombre del archivo JSON dentro de knowledge_dir.
            genre_id: Género discursivo activo (p. ej. 'tuit',
                'discurso_presidencial'). Si se pasa, las definiciones se
                filtran con `filtrar_ontologia_por_genero` antes de
                formatear: las entradas con campo `generos` solo se ofrecen
                en los géneros que declaran. None conserva la base completa
                (comportamiento previo, y el requerido por la normalización
                de aliases).
        """
        path = self._resolve(filename)
        cache_key = (path, genre_id)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        data = self._read_json(path)
        defs = self._extract_definitions(data, path)
        if genre_id is not None:
            # El filtro opera sobre `{"emociones": {...}}`; se envuelven las
            # definiciones ya extraídas para cubrir también archivos cuyo
            # mapping de entradas es el nivel superior del JSON.
            defs = filtrar_ontologia_por_genero({"emociones": defs}, genre_id)["emociones"]
        formatted = self._format_definitions(defs)

        self._cache[cache_key] = formatted
        logger.debug(
            f"[Knowledge] Cargada ontología: {path.name} "
            f"({len(defs)} entradas, genero={genre_id or 'todos'})"
        )
        return formatted

    def load_diccionario_tipos(self, filename: str) -> dict[str, Any]:
        """Carga el diccionario de tipos de discurso como dict."""
        path = self._resolve(filename)
        return self._read_json(path)

    def load_heuristics(self, filename: str) -> str:
        """Carga heurísticas desde un archivo de texto plano."""
        path = self._resolve(filename)
        cached = self._cache.get(path)
        if cached is not None:
            return cached

        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError as e:
            raise KnowledgeError(f"No pude leer {path}: {e}") from e

        if not content:
            raise KnowledgeError(f"Archivo de heurísticas vacío: {path}")

        self._cache[path] = content
        logger.debug(f"[Knowledge] Cargadas heurísticas: {path.name} ({len(content)} chars)")
        return content

    def load_emotion_normalization_catalog(
        self,
        filename: str = "catalogo_normalizacion_emociones.json",
    ) -> dict[str, Any]:
        """Carga el catálogo canónico usado después de la detección.

        Este recurso es exclusivo de normalización/evaluación ex post. No debe
        inyectarse en prompts ni usarse para cerrar el vocabulario del LLM.
        """
        path = self._resolve(filename)
        data = self._read_json(path)
        logger.debug(
            f"[Knowledge] Cargado catálogo de normalización emocional: {path.name} "
            f"({len(data.get('emociones', {}))} entradas)"
        )
        return data

    def load_emotion_characterization_constraints(
        self,
        filename: str = "restricciones_caracterizacion_emociones.json",
    ) -> dict[str, Any]:
        """Carga restricciones ex post para V11, separadas del catálogo.

        Este recurso no contiene aliases y no participa en prompts, detección
        ni normalización. Se consulta únicamente al validar caracterizaciones
        ya persistidas.
        """
        path = self._resolve(filename)
        data = self._read_json(path)
        logger.debug(
            f"[Knowledge] Cargadas restricciones de caracterización emocional: "
            f"{path.name} ({len(data.get('emociones', {}))} entradas)"
        )
        return data

    def load_semas(self, filename: str = "semas.json") -> dict[str, Any]:
        """Devuelve el vocabulario de semas crudo (dimensiones + lista plana)."""
        return self._read_json(self._resolve(filename))

    def load_colectivos(
        self,
        filename: str = "colectivos.json",
    ) -> dict[str, Any]:
        """Devuelve la ontología de colectivos de identificación, por tipo de discurso.

        Estructura esperada:
        `{"version": "...", "<tipo_discurso>": {<clase>: {"descripcion": ..., "ejemplo": ...}}}`.
        Inyectada en el system prompt de enunciation para acotar las clases
        válidas de colectivo de identificación según el género discursivo.
        """
        path = self._resolve(filename)
        data = self._read_json(path)
        logger.debug(
            f"[Knowledge] Cargada ontología de colectivos: {path.name} "
            f"({sum(1 for k in data if k != 'version')} tipos)"
        )
        return data

    def load_destinatarios_indicadores(
        self,
        genre_id: str,
        filename: str = "destinatarios_indicadores.json",
    ) -> dict[str, Any]:
        """Indicadores lingüísticos de destinatario para un género.

        Estructura esperada:
        `{"version": "...", "<genre_id>": {"transversales": {<rol>: [...]},
        "tipos": {<tipo>: {<rol>: [...]}}}}`.
        Devuelve el subárbol del género (`{}` si el archivo o el género no
        están): son pistas de lectura opcionales, su ausencia no debe romper
        la construcción del agente de enunciación. El agente inyecta solo las
        del tipo de discurso identificado, con encuadre orientativo.
        """
        path = self._resolve(filename)
        if not path.is_file():
            return {}
        data = self._read_json(path)
        sub = data.get(genre_id)
        if not isinstance(sub, dict):
            return {}
        logger.debug(
            f"[Knowledge] Cargados indicadores de destinatario: {path.name} "
            f"(genero={genre_id}, {len(sub.get('tipos', {}))} tipos)"
        )
        return sub

    def load_referentes_kb(
        self,
        filename: str = "referentes_kb.json",
    ) -> dict[str, Any]:
        """Devuelve el dict crudo de la KB de referentes, sin formateo.

        Estructura esperada:
        `{"version": "...", "referentes": {<canonical_id>: {...}}}`.
        """
        path = self._resolve(filename)
        data = self._read_json(path)
        logger.debug(
            f"[Knowledge] Cargada KB de referentes: {path.name} "
            f"({len(data.get('referentes', {}))} entradas)"
        )
        return data

    def load_enunciacion_kb(
        self,
        filename: str = "enunciacion_kb.json",
    ) -> dict[str, Any]:
        """Devuelve el dict crudo de la KB de enunciación, sin formateo.

        Estructura esperada:
        `{"version": "...", "enunciadores": {<canonical_id>: {"display_name":
        ..., "enunciatarios": [...], "colectivos": [...]}}}`.
        La KB es opcional (se puebla desde el dashboard promoviendo
        enunciaciones revisadas): si el archivo no existe, devuelve la
        estructura vacía en lugar de fallar.
        """
        path = self._resolve(filename)
        if not path.is_file():
            return {"version": None, "enunciadores": {}}
        data = self._read_json(path)
        logger.debug(
            f"[Knowledge] Cargada KB de enunciación: {path.name} "
            f"({len(data.get('enunciadores', {}))} enunciadores)"
        )
        return data

    def load_actors_kb(self, filename: str = "actors_kb.json") -> dict[str, Any]:
        """Devuelve el dict crudo de la KB de actores, sin formateo.

        Estructura esperada: `{"version": "...", "actors": {<canonical_id>: {...}}}`.
        """
        path = self._resolve(filename)
        data = self._read_json(path)
        logger.debug(
            f"[Knowledge] Cargada KB de actores: {path.name} "
            f"({len(data.get('actors', {}))} entradas)"
        )
        return data

    def load_emotion_configurations(
        self,
        filename: str = "configuraciones_emocion.json",
    ) -> str:
        """Carga los ocho tipos de configuraciones de simulacro emocional.

        Devuelve un string formateado para inyectar directamente en el
        system prompt del agente de emociones. Cada configuración aparece
        con su nombre canónico (la clave del Literal `TipoConfiguracion`),
        su definición operativa, la heurística de detección y 1-N ejemplos.
        """
        path = self._resolve(filename)
        cached = self._cache.get(path)
        if cached is not None:
            return cached

        data = self._read_json(path)
        configs = data.get("configuraciones") or {}
        if not isinstance(configs, dict) or not configs:
            raise KnowledgeError(
                f"El JSON de {path} no contiene una clave 'configuraciones' con entradas válidas."
            )

        lines: list[str] = []
        for key, entry in configs.items():
            if not isinstance(entry, dict):
                continue
            id_ = entry.get("id", "?")
            definicion = entry.get("definicion", "")
            heuristica = entry.get("heuristica_deteccion", "")
            ejemplos = entry.get("ejemplos") or []

            lines.append(f"- {key} (id {id_}): {definicion}")
            if heuristica:
                lines.append(f"  Detección: {heuristica}")
            if ejemplos:
                ejemplos_str = "; ".join(str(e) for e in ejemplos)
                lines.append(f"  Ejemplos: {ejemplos_str}")

        formatted = "\n".join(lines)
        self._cache[path] = formatted
        logger.debug(
            f"[Knowledge] Cargadas configuraciones de emoción: "
            f"{path.name} ({len(configs)} entradas)"
        )
        return formatted

    def clear_cache(self) -> None:
        """Limpia el cache."""
        self._cache.clear()
        logger.debug("[Knowledge] Cache limpiada")

    # ── Helpers internos ─────────────────────────────────────────────────────

    def _resolve(self, filename: str) -> Path:
        """Dónde está filename, en la versión activa o en knowledge_dir, y avisa que se va a usar."""
        p = Path(filename)
        tipo = "heuristica" if p.suffix == ".md" else "conocimiento"
        nombre = p.name if p.is_absolute() else filename
        path = versiones.reemplazo(tipo, nombre) or (
            p if p.is_absolute() else (self._dir / filename).resolve()
        )
        if path.is_file():
            avisar(tipo, nombre, lambda: path.read_text(encoding="utf-8"))
        return path

    def load_json(self, filename: str) -> dict[str, Any]:
        """Un archivo JSON tal cual está, sin formatearlo."""
        return self._read_json(self._resolve(filename))

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        """Lee y parsea JSON desde path."""
        if not path.is_file():
            raise KnowledgeError(f"Archivo no encontrado: {path}")
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            raise KnowledgeError(f"No pude leer {path}: {e}") from e
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise KnowledgeError(f"JSON inválido en {path}: {e}") from e
        if not isinstance(data, dict):
            raise KnowledgeError(
                f"El JSON de {path} debe ser un mapping, recibí: {type(data).__name__}"
            )
        return data

    @staticmethod
    def _extract_definitions(data: dict[str, Any], path: Path) -> dict[str, Any]:
        """Extrae dict de definiciones desde JSON cargado."""
        if not data:
            raise KnowledgeError(f"JSON vacío en {path}")

        if len(data) == 1:
            only_key = next(iter(data))
            value = data[only_key]
            if isinstance(value, dict) and all(isinstance(v, dict) for v in value.values()):
                return value

        if all(isinstance(v, dict) for v in data.values()):
            return data

        raise KnowledgeError(
            f"No pude inferir la estructura de definiciones en {path}. "
            f"Esperaba uno de estos formatos:\n"
            f"  {{<clave_top>: {{<id>: {{...}}}}}} o\n"
            f"  {{<id>: {{...}}}}"
        )

    @staticmethod
    def _format_definitions(defs: dict[str, Any]) -> str:
        """Formatea definiciones como string legible."""
        lines: list[str] = []
        for key, entry in defs.items():
            if not isinstance(entry, dict):
                continue
            nombre = entry.get("nombre", key)
            descripcion = entry.get("descripcion", "")
            ejemplo = entry.get("ejemplo", "")

            line = f"- {nombre}"
            if descripcion:
                line += f": {descripcion}"
            if ejemplo:
                line += f" Ej: {ejemplo}"
            lines.append(line)
        return "\n".join(lines)
