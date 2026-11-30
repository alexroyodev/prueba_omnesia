"""Tests unitarios para infrastructure/parser.py usando tmp_path."""

import hashlib
from pathlib import Path

import pytest

from omnesia_classifier.infrastructure.parser import (
    compute_sha256,
    is_hidden_file,
    is_temporary_file,
    parse_file,
    parse_key_value_content,
)


VALID_CONTENT = """\
=== DOCUMENTO ADUANERO ===

TIPO: DUA
MRN: 26ES13YWB77MXATXKP
FECHA: 2026-06-15
NIF-CLIENTE: 75502037Y
CLIENTE: Aceites del Sur, S.L.
NOTA: RECTIFICACION: importe corregido
"""


class TestPreFiltering:
    def test_hidden_file_ds_store_discarded(self, tmp_path: Path) -> None:
        hidden = tmp_path / ".DS_Store"
        hidden.write_text(VALID_CONTENT, encoding="utf-8")

        result = parse_file(hidden)

        assert is_hidden_file(hidden) is True
        assert result.is_ok is False
        assert result.document is None
        assert result.error == "Archivo oculto o de sistema"

    @pytest.mark.parametrize(
        "filename",
        [
            "~$DUA_26ES13YWB77MXATXKP.tmp",
            "~$borrador.txt",
            "temporal.tmp",
            "TEMPORAL.TMP",
        ],
    )
    def test_temporary_files_discarded(self, tmp_path: Path, filename: str) -> None:
        temp_file = tmp_path / filename
        temp_file.write_text(VALID_CONTENT, encoding="utf-8")

        result = parse_file(temp_file)

        assert is_temporary_file(temp_file) is True
        assert result.is_ok is False
        assert result.error == "Archivo temporal"

    def test_empty_file_discarded(self, tmp_path: Path) -> None:
        empty_file = tmp_path / "DUA_vacio.txt"
        empty_file.write_bytes(b"")

        result = parse_file(empty_file)

        assert result.is_ok is False
        assert result.error == "Archivo vacío (0 bytes)"

    def test_invalid_utf8_encoding_discarded(self, tmp_path: Path) -> None:
        bad_encoding = tmp_path / "DUA_latin1.txt"
        bad_encoding.write_bytes(b"CLIENTE: Log\xedstica Ib\xe9rica\n")

        result = parse_file(bad_encoding)

        assert result.is_ok is False
        assert result.error == "Archivo binario o no decodificable en UTF-8"

    def test_binary_file_with_null_bytes_discarded(self, tmp_path: Path) -> None:
        binary_file = tmp_path / "imagen.bin"
        binary_file.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

        result = parse_file(binary_file)

        assert result.is_ok is False
        assert result.error == "Archivo binario o no decodificable en UTF-8"

    def test_non_customs_text_file_discarded(self, tmp_path: Path) -> None:
        notes = tmp_path / "notas_reunion.txt"
        notes.write_text(
            "Reunión de seguimiento\nAcordamos revisar expedientes el lunes.\n",
            encoding="utf-8",
        )

        result = parse_file(notes)

        assert result.is_ok is False
        assert result.error == "Archivo sin estructura de documento aduanero"

    def test_incomplete_customs_structure_discarded(self, tmp_path: Path) -> None:
        incomplete = tmp_path / "DUA_incompleto.txt"
        incomplete.write_text(
            "TIPO: DUA\nMRN: 26ES13YWB77MXATXKP\n",
            encoding="utf-8",
        )

        result = parse_file(incomplete)

        assert result.is_ok is False
        assert result.error is not None
        assert "incompleta" in result.error
        assert "CLIENTE" in result.error
        assert "FECHA" in result.error
        assert "NIF-CLIENTE" in result.error


class TestKeyValueParsingAndHash:
    def test_parse_valid_document_and_sha256(self, tmp_path: Path) -> None:
        doc_path = tmp_path / "DUA_26ES13YWB77MXATXKP_20260615_75502037Y.txt"
        raw_bytes = VALID_CONTENT.encode("utf-8")
        doc_path.write_bytes(raw_bytes)

        result = parse_file(doc_path)

        assert result.is_ok is True
        assert result.error is None
        assert result.document is not None
        assert result.document.source_path == doc_path
        assert result.document.raw_type == "DUA"
        assert result.document.mrn == "26ES13YWB77MXATXKP"
        assert result.document.raw_date == "2026-06-15"
        assert result.document.nif_client == "75502037Y"
        assert result.document.client_name == "Aceites del Sur, S.L."
        assert result.document.note == "RECTIFICACION: importe corregido"
        assert result.document.sha256 == hashlib.sha256(raw_bytes).hexdigest()

    def test_parse_case_insensitive_keys_bom_and_malformed_lines(
        self, tmp_path: Path
    ) -> None:
        content = (
            "=== CABECERA: DECORATIVA ===\n"
            "\n"
            "línea suelta sin separador\n"
            ": valor sin clave\n"
            "  tipo :   fra  \n"
            "mrn: 26ES13YWB77MXATXKP\n"
            "Fecha: 2026-06-15\n"
            "nif-cliente: 75502037Y\n"
            "Cliente: Exportaciones Norte S.L.\n"
        )
        doc_path = tmp_path / "FRA_26ES13YWB77MXATXKP.txt"
        doc_path.write_bytes(b"\xef\xbb\xbf" + content.encode("utf-8"))

        result = parse_file(doc_path)

        assert result.is_ok is True
        assert result.document is not None
        assert result.document.raw_type == "fra"
        assert result.document.client_name == "Exportaciones Norte S.L."
        assert result.document.note is None

    def test_parse_key_value_content_splits_only_on_first_colon(self) -> None:
        fields = parse_key_value_content("NOTA: Hora 10:30:00\nCLIENTE: Empresa A\n")
        assert fields == {"NOTA": "Hora 10:30:00", "CLIENTE": "Empresa A"}

    def test_compute_sha256_matches_hashlib(self) -> None:
        data = b"contenido de prueba"
        assert compute_sha256(data) == hashlib.sha256(data).hexdigest()
