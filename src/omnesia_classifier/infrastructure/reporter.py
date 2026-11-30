"""Generación del informe Markdown según la sección 5 de SPEC.md."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from omnesia_classifier.domain.models import Dossier, ProcessingResult
from omnesia_classifier.infrastructure.filesystem import write_text_idempotent


def _escape_md(value: str) -> str:
    """Escapa caracteres que romperían una celda de tabla Markdown."""
    return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _format_found_documents(dossier: Dossier) -> str:
    """Formatea los tipos encontrados en orden alfabético, indicando versiones si hay >1."""
    versions_by_type: dict[str, list[int]] = defaultdict(list)
    for archived in dossier.documents:
        versions_by_type[archived.document.doc_type.value].append(archived.version)

    entries: list[str] = []
    for doc_type_name in sorted(versions_by_type):
        versions = sorted(versions_by_type[doc_type_name])
        if len(versions) == 1:
            entries.append(doc_type_name)
        else:
            versions_str = ", ".join(f"v{v}" for v in versions)
            entries.append(f"{doc_type_name} ({versions_str})")

    return ", ".join(entries) if entries else "-"


def _format_missing_documents(dossier: Dossier) -> str:
    """Formatea los documentos obligatorios ausentes o '-' si el expediente está completo."""
    if not dossier.missing_types:
        return "-"
    return ", ".join(doc_type.value for doc_type in dossier.missing_types)


def render_markdown_report(result: ProcessingResult) -> str:
    """Genera el contenido Markdown completo de informe.md."""
    lines: list[str] = [
        "# Informe de Clasificación Documental",
        "",
        "## 1. Resumen ejecutivo",
        "",
        f"- **Fecha de referencia:** {result.reference_date.isoformat()}",
        f"- **Total de archivos analizados:** {result.total_files_analyzed}",
        f"- **Documentos archivados:** {result.total_archived_documents}",
        (
            f"- **Total de expedientes:** {result.total_dossiers} "
            f"({result.complete_dossiers} completos, {result.incomplete_dossiers} incompletos)"
        ),
        f"- **Total de incidencias:** {result.total_incidents}",
        "",
        "## 2. Expedientes",
        "",
    ]

    if result.dossiers:
        lines.extend(
            [
                "| Cliente | MRN | Estado | Documentos encontrados | Documentos ausentes |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for dossier in result.dossiers:
            lines.append(
                f"| {_escape_md(dossier.client_name)} "
                f"| {_escape_md(dossier.mrn)} "
                f"| {dossier.status.value} "
                f"| {_escape_md(_format_found_documents(dossier))} "
                f"| {_escape_md(_format_missing_documents(dossier))} |"
            )
    else:
        lines.append("_No se han encontrado expedientes válidos._")

    lines.extend(["", "## 3. Incidencias", ""])

    if result.incidents:
        lines.extend(
            [
                "| Fichero | Problema detectado | Decisión adoptada |",
                "| --- | --- | --- |",
            ]
        )
        for incident in result.incidents:
            lines.append(
                f"| {_escape_md(incident.filename)} "
                f"| {_escape_md(incident.problem)} "
                f"| {_escape_md(incident.decision)} |"
            )
    else:
        lines.append("_No se han registrado incidencias._")

    return "\n".join(lines) + "\n"


def write_markdown_report(result: ProcessingResult, report_path: Path) -> bool:
    """Renderiza y escribe informe.md de forma idempotente."""
    content = render_markdown_report(result)
    return write_text_idempotent(report_path, content)
