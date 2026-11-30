"""Lectura de archivos de entrada, descarte previo (3.1) y parseo clave-valor (3.2)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

REQUIRED_FIELDS: frozenset[str] = frozenset(
    {
        "TIPO",
        "MRN",
        "FECHA",
        "NIF-CLIENTE",
        "CLIENTE",
    }
)


@dataclass(frozen=True)
class ParsedDocument:
    """Metadatos crudos extraídos de un archivo con estructura aduanera."""

    source_path: Path
    raw_type: str
    mrn: str
    raw_date: str
    nif_client: str
    client_name: str
    sha256: str
    note: str | None = None


@dataclass(frozen=True)
class ParseResult:
    """Resultado de intentar parsear un fichero del directorio inbox."""

    document: ParsedDocument | None = None
    error: str | None = None

    @property
    def is_ok(self) -> bool:
        """Indica si el archivo pasó el descarte previo y tiene estructura válida."""
        return self.document is not None


def is_hidden_file(path: Path) -> bool:
    """Detecta archivos ocultos o de sistema (empiezan por '.')."""
    return path.name.startswith(".")


def is_temporary_file(path: Path) -> bool:
    """Detecta archivos temporales (prefijo '~$' o extensión '.tmp')."""
    return path.name.startswith("~$") or path.suffix.lower() == ".tmp"


def compute_sha256(raw_bytes: bytes) -> str:
    """Calcula el hash SHA-256 hexadecimal de un bloque de bytes."""
    return hashlib.sha256(raw_bytes).hexdigest()


def parse_key_value_content(text: str) -> dict[str, str]:
    """Extrae pares CLAVE: valor normalizando claves a mayúsculas e ignorando ruido."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("===") and stripped.endswith("==="):
            continue
        if ":" not in stripped:
            continue

        raw_key, raw_value = stripped.split(":", 1)
        key = raw_key.strip().upper()
        value = raw_value.strip()
        if not key:
            continue
        fields[key] = value

    return fields


def parse_file(path: Path) -> ParseResult:
    """Aplica las reglas de descarte previo (3.1) y parsea el documento aduanero (3.2)."""
    if is_hidden_file(path):
        return ParseResult(error="Archivo oculto o de sistema")

    if is_temporary_file(path):
        return ParseResult(error="Archivo temporal")

    if path.stat().st_size == 0:
        return ParseResult(error="Archivo vacío (0 bytes)")

    raw_bytes = path.read_bytes()
    file_hash = compute_sha256(raw_bytes)

    if b"\x00" in raw_bytes:
        return ParseResult(error="Archivo binario o no decodificable en UTF-8")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ParseResult(error="Archivo binario o no decodificable en UTF-8")

    fields = parse_key_value_content(text)
    missing_fields = sorted(REQUIRED_FIELDS - fields.keys())

    if len(missing_fields) == len(REQUIRED_FIELDS):
        return ParseResult(error="Archivo sin estructura de documento aduanero")

    if missing_fields:
        missing_str = ", ".join(missing_fields)
        return ParseResult(
            error=f"Estructura de documento aduanero incompleta (faltan: {missing_str})"
        )

    note_value = fields.get("NOTA") or None
    parsed = ParsedDocument(
        source_path=path,
        raw_type=fields["TIPO"],
        mrn=fields["MRN"],
        raw_date=fields["FECHA"],
        nif_client=fields["NIF-CLIENTE"],
        client_name=fields["CLIENTE"],
        sha256=file_hash,
        note=note_value,
    )
    return ParseResult(document=parsed)
