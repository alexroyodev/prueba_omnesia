"""Validadores puros de dominio según la sección 3 de SPEC.md."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from omnesia_classifier.domain.models import DocumentType

MRN_PATTERN = re.compile(r"[0-9]{2}[A-Z]{2}[A-Z0-9]{14}")
NIF_PATTERN = re.compile(r"[0-9]{8}[A-Z]")
ISO_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")

NIF_CONTROL_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"

DOCUMENT_TYPE_ALIASES: dict[str, DocumentType] = {
    "DUA": DocumentType.DUA,
    "FACTURA": DocumentType.FACTURA,
    "FRA": DocumentType.FACTURA,
    "PACKING": DocumentType.PACKING,
    "PACKINGLIST": DocumentType.PACKING,
    "PLIST": DocumentType.PACKING,
    "TRANSPORTE": DocumentType.TRANSPORTE,
    "CMR": DocumentType.TRANSPORTE,
    "BL": DocumentType.TRANSPORTE,
    "B/L": DocumentType.TRANSPORTE,
    "AWB": DocumentType.TRANSPORTE,
    "CERTORIGEN": DocumentType.CERTORIGEN,
    "CERTIFICADO ORIGEN": DocumentType.CERTORIGEN,
    "CERTIFICADO_ORIGEN": DocumentType.CERTORIGEN,
}

# Ordenados de mayor a menor longitud para priorizar prefijos compuestos
# (por ejemplo, CERTIFICADO_ORIGEN o PACKINGLIST frente a prefijos más cortos).
_SORTED_ALIASES: tuple[str, ...] = tuple(
    sorted(DOCUMENT_TYPE_ALIASES, key=len, reverse=True)
)


def normalize_document_type(raw_type: str) -> DocumentType | None:
    """Normaliza un tipo documental o alias a su tipo canónico (case-insensitive)."""
    cleaned = re.sub(r"\s+", " ", raw_type.strip().upper())
    return DOCUMENT_TYPE_ALIASES.get(cleaned)


def extract_document_type_from_filename(filename: str) -> DocumentType | None:
    """Extrae el tipo documental del prefijo del nombre de archivo si es reconocible."""
    stem_upper = Path(filename).stem.strip().upper()
    for alias in _SORTED_ALIASES:
        if stem_upper == alias or stem_upper.startswith(
            (f"{alias}_", f"{alias}-", f"{alias} ")
        ):
            return DOCUMENT_TYPE_ALIASES[alias]
    return None


def is_valid_mrn(mrn: str) -> bool:
    """Valida el formato estricto de MRN (18 caracteres alfanuméricos en mayúscula)."""
    return bool(MRN_PATTERN.fullmatch(mrn.strip()))


def is_valid_nif(nif: str) -> bool:
    """Valida un NIF español estricto (8 dígitos + letra de control módulo 23)."""
    cleaned = nif.strip()
    if not NIF_PATTERN.fullmatch(cleaned):
        return False
    number = int(cleaned[:8])
    expected_letter = NIF_CONTROL_LETTERS[number % 23]
    return cleaned[8] == expected_letter


def parse_and_validate_date(raw_date: str, reference_date: date) -> date:
    """Parsea una fecha YYYY-MM-DD real de calendario y verifica que no sea futura."""
    cleaned = raw_date.strip()
    if not ISO_DATE_PATTERN.fullmatch(cleaned):
        raise ValueError(f"Formato de fecha inválido '{cleaned}' (esperado YYYY-MM-DD)")

    try:
        parsed_date = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"Fecha inexistente en el calendario: '{cleaned}'") from exc

    if parsed_date > reference_date:
        raise ValueError(
            f"Fecha futura '{cleaned}' posterior a la fecha de referencia '{reference_date.isoformat()}'"
        )

    return parsed_date


def is_valid_client(client_name: str) -> bool:
    """Comprueba que el campo CLIENTE no esté vacío."""
    return bool(client_name.strip())
