"""Interfaz de línea de comandos según la sección 2 de SPEC.md."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import date
from pathlib import Path
import sys

from omnesia_classifier.application.processor import process_inbox
from omnesia_classifier.domain.validators import ISO_DATE_PATTERN
from omnesia_classifier.infrastructure.filesystem import archive_dossiers
from omnesia_classifier.infrastructure.reporter import write_markdown_report


def _parse_reference_date(raw_value: str) -> date:
    """Valida el argumento --reference-date en formato estricto YYYY-MM-DD."""
    cleaned = raw_value.strip()
    if not ISO_DATE_PATTERN.fullmatch(cleaned):
        raise argparse.ArgumentTypeError(
            f"Fecha inválida '{raw_value}': usa el formato YYYY-MM-DD."
        )
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Fecha inexistente en el calendario: '{raw_value}'."
        ) from exc


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser CLI con los argumentos definidos en SPEC.md."""
    parser = argparse.ArgumentParser(
        prog="omnesia_classifier",
        description=(
            "Clasifica y archiva documentos aduaneros desde un directorio inbox "
            "en modo solo lectura y genera un informe en Markdown."
        ),
    )
    parser.add_argument(
        "--inbox",
        type=Path,
        default=Path("./inbox"),
        help="Directorio de entrada de solo lectura (por defecto: ./inbox).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("./archivo"),
        help="Directorio de archivo de salida (por defecto: ./archivo).",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("./informe.md"),
        help="Ruta del informe Markdown generado (por defecto: ./informe.md).",
    )
    parser.add_argument(
        "--reference-date",
        type=_parse_reference_date,
        default=None,
        help="Fecha de referencia YYYY-MM-DD para validar fechas futuras (por defecto: hoy).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal de la CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    reference_date: date = args.reference_date or date.today()

    try:
        result = process_inbox(args.inbox, reference_date)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    archive_dossiers(result.dossiers, args.output)
    write_markdown_report(result, args.report)
    return 0
