"""Orquestación de casos de uso: análisis, validación y clasificación de expedientes."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

from omnesia_classifier.domain.models import (
    Document,
    Incident,
    ProcessingResult,
)
from omnesia_classifier.domain.rules import build_dossiers, normalize_client_name
from omnesia_classifier.domain.validators import (
    extract_document_type_from_filename,
    is_valid_client,
    is_valid_mrn,
    is_valid_nif,
    normalize_document_type,
    parse_and_validate_date,
)
from omnesia_classifier.infrastructure.parser import ParsedDocument, parse_file


def _validate_parsed_document(
    parsed: ParsedDocument,
    reference_date: date,
) -> tuple[Document | None, Incident | None]:
    """Valida los campos de un documento parseado según las reglas 3.2 y 3.3."""
    errors: list[str] = []

    doc_type = normalize_document_type(parsed.raw_type)
    if doc_type is None:
        errors.append(f"Tipo documental no reconocido: '{parsed.raw_type}'")
    else:
        filename_type = extract_document_type_from_filename(parsed.source_path.name)
        if filename_type is not None and filename_type is not doc_type:
            errors.append(
                f"Discrepancia entre nombre de archivo ({filename_type.value}) "
                f"y contenido interno ({doc_type.value})"
            )

    if not is_valid_mrn(parsed.mrn):
        errors.append(f"MRN inválido: '{parsed.mrn}'")

    if not is_valid_nif(parsed.nif_client):
        errors.append(f"NIF-CLIENTE inválido: '{parsed.nif_client}'")

    doc_date: date | None = None
    try:
        doc_date = parse_and_validate_date(parsed.raw_date, reference_date)
    except ValueError as exc:
        errors.append(str(exc))

    normalized_client = ""
    if not is_valid_client(parsed.client_name):
        errors.append("CLIENTE vacío")
    else:
        normalized_client = normalize_client_name(parsed.client_name)
        if not normalized_client:
            errors.append(f"CLIENTE sin caracteres válidos: '{parsed.client_name}'")

    if errors:
        return None, Incident(
            filename=parsed.source_path.name,
            problem="; ".join(errors),
            decision="Rechazado",
        )

    assert doc_type is not None
    assert doc_date is not None

    document = Document(
        source_path=parsed.source_path,
        doc_type=doc_type,
        mrn=parsed.mrn.strip(),
        doc_date=doc_date,
        nif_client=parsed.nif_client.strip(),
        client_name=parsed.client_name.strip(),
        normalized_client=normalized_client,
        sha256=parsed.sha256,
        note=parsed.note,
    )
    return document, None


def process_files(
    file_paths: Sequence[Path],
    reference_date: date,
) -> ProcessingResult:
    """Procesa una secuencia de ficheros y devuelve expedientes e incidencias ordenados."""
    sorted_paths = sorted(file_paths, key=lambda path: path.name)
    valid_documents: list[Document] = []
    incidents: list[Incident] = []

    for path in sorted_paths:
        parse_result = parse_file(path)
        if not parse_result.is_ok:
            incidents.append(
                Incident(
                    filename=path.name,
                    problem=parse_result.error or "Archivo no procesable",
                    decision="Ignorado",
                )
            )
            continue

        assert parse_result.document is not None
        document, validation_incident = _validate_parsed_document(
            parse_result.document,
            reference_date,
        )
        if validation_incident is not None:
            incidents.append(validation_incident)
            continue

        assert document is not None
        valid_documents.append(document)

    dossiers, rule_incidents = build_dossiers(valid_documents)
    incidents.extend(rule_incidents)

    sorted_incidents = tuple(
        sorted(
            incidents,
            key=lambda inc: (inc.filename, inc.problem, inc.decision),
        )
    )

    return ProcessingResult(
        reference_date=reference_date,
        total_files_analyzed=len(sorted_paths),
        dossiers=dossiers,
        incidents=sorted_incidents,
    )


def process_inbox(inbox_dir: Path, reference_date: date) -> ProcessingResult:
    """Escanea el primer nivel de inbox_dir (solo lectura) y clasifica sus archivos."""
    if not inbox_dir.exists() or not inbox_dir.is_dir():
        raise FileNotFoundError(
            f"El directorio inbox no existe o no es un directorio: {inbox_dir}"
        )

    files = [entry for entry in inbox_dir.iterdir() if entry.is_file()]
    return process_files(files, reference_date)
