"""Reglas puras de negocio: normalización de cliente, duplicados, versiones y expedientes."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path

from omnesia_classifier.domain.models import (
    MANDATORY_DOCUMENT_TYPES,
    ArchivedDocument,
    Document,
    DocumentType,
    Dossier,
    DossierStatus,
    Incident,
)

_COPY_SUFFIX_PATTERN = re.compile(r"(?:_copia|\s*\(\d+\))$", re.IGNORECASE)


def normalize_client_name(client_name: str) -> str:
    """Normaliza el nombre del cliente para usarlo como nombre de carpeta seguro."""
    decomposed = unicodedata.normalize("NFKD", client_name.strip())
    without_diacritics = "".join(
        ch for ch in decomposed if not unicodedata.combining(ch)
    )
    with_underscores = re.sub(r"\s+", "_", without_diacritics)
    safe_chars = re.sub(r"[^A-Za-z0-9_-]", "", with_underscores)
    return re.sub(r"_+", "_", safe_chars).strip("_")


def has_copy_suffix(filename: str) -> bool:
    """Indica si el nombre sin extensión termina en sufijo de copia (_copia o (N))."""
    stem = Path(filename).stem
    return bool(_COPY_SUFFIX_PATTERN.search(stem))


def document_sort_key(document: Document) -> tuple[bool, bool, int, str]:
    """Clave de ordenación determinista para priorizar el documento base."""
    return (
        document.is_rectification,
        has_copy_suffix(document.filename),
        len(document.filename),
        document.filename,
    )


def resolve_document_group(
    documents: Sequence[Document],
) -> tuple[tuple[ArchivedDocument, ...], list[Incident]]:
    """Resuelve duplicados exactos y versiones/rectificaciones en un grupo (MRN, TIPO)."""
    ordered_docs = sorted(documents, key=document_sort_key)
    seen_hashes: set[str] = set()
    archived: list[ArchivedDocument] = []
    incidents: list[Incident] = []

    for doc in ordered_docs:
        if doc.sha256 in seen_hashes:
            incidents.append(
                Incident(
                    filename=doc.filename,
                    problem="Duplicado exacto",
                    decision="Ignorado",
                )
            )
            continue

        seen_hashes.add(doc.sha256)
        version = len(archived) + 1
        archived_doc = ArchivedDocument(document=doc, version=version)
        archived.append(archived_doc)

        if version > 1:
            if doc.is_rectification:
                problem = (
                    f"Contenido diferente para {doc.doc_type.value} en MRN {doc.mrn} "
                    f"(incluye NOTA: RECTIFICACION)"
                )
            else:
                problem = (
                    f"Contenido diferente para {doc.doc_type.value} en MRN {doc.mrn} "
                    f"(conflicto de contenido)"
                )
            incidents.append(
                Incident(
                    filename=doc.filename,
                    problem=problem,
                    decision=(
                        f"Archivado como {archived_doc.target_filename} "
                        f"conservando ambas versiones para trazabilidad"
                    ),
                )
            )

    return tuple(archived), incidents


def evaluate_dossier_status(
    archived_documents: Sequence[ArchivedDocument],
) -> tuple[DossierStatus, tuple[DocumentType, ...]]:
    """Calcula el estado del expediente y los tipos obligatorios ausentes ordenados."""
    present_types = {item.document.doc_type for item in archived_documents}
    missing_types = tuple(
        sorted(MANDATORY_DOCUMENT_TYPES - present_types, key=lambda dt: dt.value)
    )
    status = DossierStatus.COMPLETO if not missing_types else DossierStatus.INCOMPLETO
    return status, missing_types


def build_dossiers(
    documents: Sequence[Document],
) -> tuple[tuple[Dossier, ...], list[Incident]]:
    """Agrupa documentos válidos por MRN, valida unicidad de cliente y resuelve versiones."""
    docs_by_mrn: dict[str, list[Document]] = defaultdict(list)
    for doc in documents:
        docs_by_mrn[doc.mrn].append(doc)

    dossiers: list[Dossier] = []
    incidents: list[Incident] = []

    for mrn in sorted(docs_by_mrn):
        mrn_docs = sorted(docs_by_mrn[mrn], key=document_sort_key)
        client_counts = Counter(doc.normalized_client for doc in mrn_docs)
        max_count = max(client_counts.values())
        top_clients = sorted(
            client for client, count in client_counts.items() if count == max_count
        )

        if len(top_clients) > 1:
            tied_clients = ", ".join(top_clients)
            for doc in mrn_docs:
                incidents.append(
                    Incident(
                        filename=doc.filename,
                        problem=(
                            f"Conflicto irresoluble de cliente en expediente {mrn}: "
                            f"empate entre clientes ({tied_clients})"
                        ),
                        decision="Rechazado",
                    )
                )
            continue

        canonical_normalized_client = top_clients[0]
        canonical_client_name = next(
            doc.client_name
            for doc in mrn_docs
            if doc.normalized_client == canonical_normalized_client
        )

        accepted_by_type: dict[DocumentType, list[Document]] = defaultdict(list)
        for doc in mrn_docs:
            if doc.normalized_client != canonical_normalized_client:
                incidents.append(
                    Incident(
                        filename=doc.filename,
                        problem=(
                            f"Conflicto de cliente en expediente {mrn}: "
                            f"'{doc.client_name}' difiere de '{canonical_client_name}'"
                        ),
                        decision="Rechazado",
                    )
                )
                continue
            accepted_by_type[doc.doc_type].append(doc)

        archived_for_dossier: list[ArchivedDocument] = []
        for doc_type in sorted(accepted_by_type, key=lambda dt: dt.value):
            archived_group, group_incidents = resolve_document_group(
                accepted_by_type[doc_type]
            )
            archived_for_dossier.extend(archived_group)
            incidents.extend(group_incidents)

        status, missing_types = evaluate_dossier_status(archived_for_dossier)
        dossiers.append(
            Dossier(
                mrn=mrn,
                client_name=canonical_client_name,
                normalized_client=canonical_normalized_client,
                documents=tuple(archived_for_dossier),
                status=status,
                missing_types=missing_types,
            )
        )

    dossiers.sort(key=lambda d: (d.normalized_client, d.mrn))
    return tuple(dossiers), incidents
