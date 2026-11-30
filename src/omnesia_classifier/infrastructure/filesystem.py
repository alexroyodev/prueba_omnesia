"""Escritura idempotente en disco para el archivo de expedientes y el informe."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from omnesia_classifier.domain.models import Dossier
from omnesia_classifier.infrastructure.parser import compute_sha256


@dataclass(frozen=True)
class ArchiveStats:
    """Resumen de operaciones de copia realizadas en el directorio de salida."""

    copied: int
    skipped_unchanged: int


def copy_file_idempotent(
    source: Path,
    destination: Path,
    *,
    source_sha256: str | None = None,
) -> bool:
    """Copia source a destination solo si no existe o su SHA-256 difiere.

    Devuelve True si se escribió el archivo y False si se omitió por ser idéntico.
    """
    expected_hash = source_sha256 or compute_sha256(source.read_bytes())

    if destination.exists() and destination.is_file():
        destination_hash = compute_sha256(destination.read_bytes())
        if destination_hash == expected_hash:
            return False

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return True


def write_text_idempotent(destination: Path, content: str) -> bool:
    """Escribe texto UTF-8 en destination solo si no existe o su SHA-256 difiere."""
    content_bytes = content.encode("utf-8")
    expected_hash = compute_sha256(content_bytes)

    if destination.exists() and destination.is_file():
        destination_hash = compute_sha256(destination.read_bytes())
        if destination_hash == expected_hash:
            return False

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content_bytes)
    return True


def archive_dossiers(
    dossiers: Sequence[Dossier],
    output_dir: Path,
) -> ArchiveStats:
    """Archiva los documentos clasificados en archivo/<CLIENTE_NORMALIZADO>/<MRN>/."""
    output_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    skipped = 0

    for dossier in dossiers:
        dossier_dir = output_dir / dossier.normalized_client / dossier.mrn
        for archived_doc in dossier.documents:
            destination = dossier_dir / archived_doc.target_filename
            was_copied = copy_file_idempotent(
                archived_doc.document.source_path,
                destination,
                source_sha256=archived_doc.document.sha256,
            )
            if was_copied:
                copied += 1
            else:
                skipped += 1

    return ArchiveStats(copied=copied, skipped_unchanged=skipped)
