"""Modelos inmutables de la capa de dominio."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path


class DocumentType(StrEnum):
    """Tipos documentales canónicos reconocidos por el sistema."""

    DUA = "DUA"
    FACTURA = "FACTURA"
    PACKING = "PACKING"
    TRANSPORTE = "TRANSPORTE"
    CERTORIGEN = "CERTORIGEN"


MANDATORY_DOCUMENT_TYPES: frozenset[DocumentType] = frozenset(
    {
        DocumentType.DUA,
        DocumentType.FACTURA,
        DocumentType.PACKING,
    }
)

OPTIONAL_DOCUMENT_TYPES: frozenset[DocumentType] = frozenset(
    {
        DocumentType.TRANSPORTE,
        DocumentType.CERTORIGEN,
    }
)


class DossierStatus(StrEnum):
    """Estado de completitud de un expediente aduanero."""

    COMPLETO = "Completo"
    INCOMPLETO = "Incompleto"


@dataclass(frozen=True)
class Document:
    """Documento aduanero validado listo para clasificación."""

    source_path: Path
    doc_type: DocumentType
    mrn: str
    doc_date: date
    nif_client: str
    client_name: str
    normalized_client: str
    sha256: str
    note: str | None = None

    @property
    def filename(self) -> str:
        """Nombre base del archivo original."""
        return self.source_path.name

    @property
    def is_rectification(self) -> bool:
        """Indica si el documento incluye una nota de rectificación."""
        return bool(self.note and "RECTIFICACION" in self.note.upper())


@dataclass(frozen=True)
class ArchivedDocument:
    """Documento clasificado con su número de versión asignado dentro del expediente."""

    document: Document
    version: int

    @property
    def target_filename(self) -> str:
        """Nombre final del archivo dentro de la carpeta del expediente."""
        if self.version == 1:
            return f"{self.document.doc_type.value}.txt"
        return f"{self.document.doc_type.value}_v{self.version}.txt"


@dataclass(frozen=True)
class Incident:
    """Incidencia registrada durante el análisis o clasificación."""

    filename: str
    problem: str
    decision: str


@dataclass(frozen=True)
class Dossier:
    """Expediente aduanero agrupado por MRN y perteneciente a un único cliente."""

    mrn: str
    client_name: str
    normalized_client: str
    documents: tuple[ArchivedDocument, ...]
    status: DossierStatus
    missing_types: tuple[DocumentType, ...]


@dataclass(frozen=True)
class ProcessingResult:
    """Resultado completo de una ejecución de clasificación."""

    reference_date: date
    total_files_analyzed: int
    dossiers: tuple[Dossier, ...]
    incidents: tuple[Incident, ...]

    @property
    def total_archived_documents(self) -> int:
        return sum(len(dossier.documents) for dossier in self.dossiers)

    @property
    def total_dossiers(self) -> int:
        return len(self.dossiers)

    @property
    def complete_dossiers(self) -> int:
        return sum(1 for dossier in self.dossiers if dossier.status is DossierStatus.COMPLETO)

    @property
    def incomplete_dossiers(self) -> int:
        return sum(1 for dossier in self.dossiers if dossier.status is DossierStatus.INCOMPLETO)

    @property
    def total_incidents(self) -> int:
        return len(self.incidents)
