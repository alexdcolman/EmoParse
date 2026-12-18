"""Registro optativo y progresivo de evidencia C7, independiente de las decisiones.

Los registros contienen textos de corpus y respuestas crudas. Son locales y sensibles;
no integrarlos a relevos del repositorio ni compartirlos sin revisión.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import traceback
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from emoparse.analysis.posicionamientos_gramatica import LlamaServerC7

VERSION_AUDITORIA = "C7-AUDIT-1"
_ARCHIVOS = (
    "auditoria_solicitudes.jsonl",
    "auditoria_propuestas.jsonl",
    "auditoria_incidencias.jsonl",
)


def _fecha() -> str:
    return datetime.now(UTC).isoformat()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _exception(exc: BaseException) -> dict[str, str]:
    return {
        "tipo": type(exc).__name__,
        "mensaje": str(exc),
        "traza": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
    }


def _rango(texto: str, fragmento: str) -> list[int] | None:
    if not fragmento:
        return None
    index = texto.find(fragmento)
    return [index, index + len(fragmento)] if index >= 0 else None


def diagnostico_literal(texto: str, evidencia: str, marca: str, tipo_voz: str) -> dict[str, Any]:
    """Diagnóstico adicional; NO reemplaza el validador contractual de C7."""
    checks: dict[str, Any] = {}
    for nombre, fragmento in (("evidencia", evidencia), ("marca_voz", marca)):
        exact = fragmento in texto if fragmento else False
        checks[nombre] = {
            "valor": fragmento,
            "vacio": not bool(fragmento),
            "literal": exact,
            "rango_literal": _rango(texto, fragmento),
            "nfc_coincide": bool(fragmento)
            and unicodedata.normalize("NFC", fragmento) in unicodedata.normalize("NFC", texto),
            "espacios_colapsados_coinciden": bool(fragmento)
            and " ".join(fragmento.split()) in " ".join(texto.split()),
        }
    checks["reglas"] = {
        "evidencia_ausente_del_texto": not checks["evidencia"]["literal"],
        "marca_voz_ausente_del_texto": bool(marca) and not checks["marca_voz"]["literal"],
        "voz_ajena_sin_marca": tipo_voz in {"voz_citada", "otro_actor"} and not marca,
    }
    return checks


class AuditoriaC7:
    """Diario durable por solicitud; al publicar se agrega al resultado C7."""

    def __init__(self, salida: Path, *, origen: Path, objetos: list[dict[str, str]], modelo: str):
        self.salida = salida
        self.tmp = salida.with_name(salida.name + ".auditoria_en_curso")
        self.tmp.mkdir(parents=True, exist_ok=False)
        self.started = _fecha()
        self.counts = {
            "solicitudes_iniciadas": 0,
            "solicitudes_cerradas": 0,
            "propuestas": 0,
            "incidencias": 0,
        }
        self._files = {name: (self.tmp / name).open("x", encoding="utf-8") for name in _ARCHIVOS}
        self._identity = {
            "version": VERSION_AUDITORIA,
            "fecha_inicio": self.started,
            "origen": str(origen.absolute()),
            "objetos": objetos,
            "modelo": modelo,
        }
        self._write_status("en_curso")

    def _write_status(self, estado: str) -> None:
        body = {**self._identity, "estado": estado, "conteos": self.counts, "actualizado": _fecha()}
        path = self.tmp / "estado_auditoria.json"
        partial = self.tmp / ".estado_auditoria.tmp"
        partial.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(partial, path)

    def write(self, archivo: str, data: dict[str, Any]) -> None:
        """Una entrada autocontenida por línea, con flush+fsync antes de seguir."""
        handle = self._files[archivo]
        handle.write(json.dumps({"instante": _fecha(), **data}, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        if archivo == "auditoria_propuestas.jsonl":
            self.counts["propuestas"] += 1
        elif archivo == "auditoria_incidencias.jsonl":
            self.counts["incidencias"] += 1
        elif data.get("evento") == "inicio_solicitud":
            self.counts["solicitudes_iniciadas"] += 1
        elif data.get("evento") == "fin_solicitud":
            self.counts["solicitudes_cerradas"] += 1
        self._write_status("en_curso")

    def solicitud(self, data: dict[str, Any]) -> None:
        self.write("auditoria_solicitudes.jsonl", data)

    def propuesta(self, data: dict[str, Any]) -> None:
        self.write("auditoria_propuestas.jsonl", data)

    def incidente(self, data: dict[str, Any]) -> None:
        self.write("auditoria_incidencias.jsonl", data)

    def fallo(self, fase: str, exc: BaseException, *, solicitud_id: str | None = None) -> None:
        self.incidente({"fase": fase, "solicitud_id": solicitud_id, "excepcion": _exception(exc)})

    def cerrar(self, estado: str = "interrumpida") -> None:
        self._write_status(estado)
        for handle in self._files.values():
            if not handle.closed:
                handle.close()

    def publicar(self, destino_temporal: Path) -> None:
        """Copia journals verificados al directorio de salida antes del rename final."""
        self.cerrar("publicada")
        hashes: dict[str, str] = {}
        for filename in (*_ARCHIVOS, "estado_auditoria.json", "gramatica_c7.gbnf"):
            path = self.tmp / filename
            data = path.read_bytes()
            (destino_temporal / filename).write_bytes(data)
            hashes[filename] = _sha(data)
        (destino_temporal / "manifest_auditoria.json").write_text(
            json.dumps(
                {
                    **self._identity,
                    "estado": "publicada",
                    "conteos": self.counts,
                    "sha256": hashes,
                    "advertencia": "Incluye corpus y respuestas originales. Revisión privada antes de compartir.",
                    "regla": "Registro descriptivo; sin alteración de aceptación C7.",
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

    def limpiar_tras_publicar(self) -> None:
        """Sólo la carpeta de auditoría recién creada en esta ejecución."""
        if self.tmp.is_dir() and (self.tmp / "estado_auditoria.json").is_file():
            shutil.rmtree(self.tmp)


class LlamaServerAuditoriaC7(LlamaServerC7):
    """Observabilidad C7 opt-in, sin tocar el backend compartido."""

    def __init__(self, alias: str, model_config: dict[str, Any]):
        super().__init__(alias, model_config)
        self.auditor: AuditoriaC7 | None = None
        self.solicitud_id: str | None = None
        self._last_status: int | None = None
        self._last_http_error_body: str | None = None
        self._last_response_body: str | None = None
        self._http.event_hooks["response"].append(self._on_response)

    def _on_response(self, response: httpx.Response) -> None:
        if response.request.url.path != "/v1/chat/completions" or self.solicitud_id is None:
            return
        self._last_status = response.status_code
        # La captura HTTP queda limitada al backend optativo de auditoría C7.
        # Necesaria también para JSON no válido devuelto con HTTP 200.
        response.read()
        self._last_response_body = response.text
        if response.status_code >= 400:
            self._last_http_error_body = response.text

    def _post_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        start = time.perf_counter()
        self._last_status = None
        self._last_http_error_body = None
        self._last_response_body = None
        try:
            data = super()._post_chat(payload)
        except Exception as exc:
            if self.auditor is not None and self.solicitud_id is not None:
                self.auditor.solicitud(
                    {
                        "evento": "respuesta_http_fallida",
                        "solicitud_id": self.solicitud_id,
                        "estado_http": self._last_status,
                        "duracion_ms": (time.perf_counter() - start) * 1000,
                        "cuerpo_error_http": self._last_http_error_body,
                        "cuerpo_respuesta_original": self._last_response_body,
                        "excepcion": _exception(exc),
                    }
                )
            raise
        if self.auditor is not None and self.solicitud_id is not None:
            self.auditor.solicitud(
                {
                    "evento": "respuesta_http",
                    "solicitud_id": self.solicitud_id,
                    "estado_http": self._last_status,
                    "duracion_ms": (time.perf_counter() - start) * 1000,
                    "respuesta_original": data,
                    "finish_reason": (data.get("choices") or [{}])[0].get("finish_reason"),
                    "usage": data.get("usage"),
                }
            )
        return data
