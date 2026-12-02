"""Tests unitarios de orquestación para application/processor.py."""

from datetime import date
from itertools import permutations
from pathlib import Path

import pytest

from omnesia_classifier.application.processor import process_files, process_inbox
from omnesia_classifier.domain.models import DocumentType, DossierStatus

REF_DATE = date(2026, 11, 30)


def _write_doc(
    directory: Path,
    filename: str,
    *,
    doc_type: str = "DUA",
    mrn: str = "26ES13YWB77MXATXKP",
    doc_date: str = "2026-06-15",
    nif: str = "75502037Y",
    client: str = "Aceites del Sur, S.L.",
    note: str | None = None,
    extra: str = "",
) -> Path:
    lines = [
        "=== DOCUMENTO ADUANERO ===",
        f"TIPO: {doc_type}",
        f"MRN: {mrn}",
        f"FECHA: {doc_date}",
        f"NIF-CLIENTE: {nif}",
        f"CLIENTE: {client}",
    ]
    if note is not None:
        lines.append(f"NOTA: {note}")
    if extra:
        lines.append(extra)
    path = directory / filename
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class TestProcessorWorkflow:
    def test_complete_and_incomplete_dossiers_sorted_deterministically(
        self, tmp_path: Path
    ) -> None:
        # Cliente B (expediente completo con alias CMR y FRA)
        _write_doc(
            tmp_path,
            "DUA_26ES13YWB77MXATXKP.txt",
            doc_type="DUA",
            mrn="26ES13YWB77MXATXKP",
            client="Zeta Export S.L.",
        )
        _write_doc(
            tmp_path,
            "FRA_26ES13YWB77MXATXKP.txt",
            doc_type="FRA",
            mrn="26ES13YWB77MXATXKP",
            client="Zeta Export S.L.",
        )
        _write_doc(
            tmp_path,
            "PACKING_26ES13YWB77MXATXKP.txt",
            doc_type="PACKINGLIST",
            mrn="26ES13YWB77MXATXKP",
            client="Zeta Export S.L.",
        )
        _write_doc(
            tmp_path,
            "CMR_26ES13YWB77MXATXKP.txt",
            doc_type="CMR",
            mrn="26ES13YWB77MXATXKP",
            client="Zeta Export S.L.",
        )

        # Cliente A (expediente incompleto: solo DUA)
        _write_doc(
            tmp_path,
            "DUA_26ESHGDBTXVL72JJAP.txt",
            doc_type="DUA",
            mrn="26ESHGDBTXVL72JJAP",
            nif="44582623K",
            client="Aceites del Sur, S.L.",
        )

        # Subdirectorio que debe ignorarse (solo primer nivel)
        subdir = tmp_path / "subcarpeta"
        subdir.mkdir()
        _write_doc(
            subdir,
            "FACTURA_26ESHGDBTXVL72JJAP.txt",
            doc_type="FACTURA",
            mrn="26ESHGDBTXVL72JJAP",
            nif="44582623K",
            client="Aceites del Sur, S.L.",
        )

        result = process_inbox(tmp_path, REF_DATE)

        assert result.total_files_analyzed == 5
        assert result.total_dossiers == 2
        assert result.complete_dossiers == 1
        assert result.incomplete_dossiers == 1
        assert result.total_incidents == 0

        # Ordenado por Cliente normalizado, luego MRN
        assert [d.normalized_client for d in result.dossiers] == [
            "Aceites_del_Sur_SL",
            "Zeta_Export_SL",
        ]
        assert result.dossiers[0].status is DossierStatus.INCOMPLETO
        assert result.dossiers[0].missing_types == (
            DocumentType.FACTURA,
            DocumentType.PACKING,
        )
        assert result.dossiers[1].status is DossierStatus.COMPLETO
        assert result.dossiers[1].missing_types == ()

    def test_exact_duplicate_vs_rectification_and_conflict(self, tmp_path: Path) -> None:
        base = _write_doc(tmp_path, "DUA_26ES13YWB77MXATXKP.txt")
        exact_copy = _write_doc(tmp_path, "DUA_26ES13YWB77MXATXKP_copia.txt")
        rectification = _write_doc(
            tmp_path,
            "DUA_26ES13YWB77MXATXKP (1).txt",
            note="RECTIFICACION",
            extra="IMPORTE: 15000 EUR",
        )
        rectification_exact_copy = _write_doc(
            tmp_path,
            "DUA_26ES13YWB77MXATXKP (2).txt",
            note="RECTIFICACION",
            extra="IMPORTE: 15000 EUR",
        )

        result = process_inbox(tmp_path, REF_DATE)

        assert result.total_files_analyzed == 4
        assert result.total_archived_documents == 2
        dossier = result.dossiers[0]
        assert [(a.target_filename, a.document.filename) for a in dossier.documents] == [
            ("DUA.txt", base.name),
            ("DUA_v2.txt", rectification.name),
        ]

        incidents_by_file = {inc.filename: inc for inc in result.incidents}
        assert incidents_by_file[exact_copy.name].problem == "Duplicado exacto"
        assert incidents_by_file[exact_copy.name].decision == "Ignorado"
        assert incidents_by_file[rectification_exact_copy.name].problem == "Duplicado exacto"
        assert incidents_by_file[rectification_exact_copy.name].decision == "Ignorado"
        assert "RECTIFICACION" in incidents_by_file[rectification.name].problem
        assert "DUA_v2.txt" in incidents_by_file[rectification.name].decision

    def test_input_order_independence_across_all_permutations(self, tmp_path: Path) -> None:
        base = _write_doc(tmp_path, "DUA_26ES13YWB77MXATXKP.txt", extra="V: 1")
        copy_conflict = _write_doc(
            tmp_path, "DUA_26ES13YWB77MXATXKP (1).txt", extra="V: 2"
        )
        rectification = _write_doc(
            tmp_path,
            "DUA_26ES13YWB77MXATXKP_rect.txt",
            note="RECTIFICACION",
            extra="V: 3",
        )
        files = [base, copy_conflict, rectification]

        expected_order = [
            ("DUA.txt", base.name),
            ("DUA_v2.txt", copy_conflict.name),
            ("DUA_v3.txt", rectification.name),
        ]

        for perm in permutations(files):
            result = process_files(list(perm), REF_DATE)
            actual = [
                (archived.target_filename, archived.document.filename)
                for archived in result.dossiers[0].documents
            ]
            assert actual == expected_order

    def test_rejections_and_discarded_files_recorded_in_incidents(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / ".DS_Store").write_text("junk", encoding="utf-8")
        (tmp_path / "notas_reunion.txt").write_text("Hola equipo", encoding="utf-8")
        _write_doc(
            tmp_path,
            "FACTURA_26ES13YWB77MXATXKP.txt",
            doc_type="DUA",  # contradice el prefijo FACTURA_
        )
        _write_doc(
            tmp_path,
            "DUA_mal_mrn.txt",
            mrn="26ES-CORTO",
            nif="75502037A",
            doc_date="2027-01-15",
            client="",
        )

        result = process_inbox(tmp_path, REF_DATE)

        assert result.total_files_analyzed == 4
        assert result.total_dossiers == 0
        assert result.total_incidents == 4
        assert [inc.filename for inc in result.incidents] == sorted(
            inc.filename for inc in result.incidents
        )

        by_file = {inc.filename: inc for inc in result.incidents}
        assert by_file[".DS_Store"].decision == "Ignorado"
        assert by_file["notas_reunion.txt"].decision == "Ignorado"
        assert by_file["FACTURA_26ES13YWB77MXATXKP.txt"].decision == "Rechazado"
        assert "Discrepancia" in by_file["FACTURA_26ES13YWB77MXATXKP.txt"].problem
        assert by_file["DUA_mal_mrn.txt"].decision == "Rechazado"
        assert "MRN inválido" in by_file["DUA_mal_mrn.txt"].problem
        assert "NIF-CLIENTE inválido" in by_file["DUA_mal_mrn.txt"].problem
        assert "Fecha futura" in by_file["DUA_mal_mrn.txt"].problem
        assert "CLIENTE vacío" in by_file["DUA_mal_mrn.txt"].problem

    def test_client_conflict_intruder_with_shorter_name_loses_by_majority(
        self, tmp_path: Path
    ) -> None:
        _write_doc(
            tmp_path,
            "DUA_26ES13YWB77MXATXKP.txt",
            doc_type="DUA",
            mrn="26ES13YWB77MXATXKP",
            client="Aceites del Sur, S.L.",
        )
        _write_doc(
            tmp_path,
            "FACTURA_26ES13YWB77MXATXKP.txt",
            doc_type="FACTURA",
            mrn="26ES13YWB77MXATXKP",
            client="Aceites del Sur, S.L.",
        )
        intruder = _write_doc(
            tmp_path,
            "BL_26ES13YWB77MXATXKP.txt",  # nombre más corto que DUA_ y FACTURA_
            doc_type="BL",
            mrn="26ES13YWB77MXATXKP",
            client="Cliente Intruso S.A.",
        )

        result = process_inbox(tmp_path, REF_DATE)

        assert result.total_files_analyzed == 3
        assert result.total_dossiers == 1
        assert result.dossiers[0].normalized_client == "Aceites_del_Sur_SL"
        assert result.dossiers[0].client_name == "Aceites del Sur, S.L."
        assert len(result.dossiers[0].documents) == 2
        assert result.total_incidents == 1
        assert result.incidents[0].filename == intruder.name
        assert result.incidents[0].decision == "Rechazado"
        assert "Conflicto de cliente" in result.incidents[0].problem

    def test_client_conflict_tie_rejects_all_documents_and_creates_no_dossier(
        self, tmp_path: Path
    ) -> None:
        doc_a = _write_doc(
            tmp_path,
            "DUA_26ES13YWB77MXATXKP.txt",
            doc_type="DUA",
            mrn="26ES13YWB77MXATXKP",
            client="Aceites del Sur, S.L.",
        )
        doc_b = _write_doc(
            tmp_path,
            "FACTURA_26ES13YWB77MXATXKP.txt",
            doc_type="FACTURA",
            mrn="26ES13YWB77MXATXKP",
            client="Otro Cliente S.A.",
        )

        result = process_inbox(tmp_path, REF_DATE)

        assert result.total_files_analyzed == 2
        assert result.total_dossiers == 0
        assert result.total_archived_documents == 0
        assert result.total_incidents == 2
        assert [inc.filename for inc in result.incidents] == [doc_a.name, doc_b.name]
        assert all(inc.decision == "Rechazado" for inc in result.incidents)
        assert all("Conflicto irresoluble de cliente" in inc.problem for inc in result.incidents)

    def test_process_inbox_missing_directory_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            process_inbox(tmp_path / "no_existe", REF_DATE)
